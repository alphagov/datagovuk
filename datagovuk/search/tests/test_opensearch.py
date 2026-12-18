import uuid
from datetime import datetime

import pytest
from django.core.cache import cache
from pydantic import ValidationError

from datagovuk.search.opensearch import (
    CollectionSearchResult,
    Dataset,
    DatasetSearchResult,
    Licence,
    Resource,
    get_directory_document_by_uuid,
    get_opensearch_client,
    get_organisation_slugs_by_name,
    search,
)

from .factories import CollectionFactory, DatasetFactory, OrganisationFactory, ResourceFactory

DIRECTORY_RESULTS = 20
EXTRA_RESULTS = 3
FILTERED_RESULTS = 2


def _rail_collection(**kwargs):
    """A collection that matches the query "rail", so tests that aren't about the query can still reach collections."""
    return CollectionFactory(**{"title": "Rail timetables", **kwargs})


def _slugs(documents):
    return [document.slug for document in documents]


def test_resource_last_updated_falls_back_to_created_at_when_no_last_modified():
    resource = Resource(**ResourceFactory(last_modified=None, created_at="2026-06-01T00:00:00+00:00"))
    assert resource.last_updated == datetime.fromisoformat("2026-06-01T00:00:00+00:00")


def test_resource_last_updated_prefers_last_modified_when_multiple_dates_present():
    resource = Resource(
        **ResourceFactory(
            last_modified="2026-01-01T00:00:00+00:00",
            created_at="2023-01-01T00:00:00+00:00",
        ),
    )
    assert resource.last_updated == datetime.fromisoformat("2026-01-01T00:00:00+00:00")


def test_resource_last_updated_returns_none_when_all_dates_absent():
    resource = Resource(**ResourceFactory(last_modified=None, created_at=None))
    assert resource.last_updated is None


def test_resource_supporting_document_name_defaults_to_no_name_specified():
    resource = Resource(**ResourceFactory(name=None, resource_type="supporting-document"))
    assert resource.name == "No name specified"


def test_resource_name_defaults_to_description_when_not_supporting_document():
    resource = Resource(**ResourceFactory(name=None, description="My description", resource_type="data-link"))
    assert resource.name == "My description"


def test_resource_name_is_none_when_no_name_or_description():
    resource = Resource(**ResourceFactory(name=None, resource_type="data-link"))
    assert resource.name is None


def test_resource_name_is_kept_when_present():
    resource = Resource(**ResourceFactory(name="My file", description="My description", resource_type="data-link"))
    assert resource.name == "My file"


def test_resource_is_csv_true_for_csv_format():
    assert Resource(**ResourceFactory(format="CSV")).is_csv is True


def test_resource_is_csv_false_for_non_csv_format():
    assert Resource(**ResourceFactory(format="JSON")).is_csv is False


def test_resource_is_csv_false_when_format_is_none():
    assert Resource(**ResourceFactory(format=None)).is_csv is False


def test_dataset_additional_information_list_converted_to_dict():
    dataset = DatasetFactory(additional_information=[{"key": "licence", "value": "test", "type": "string"}])
    assert Dataset(**dataset).additional_information == {"licence": "test"}


def test_dataset_additional_information_json_value_key_is_parsed():
    additional_information = [
        {"key": "access_constraints", "value": '["OGL"]', "type": "json"},
        {"key": "dataset-reference-date", "value": '[{"type": "creation", "value": "2026-01-01"}]', "type": "json"},
    ]
    dataset = DatasetFactory(additional_information=additional_information)
    assert Dataset(**dataset).additional_information == {
        "access_constraints": ["OGL"],
        "dataset-reference-date": [{"type": "creation", "value": "2026-01-01"}],
    }


def test_dataset_additional_information_invalid_json_falls_back_to_raw_string():
    dataset = DatasetFactory(
        additional_information=[{"key": "access_constraints", "value": "invalid-json", "type": "json"}],
    )
    assert Dataset(**dataset).additional_information == {"access_constraints": "invalid-json"}


def test_dataset_additional_information_none_value_falls_back_to_none():
    dataset = DatasetFactory(additional_information=[{"key": "access_constraints", "value": None, "type": "json"}])
    assert Dataset(**dataset).additional_information == {"access_constraints": None}


def test_dataset_additional_information_without_key_is_skipped():
    dataset = DatasetFactory(
        additional_information=[
            {"key": None, "value": "ignored", "type": "json"},
            {"key": "test-key", "value": "test-value", "type": "string"},
        ],
    )
    assert Dataset(**dataset).additional_information == {"test-key": "test-value"}


def test_dataset_additional_information_empty_list_produces_empty_dict():
    dataset = DatasetFactory(additional_information=[])
    assert Dataset(**dataset).additional_information == {}


