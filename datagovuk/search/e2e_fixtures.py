import uuid

from django.conf import settings
from django.core.cache import cache
from opensearchpy import helpers

from .opensearch import get_opensearch_client
from .tests.factories import DatasetFactory, OrganisationFactory, ResourceFactory

ORGANISATION = OrganisationFactory(
    uuid="5b0f1c8e-3d64-4b8a-9a8e-4a3f6f1e0c01",
    slug="e2e-search-publisher-1",
    name="E2E Search Publisher 1",
)
ORGANISATION_2 = OrganisationFactory(
    uuid="5b0f1c8e-3d64-4b8a-9a8e-4a3f6f1e0c02",
    slug="e2e-search-publisher-2",
    name="E2E Search Publisher 2",
)
OGL_LICENCE = {
    "slug": "uk-ogl",
    "title": "Open Government Licence",
    "url": "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/",
}

DATASET_UUID = "3c1d6f0a-2b8e-4f47-8d6a-7e1f2a9b5c01"
DATASET_SLUG = "e2e-search-dataset-page"
DATASET_TITLE = "E2E Dataset page"
DATAFILE_NAME = "E2E data file"
SUPPORTING_DOCUMENT_NAME = "E2E supporting document"

# Matches only the search datasets, not the dataset page or pagination datasets, nor any collection
SEARCH_QUERY = '"E2E Search"'
PAGINATION_QUERY = '"E2E Pagination"'
PAGINATION_DATASET_COUNT = 25

# Namespace for the fixed uuids of fixture datasets, so that reloading the fixtures updates them rather than adding
# duplicates
E2E_UUID_NAMESPACE = uuid.UUID("3c1d6f0a-2b8e-4f47-8d6a-7e1f2a9b5c00")


def fixture_dataset(slug, **kwargs):
    return DatasetFactory(uuid=str(uuid.uuid5(E2E_UUID_NAMESPACE, slug)), slug=slug, **kwargs)


def dataset_page_dataset():
    return DatasetFactory(
        uuid=DATASET_UUID,
        slug=DATASET_SLUG,
        title=DATASET_TITLE,
        description_raw="A fully populated dataset for the dataset page.",
        description="A fully populated dataset for the dataset page.",
        organisations=[ORGANISATION],
        topic="Environment",
        topic_slug="environment",
        licence=OGL_LICENCE,
        contact_email="e2e-enquiries@example.com",
        foi_email="e2e-foi@example.com",
        additional_information=[
            {"key": "frequency-of-update", "value": "annual", "type": "string"},
            {"key": "responsible-party", "value": "E2E Search Publisher 1 (pointOfContact)", "type": "string"},
        ],
        resources=[
            ResourceFactory(
                uuid="3c1d6f0a-2b8e-4f47-8d6a-7e1f2a9b5c02",
                name=DATAFILE_NAME,
                url="https://example.com/e2e-data-file.csv",
            ),
            ResourceFactory(
                uuid="3c1d6f0a-2b8e-4f47-8d6a-7e1f2a9b5c03",
                name=SUPPORTING_DOCUMENT_NAME,
                url="https://example.com/e2e-supporting-document.pdf",
                format="PDF",
                resource_type="supporting-document",
            ),
        ],
    )


def search_datasets():
    """
    Datasets which each differ from the generic one by one filterable or sortable field.
    """
    return [
        fixture_dataset(slug="e2e-search-dataset-generic", organisations=[ORGANISATION]),
        fixture_dataset(slug="e2e-search-dataset-publisher", organisations=[ORGANISATION_2]),
        fixture_dataset(
            slug="e2e-search-dataset-topic",
            organisations=[ORGANISATION],
            topic="Environment",
            topic_slug="environment",
        ),
        fixture_dataset(
            slug="e2e-search-dataset-format",
            organisations=[ORGANISATION],
            resources=[ResourceFactory(format="GEOJSON")],
        ),
        fixture_dataset(slug="e2e-search-dataset-licence", organisations=[ORGANISATION], licence=OGL_LICENCE),
        fixture_dataset(
            slug="e2e-search-dataset-recent",
            organisations=[ORGANISATION],
            updated_at="2026-01-01T00:00:00+00:00",
        ),
        fixture_dataset(slug="e2e-search-dataset-no-links", organisations=[ORGANISATION], resources=[]),
    ]


def pagination_datasets():
    return [
        fixture_dataset(slug=f"e2e-pagination-dataset-{n}", organisations=[ORGANISATION])
        for n in range(1, PAGINATION_DATASET_COUNT + 1)
    ]


def create_e2e_fixtures():
    """
    Adds the E2E fixture datasets to the datasets index, creating the index if it doesn't exist. Existing documents
    are left in place, and fixture datasets are updated by their fixed uuids.

    Collections are not created: searches use the collections already in the opensearch image, which come from the
    static content in this repository.
    """
    client = get_opensearch_client()
    index = settings.OPENSEARCH_DATASETS_INDEX
    if not client.indices.exists(index=index):
        # The `datasets-*` index template baked into the opensearch image supplies the mapping
        client.indices.create(index=index, body={"settings": {"number_of_replicas": 0}})
    documents = [dataset_page_dataset(), *search_datasets(), *pagination_datasets()]
    helpers.bulk(
        client,
        ({"_index": index, "_id": document["uuid"], "_source": document} for document in documents),
        refresh=True,
    )
    cache.clear()
