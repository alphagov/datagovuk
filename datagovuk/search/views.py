from urllib.parse import urlencode

from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.text import slugify
from django.views.generic import TemplateView

from datagovuk.core.utils import build_table_data
from datagovuk.core.views import GETFormView, PaginationMixin

from .forms import SearchForm
from .opensearch import (
    MAX_RESULT_WINDOW,
    get_directory_document_by_uuid,
    get_organisation_slugs_by_name,
    search,
)
from .preview_utils import fetch_csv

# Each group is (key, heading, facet names). A facet's name is also the query string parameter it sets.
FACET_GROUPS = [
    ("publisher", "Publisher", ["publisher"]),
    ("topic", "Topic", ["topic"]),
    ("format", "Format", ["format"]),
    ("other", "More filters", ["open_government_licence_only", "include_datasets_with_no_links"]),
]


def _build_facet_groups(facets, params):
    """
    Turn the directory search facets into groups of links. Selecting a facet links to the current search with its
    parameter set, a selected facet links to the current search with it removed. Changing a filter resets the page.
    """
    base = params.copy()
    base.pop("page", None)
    facet_groups = []
    for key, label, names in FACET_GROUPS:
        group_facets = []
        for name in names:
            for facet in facets.get(name, []):
                is_selected = params.get(name) == facet["value"]
                link_params = base.copy()
                if is_selected:
                    link_params.pop(name)
                else:
                    link_params[name] = facet["value"]
                group_facets.append(
                    {
                        "label": facet["label"],
                        "count": facet["count"],
                        "selected": is_selected,
                        "url": "?" + urlencode(link_params),
                    },
                )
        if group_facets:
            group_facets.sort(key=lambda facet: not facet["selected"])  # stable, so selected facets move to the top
            facet_groups.append({"key": key, "label": label, "facets": group_facets})
    return facet_groups


SORT_OPTIONS = {"best": "Most relevant", "recent": "Most recent"}
DEFAULT_SORT = "best"