def test_dataset_additional_information_defaults_to_empty_dict():
    dataset = DatasetFactory()
    del dataset["additional_information"]
    assert Dataset(**dataset).additional_information == {}


def test_dataset_is_harvested_true():
    dataset = DatasetFactory(is_harvested=True)
    assert Dataset(**dataset).is_harvested is True


def test_dataset_is_harvested_false():
    dataset = DatasetFactory(is_harvested=False)
    assert Dataset(**dataset).is_harvested is False


def test_dataset_url_contains_uuid_and_slug():
    dataset = DatasetFactory(slug="wanted")
    assert Dataset(**dataset).url == f"/v2/dataset/{dataset['uuid']}/wanted"


def test_dataset_search_result_url_matches_dataset_url():
    dataset = DatasetFactory(slug="wanted")
    assert DatasetSearchResult(**dataset).url == Dataset(**dataset).url


def test_dataset_preview_url_contains_dataset_uuid_slug_and_datafile_uuid():
    resource = ResourceFactory()
    dataset = Dataset(**DatasetFactory(slug="wanted", resources=[resource]))
    assert dataset.preview_url(dataset.resources[0]) == (
        f"/v2/dataset/{dataset.uuid}/wanted/datafile/{resource['uuid']}/preview"
    )


def test_dataset_is_harvested_defaults_to_false():
    dataset = DatasetFactory()
    del dataset["is_harvested"]
    assert Dataset(**dataset).is_harvested is False


def test_dataset_additional_information_metadata_date_is_parsed():
    dataset = DatasetFactory(
        additional_information=[{"key": "metadata-date", "value": "2026-03-04T05:06:07", "type": "string"}],
    )
    assert Dataset(**dataset).additional_information == {
        "metadata-date": datetime.fromisoformat("2026-03-04T05:06:07"),
    }


def test_dataset_additional_information_invalid_metadata_date_is_none():
    dataset = DatasetFactory(
        additional_information=[{"key": "metadata-date", "value": "not-a-date", "type": "string"}],
    )
    assert Dataset(**dataset).additional_information == {"metadata-date": None}


def test_dataset_additional_information_empty_metadata_date_is_none():
    dataset = DatasetFactory(additional_information=[{"key": "metadata-date", "value": None, "type": "string"}])
    assert Dataset(**dataset).additional_information == {"metadata-date": None}


def test_dataset_licence_is_converted_to_licence():
    dataset = Dataset(
        **DatasetFactory(licence={"slug": "uk-ogl", "title": "Open Government Licence", "url": "https://example.com"}),
    )

    assert dataset.licence == Licence(slug="uk-ogl", title="Open Government Licence", url="https://example.com")


def test_dataset_search_result_resources_formats_drops_blank_and_unrecognised_values_and_duplicates_and_sorts():
    result = DatasetSearchResult(
        **DatasetFactory(resources_formats=["XLS", "", " ", "CSV", "XLS", None, "NOT A FORMAT"]),
    )

    assert result.resources_formats == ["CSV", "XLS"]


def test_get_opensearch_client_connects_to_configured_cluster():
    client = get_opensearch_client()

    assert client.ping() is True


def test_search_for_collections_matches_on_title(opensearch_documents):
    opensearch_documents(
        [
            CollectionFactory(slug="in-title", title="Rail timetables"),
            CollectionFactory(slug="other", title="Bus routes"),
        ],
    )

    result = search("rail").collection
    assert _slugs(result.docs) == ["in-title"]


def test_search_for_collections_does_not_match_on_description(opensearch_documents):
    opensearch_documents(
        [CollectionFactory(title="Bus routes", description="Includes rail replacement services")],
    )

    result = search("rail").collection

    assert result.docs == []


def test_search_for_collections_matches_stemmed_title(opensearch_documents):
    opensearch_documents([CollectionFactory(slug="railway", title="Railway stations")])

    result = search("railways").collection

    assert _slugs(result.docs) == ["railway"]


def test_search_for_collections_with_padded_query_matches(opensearch_documents):
    opensearch_documents([CollectionFactory(slug="rail", title="Rail timetables")])

    result = search("  rail  ").collection

    assert _slugs(result.docs) == ["rail"]


def test_search_for_collections_with_quoted_query_only_matches_exact_phrase(opensearch_documents):
    opensearch_documents(
        [
            CollectionFactory(slug="exact", title="Rail timetables"),
            CollectionFactory(slug="reordered", title="Timetables for rail"),
            CollectionFactory(slug="separated", title="Rail and bus timetables"),
        ],
    )

    result = search('"rail timetables"').collection

    assert _slugs(result.docs) == ["exact"]


