import re

import pytest
from playwright.sync_api import expect

from datagovuk.search.e2e_fixtures import PAGINATION_QUERY, SEARCH_QUERY

RESULTS_COUNT = re.compile(r"^\s*[\d,]+ results?\s*$")


def search_for(page, query):
    page.get_by_role("searchbox", name="Search").fill(query)
    page.get_by_role("searchbox", name="Search").press("Enter")


def dataset_results(page):
    return page.locator("#datagovuk-search-results > .datagovuk-search-results > .datagovuk-search-results__item")


def results_count(page):
    return page.locator(".datagovuk-search__results-count")


def selected_filters(page):
    return page.get_by_role("list", name="Selected filters").get_by_role("link")


class TestSearch:
    """
    Tests which make no assumptions about the datasets in the index, so can run against any environment.
    Collections are the same in every environment, as they come from the static content in this repository.
    """

    # @pytest.mark.smoke  # TODO: Uncomment this when search V2 is active on integration/staging/production environments
    def test_search_page_shows_results_and_filters(self, page, live_server_url, search_url, open_filters):
        page.goto(live_server_url + search_url)
        expect(results_count(page)).to_have_text(RESULTS_COUNT)
        expect(dataset_results(page).first).to_be_visible()
        open_filters(page)
        expect(page.get_by_role("group", name="Publisher")).to_be_visible()

    # @pytest.mark.smoke  # TODO: Uncomment this when search V2 is active on integration/staging/production environments
    def test_search_query_shows_results(self, page, live_server_url, search_url):
        page.goto(live_server_url + search_url)
        search_for(page, "dataset")
        expect(page).to_have_url(re.compile(r"query=dataset"))
        expect(results_count(page)).to_have_text(RESULTS_COUNT)
        expect(dataset_results(page).first).to_be_visible()

    # @pytest.mark.smoke  # TODO: Uncomment this when search V2 is active on integration/staging/production environments
    def test_search_filter_by_publisher(self, page, live_server_url, search_url, open_filters):
        page.goto(live_server_url + search_url)
        open_filters(page)
        page.get_by_role("group", name="Publisher").get_by_role("link").first.click()
        expect(selected_filters(page)).to_have_count(1)
        expect(results_count(page)).to_have_text(RESULTS_COUNT)

    # @pytest.mark.smoke  # TODO: Uncomment this when search V2 is active on integration/staging/production environments
    def test_search_result_opens_dataset_page(self, page, live_server_url, search_url):
        page.goto(live_server_url + search_url)
        first_result = dataset_results(page).first.get_by_role("link")
        title = first_result.inner_text()
        first_result.click()
        expect(page.get_by_role("heading", level=1)).to_have_text(title)

    # @pytest.mark.smoke  # TODO: Uncomment this when search V2 is active on integration/staging/production environments
    def test_search_collections_show_more(self, page, live_server_url, search_url):
        page.goto(live_server_url + search_url)
        # Matches more collections than are shown before "Show more"
        search_for(page, "road")
        collections = page.locator(".datagovuk-search-collections")
        expect(collections.get_by_role("heading", name="From the collections")).to_be_visible()
        expect(page.locator("#collections-rest")).to_be_hidden()
        collections.get_by_role("button", name="Show more").click()
        expect(page.locator("#collections-rest")).to_be_visible()
        collections.get_by_role("button", name="Show less").click()
        expect(page.locator("#collections-rest")).to_be_hidden()


class TestSearchFixtures:
    """
    Tests which depend on the E2E fixture datasets, so only run locally and in CI.
    """

    def test_search_query(self, page, live_server_url, search_url):
        page.goto(live_server_url + search_url)
        search_for(page, SEARCH_QUERY)
        expect(results_count(page)).to_have_text("6 results")
        for title in [
            "E2E Search Dataset Generic",
            "E2E Search Dataset Publisher",
            "E2E Search Dataset Topic",
            "E2E Search Dataset Format",
            "E2E Search Dataset Licence",
            "E2E Search Dataset Recent",
        ]:
            expect(page.get_by_role("link", name=title)).to_be_visible()

    @pytest.mark.parametrize(
        ("group", "facet", "expected_title"),
        [
            ("Publisher", "E2E Search Publisher 2", "E2E Search Dataset Publisher"),
            ("Topic", "Environment", "E2E Search Dataset Topic"),
            ("Format", "GEOJSON", "E2E Search Dataset Format"),
            ("More filters", "Open Government Licence", "E2E Search Dataset Licence"),
        ],
    )
    def test_search_filter(  # noqa: PLR0913
        self,
        page,
        live_server_url,
        search_url,
        open_filters,
        group,
        facet,
        expected_title,
    ):
        page.goto(live_server_url + search_url)
        search_for(page, SEARCH_QUERY)
        open_filters(page)
        page.get_by_role("group", name=group).get_by_role("link", name=facet).click()
        expect(results_count(page)).to_have_text("1 result")
        expect(dataset_results(page).get_by_role("link")).to_have_text(expected_title)

    def test_search_include_datasets_with_no_links(self, page, live_server_url, search_url, open_filters):
        page.goto(live_server_url + search_url)
        search_for(page, SEARCH_QUERY)
        expect(page.get_by_role("link", name="E2E Search Dataset No Links")).to_have_count(0)
        open_filters(page)
        page.get_by_role("group", name="More filters").get_by_role(
            "link",
            name="Include datasets with no links",
        ).click()
        expect(results_count(page)).to_have_text("7 results")
        expect(page.get_by_role("link", name="E2E Search Dataset No Links")).to_be_visible()

    def test_search_remove_filter(self, page, live_server_url, search_url, open_filters):
        page.goto(live_server_url + search_url)
        search_for(page, SEARCH_QUERY)
        open_filters(page)
        page.get_by_role("group", name="Publisher").get_by_role("link", name="E2E Search Publisher 2").click()
        expect(results_count(page)).to_have_text("1 result")
        selected_filters(page).get_by_text("E2E Search Publisher 2").click()
        expect(selected_filters(page)).to_have_count(0)
        expect(results_count(page)).to_have_text("6 results")

    def test_search_sort_by_most_recent(self, page, live_server_url, search_url):
        page.goto(live_server_url + search_url)
        search_for(page, SEARCH_QUERY)
        page.get_by_label("Sort by").select_option(label="Most recent")
        expect(page).to_have_url(re.compile(r"sort=recent"))
        expect(dataset_results(page).first.get_by_role("link")).to_have_text("E2E Search Dataset Recent")

    def test_search_pagination(self, page, live_server_url, search_url):
        page.goto(live_server_url + search_url)
        search_for(page, PAGINATION_QUERY)
        expect(results_count(page)).to_have_text("25 results")
        expect(dataset_results(page)).to_have_count(20)
        page.get_by_role("link", name="Next").click()
        expect(results_count(page)).to_have_text("21 to 25 of 25 results")
        expect(dataset_results(page)).to_have_count(5)

    def test_search_legacy_query_parameter_redirects(self, page, live_server_url, search_url):
        page.goto(live_server_url + search_url + "?q=" + SEARCH_QUERY)
        expect(page).to_have_url(re.compile(r"\?query="))
        expect(results_count(page)).to_have_text("6 results")
