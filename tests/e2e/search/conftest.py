import pytest
from django.urls import reverse

from datagovuk.search.e2e_fixtures import DATASET_SLUG, DATASET_UUID


@pytest.fixture(autouse=True)
def search_v2_flag_enabled(set_search_v2_flag):
    set_search_v2_flag(enabled=True)


@pytest.fixture
def search_url():
    return reverse("search:search")


@pytest.fixture
def dataset_url():
    return reverse("search:dataset", kwargs={"slug": DATASET_SLUG, "uuid": DATASET_UUID})


@pytest.fixture
def open_filters(device_name):
    """
    On mobile the filters are behind a "Filters" button, which is hidden on desktop.
    """

    def _open_filters(page):
        if device_name == "mobile":
            page.get_by_role("button", name="Filters").click()

    return _open_filters
