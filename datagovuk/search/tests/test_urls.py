import uuid
from http import HTTPStatus

import pytest
from django.urls import NoReverseMatch, reverse

from .factories import DatasetFactory


def test_search_urls_are_present_when_search_v2_flag_is_enabled(client, set_search_v2_flag, opensearch_documents):
    dataset = DatasetFactory(slug="some-dataset")
    opensearch_documents([dataset])
    set_search_v2_flag(enabled=True)

    dataset_url = f"/v2/dataset/{dataset['uuid']}/some-dataset"
    assert reverse("search:search") == "/v2/search"
    assert reverse("search:dataset", kwargs={"uuid": dataset["uuid"], "slug": "some-dataset"}) == dataset_url
    assert client.get("/v2/search").status_code == HTTPStatus.OK
    assert client.get(dataset_url).status_code == HTTPStatus.OK


def test_search_urls_are_absent_when_search_v2_flag_is_disabled(client, set_search_v2_flag, opensearch_documents):
    dataset = DatasetFactory(slug="some-dataset")
    opensearch_documents([dataset])
    set_search_v2_flag(enabled=False)

    with pytest.raises(NoReverseMatch):
        reverse("search:search")
    with pytest.raises(NoReverseMatch):
        reverse("search:dataset", kwargs={"uuid": dataset["uuid"], "slug": "some-dataset"})
    assert client.get("/v2/search").status_code == HTTPStatus.NOT_FOUND
    assert client.get(f"/v2/dataset/{dataset['uuid']}/some-dataset").status_code == HTTPStatus.NOT_FOUND


def test_search_urls_match_directory_urls_with_v2_prefix():
    # Search V2 URLs should only differ from search V1 (directory) URLs by the /v2 prefix
    dataset_uuid = uuid.uuid4()
    datafile_uuid = uuid.uuid4()

    assert reverse("search:search") == "/v2" + reverse("directory:search")
    assert reverse("search:dataset", kwargs={"uuid": dataset_uuid, "slug": "some-dataset"}) == "/v2" + reverse(
        "directory:dataset",
        kwargs={"uuid": dataset_uuid, "slug": "some-dataset"},
    )
    assert reverse(
        "search:preview",
        kwargs={"dataset_uuid": dataset_uuid, "slug": "some-dataset", "datafile_uuid": datafile_uuid},
    ) == "/v2" + reverse(
        "directory:preview",
        kwargs={"dataset_uuid": dataset_uuid, "name": "some-dataset", "datafile_uuid": datafile_uuid},
    )