@pytest.mark.parametrize("query", [None, "", " ", " \t\n "])
def test_search_for_collections_with_blank_query_returns_no_collections(query, opensearch_documents):
    opensearch_documents(
        [
            CollectionFactory(slug="first", title="Rail timetables"),
            CollectionFactory(slug="second", title="Bus routes"),
        ],
    )

    result = search(query).collection

    assert result.docs == []
    assert result.total == 0


def test_search_for_collections_with_blank_query_and_publisher_returns_that_publisher(opensearch_documents):
    opensearch_documents(
        [
            CollectionFactory(slug="wanted", organisations=[OrganisationFactory(slug="wanted")]),
            CollectionFactory(slug="other", organisations=[OrganisationFactory(slug="other")]),
        ],
    )

    result = search("", {"publisher": "wanted"}).collection

    assert _slugs(result.docs) == ["wanted"]


@pytest.mark.parametrize(
    "filters",
    [
        {"format": "CSV"},
        {"open_government_licence_only": True, "include_datasets_with_no_links": True},
    ],
)
def test_search_for_collections_with_blank_query_and_only_other_filters_returns_no_collections(
    filters,
    opensearch_documents,
):
    opensearch_documents([CollectionFactory(slug="csv", topic_slug="transport", formats=["CSV"])])

    result = search("", filters).collection

    assert result.docs == []
    assert result.total == 0


def test_search_for_collections_with_blank_query_and_topic_returns_that_topic_most_recent_first(opensearch_documents):
    opensearch_documents(
        [
            CollectionFactory(slug="oldest", topic_slug="transport", updated_at="2024-01-01T00:00:00+00:00"),
            CollectionFactory(slug="newest", topic_slug="transport", updated_at="2026-01-01T00:00:00+00:00"),
            CollectionFactory(slug="middle", topic_slug="transport", updated_at="2025-01-01T00:00:00+00:00"),
            CollectionFactory(slug="health", topic_slug="health", updated_at="2027-01-01T00:00:00+00:00"),
        ],
    )

    result = search("", {"topic": "transport"}).collection

    assert _slugs(result.docs) == ["newest", "middle", "oldest"]


def test_search_for_collections_returns_raw_response_and_documents_in_hit_order(opensearch_documents):
    opensearch_documents([CollectionFactory(title=f"Rail collection {i}") for i in range(2)])

    result = search("rail").collection

    assert all(isinstance(doc, CollectionSearchResult) for doc in result.docs)
    assert _slugs(result.docs) == [hit["_source"]["slug"] for hit in result.response["hits"]["hits"]]
    assert len(result.docs) == len(result.response["hits"]["hits"])


def test_search_for_collections_only_fetches_search_result_fields(opensearch_documents):
    opensearch_documents([CollectionFactory(title="Rail collection")])

    result = search("rail").collection

    assert result.response["hits"]["hits"][0]["_source"].keys() == set(CollectionSearchResult.model_fields)


def test_search_for_collections_without_hits_returns_no_documents(opensearch_documents):
    opensearch_documents([CollectionFactory(title="Rail timetables")])

    result = search("nothing matches").collection

    assert result.total == 0
    assert result.docs == []


def test_search_for_collections_with_invalid_document_raises(opensearch_documents):
    opensearch_documents([{"uuid": str(uuid.uuid4()), "collection": "foo", "title": "Rail"}])

    with pytest.raises(ValidationError):
        search("rail")


def test_search_for_collections_only_returns_collection_documents(opensearch_documents):
    opensearch_documents(
        [
            DatasetFactory(slug="from-ckan"),
            _rail_collection(slug="from-collection"),
        ],
    )

    result = search("rail").collection

    assert _slugs(result.docs) == ["from-collection"]


def test_search_for_collections_returns_all_matching_documents(opensearch_documents):
    collection_count = 5
    opensearch_documents([_rail_collection() for _ in range(collection_count)])

    result = search("rail").collection

    assert len(result.docs) == collection_count
    assert result.total == collection_count


@pytest.mark.parametrize(
    "filters",
    [
        None,
        {},
        {
            "topic": "",
            "publisher": "",
            "format": "",
            "open_government_licence_only": False,
            "include_datasets_with_no_links": False,
        },
    ],
)
def test_search_for_collections_without_filter_values_matches_all(filters, opensearch_documents):
    opensearch_documents(
        [
            _rail_collection(slug="first", topic_slug="transport"),
            _rail_collection(slug="second", topic_slug="health"),
        ],
    )

    result = search("rail", filters).collection

    assert sorted(_slugs(result.docs)) == ["first", "second"]


