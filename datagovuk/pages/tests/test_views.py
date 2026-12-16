from http import HTTPStatus
from unittest.mock import patch

from django.urls import reverse

from datagovuk.collections.constants import get_collections
from datagovuk.data_manual.constants import DATA_MANUAL_PAGES

DATASET_COUNT = 12345


def test_components(client):
    url = reverse("pages:components")
    response = client.get(url)

    assert response.status_code == HTTPStatus.OK
    assert response.headers["Cache-Control"] == "max-age=1800, public"
    assert "Components - National Data Library" in response.content.decode()


def test_home(client):
    url = reverse("pages:home")
    response = client.get(url)

    assert response.status_code == HTTPStatus.OK
    assert response.headers["Cache-Control"] == "max-age=1800, public"
    response_content = response.content.decode()
    assert "National Data Library - The home of UK public data - data.gov.uk" in response_content
    assert "Test feature flag enabled" not in response_content
    assert "/updates/2026/cleaning-up-data-gov-uk" in response_content


def test_home_test_feature_flag_enabled(client, settings):
    settings.FEATURE_FLAGS_ENABLED = ["test-feature-flag"]
    url = reverse("pages:home")
    response = client.get(url)

    assert response.status_code == HTTPStatus.OK
    response_content = response.content.decode()
    assert "Test feature flag enabled" in response_content


def test_home_search_v2_flag_disabled(client):
    response = client.get(reverse("pages:home"))

    assert response.status_code == HTTPStatus.OK
    assert "The home of UK public data to inform decisions and build services" in response.content.decode()
    assert 'role="search"' not in response.content.decode()


def test_home_search_v2_flag_enabled(client, set_search_v2_flag):
    set_search_v2_flag(enabled=True)

    response = client.get(reverse("pages:home"))

    assert response.status_code == HTTPStatus.OK
    response_content = response.content.decode()
    assert "Discover UK public data" in response_content
    # Only the hero search box is shown, not the one in the header
    assert 'id="datagovuk-home-search"' in response_content
    assert 'id="datagovuk-header-search"' not in response_content
    assert "datagovuk-header--without-search" in response_content


def test_header_search_shown_on_other_pages_when_search_v2_flag_enabled(client, set_search_v2_flag):
    set_search_v2_flag(enabled=True)

    response = client.get(reverse("pages:help"))

    assert response.status_code == HTTPStatus.OK
    response_content = response.content.decode()
    assert 'id="datagovuk-header-search"' in response_content
    assert "datagovuk-header--without-search" not in response_content


def test_about(client):
    url = reverse("pages:about")
    response = client.get(url)
    response_content = response.content.decode()

    assert response.status_code == HTTPStatus.OK
    assert "About - National Data Library" in response_content
    assert "About the National Data Library" in response_content
    assert '<meta property="og:title" content="About" />' in response_content


def test_help(client):
    url = reverse("pages:help")
    response = client.get(url)
    response_content = response.content.decode()

    assert response.status_code == HTTPStatus.OK
    assert response.headers["Cache-Control"] == "max-age=1800, public"
    assert "Help" in response_content
    assert "Test feature flag enabled" not in response_content


def test_data_curation(client):
    url = reverse("pages:data_curation")
    response = client.get(url)
    response_content = response.content.decode()

    assert response.status_code == HTTPStatus.OK
    assert "How we curate data - National Data Library" in response_content
    assert "In March 2026, we introduced collections to the National Data Library" in response_content


def test_cookies(client):
    url = reverse("pages:cookies")
    response = client.get(url)
    response_content = response.content.decode()

    assert response.status_code == HTTPStatus.OK
    assert "Cookies - National Data Library" in response_content


def test_publishers(client):
    url = reverse("pages:publishers")
    response = client.get(url)
    response_content = response.content.decode()

    assert response.status_code == HTTPStatus.OK
    assert "Publishers - National Data Library" in response_content


def test_accessibility(client):
    url = reverse("pages:accessibility")
    response = client.get(url)
    response_content = response.content.decode()

    assert response.status_code == HTTPStatus.OK
    assert "Accessibility - National Data Library" in response_content
    assert "Accessibility statement for the National Data Library" in response_content


def test_team(client):
    response = client.get(reverse("pages:team"))
    response_content = response.content.decode()

    assert response.status_code == HTTPStatus.OK
    assert "Team - National Data Library" in response_content
    assert "National Data Library team" in response_content


def test_privacy_and_terms(client):
    response = client.get(reverse("pages:privacy-and-terms"))
    response_content = response.content.decode()

    assert response.status_code == HTTPStatus.OK
    assert "Privacy and terms - National Data Library" in response_content
    assert "Terms of use" in response_content


def test_roadmap(client):
    response = client.get(reverse("pages:roadmap"))
    response_content = response.content.decode()

    assert response.status_code == HTTPStatus.OK
    assert "The National Data Library roadmap - National Data Library" in response_content
    assert "National Data Library roadmap" in response_content


def test_sitemap(client):
    response = client.get(reverse("pages:sitemap"))

    response_content = response.content.decode()
    assert response.status_code == HTTPStatus.OK
    assert {"title": "About", "url": "/about"} in response.context_data["static_pages"]
    assert response.context_data["update_posts"]
    assert response.context_data["data_manual_pages"] == DATA_MANUAL_PAGES
    assert "Sitemap - National Data Library" in response_content
    for collection in get_collections():
        for page in collection["topics"]:
            assert f'href="/collections/{collection["slug"]}/{page["slug"]}"' in response_content
    for page in DATA_MANUAL_PAGES:
        assert f'href="{page["url"]}"' in response_content


@patch("datagovuk.pages.views.get_default_search_count", return_value=DATASET_COUNT)
def test_home_search_v2_flag_enabled_shows_browse_and_about_links(count_mock, client, set_search_v2_flag):
    set_search_v2_flag(enabled=True)

    response = client.get(reverse("pages:home"))

    response_content = " ".join(response.content.decode().split())
    assert 'href="/v2/search"' in response_content
    assert "Browse all 12,345 datasets" in response_content
    assert 'href="/about"' in response_content
    assert "About the National Data Library" in response_content


@patch("datagovuk.pages.views.get_default_search_count")
def test_home_search_v2_flag_disabled_does_not_get_dataset_count(count_mock, client):
    response = client.get(reverse("pages:home"))

    assert "Browse all" not in response.content.decode()
    count_mock.assert_not_called()
