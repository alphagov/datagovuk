from uuid import uuid4

from django.urls import reverse
from playwright.sync_api import expect

from datagovuk.search.e2e_fixtures import DATAFILE_NAME, DATASET_TITLE, SUPPORTING_DOCUMENT_NAME


class TestDatasetPage:
    def test_heading(self, page, live_server_url, dataset_url):
        page.goto(live_server_url + dataset_url)
        expect(page.get_by_role("heading", level=1)).to_have_text(DATASET_TITLE)

    def test_summary(self, page, live_server_url, dataset_url):
        page.goto(live_server_url + dataset_url)
        summary = page.locator(".datagovuk-summary-list")
        expect(summary.get_by_text("E2E Search Publisher 1", exact=True)).to_be_visible()
        expect(summary.get_by_text("Environment", exact=True)).to_be_visible()
        expect(summary.get_by_role("link", name="Open Government Licence")).to_be_visible()

    def test_data_links(self, page, live_server_url, dataset_url):
        page.goto(live_server_url + dataset_url)
        expect(page.get_by_role("heading", level=2, name="Data links")).to_be_visible()
        resources_table = page.locator("#datagovuk-resources-table")
        expect(resources_table.get_by_role("link", name=DATAFILE_NAME)).to_be_visible()
        expect(resources_table.get_by_role("link", name="Preview")).to_be_visible()

    def test_supporting_documents(self, page, live_server_url, dataset_url):
        page.goto(live_server_url + dataset_url)
        expect(page.get_by_role("heading", level=2, name="Supporting documents")).to_be_visible()
        expect(page.get_by_role("link", name=SUPPORTING_DOCUMENT_NAME)).to_be_visible()

    def test_additional_information(self, page, live_server_url, dataset_url):
        page.goto(live_server_url + dataset_url)
        additional_information = page.locator("#additional-information")
        expect(additional_information).to_be_hidden()
        page.get_by_role("button", name="View additional information").click()
        expect(additional_information.get_by_text("Frequency of update")).to_be_visible()
        expect(additional_information.get_by_text("annual")).to_be_visible()

    def test_contact(self, page, live_server_url, dataset_url):
        page.goto(live_server_url + dataset_url)
        expect(page.get_by_role("link", name="e2e-enquiries@example.com")).to_be_visible()
        expect(page.get_by_role("link", name="e2e-foi@example.com")).to_be_visible()

    def test_more_from_publisher_link(self, page, live_server_url, dataset_url):
        page.goto(live_server_url + dataset_url)
        page.get_by_role("link", name="All datasets from E2E Search Publisher 1").filter(visible=True).click()
        selected_filters = page.get_by_role("list", name="Selected filters").get_by_role("link")
        expect(selected_filters).to_have_count(1)
        expect(selected_filters).to_contain_text("E2E Search Publisher 1")

    # @pytest.mark.smoke  # TODO: Uncomment this when search V2 is active on integration/staging/production environments
    def test_unknown_dataset_is_not_found(self, page, live_server_url):
        response = page.goto(
            live_server_url + reverse("search:dataset", kwargs={"slug": "e2e-unknown-dataset", "uuid": uuid4()}),
        )
        assert response.status == 404  # noqa: PLR2004
