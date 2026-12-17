# Testing in datagovuk

We have three categories of tests in datagovuk; unit tests, django view tests and end to end tests.

## Unit tests

- These tests should be located as close as possible to the code under test - within a `tests/` directory.
- Tests should reflect the structure of the code under test; e.g. 
  `class CollectionService` should be tested with `class TestCollectionService`
  `def render_markdown` should be tested with `def test_render_markdown_...`
- Test function/method names should describe;
    - The thing under test (method, function, view)
    - The test state
    - The expected behaviour
    - Although sometimes, the state/expected behaviour is superfluous.  We should be pragmatic when naming tests.

## Django view tests

These are more like integration tests as they can involve more dependencies than unit tests - e.g. database access.  
They use [django's test client](https://docs.djangoproject.com/en/6.0/topics/testing/tools/#the-test-client) which simulates browser access to the application.

For rendered HTML responses, we should use these tests to check that the template context is as expected under
different states.

## End to end tests

We use [playwright](https://playwright.dev/) as an end to end test runner.

These tests orchestrate a browser to interact with the application.  They should simulate real user interactions
and give us confidence that the application is behaving correctly and that users will be able to achieve their goals.

### Fixture data

Before the end to end tests run locally (and in CI), canned data is loaded once per test run by `setup_suite` in
`tests/e2e/conftest.py`:

- `datagovuk/directory/e2e_fixtures.py` adds directory datasets to Solr.
- `datagovuk/search/e2e_fixtures.py` adds search datasets to the `datasets-e2e` OpenSearch index
  (`OPENSEARCH_DATASETS_INDEX` in `config/settings/test.py`), creating it if it doesn't exist. Fixture datasets have
  fixed uuids, so reloading them updates them in place, and nothing is deleted. Collections are not part of the
  fixtures: searches use the `collections` index in the OpenSearch image, which comes from the static content in
  this repository.

### Smoke tests against a real environment

Tests marked `@pytest.mark.smoke` are run against a deployed environment by the `smoke-tests.yml` workflow, by
setting `BASE_URL`. No fixture data is loaded in that case. Real environments are indexed by
[datagovuk-indexer](https://github.com/alphagov/datagovuk-indexer), which replaces the whole index each time it runs,
so we don't add fixture data to them either.

Smoke tests must not depend on the fixture data. They should only make assertions which hold for any real data,
e.g. that a search shows results.