class SearchView(GETFormView, PaginationMixin):
    template_name = "search/search.jinja"
    form_class = SearchForm
    rows_per_page = 20
    # A request without parameters searches for everything, like ?query=
    force_form_bound = True

    def form_invalid(self, form):
        if "query" not in form.errors:
            return self.form_valid(form)
        query_errors = [{"text": error, "href": "#datagovuk-header-search"} for error in form.errors["query"]]
        return self.render_to_response(self.get_context_data(form=form, query_errors=query_errors))

    def _translate_legacy_params(self, get_params):
        """
        Translate GET params from prior to Rails-based find.
        """
        legacy_params = {
            "q": "query",
            "filters[publisher]": "publisher",
            "filters[topic]": "topic",
            "filters[format]": "format",
            "filters[licence_code]": "open_government_licence_only",
        }
        for legacy_param, new_param in legacy_params.items():
            is_new_param_set = get_params.get(new_param)
            if is_new_param_set:
                continue
            is_legacy_param_set = get_params.get(legacy_param)
            if is_legacy_param_set:
                get_params[new_param] = get_params[legacy_param]
                del get_params[legacy_param]

    def _translate_directory_publisher(self, publisher):
        organisation_slugs_by_name = get_organisation_slugs_by_name()
        return organisation_slugs_by_name.get(publisher, publisher)

    def _translate_directory_params(self, get_params):
        """
        Translate GET params from directory app (solr-based search).
        """
        if "topic" in get_params:
            get_params["topic"] = slugify(get_params["topic"])
        if "publisher" in get_params:
            publisher = get_params["publisher"]
            slugified_publisher = slugify(publisher)
            if publisher != slugified_publisher:
                get_params["publisher"] = self._translate_directory_publisher(publisher)

    def get(self, request, *args, **kwargs):
        translated_get_params = request.GET.copy()
        self._translate_legacy_params(translated_get_params)
        self._translate_directory_params(translated_get_params)
        is_search_params_outdated = translated_get_params != request.GET
        if is_search_params_outdated:
            return redirect(f"{request.path}?{translated_get_params.urlencode()}", permanent=True)

        return super().get(request, *args, **kwargs)

    def form_valid(self, form):
        query = form.cleaned_data.pop("query", "")
        page = self._get_page()
        sort = self._get_sort()
        search_results = search(
            query,
            filters=form.cleaned_data,
            start=(page - 1) * self.rows_per_page,
            rows=self.rows_per_page,
            sort=sort,
        )
        directory_search = search_results.directory
        total = min(directory_search.total, MAX_RESULT_WINDOW)
        redirect = self.get_last_page_redirect(page, self.rows_per_page, total)
        if redirect:
            return redirect

        params = {name: value for name, value in self.request.GET.dict().items() if name not in form.errors}
        facet_groups = _build_facet_groups(directory_search.facets, params)
        # The page highlights collection pages for a query, topic or publisher, so there are none otherwise or after
        # the first page
        collection_search = search_results.collection
        context = self.get_context_data(
            search_made=True,
            search_query=query,
            facet_groups=facet_groups,
            sort=sort,
            sort_options=[{"value": value, "text": text} for value, text in SORT_OPTIONS.items()],
            # Everything in the current search except sort (which the select supplies) and page (changing the sort
            # returns to the first page)
            sort_form_params=[
                (key, value)
                for key, values in self.request.GET.lists()
                if key not in {"sort", "page"}
                for value in values
            ],
            selected_filters=[
                {"key": group["key"], "label": facet["label"], "url": facet["url"]}
                for group in facet_groups
                for facet in group["facets"]
                if facet["selected"]
            ],
            directory_search=directory_search,
            collection_search=collection_search,
            pagination=self.get_govuk_pagination(
                page=page,
                rows_per_page=self.rows_per_page,
                total_results=total,
            ),
        )
        return self.render_to_response(context)

    def _get_sort(self):
        # Without a query every dataset matches equally, so relevance means nothing: default to most recent
        default = DEFAULT_SORT if self.request.GET.get("query", "").strip() else "recent"
        sort = self.request.GET.get("sort", default)
        return sort if sort in SORT_OPTIONS else default

    def _get_page(self):
        try:
            page = int(self.request.GET.get("page", 1))
        except ValueError:
            page = 1
        return max(1, min(page, MAX_RESULT_WINDOW // self.rows_per_page))


class DatasetView(TemplateView):
    template_name = "search/dataset.jinja"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # As with search V1, the dataset is found by uuid and the slug in the URL is ignored. A dataset's slug
        # changes if it is renamed but its uuid never does, so links with an out of date slug keep working.
        dataset_uuid = self.kwargs["uuid"]
        document = get_directory_document_by_uuid(dataset_uuid)
        if not document:
            message = f"Active dataset {dataset_uuid} ({self.kwargs['slug']}) not found"
            raise Http404(message)
        context["doc"] = document
        context["publisher_search_url"] = (
            f"{reverse('search:search')}?{urlencode({'publisher': document.organisation.slug})}"
        )
        return context


class PreviewView(TemplateView):
    template_name = "search/preview.jinja"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        dataset = self.get_dataset()
        datafile = self.get_datafile(dataset)

        if not datafile.is_csv:
            raise Http404

        all_rows = fetch_csv(datafile.url)
        headers = all_rows[0] if all_rows else []
        limited_data = all_rows[1:5] if len(all_rows) > 1 else []

        table_headings, table_rows = build_table_data(headers, limited_data)

        context.update(
            {
                "back_link": dataset.url,
                "datafile": datafile,
                "dataset": dataset,
                "table_headings": table_headings,
                "table_rows": table_rows,
                "preview_rows": len(limited_data),
                "preview_exists": bool(limited_data),
            },
        )
        return context

    def get_dataset(self):
        dataset = get_directory_document_by_uuid(self.kwargs["dataset_uuid"])
        if not dataset:
            raise Http404
        return dataset

    def get_datafile(self, dataset):
        datafile_uuid = str(self.kwargs["datafile_uuid"])
        datafile = next((f for f in dataset.datafiles if f.uuid == datafile_uuid), None)
        if datafile is None:
            raise Http404
        return datafile
