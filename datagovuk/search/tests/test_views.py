from http import HTTPStatus
from unittest.mock import patch

import pytest
from django.urls import reverse

from datagovuk.search.opensearch import CollectionSearchResult, Dataset, DatasetSearchResult

from .factories import CollectionFactory, DatasetFactory, OrganisationFactory, ResourceFactory

TOTAL_RESULTS = 25
SECOND_PAGE = 2
SECOND_PAGE_RESULTS = TOTAL_RESULTS - 20


@pytest.fixture
def search_url():
    return reverse("search:search")


def dataset_url(dataset, slug=None):
    return reverse("search:dataset", kwargs={"uuid": dataset["uuid"], "slug": slug or dataset["slug"]})


class TestSearchView:
    def test_get_with_query_searches_directory_and_collections(self, client, search_url, opensearch_documents):
        opensearch_documents(
            [
                DatasetFactory(slug="rail-data"),
                DatasetFactory(slug="bus-data"),
                CollectionFactory(slug="rail-collection", collection="transport"),
                CollectionFactory(slug="bus-collection", collection="transport"),
            ],
        )

        response = client.get(search_url, {"query": "rail"})

        assert response.status_code == HTTPStatus.OK
        context = response.context_data
        assert context["search_made"] is True
        assert context["search_query"] == "rail"
        assert [doc.slug for doc in context["directory_search"].docs] == ["rail-data"]
        assert [doc.slug for doc in context["collection_search"].docs] == ["rail-collection"]
        assert all(isinstance(doc, DatasetSearchResult) for doc in context["directory_search"].docs)
        assert all(isinstance(doc, CollectionSearchResult) for doc in context["collection_search"].docs)
        assert context["directory_search"].total == 1
        assert context["collection_search"].total == 1

    def test_get_with_query_links_directory_results_to_dataset_pages(self, client, search_url, opensearch_documents):
        dataset = DatasetFactory(slug="rail-data")
        opensearch_documents([dataset])

        response = client.get(search_url, {"query": "rail"})

        assert f'href="{dataset_url(dataset)}"' in response.content.decode()

    def test_get_with_selected_facets_lists_filters_that_remove_themselves(
        self,
        client,
        search_url,
        opensearch_documents,
    ):
        publisher = OrganisationFactory(slug="ordnance-survey", name="Ordnance Survey")
        opensearch_documents([DatasetFactory(title=f"Rail {n}", organisations=[publisher]) for n in range(25)])

        response = client.get(search_url, {"query": "rail", "publisher": "ordnance-survey", "page": "2"})

        assert response.context_data["selected_filters"] == [
            {"key": "publisher", "label": "Ordnance Survey", "url": "?query=rail"},
        ]

    def test_get_groups_open_government_licence_and_no_links_in_more_filters(
        self,
        client,
        search_url,
        opensearch_documents,
    ):
        opensearch_documents([DatasetFactory(licence={"slug": "uk-ogl", "title": "Open Government Licence"})])

        response = client.get(search_url, {"query": ""})

        group = next(g for g in response.context_data["facet_groups"] if g["key"] == "other")
        assert group["label"] == "More filters"
        assert [(f["label"], f["url"]) for f in group["facets"]] == [
            ("Open Government Licence", "?query=&open_government_licence_only=on"),
            ("Include datasets with no links", "?query=&include_datasets_with_no_links=on"),
        ]

    def test_get_with_lowercase_facet_format_filters_directory_results(self, client, search_url, opensearch_documents):
        opensearch_documents(
            [
                DatasetFactory(slug="csv-data", resources=[ResourceFactory(format="CSV")]),
                DatasetFactory(slug="pdf-data", resources=[ResourceFactory(format="PDF")]),
            ],
        )

        response = client.get(search_url, {"query": "", "format": "csv"})

        assert response.status_code == HTTPStatus.OK
        assert [doc.slug for doc in response.context_data["directory_search"].docs] == ["csv-data"]

    def test_get_without_sort_uses_best_match(self, client, search_url, opensearch_documents):
        opensearch_documents([DatasetFactory(slug="rail-data")])

        response = client.get(search_url, {"query": "rail"})

        assert response.context_data["sort"] == "best"
        assert [option["value"] for option in response.context_data["sort_options"]] == ["best", "recent"]

    @pytest.mark.parametrize("query", ["", "   "])
    def test_get_without_query_or_sort_uses_recent(self, client, search_url, opensearch_documents, query):
        opensearch_documents([DatasetFactory(slug="rail-data")])

        response = client.get(search_url, {"query": query})

        assert response.context_data["sort"] == "recent"

    def test_get_without_query_with_explicit_sort_keeps_it(self, client, search_url, opensearch_documents):
        opensearch_documents([DatasetFactory(slug="rail-data")])

        response = client.get(search_url, {"query": "", "sort": "best"})

        assert response.context_data["sort"] == "best"

    def test_get_with_invalid_sort_uses_best_match(self, client, search_url, opensearch_documents):
        opensearch_documents([DatasetFactory(slug="rail-data")])

        response = client.get(search_url, {"query": "rail", "sort": "nonsense"})

        assert response.status_code == HTTPStatus.OK
        assert response.context_data["sort"] == "best"

    def test_get_with_recent_sort_orders_by_updated_at_descending(self, client, search_url, opensearch_documents):
        opensearch_documents(
            [
                DatasetFactory(slug="oldest", updated_at="2020-01-01T00:00:00Z"),
                DatasetFactory(slug="newest", updated_at="2024-01-01T00:00:00Z"),
                DatasetFactory(slug="middle", updated_at="2022-01-01T00:00:00Z"),
            ],
        )

        response = client.get(search_url, {"query": "", "sort": "recent"})

        assert response.context_data["sort"] == "recent"
        assert [doc.slug for doc in response.context_data["directory_search"].docs] == ["newest", "middle", "oldest"]

    def test_get_sort_form_params_keep_query_and_filters_but_not_sort_or_page(
        self,
        client,
        search_url,
        opensearch_documents,
    ):
        opensearch_documents([DatasetFactory(slug="rail-data")])

        response = client.get(
            search_url,
            {"query": "rail", "publisher": "ordnance-survey", "sort": "recent", "page": 1},
        )

        assert response.context_data["sort_form_params"] == [("query", "rail"), ("publisher", "ordnance-survey")]

    def test_get_without_selected_facets_has_no_selected_filters(self, client, search_url, opensearch_documents):
        opensearch_documents([DatasetFactory()])

        response = client.get(search_url, {"query": "rail"})

        assert response.context_data["selected_filters"] == []

    @pytest.mark.parametrize("params", [{}, {"query": ""}, {"query": "   "}])
    def test_get_without_query_matches_all_datasets_but_no_collections(
        self,
        client,
        search_url,
        opensearch_documents,
        params,
    ):
        opensearch_documents(
            [
                DatasetFactory(slug="anything"),
                CollectionFactory(slug="any-collection", collection="transport"),
            ],
        )

        response = client.get(search_url, params)

        assert response.status_code == HTTPStatus.OK
        assert response.context_data["search_made"] is True
        assert [doc.slug for doc in response.context_data["directory_search"].docs] == ["anything"]
        assert response.context_data["collection_search"].docs == []
        assert response.context_data["collection_search"].total == 0

    def test_get_with_no_results(self, client, search_url, opensearch_documents):
        opensearch_documents([DatasetFactory(), CollectionFactory()])

        response = client.get(search_url, {"query": "nothing matches"})

        assert response.status_code == HTTPStatus.OK
        assert response.context_data["search_made"] is True
        assert response.context_data["directory_search"].docs == []
        assert response.context_data["collection_search"].docs == []
        assert response.context_data["directory_search"].total == 0
        assert response.context_data["collection_search"].total == 0

    def test_get_with_only_collection_results(self, client, search_url, opensearch_documents):
        opensearch_documents([CollectionFactory(slug="only-collection", collection="transport")])

        response = client.get(search_url, {"query": "collection"})

        assert response.status_code == HTTPStatus.OK
        assert response.context_data["directory_search"].docs == []
        assert [doc.slug for doc in response.context_data["collection_search"].docs] == ["only-collection"]

    def test_get_with_only_directory_results(self, client, search_url, opensearch_documents):
        opensearch_documents([DatasetFactory(slug="only-directory")])

        response = client.get(search_url, {"query": "directory"})

        assert response.status_code == HTTPStatus.OK
        assert [doc.slug for doc in response.context_data["directory_search"].docs] == ["only-directory"]
        assert response.context_data["collection_search"].docs == []

    def test_get_with_query_at_maximum_length_is_valid(self, client, search_url):
        response = client.get(search_url, {"query": "a" * 256})

        assert response.status_code == HTTPStatus.OK
        assert response.context_data["search_made"] is True

    def test_get_with_query_over_maximum_length_is_invalid(self, client, search_url):
        response = client.get(search_url, {"query": "a" * 257})

        assert response.status_code == HTTPStatus.OK
        assert response.template_name == ["search/search.jinja"]
        assert response.context_data["query_errors"] == [
            {
                "text": "Search must be 256 characters or fewer. Your search was 257 characters.",
                "href": "#datagovuk-header-search",
            },
        ]
        assert "search_made" not in response.context_data
        assert "search_query" not in response.context_data
        assert "directory_search" not in response.context_data

    def test_get_with_null_character_in_query_shows_its_error(self, client, search_url):
        response = client.get(search_url, {"query": "a\x00b"})

        assert [error["text"] for error in response.context_data["query_errors"]] == [
            "Null characters are not allowed.",
        ]

    def test_result_with_multiple_organisations_shows_first(self, client, search_url, opensearch_documents):
        organisations = [OrganisationFactory(name="First publisher"), OrganisationFactory(name="Second publisher")]
        opensearch_documents([DatasetFactory(title="Rail timetables", organisations=organisations)])

        response = client.get(search_url, {"query": "rail"})

        assert response.status_code == HTTPStatus.OK
        assert response.context_data["directory_search"].docs[0].organisation.name == "First publisher"

    def test_result_shows_each_format_once(self, client, search_url, opensearch_documents):
        resources = [ResourceFactory(format="CSV"), ResourceFactory(format="CSV"), ResourceFactory(format="XLS")]
        opensearch_documents([DatasetFactory(title="Rail timetables", resources=resources)])

        response = client.get(search_url, {"query": "rail"})

        assert response.context_data["directory_search"].docs[0].resources_formats == ["CSV", "XLS"]
        assert "CSV, XLS" in response.content.decode()

    def test_result_with_many_formats_summarises_the_rest(self, client, search_url, opensearch_documents):
        formats = ["CSV", "HTML", "JSON", "KML", "PDF", "XLS", "XML"]
        resources = [ResourceFactory(format=resource_format) for resource_format in formats]
        opensearch_documents([DatasetFactory(title="Rail timetables", resources=resources)])

        response = client.get(search_url, {"query": "rail"})

        assert "CSV, HTML, JSON, KML, PDF +2 more" in response.content.decode()

    def test_result_with_only_blank_formats_has_no_format_row(self, client, search_url, opensearch_documents):
        opensearch_documents([DatasetFactory(title="Rail timetables", resources_formats=["", " "])])

        response = client.get(search_url, {"query": "rail"})

        assert "Format</div>" not in response.content.decode()

    def test_get_with_filters_filters_directory_and_collections(self, client, search_url, opensearch_documents):
        opensearch_documents(
            [
                DatasetFactory(slug="transport", title="Rail transport", topic_slug="transport"),
                DatasetFactory(slug="health", title="Rail health", topic_slug="health"),
                CollectionFactory(slug="transport-collection", title="Rail transport", topic_slug="transport"),
                CollectionFactory(slug="health-collection", title="Rail health", topic_slug="health"),
            ],
        )

        response = client.get(search_url, {"query": "rail", "topic": "transport"})

        assert response.status_code == HTTPStatus.OK
        assert response.context_data["search_made"] is True
        assert [doc.slug for doc in response.context_data["directory_search"].docs] == ["transport"]
        assert [doc.slug for doc in response.context_data["collection_search"].docs] == ["transport-collection"]

    def test_get_with_only_format_and_no_query_shows_no_collections(self, client, search_url, opensearch_documents):
        opensearch_documents([CollectionFactory(slug="csv-collection", formats=["CSV"])])

        response = client.get(search_url, {"format": "csv"})

        assert response.context_data["collection_search"].docs == []

    def test_get_with_lowercase_facet_format_filters_collection_results(self, client, search_url, opensearch_documents):
        opensearch_documents(
            [
                CollectionFactory(slug="csv-collection", title="Rail CSV", formats=["CSV"]),
                CollectionFactory(slug="pdf-collection", title="Rail PDF", formats=["PDF"]),
            ],
        )

        response = client.get(search_url, {"query": "rail", "format": "csv"})

        assert response.status_code == HTTPStatus.OK
        assert [doc.slug for doc in response.context_data["collection_search"].docs] == ["csv-collection"]

    def test_get_with_publisher_filters_directory_results(self, client, search_url, opensearch_documents):
        opensearch_documents(
            [
                DatasetFactory(slug="wanted", organisations=[OrganisationFactory(slug="wanted-publisher")]),
                DatasetFactory(slug="other", organisations=[OrganisationFactory(slug="other-publisher")]),
            ],
        )

        response = client.get(search_url, {"publisher": "wanted-publisher"})

        assert response.status_code == HTTPStatus.OK
        assert [doc.slug for doc in response.context_data["directory_search"].docs] == ["wanted"]

    def test_get_with_format_filters_directory_results(self, client, search_url, opensearch_documents):
        opensearch_documents(
            [
                DatasetFactory(slug="csv", resources=[ResourceFactory(format="CSV")]),
                DatasetFactory(slug="pdf", resources=[ResourceFactory(format="PDF")]),
            ],
        )

        response = client.get(search_url, {"format": "CSV"})

        assert response.status_code == HTTPStatus.OK
        assert [doc.slug for doc in response.context_data["directory_search"].docs] == ["csv"]

    def test_get_with_open_government_licence_only_filters_directory_results(
        self,
        client,
        search_url,
        opensearch_documents,
    ):
        opensearch_documents(
            [
                DatasetFactory(slug="ogl", licence={"slug": "uk-ogl", "title": "Open Government Licence"}),
                DatasetFactory(slug="other", licence={"slug": "cc-by", "title": "Creative Commons"}),
            ],
        )

        response = client.get(search_url, {"open_government_licence_only": "on"})

        assert response.status_code == HTTPStatus.OK
        assert [doc.slug for doc in response.context_data["directory_search"].docs] == ["ogl"]

    def test_get_without_include_datasets_with_no_links_excludes_them(self, client, search_url, opensearch_documents):
        opensearch_documents([DatasetFactory(slug="with-links"), DatasetFactory(slug="no-links", resources=[])])

        response = client.get(search_url, {"query": ""})

        assert response.status_code == HTTPStatus.OK
        assert [doc.slug for doc in response.context_data["directory_search"].docs] == ["with-links"]

    def test_get_with_include_datasets_with_no_links_includes_them(self, client, search_url, opensearch_documents):
        opensearch_documents([DatasetFactory(slug="with-links"), DatasetFactory(slug="no-links", resources=[])])

        response = client.get(search_url, {"include_datasets_with_no_links": "on"})

        assert response.status_code == HTTPStatus.OK
        assert sorted(doc.slug for doc in response.context_data["directory_search"].docs) == ["no-links", "with-links"]

    def test_get_with_query_and_filters_combines_them(self, client, search_url, opensearch_documents):
        opensearch_documents(
            [
                DatasetFactory(slug="rail-transport", title="Rail timetables", topic_slug="transport"),
                DatasetFactory(slug="rail-health", title="Rail accidents", topic_slug="health"),
                DatasetFactory(slug="bus-transport", title="Bus routes", topic_slug="transport"),
            ],
        )

        response = client.get(search_url, {"query": "rail", "topic": "transport"})

        assert response.status_code == HTTPStatus.OK
        assert [doc.slug for doc in response.context_data["directory_search"].docs] == ["rail-transport"]

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("topic", "not-a-topic"),
            ("format", "NOT-A-FORMAT"),
        ],
    )
    def test_get_with_invalid_filter_searches_without_it(self, client, search_url, opensearch_documents, field, value):
        opensearch_documents([DatasetFactory(slug="anything")])

        response = client.get(search_url, {field: value})

        assert response.status_code == HTTPStatus.OK
        assert "query_errors" not in response.context_data
        assert [doc.slug for doc in response.context_data["directory_search"].docs] == ["anything"]
        assert response.context_data["selected_filters"] == []

    def test_get_with_legacy_query_searches_directory_and_collections(self, client, search_url, opensearch_documents):
        opensearch_documents(
            [
                DatasetFactory(slug="rail-data"),
                DatasetFactory(slug="bus-data"),
                CollectionFactory(slug="rail-collection", collection="transport"),
            ],
        )

        response = client.get(search_url, {"q": "rail"}, follow=True)

        assert response.redirect_chain == [(f"{search_url}?query=rail", HTTPStatus.MOVED_PERMANENTLY)]
        assert response.status_code == HTTPStatus.OK
        assert response.context_data["search_query"] == "rail"
        assert [doc.slug for doc in response.context_data["directory_search"].docs] == ["rail-data"]
        assert [doc.slug for doc in response.context_data["collection_search"].docs] == ["rail-collection"]

    def test_get_with_query_and_legacy_query_uses_query(self, client, search_url, opensearch_documents):
        opensearch_documents([DatasetFactory(slug="rail-data"), DatasetFactory(slug="bus-data")])

        response = client.get(search_url, {"query": "rail", "q": "bus"})

        assert response.status_code == HTTPStatus.OK
        assert response.context_data["search_query"] == "rail"
        assert [doc.slug for doc in response.context_data["directory_search"].docs] == ["rail-data"]

    @pytest.mark.parametrize(
        ("params", "expected_query_string"),
        [
            ({"filters[publisher]": "wanted-publisher"}, "publisher=wanted-publisher"),
            ({"filters[topic]": "transport"}, "topic=transport"),
            ({"filters[format]": "CSV"}, "format=CSV"),
            ({"filters[licence_code]": "uk-ogl"}, "open_government_licence_only=uk-ogl"),
        ],
    )
    def test_get_with_legacy_filter_filters_directory_results(
        self,
        client,
        search_url,
        opensearch_documents,
        params,
        expected_query_string,
    ):
        opensearch_documents(
            [
                DatasetFactory(
                    slug="wanted",
                    organisations=[OrganisationFactory(slug="wanted-publisher")],
                    topic_slug="transport",
                    resources=[ResourceFactory(format="CSV")],
                    licence={"slug": "uk-ogl", "title": "Open Government Licence"},
                ),
                DatasetFactory(
                    slug="other",
                    organisations=[OrganisationFactory(slug="other-publisher")],
                    topic_slug="health",
                    resources=[ResourceFactory(format="PDF")],
                    licence={"slug": "cc-by", "title": "Creative Commons"},
                ),
            ],
        )

        response = client.get(search_url, params, follow=True)

        assert response.redirect_chain == [(f"{search_url}?{expected_query_string}", HTTPStatus.MOVED_PERMANENTLY)]
        assert response.status_code == HTTPStatus.OK
        assert [doc.slug for doc in response.context_data["directory_search"].docs] == ["wanted"]

    def test_get_with_filter_and_legacy_filter_uses_filter(self, client, search_url, opensearch_documents):
        opensearch_documents(
            [
                DatasetFactory(slug="transport", topic_slug="transport"),
                DatasetFactory(slug="health", topic_slug="health"),
            ],
        )

        response = client.get(search_url, {"topic": "transport", "filters[topic]": "health"})

        assert [doc.slug for doc in response.context_data["directory_search"].docs] == ["transport"]

    @pytest.mark.parametrize(
        ("params", "expected_query_string"),
        [
            ({"publisher": "Wanted Publisher"}, "publisher=wanted-publisher"),
            ({"topic": "Towns and cities"}, "topic=towns-and-cities"),
            ({"filters[publisher]": "Wanted Publisher"}, "publisher=wanted-publisher"),
        ],
    )
    def test_get_with_directory_filter_values_filters_directory_results(
        self,
        client,
        search_url,
        opensearch_documents,
        params,
        expected_query_string,
    ):
        opensearch_documents(
            [
                DatasetFactory(
                    slug="wanted",
                    organisations=[OrganisationFactory(slug="wanted-publisher", name="Wanted Publisher")],
                    topic_slug="towns-and-cities",
                    resources=[ResourceFactory(format="CSV")],
                ),
                DatasetFactory(
                    slug="other",
                    organisations=[OrganisationFactory(slug="other-publisher", name="Other Publisher")],
                    topic_slug="health",
                    resources=[ResourceFactory(format="PDF")],
                ),
            ],
        )

        response = client.get(search_url, params, follow=True)

        assert response.redirect_chain == [(f"{search_url}?{expected_query_string}", HTTPStatus.MOVED_PERMANENTLY)]
        assert response.status_code == HTTPStatus.OK
        assert [doc.slug for doc in response.context_data["directory_search"].docs] == ["wanted"]

    def test_get_with_directory_filter_values_links_selected_filters_by_slug(
        self,
        client,
        search_url,
        opensearch_documents,
    ):
        publisher = OrganisationFactory(slug="ordnance-survey", name="Ordnance Survey")
        opensearch_documents([DatasetFactory(title="Rail data", organisations=[publisher])])

        response = client.get(search_url, {"query": "rail", "publisher": "Ordnance Survey"}, follow=True)

        assert response.context_data["selected_filters"] == [
            {"key": "publisher", "label": "Ordnance Survey", "url": "?query=rail"},
        ]

    def test_get_with_publisher_name_filters_by_matching_organisation_slug(
        self,
        client,
        search_url,
        opensearch_documents,
    ):
        opensearch_documents(
            [
                DatasetFactory(slug="wanted", organisations=[OrganisationFactory(slug="os", name="Ordnance Survey")]),
                DatasetFactory(slug="other", organisations=[OrganisationFactory(slug="other", name="Other")]),
            ],
        )

        response = client.get(search_url, {"publisher": "Ordnance Survey"}, follow=True)

        assert response.redirect_chain == [(f"{search_url}?publisher=os", HTTPStatus.MOVED_PERMANENTLY)]
        assert response.status_code == HTTPStatus.OK
        assert [doc.slug for doc in response.context_data["directory_search"].docs] == ["wanted"]

    def test_get_with_publisher_slug_does_not_look_up_organisation_slugs(
        self,
        client,
        search_url,
        opensearch_documents,
    ):
        opensearch_documents(
            [
                DatasetFactory(slug="wanted", organisations=[OrganisationFactory(slug="ordnance-survey")]),
                DatasetFactory(slug="other", organisations=[OrganisationFactory(slug="other")]),
            ],
        )

        with patch("datagovuk.search.views.get_organisation_slugs_by_name") as mock_get_organisation_slugs_by_name:
            response = client.get(search_url, {"publisher": "ordnance-survey"})

        mock_get_organisation_slugs_by_name.assert_not_called()
        assert response.status_code == HTTPStatus.OK
        assert [doc.slug for doc in response.context_data["directory_search"].docs] == ["wanted"]