def test_search_for_collections_filters_by_topic(opensearch_documents):
    opensearch_documents(
        [
            _rail_collection(slug="transport", topic_slug="transport"),
            _rail_collection(slug="health", topic_slug="health"),
            _rail_collection(slug="no-topic", topic_slug=None),
        ],
    )

    result = search("rail", {"topic": "transport"}).collection

    assert _slugs(result.docs) == ["transport"]


def test_search_for_collections_filters_by_publisher_on_any_organisation(opensearch_documents):
    opensearch_documents(
        [
            _rail_collection(slug="first-publisher", organisations=[OrganisationFactory(slug="wanted")]),
            _rail_collection(
                slug="second-publisher",
                organisations=[OrganisationFactory(slug="other"), OrganisationFactory(slug="wanted")],
            ),
            _rail_collection(slug="other-publisher", organisations=[OrganisationFactory(slug="other")]),
        ],
    )

    result = search("rail", {"publisher": "wanted"}).collection

    assert sorted(_slugs(result.docs)) == ["first-publisher", "second-publisher"]


def test_search_for_collections_filters_by_format_on_any_format(opensearch_documents):
    opensearch_documents(
        [
            _rail_collection(slug="csv", formats=["CSV"]),
            _rail_collection(slug="mixed", formats=["PDF", "CSV"]),
            _rail_collection(slug="pdf", formats=["PDF"]),
            _rail_collection(slug="no-formats", formats=[]),
        ],
    )

    result = search("rail", {"format": "CSV"}).collection

    assert sorted(_slugs(result.docs)) == ["csv", "mixed"]


def test_search_for_collections_combines_filters(opensearch_documents):
    opensearch_documents(
        [
            _rail_collection(slug="both", topic_slug="transport", formats=["CSV"]),
            _rail_collection(slug="topic-only", topic_slug="transport", formats=["PDF"]),
            _rail_collection(slug="format-only", topic_slug="health", formats=["CSV"]),
        ],
    )

    result = search("rail", {"topic": "transport", "format": "CSV"}).collection

    assert _slugs(result.docs) == ["both"]


def test_search_for_collections_combines_query_and_filters(opensearch_documents):
    opensearch_documents(
        [
            CollectionFactory(slug="rail-transport", title="Rail timetables", topic_slug="transport"),
            CollectionFactory(slug="rail-health", title="Rail accidents", topic_slug="health"),
            CollectionFactory(slug="bus-transport", title="Bus routes", topic_slug="transport"),
        ],
    )

    result = search("rail", {"topic": "transport"}).collection

    assert _slugs(result.docs) == ["rail-transport"]


def test_search_for_collections_ignores_dataset_only_filters(opensearch_documents):
    opensearch_documents([_rail_collection(slug="first"), _rail_collection(slug="second")])

    result = search("rail", {"open_government_licence_only": True, "include_datasets_with_no_links": True}).collection

    assert sorted(_slugs(result.docs)) == ["first", "second"]


def test_search_for_datasets_matches_on_title_and_description(opensearch_documents):
    opensearch_documents(
        [
            DatasetFactory(slug="in-title", title="Rail timetables"),
            DatasetFactory(slug="in-description", title="Bus routes", description="Includes rail replacement"),
            DatasetFactory(slug="other", title="Road traffic", description="Counts of vehicles"),
        ],
    )

    result = search("rail").directory

    assert sorted(_slugs(result.docs)) == ["in-description", "in-title"]


def test_search_for_datasets_ranks_title_matches_above_description_matches(opensearch_documents):
    opensearch_documents(
        [
            DatasetFactory(slug="in-description", title="Bus routes", description="Includes rail replacement"),
            DatasetFactory(slug="in-title", title="Rail timetables", description="Timetables for trains"),
        ],
    )

    result = search("rail").directory

    assert _slugs(result.docs) == ["in-title", "in-description"]


def test_search_for_datasets_matches_stemmed_title_and_description(opensearch_documents):
    opensearch_documents(
        [
            DatasetFactory(slug="in-title", title="Railway stations"),
            DatasetFactory(slug="in-description", title="Bus routes", description="Replacement railway services"),
        ],
    )

    result = search("railways").directory

    assert sorted(_slugs(result.docs)) == ["in-description", "in-title"]


def test_search_for_datasets_with_padded_query_matches(opensearch_documents):
    opensearch_documents([DatasetFactory(slug="rail", title="Rail timetables")])

    result = search("  rail  ").directory

    assert _slugs(result.docs) == ["rail"]


def test_search_for_datasets_with_quoted_query_only_matches_exact_phrase_in_title(opensearch_documents):
    opensearch_documents(
        [
            DatasetFactory(slug="exact", title="Rail timetables", description="Train times"),
            DatasetFactory(slug="reordered", title="Timetables for rail", description="Train times"),
            DatasetFactory(slug="separated", title="Rail and bus timetables", description="Train times"),
        ],
    )

    result = search('"rail timetables"').directory

    assert _slugs(result.docs) == ["exact"]


