from django.urls import path

from . import views

app_name = "search"

urlpatterns = [
    path(
        "search",
        views.SearchView.as_view(),
        name="search",
    ),
    path(
        "dataset/<slug:slug>",
        views.DatasetView.as_view(),
        name="dataset",
    ),
    path(
        "dataset/<slug:slug>/datafile/<uuid:datafile_uuid>/preview",
        views.PreviewView.as_view(),
        name="preview",
    ),
]
