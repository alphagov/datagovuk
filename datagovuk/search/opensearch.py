import json
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache

import boto3
from cache_memoize import cache_memoize
from django.conf import settings
from django.urls import reverse
from opensearchpy import AWSV4SignerAuth, MultiSearch, OpenSearch, Q, RequestsHttpConnection, Search
from opensearchpy.helpers.faceted_search import Facet, FacetedResponse, FacetedSearch, TermsFacet
from opensearchpy.helpers.query import Terms
from pydantic import BaseModel, Field, field_validator, model_validator

from .constants import FormatChoices

# Must not exceed the index's `index.max_result_window` (OpenSearch defaults to 10,000, so it needs raising).
# Results beyond this are unreachable: pagination is clipped. The indexer warns when the dataset count passes it;
# we'd then need to raise the index setting or move to `search_after` (cursor) pagination.
MAX_RESULT_WINDOW = 100_000
# Safety cap on collection pages returned for a search. In the current design they only appear at the top of
# results, no pagination so 10 is reasonable
MAX_COLLECTION_RESULTS = 10
ORGANISATION_CACHE_SECONDS = 60 * 60
EMPTY_RESPONSE = {"hits": {"total": {"value": 0}, "hits": []}}


def is_known_format(value):
    """
    Whether a format is one we offer as a filter. Blank and unrecognised formats are left out wherever formats
    are listed, so the facet and the results always agree.
    """
    value = (value or "").strip().upper()
    return bool(value) and value in FormatChoices.values


class Organisation(BaseModel):
    uuid: str
    slug: str
    name: str


class Licence(BaseModel):
    slug: str
    title: str | None = None
    url: str | None = None


class Resource(BaseModel):
    uuid: str
    name: str | None = None
    description: str | None = None
    format: str | None = None
    url: str
    resource_type: str | None = None
    size: int | None = None
    created_at: datetime | None = None
    last_modified: datetime | None = None

    @model_validator(mode="before")
    @classmethod
    def default_name(cls, data):
        if not data.get("name"):
            if data.get("resource_type") == "supporting-document":
                data["name"] = "No name specified"
            else:
                data["name"] = data.get("description")
        return data

    @property
    def file_size(self):
        return self.size

    @property
    def last_updated(self):
        return self.last_modified or self.created_at

    @property
    def is_csv(self):
        return self.format == "CSV"


class Dataset(BaseModel):
    uuid: str
    slug: str
    title: str
    description_raw: str
    description: str
    is_harvested: bool = False
    organisations: list[Organisation] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
    additional_information: dict = Field(default_factory=dict)
    resources: list[Resource] = Field(default_factory=list)
    topic: str | None = None
    licence: Licence | None = None
    licence_custom: str | None = None
    contact_email: str | None = None
    foi_email: str | None = None
    foi_web: str | None = None

    @property
    def name(self):
        return self.slug

    @property
    def url(self):
        return reverse("search:dataset", kwargs={"uuid": self.uuid, "slug": self.slug})

    def preview_url(self, datafile):
        return reverse(
            "search:preview",
            kwargs={"dataset_uuid": self.uuid, "slug": self.slug, "datafile_uuid": datafile.uuid},
        )

    @property
    def datafiles(self):
        return [resource for resource in self.resources if resource.resource_type != "supporting-document"]

    @property
    def docs(self):
        return [resource for resource in self.resources if resource.resource_type == "supporting-document"]

    @model_validator(mode="before")
    @classmethod
    def convert_additional_information(cls, data):
        result = {}
        for info in data.get("additional_information", []):
            key = info.get("key")
            value = info.get("value")
            value_type = info.get("type")
            if key is not None:
                if value_type == "json":
                    try:
                        result[key] = json.loads(value)
                    except json.JSONDecodeError, TypeError:
                        result[key] = value
                elif key == "metadata-date":
                    try:
                        result[key] = datetime.fromisoformat(value) if value else None
                    except ValueError:
                        result[key] = None
                else:
                    result[key] = value
        data["additional_information"] = result
        return data

    @property
    def organisation(self):
        return self.organisations[0]


class DatasetSearchResult(BaseModel):
    """A single dataset hit in search results, with only the fields the results list displays."""

    uuid: str
    slug: str
    title: str
    description: str
    organisations: list[Organisation] = Field(default_factory=list)
    updated_at: datetime
    resources_formats: list[str | None] = Field(default_factory=list)

    @field_validator("resources_formats")
    @classmethod
    def clean_resources_formats(cls, formats):
        """
        The index can hold blank, repeated or unrecognised formats, so keep each known format once, sorted.
        """
        return sorted({format_.strip() for format_ in formats if is_known_format(format_)})

    @property
    def organisation(self):
        return self.organisations[0]

    @property
    def url(self):
        return reverse("search:dataset", kwargs={"uuid": self.uuid, "slug": self.slug})