def test_search_for_datasets_with_quoted_query_only_matches_exact_phrase_in_description(opensearch_documents):
    opensearch_documents(
        [
            DatasetFactory(slug="exact", title="Bus routes", description="Includes rail replacement services"),
            DatasetFactory(slug="reordered", title="Bus routes", description="Replacement for rail services"),
            DatasetFactory(slug="separated", title="Bus routes", description="Rail and bus replacement services"),
        ],
    )

    result = search('"rail replacement"').directory

    assert _slugs(result.docs) == ["exact"]


@pytest.mark.parametrize("query", [None, "", " ", " \t\n "])
def test_search_for_datasets_with_blank_query_matches_all(query, opensearch_documents):
    opensearch_documents(
        [
            DatasetFactory(slug="first", title="Rail timetables"),
            DatasetFactory(slug="second", title="Bus routes"),
        ],
    )

    result = search(query).directory

    assert sorted(_slugs(result.docs)) == ["first", "second"]


def test_search_for_datasets_returns_raw_response_and_documents_in_hit_order(opensearch_documents):
    opensearch_documents([DatasetFactory(title=f"Rail dataset {i}") for i in range(2)])

    result = search("rail").directory

    assert all(isinstance(doc, DatasetSearchResult) for doc in result.docs)
    assert _slugs(result.docs) == [hit["_source"]["slug"] for hit in result.response["hits"]["hits"]]
    assert len(result.docs) == len(result.response["hits"]["hits"])


def test_search_for_datasets_only_fetches_search_result_fields(opensearch_documents):
    opensearch_documents([DatasetFactory(title="Rail dataset")])

    result = search("rail").directory

    assert result.response["hits"]["hits"][0]["_source"].keys() == set(DatasetSearchResult.model_fields)


def test_search_for_datasets_without_hits_returns_no_documents(opensearch_documents):
    opensearch_documents([DatasetFactory(title="Rail timetables")])

    result = search("nothing matches").directory

    assert result.total == 0
    assert result.docs == []


def test_search_for_datasets_with_invalid_document_raises(opensearch_documents):
    opensearch_documents([{"uuid": str(uuid.uuid4()), "slug": "rail", "title": "Rail"}])

    with pytest.raises(ValidationError):
        search("rail")


def test_search_for_datasets_only_returns_ckan_documents(opensearch_documents):
    opensearch_documents(
        [
            DatasetFactory(slug="from-ckan"),
            CollectionFactory(slug="from-collection"),
        ],
    )

    result = search("").directory

    assert _slugs(result.docs) == ["from-ckan"]


def test_search_for_datasets_limits_documents_but_not_total(opensearch_documents):
    opensearch_documents([DatasetFactory() for _ in range(DIRECTORY_RESULTS + EXTRA_RESULTS)])

    result = search("").directory

    assert len(result.docs) == DIRECTORY_RESULTS
    assert result.total == DIRECTORY_RESULTS + EXTRA_RESULTS


@pytest.mark.parametrize(
    "filters",
    [
        None,
        {},
        {
            "topic": "",
            "publisher": "",
            "format": "",
            "open_government_licence_only": False,
            "include_datasets_with_no_links": False,
        },
    ],
)
def test_search_for_datasets_without_filter_values_matches_all(filters, opensearch_documents):
    opensearch_documents(
        [
            DatasetFactory(slug="first", topic_slug="transport"),
            DatasetFactory(slug="second", topic_slug="health"),
        ],
    )

    result = search("", filters).directory

    assert sorted(_slugs(result.docs)) == ["first", "second"]


def test_search_for_datasets_filters_by_topic(opensearch_documents):
    opensearch_documents(
        [
            DatasetFactory(slug="transport", topic_slug="transport"),
            DatasetFactory(slug="health", topic_slug="health"),
            DatasetFactory(slug="no-topic", topic_slug=None),
        ],
    )

    result = search("", {"topic": "transport"}).directory

    assert _slugs(result.docs) == ["transport"]


def test_search_for_datasets_filters_by_publisher_on_any_organisation(opensearch_documents):
    opensearch_documents(
        [
            DatasetFactory(slug="first-publisher", organisations=[OrganisationFactory(slug="wanted")]),
            DatasetFactory(
                slug="second-publisher",
                organisations=[OrganisationFactory(slug="other"), OrganisationFactory(slug="wanted")],
            ),
            DatasetFactory(slug="other-publisher", organisations=[OrganisationFactory(slug="other")]),
        ],
    )

    result = search("", {"publisher": "wanted"}).directory

    assert sorted(_slugs(result.docs)) == ["first-publisher", "second-publisher"]