class TestDatasetView:
    def test_get_existing_dataset(self, client, opensearch_documents):
        dataset = DatasetFactory(slug="wanted", title="Wanted dataset")
        opensearch_documents([dataset, DatasetFactory(slug="other")])

        response = client.get(dataset_url(dataset))

        assert response.status_code == HTTPStatus.OK
        assert response.template_name == ["search/dataset.jinja"]
        doc = response.context_data["doc"]
        assert isinstance(doc, Dataset)
        assert doc.slug == "wanted"
        assert doc.title == "Wanted dataset"

    def test_get_unknown_dataset_is_not_found(self, client, opensearch_documents):
        unindexed_dataset = DatasetFactory()
        opensearch_documents([DatasetFactory()])

        response = client.get(dataset_url(unindexed_dataset))

        assert response.status_code == HTTPStatus.NOT_FOUND

    def test_get_collection_document_is_not_found(self, client, opensearch_documents):
        collection = CollectionFactory()
        opensearch_documents([collection])

        response = client.get(dataset_url(collection))

        assert response.status_code == HTTPStatus.NOT_FOUND

    @pytest.mark.parametrize("url_slug", ["a b", "a.b", "a%2Fb", "caf%C3%A9"])
    def test_get_with_malformed_slug_in_url_is_not_found(self, client, opensearch_documents, url_slug):
        dataset = DatasetFactory()
        opensearch_documents([dataset])

        response = client.get(f"/v2/dataset/{dataset['uuid']}/{url_slug}")

        assert response.status_code == HTTPStatus.NOT_FOUND

    def test_get_with_out_of_date_slug_finds_dataset_by_uuid(self, client, opensearch_documents):
        dataset = DatasetFactory(slug="wanted")
        opensearch_documents([dataset])

        response = client.get(dataset_url(dataset, slug="renamed"))

        assert response.status_code == HTTPStatus.OK
        assert response.context_data["doc"].slug == "wanted"

    def test_get_with_malformed_uuid_in_url_is_not_found(self, client, opensearch_documents):
        opensearch_documents([DatasetFactory(slug="wanted")])

        response = client.get("/v2/dataset/not-a-uuid/wanted")

        assert response.status_code == HTTPStatus.NOT_FOUND

    def test_get_dataset_harvested_true_is_in_context(self, client, opensearch_documents):
        dataset = DatasetFactory(is_harvested=True)
        opensearch_documents([dataset])

        response = client.get(dataset_url(dataset))

        assert response.context_data["doc"].is_harvested is True

    def test_get_dataset_harvested_false_is_in_context(self, client, opensearch_documents):
        dataset = DatasetFactory(is_harvested=False)
        opensearch_documents([dataset])

        response = client.get(dataset_url(dataset))

        assert response.context_data["doc"].is_harvested is False

    def test_get_dataset_additional_information_is_in_context(self, client, opensearch_documents):
        dataset = DatasetFactory(
            additional_information=[
                {"key": "licence", "value": "OGL", "type": "string"},
                {"key": "dataset-reference-date", "value": "invalid-json", "type": "json"},
                {"key": "access_constraints", "value": '{"test-key": "test-value"}', "type": "json"},
            ],
        )
        opensearch_documents([dataset])

        response = client.get(dataset_url(dataset))
        doc = response.context_data["doc"]
        additional_information = doc.additional_information

        assert response.status_code == HTTPStatus.OK
        assert response.template_name == ["search/dataset.jinja"]
        assert additional_information == {
            "licence": "OGL",
            "dataset-reference-date": "invalid-json",
            "access_constraints": {"test-key": "test-value"},
        }

    def test_get_dataset_resources_split_into_datafiles_and_docs(self, client, opensearch_documents):
        dataset = DatasetFactory(
            resources=[
                ResourceFactory(name="My CSV", format="CSV", resource_type="data-link"),
                ResourceFactory(name="My Doc", format="PDF", resource_type="supporting-document"),
            ],
        )
        opensearch_documents([dataset])

        response = client.get(dataset_url(dataset))
        doc = response.context_data["doc"]

        assert response.status_code == HTTPStatus.OK
        assert len(doc.datafiles) == 1
        assert doc.datafiles[0].name == "My CSV"
        assert doc.datafiles[0].is_csv is True
        assert len(doc.docs) == 1
        assert doc.docs[0].name == "My Doc"

    def test_get_dataset_topic_licence_and_contact_details_are_in_context(self, client, opensearch_documents):
        dataset = DatasetFactory(
            topic_slug="business-and-economy",
            topic="Business and economy",
            licence={
                "slug": "uk-ogl",
                "title": "Open Government Licence",
                "url": "https://www.nationalarchives.gov.uk/doc/open-government-licence/",
            },
            licence_custom="Some custom licence",
            contact_email="enquiries@example.com",
            foi_email="foi@example.com",
            foi_web="https://example.com/foi",
        )
        opensearch_documents([dataset])

        response = client.get(dataset_url(dataset))
        doc = response.context_data["doc"]

        assert response.status_code == HTTPStatus.OK
        assert doc.topic == "Business and economy"
        assert doc.licence.title == "Open Government Licence"
        assert doc.licence.url == "https://www.nationalarchives.gov.uk/doc/open-government-licence/"
        assert doc.licence_custom == "Some custom licence"
        assert doc.contact_email == "enquiries@example.com"
        assert doc.foi_email == "foi@example.com"
        assert doc.foi_web == "https://example.com/foi"

    def test_get_dataset_without_topic_licence_or_contact_details_is_ok(self, client, opensearch_documents):
        dataset = DatasetFactory()
        opensearch_documents([dataset])

        response = client.get(dataset_url(dataset))
        doc = response.context_data["doc"]

        assert response.status_code == HTTPStatus.OK
        assert doc.topic is None
        assert doc.licence is None
        assert doc.licence_custom is None
        assert doc.contact_email is None
        assert doc.foi_email is None
        assert doc.foi_web is None

    def test_get_dataset_publisher_search_url_filters_v2_search_by_publisher(self, client, opensearch_documents):
        dataset = DatasetFactory(organisations=[OrganisationFactory(slug="my-org")])
        opensearch_documents([dataset])

        response = client.get(dataset_url(dataset))

        assert response.context_data["publisher_search_url"] == f"{reverse('search:search')}?publisher=my-org"

    def test_get_with_many_results_paginates_directory_results(self, client, search_url, opensearch_documents):
        opensearch_documents([DatasetFactory(title=f"Rail {n}") for n in range(25)])

        response = client.get(search_url, {"query": "rail", "page": "2"})

        context = response.context_data
        assert len(context["directory_search"].docs) == SECOND_PAGE_RESULTS
        assert context["directory_search"].total == TOTAL_RESULTS
        assert context["pagination"]["total_results"] == TOTAL_RESULTS
        assert context["pagination"]["page"] == SECOND_PAGE

    def test_get_with_page_past_the_end_redirects_to_last_page(self, client, search_url, opensearch_documents):
        opensearch_documents([DatasetFactory(title=f"Rail {n}") for n in range(25)])

        response = client.get(search_url, {"query": "rail", "page": "9"})

        assert response.status_code == HTTPStatus.FOUND
        assert response["Location"] == f"{search_url}?query=rail&page=2"

    def test_get_with_non_numeric_page_uses_first_page(self, client, search_url, opensearch_documents):
        opensearch_documents([DatasetFactory(title="Rail")])

        response = client.get(search_url, {"query": "rail", "page": "abc"})

        assert response.context_data["pagination"]["page"] == 1

    def test_get_shows_collections_on_first_page_only(self, client, search_url, opensearch_documents):
        opensearch_documents(
            [DatasetFactory(title=f"Rail {n}") for n in range(25)]
            + [CollectionFactory(slug="rail-collection", collection="transport")],
        )

        first = client.get(search_url, {"query": "rail"})
        second = client.get(search_url, {"query": "rail", "page": "2"})

        assert [doc.slug for doc in first.context_data["collection_search"].docs] == ["rail-collection"]
        assert second.context_data["collection_search"].docs == []