class CollectionSearchResult(BaseModel):
    """A single collection hit in search results, with only the fields the results list displays."""

    slug: str
    collection: str | None = None
    title: str
    description: str


@dataclass(frozen=True)
class SearchResult:
    response: dict
    docs: list

    @property
    def total(self):
        return self.response["hits"]["total"]["value"]


@dataclass(frozen=True)
class DirectorySearchResult(SearchResult):
    facets: dict


@dataclass(frozen=True)
class CombinedSearchResult:
    directory: DirectorySearchResult
    collection: SearchResult


def get_aws_sigv4_auth():
    session = boto3.Session()
    credentials = session.get_credentials()
    region = settings.AWS_REGION
    return AWSV4SignerAuth(credentials, region)


# singleton client; such that the same client/connection pool is shared between multiple requests/threads
@lru_cache
def get_opensearch_client():
    return OpenSearch(
        hosts=[settings.OPENSEARCH_URL],
        use_ssl=settings.AWS_OPENSEARCH_USE_SSL,
        verify_certs=settings.AWS_OPENSEARCH_VERIFY_CERTS,
        connection_class=RequestsHttpConnection,
        http_auth=get_aws_sigv4_auth(),
    )


class MultiTermsFacet(Facet):
    """
    Facet over several fields at once (e.g. a slug and its display label), filtered on the first field only.
    """

    agg_type = "multi_terms"

    def __init__(self, fields, **kwargs):
        self._fields = fields
        super().__init__(terms=[{"field": field} for field in fields], **kwargs)

    def add_filter(self, filter_values):
        slug_field = self._fields[0]
        return Terms(**{slug_field: filter_values})

    def get_value(self, bucket):
        return tuple(bucket["key"])

    def is_filtered(self, key, filter_values):
        return key[0] in filter_values


class BooleanFilterFacet(Facet):
    """
    Facet with a single "on" value, which counts and filters by documents matching `query`.
    """

    agg_type = "filters"

    def __init__(self, query, **kwargs):
        self._query = query
        super().__init__(filters={"on": query}, **kwargs)

    def add_filter(self, filter_values):
        return self._query

    def get_values(self, data, filter_values):
        return [("on", data["buckets"]["on"]["doc_count"], bool(filter_values))]


class BooleanIncludeFacet(BooleanFilterFacet):
    """
    Facet with a single "on" value, which excludes documents matching `query` unless selected.

    The count is of documents matching `query`, i.e. those which selecting it would include.
    """

    def add_filter(self, filter_values):
        if any(filter_values):
            return None
        return ~self._query

    def get_values(self, data, filter_values):
        return [("on", data["buckets"]["on"]["doc_count"], any(filter_values))]


# Most recently updated first. Tie-break on slug so results are stable when documents share an updated_at.
RECENT_SORT = ({"updated_at": {"order": "desc"}}, {"slug": {"order": "asc"}})
# Sorts other than "best", which is OpenSearch's default relevance order.
DIRECTORY_SORTS = {"recent": RECENT_SORT}


class DirectorySearch(FacetedSearch):
    facets = {
        "topic": MultiTermsFacet(fields=["topic_slug", "topic.keyword"], size=10000),
        "publisher": MultiTermsFacet(fields=["organisations.slug", "organisations.name.keyword"], size=10000),
        "format": TermsFacet(field="resources_formats"),
        "open_government_licence_only": BooleanFilterFacet(Q("term", licence__slug="uk-ogl")),
        "include_datasets_with_no_links": BooleanIncludeFacet(Q("term", resources_count=0)),
    }

    def __init__(self, query=None, filters=None, sort="best"):
        # Always add the include_datasets_with_no_links filter, so that they are excluded unless selected
        super().__init__(
            query,
            filters={"include_datasets_with_no_links": False, **(filters or {})},
            sort=DIRECTORY_SORTS.get(sort, ()),
        )

    def search(self):
        search = Search(index=settings.OPENSEARCH_DATASETS_INDEX)
        return search.response_class(FacetedResponse).extra(size=20, track_total_hits=True)

    def built_search(self):
        """The fully built search (query, filters, facets and sort), for running outside of execute()."""
        return self._s

    def wrap_response(self, raw_response):
        """Wrap a raw response from built_search() so its facets resolve, as execute() would."""
        response = FacetedResponse(self._s, raw_response)
        response._faceted_search = self  # noqa: SLF001
        return response

    def query(self, search, query):
        if query and query.strip():
            return search.query(
                "simple_query_string",
                query=query,
                fields=[
                    "title^2",
                    "description.english",
                ],
            )
        return search