def test_search_for_datasets_filters_by_format_on_any_resource(opensearch_documents):
    opensearch_documents(
        [
            DatasetFactory(slug="csv", resources=[ResourceFactory(format="CSV")]),
            DatasetFactory(slug="mixed", resources=[ResourceFactory(format="PDF"), ResourceFactory(format="CSV")]),
            DatasetFactory(slug="pdf", resources=[ResourceFactory(format="PDF")]),
            DatasetFactory(slug="no-resources", resources=[]),
        ],
    )

    result = search("", {"format": "CSV"}).directory

    assert sorted(_slugs(result.docs)) == ["csv", "mixed"]


def test_search_for_datasets_filters_by_open_government_licence_only(opensearch_documents):
    opensearch_documents(
        [
            DatasetFactory(slug="ogl", licence={"slug": "uk-ogl", "title": "Open Government Licence"}),
            DatasetFactory(slug="other-licence", licence={"slug": "cc-by", "title": "Creative Commons"}),
            DatasetFactory(slug="no-licence", licence=None),
        ],
    )

    result = search("", {"open_government_licence_only": True}).directory

    assert _slugs(result.docs) == ["ogl"]


def test_search_for_datasets_combines_filters(opensearch_documents):
    opensearch_documents(
        [
            DatasetFactory(slug="both", topic_slug="transport", resources=[ResourceFactory(format="CSV")]),
            DatasetFactory(slug="topic-only", topic_slug="transport", resources=[ResourceFactory(format="PDF")]),
            DatasetFactory(slug="format-only", topic_slug="health", resources=[ResourceFactory(format="CSV")]),
        ],
    )

    result = search("", {"topic": "transport", "format": "CSV"}).directory

    assert _slugs(result.docs) == ["both"]


def test_search_for_datasets_combines_query_and_filters(opensearch_documents):
    opensearch_documents(
        [
            DatasetFactory(slug="rail-transport", title="Rail timetables", topic_slug="transport"),
            DatasetFactory(slug="rail-health", title="Rail accidents", topic_slug="health"),
            DatasetFactory(slug="bus-transport", title="Bus routes", topic_slug="transport"),
        ],
    )

    result = search("rail", {"topic": "transport"}).directory

    assert _slugs(result.docs) == ["rail-transport"]


def test_search_for_datasets_with_filters_total_excludes_filtered_documents(opensearch_documents):
    opensearch_documents(
        [DatasetFactory(topic_slug="transport") for _ in range(FILTERED_RESULTS)]
        + [DatasetFactory(topic_slug="health") for _ in range(EXTRA_RESULTS)],
    )

    result = search("", {"topic": "transport"}).directory

    assert len(result.docs) == FILTERED_RESULTS
    assert result.total == FILTERED_RESULTS


def test_search_for_datasets_ignores_filters_which_are_not_facets(opensearch_documents):
    opensearch_documents([DatasetFactory(slug="first"), DatasetFactory(slug="second")])

    result = search("", {"not_a_facet": "value"}).directory

    assert sorted(_slugs(result.docs)) == ["first", "second"]


def test_search_for_datasets_excludes_datasets_with_no_links_by_default(opensearch_documents):
    opensearch_documents([DatasetFactory(slug="with-links"), DatasetFactory(slug="no-links", resources=[])])

    result = search("").directory

    assert _slugs(result.docs) == ["with-links"]
    assert result.total == 1


def test_search_for_datasets_with_include_datasets_with_no_links_returns_all(opensearch_documents):
    opensearch_documents([DatasetFactory(slug="with-links"), DatasetFactory(slug="no-links", resources=[])])

    result = search("", {"include_datasets_with_no_links": True}).directory

    assert sorted(_slugs(result.docs)) == ["no-links", "with-links"]


def test_search_for_datasets_returns_topic_facet_with_labels_and_counts(opensearch_documents):
    opensearch_documents(
        [
            DatasetFactory(topic_slug="transport", topic="Transport"),
            DatasetFactory(topic_slug="transport", topic="Transport"),
            DatasetFactory(topic_slug="health", topic="Health"),
            DatasetFactory(topic_slug=None),
        ],
    )

    result = search("").directory

    assert result.facets["topic"] == [
        {"value": "transport", "label": "Transport", "count": 2},
        {"value": "health", "label": "Health", "count": 1},
    ]


