import importlib

import pytest
from django.urls import clear_url_caches

import config.urls


@pytest.fixture
def enable_feature_flag(settings):
    def _set_feature_flag(feature_flag):
        settings.FEATURE_FLAGS_ENABLED.append(feature_flag)

    return _set_feature_flag


@pytest.fixture
def disable_feature_flag(settings):
    def _unset_feature_flag(feature_flag):
        settings.FEATURE_FLAGS_ENABLED.remove(feature_flag)

    return _unset_feature_flag


@pytest.fixture
def set_search_v2_flag(settings):
    """
    Turns the search-v2 feature flag on or off, reloading the URLconf because the search URLs are only
    registered when the flag is enabled.
    """
    original_flags = settings.FEATURE_FLAGS_ENABLED

    def _set(enabled):
        settings.FEATURE_FLAGS_ENABLED = ["search-v2"] if enabled else []
        clear_url_caches()
        importlib.reload(config.urls)

    yield _set

    settings.FEATURE_FLAGS_ENABLED = original_flags
    clear_url_caches()
    importlib.reload(config.urls)