def _get_directory_facets(response):
    facets = response.facets
    return {
        "topic": [{"value": value, "label": label, "count": count} for (value, label), count, _ in facets.topic],
        "publisher": [
            {"value": value, "label": label, "count": count} for (value, label), count, _ in facets.publisher
        ],
        "format": [
            {"value": value, "label": value, "count": count}
            for value, count, _ in facets.format
            if is_known_format(value)
        ],
        "open_government_licence_only": [
            {"value": value, "label": "Open Government Licence", "count": count}
            for value, count, _ in facets.open_government_licence_only
        ],
        "include_datasets_with_no_links": [
            {"value": value, "label": "Include datasets with no links", "count": count}
            for value, count, _ in facets.include_datasets_with_no_links
        ],
    }


def _search_collections(query, filters=None):
    if not filters:
        filters = {}

    search = (
        Search(index=settings.OPENSEARCH_COLLECTIONS_INDEX)
        .source(list(CollectionSearchResult.model_fields))
        .extra(size=MAX_COLLECTION_RESULTS)
    )
    if query and query.strip():
        search = search.query(
            "simple_query_string",
            query=query,
            fields=[
                "title^3",  # High relevance for exact/standard title matches
                "title.english^2",  # Medium relevance for stemmed English title matches
            ],
        )
    else:
        # Nothing to rank by, so show the most recent
        search = search.sort(*RECENT_SORT)

    if filters.get("publisher"):
        search = search.filter("term", organisations__slug=filters["publisher"])
    if filters.get("format"):
        search = search.filter("term", formats=filters["format"])
    if filters.get("topic"):
        search = search.filter("term", topic_slug=filters["topic"])

    return search


def _search_directory(query, filters=None, sort="best"):
    facet_filters = {name: value for name, value in (filters or {}).items() if name in DirectorySearch.facets and value}
    return DirectorySearch(query, filters=facet_filters, sort=sort)


def search(query, filters=None, start=0, rows=20, sort="best"):
    multisearch = MultiSearch(using=get_opensearch_client())
    # The search page highlights collection pages for a query, or for a topic or publisher, so only look for them then
    # and on the first page of results. A format is too broad on its own: most collections include the common ones.
    is_collections_search = start == 0 and bool(
        (query and query.strip()) or (filters and (filters.get("topic") or filters.get("publisher"))),
    )
    search_directory = _search_directory(query, filters, sort)
    multisearch = multisearch.add(
        search_directory.built_search().source(list(DatasetSearchResult.model_fields))[start : start + rows],
    )
    if is_collections_search:
        multisearch = multisearch.add(_search_collections(query, filters))
    response = multisearch.execute()
    directory_response = search_directory.wrap_response(response[0].to_dict())
    raw_directory_response = directory_response.to_dict()
    directory_documents = [DatasetSearchResult(**hit["_source"]) for hit in raw_directory_response["hits"]["hits"]]
    directory_result = DirectorySearchResult(
        response=raw_directory_response,
        docs=directory_documents,
        facets=_get_directory_facets(directory_response),
    )
    collection_result = SearchResult(response=EMPTY_RESPONSE, docs=[])
    if is_collections_search:
        collection_response = response[1].to_dict()
        collection_documents = [CollectionSearchResult(**hit["_source"]) for hit in collection_response["hits"]["hits"]]
        collection_result = SearchResult(response=collection_response, docs=collection_documents)
    return CombinedSearchResult(directory=directory_result, collection=collection_result)


@cache_memoize(ORGANISATION_CACHE_SECONDS)
def get_organisation_slugs_by_name():
    # `organisations` isn't a nested field, so aggregating over name and slug together would pair every name with
    # every slug on datasets with several organisations. Instead, take the name from one dataset per slug.
    response = get_opensearch_client().search(
        index=settings.OPENSEARCH_DATASETS_INDEX,
        body={
            "size": 0,
            "aggs": {
                "organisations": {
                    "terms": {"field": "organisations.slug", "size": 10000},
                    "aggs": {"dataset": {"top_hits": {"size": 1, "_source": ["organisations"]}}},
                },
            },
        },
    )
    slugs_by_name = {}
    for bucket in response["aggregations"]["organisations"]["buckets"]:
        dataset = bucket["dataset"]["hits"]["hits"][0]["_source"]
        for organisation in dataset["organisations"]:
            if organisation["slug"] == bucket["key"]:
                slugs_by_name[organisation["name"]] = organisation["slug"]
    return slugs_by_name


def get_directory_document_by_uuid(uuid):
    query_body = {
        "query": {
            "bool": {
                "filter": [
                    {"term": {"uuid": str(uuid)}},
                ],
            },
        },
        "size": 1,
    }

    response = get_opensearch_client().search(index=settings.OPENSEARCH_DATASETS_INDEX, body=query_body)

    hits = response["hits"]["hits"]
    if not hits:
        return None  # Document not found

    source_data = hits[0]["_source"]

    return Dataset(**source_data)