def test_search_for_datasets_returns_publisher_facet_with_labels_and_counts(opensearch_documents):
    wanted = OrganisationFactory(slug="wanted", name="Wanted Publisher")
    opensearch_documents(
        [
            DatasetFactory(organisations=[wanted]),
            DatasetFactory(organisations=[wanted]),
            DatasetFactory(organisations=[OrganisationFactory(slug="other", name="Other Publisher")]),
        ],
    )

    result = search("").directory

    assert result.facets["publisher"] == [
        {"value": "wanted", "label": "Wanted Publisher", "count": 2},
        {"value": "other", "label": "Other Publisher", "count": 1},
    ]


def test_search_for_datasets_omits_blank_formats_from_format_facet(opensearch_documents):
    opensearch_documents(
        [DatasetFactory(resources=[ResourceFactory(format=""), ResourceFactory(format="CSV")])],
    )

    result = search("").directory

    assert [facet["value"] for facet in result.facets["format"]] == ["csv"]


def test_search_for_datasets_only_offers_known_formats_in_format_facet(opensearch_documents):
    opensearch_documents(
        [DatasetFactory(resources=[ResourceFactory(format="CSV"), ResourceFactory(format="not a real format")])],
    )

    result = search("").directory

    assert [facet["value"] for facet in result.facets["format"]] == ["csv"]


def test_search_for_datasets_orders_format_facet_by_dataset_count_not_resource_count(opensearch_documents):
    opensearch_documents(
        [
            DatasetFactory(resources=[ResourceFactory(format="CSV") for _ in range(5)]),
            DatasetFactory(resources=[ResourceFactory(format="PDF")]),
            DatasetFactory(resources=[ResourceFactory(format="PDF")]),
        ],
    )

    result = search("").directory

    assert [(facet["value"], facet["count"]) for facet in result.facets["format"]] == [("pdf", 2), ("csv", 1)]


def test_search_for_datasets_returns_format_facet_counting_datasets_not_resources(opensearch_documents):
    opensearch_documents(
        [
            DatasetFactory(resources=[ResourceFactory(format="CSV"), ResourceFactory(format="CSV")]),
            DatasetFactory(resources=[ResourceFactory(format="CSV"), ResourceFactory(format="PDF")]),
        ],
    )

    result = search("").directory

    assert result.facets["format"] == [
        {"value": "csv", "label": "csv", "count": 2},
        {"value": "pdf", "label": "pdf", "count": 1},
    ]


def test_search_for_datasets_returns_open_government_licence_facet_count(opensearch_documents):
    opensearch_documents(
        [
            DatasetFactory(licence={"slug": "uk-ogl", "title": "Open Government Licence"}),
            DatasetFactory(licence={"slug": "cc-by", "title": "Creative Commons"}),
            DatasetFactory(licence=None),
        ],
    )

    result = search("").directory

    assert result.facets["open_government_licence_only"] == [
        {"value": "on", "label": "Open Government Licence", "count": 1},
    ]


@pytest.mark.parametrize("include_datasets_with_no_links", [False, True])
def test_search_for_datasets_returns_include_datasets_with_no_links_facet_count(
    include_datasets_with_no_links,
    opensearch_documents,
):
    opensearch_documents([DatasetFactory(), DatasetFactory(resources=[]), DatasetFactory(resources=[])])

    result = search("", {"include_datasets_with_no_links": include_datasets_with_no_links}).directory

    assert result.facets["include_datasets_with_no_links"] == [
        {"value": "on", "label": "Include datasets with no links", "count": 2},
    ]


def test_search_for_datasets_excludes_datasets_with_no_links_from_other_facet_counts(opensearch_documents):
    opensearch_documents(
        [
            DatasetFactory(topic_slug="transport", topic="Transport"),
            DatasetFactory(topic_slug="health", topic="Health", resources=[]),
        ],
    )

    result = search("").directory

    assert result.facets["topic"] == [{"value": "transport", "label": "Transport", "count": 1}]


def test_search_for_datasets_facets_are_narrowed_by_query(opensearch_documents):
    opensearch_documents(
        [
            DatasetFactory(title="Rail timetables", topic_slug="transport", topic="Transport"),
            DatasetFactory(title="Hospital waiting times", topic_slug="health", topic="Health"),
        ],
    )

    result = search("rail").directory

    assert result.facets["topic"] == [{"value": "transport", "label": "Transport", "count": 1}]


def test_search_for_datasets_with_filters_narrows_other_facets_but_not_its_own(opensearch_documents):
    opensearch_documents(
        [
            DatasetFactory(
                topic_slug="transport",
                topic="Transport",
                resources=[ResourceFactory(format="CSV")],
                licence={"slug": "uk-ogl", "title": "Open Government Licence"},
            ),
            DatasetFactory(topic_slug="transport", topic="Transport", resources=[ResourceFactory(format="PDF")]),
            DatasetFactory(topic_slug="health", topic="Health", resources=[ResourceFactory(format="PDF")]),
        ],
    )

    result = search("", {"topic": "transport", "open_government_licence_only": True}).directory

    assert result.facets["topic"] == [{"value": "transport", "label": "Transport", "count": 1}]
    assert result.facets["format"] == [{"value": "csv", "label": "csv", "count": 1}]
    assert result.facets["open_government_licence_only"] == [
        {"value": "on", "label": "Open Government Licence", "count": 1},
    ]