class TestPreviewView:
    @pytest.fixture
    def mock_fetch_csv(self):
        with patch("datagovuk.search.views.fetch_csv") as mock:
            mock.return_value = [["name", "value"], ["a", "1"], ["b", "2"], ["c", "3"], ["d", "4"], ["e", "5"]]
            yield mock

    @staticmethod
    def preview_url(dataset, datafile_uuid, slug=None):
        return reverse(
            "search:preview",
            kwargs={"dataset_uuid": dataset["uuid"], "slug": slug or dataset["slug"], "datafile_uuid": datafile_uuid},
        )

    def test_get_csv_datafile_previews_first_four_rows(self, client, opensearch_documents, mock_fetch_csv):
        resource = ResourceFactory(name="My CSV", url="https://example.com/my.csv")
        dataset = DatasetFactory(title="Wanted dataset", resources=[resource])
        opensearch_documents([dataset])

        response = client.get(self.preview_url(dataset, resource["uuid"]))

        assert response.status_code == HTTPStatus.OK
        assert response.template_name == ["search/preview.jinja"]
        mock_fetch_csv.assert_called_once_with("https://example.com/my.csv")
        context = response.context_data
        assert context["dataset"].title == "Wanted dataset"
        assert context["datafile"].name == "My CSV"
        assert context["back_link"] == dataset_url(dataset)
        assert context["preview_exists"] is True
        assert context["preview_rows"] == 4  # noqa: PLR2004
        assert [heading["text"] for heading in context["table_headings"]] == ["name", "value"]

    def test_get_csv_datafile_without_content_has_no_preview(self, client, opensearch_documents, mock_fetch_csv):
        mock_fetch_csv.return_value = []
        resource = ResourceFactory()
        dataset = DatasetFactory(resources=[resource])
        opensearch_documents([dataset])

        response = client.get(self.preview_url(dataset, resource["uuid"]))

        assert response.status_code == HTTPStatus.OK
        assert response.context_data["preview_exists"] is False

    def test_get_unknown_dataset_is_not_found(self, client, opensearch_documents, mock_fetch_csv):
        resource = ResourceFactory()
        unindexed_dataset = DatasetFactory(resources=[resource])
        opensearch_documents([DatasetFactory(resources=[resource])])

        response = client.get(self.preview_url(unindexed_dataset, resource["uuid"]))

        assert response.status_code == HTTPStatus.NOT_FOUND

    def test_get_unknown_datafile_is_not_found(self, client, opensearch_documents, mock_fetch_csv):
        dataset = DatasetFactory()
        opensearch_documents([dataset])

        response = client.get(self.preview_url(dataset, "00000000-0000-0000-0000-000000000000"))

        assert response.status_code == HTTPStatus.NOT_FOUND

    def test_get_with_out_of_date_slug_finds_dataset_by_uuid(self, client, opensearch_documents, mock_fetch_csv):
        resource = ResourceFactory()
        dataset = DatasetFactory(slug="wanted", resources=[resource])
        opensearch_documents([dataset])

        response = client.get(self.preview_url(dataset, resource["uuid"], slug="renamed"))

        assert response.status_code == HTTPStatus.OK
        assert response.context_data["back_link"] == dataset_url(dataset)

    def test_get_non_csv_datafile_is_not_found(self, client, opensearch_documents, mock_fetch_csv):
        resource = ResourceFactory(format="PDF")
        dataset = DatasetFactory(resources=[resource])
        opensearch_documents([dataset])

        response = client.get(self.preview_url(dataset, resource["uuid"]))

        assert response.status_code == HTTPStatus.NOT_FOUND
        mock_fetch_csv.assert_not_called()