def test_search_for_datasets_with_topic_filter_keeps_other_topics_in_topic_facet(opensearch_documents):
    opensearch_documents(
        [
            DatasetFactory(topic_slug="transport", topic="Transport", resources=[ResourceFactory(format="CSV")]),
            DatasetFactory(topic_slug="health", topic="Health", resources=[ResourceFactory(format="PDF")]),
        ],
    )

    result = search("", {"topic": "transport"}).directory

    assert len(result.docs) == 1
    assert result.facets["topic"] == [
        {"value": "health", "label": "Health", "count": 1},
        {"value": "transport", "label": "Transport", "count": 1},
    ]
    assert result.facets["format"] == [{"value": "csv", "label": "csv", "count": 1}]


def test_get_directory_document_by_uuid_found(opensearch_documents):
    dataset = DatasetFactory(title="Wanted dataset")
    opensearch_documents([dataset, DatasetFactory()])

    document = get_directory_document_by_uuid(uuid.UUID(dataset["uuid"]))

    assert isinstance(document, Dataset)
    assert document.uuid == dataset["uuid"]
    assert document.title == "Wanted dataset"


def test_get_directory_document_by_uuid_not_found(opensearch_documents):
    opensearch_documents([DatasetFactory()])

    assert get_directory_document_by_uuid(uuid.uuid4()) is None


def test_get_directory_document_by_uuid_ignores_collection_document_with_same_uuid(opensearch_documents):
    collection = CollectionFactory()
    opensearch_documents([collection])

    assert get_directory_document_by_uuid(uuid.UUID(collection["uuid"])) is None


def test_get_directory_document_by_uuid_with_invalid_document_raises(opensearch_documents):
    document_uuid = uuid.uuid4()
    opensearch_documents([{"uuid": str(document_uuid), "slug": "wanted"}])

    with pytest.raises(ValidationError):
        get_directory_document_by_uuid(document_uuid)


def test_get_organisation_slugs_by_name_returns_all_organisations(opensearch_documents):
    opensearch_documents(
        [
            DatasetFactory(organisations=[OrganisationFactory(name="First", slug="first")]),
            DatasetFactory(
                organisations=[
                    OrganisationFactory(name="Second", slug="second"),
                    OrganisationFactory(name="Third", slug="third"),
                ],
            ),
        ],
    )

    assert get_organisation_slugs_by_name() == {"First": "first", "Second": "second", "Third": "third"}


def test_get_organisation_slugs_by_name_deduplicates_organisations_across_datasets(opensearch_documents):
    organisation = OrganisationFactory(name="Shared", slug="shared")
    opensearch_documents([DatasetFactory(organisations=[organisation]), DatasetFactory(organisations=[organisation])])

    assert get_organisation_slugs_by_name() == {"Shared": "shared"}


def test_get_organisation_slugs_by_name_ignores_collection_organisations(opensearch_documents):
    opensearch_documents(
        [
            DatasetFactory(organisations=[OrganisationFactory(name="Dataset org", slug="dataset-org")]),
            CollectionFactory(organisations=[OrganisationFactory(name="Collection org", slug="collection-org")]),
        ],
    )

    assert get_organisation_slugs_by_name() == {"Dataset org": "dataset-org"}


def test_get_organisation_slugs_by_name_with_empty_index_returns_empty_dict(opensearch_documents):
    assert get_organisation_slugs_by_name() == {}


def test_get_organisation_slugs_by_name_is_cached(opensearch_documents):
    opensearch_documents([DatasetFactory(organisations=[OrganisationFactory(name="First", slug="first")])])
    get_organisation_slugs_by_name()

    opensearch_documents([DatasetFactory(organisations=[OrganisationFactory(name="Second", slug="second")])])

    assert get_organisation_slugs_by_name() == {"First": "first"}


def test_get_organisation_slugs_by_name_updates_after_cache_expiry(opensearch_documents):
    opensearch_documents([DatasetFactory(organisations=[OrganisationFactory(name="First", slug="first")])])
    get_organisation_slugs_by_name()

    cache.clear()
    opensearch_documents([DatasetFactory(organisations=[OrganisationFactory(name="Second", slug="second")])])

    assert get_organisation_slugs_by_name() == {"First": "first", "Second": "second"}
