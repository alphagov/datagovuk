# Load tests

There are locust based load tests present in this repository under `tests/load-tests/`.

They can be run interactively (via web browser) with `just load-test-interactive` 
or they can be run headlessly with e.g. `just load-test --root-url=http://staging.data.gov.uk --users=100 --spawn-rate=5 --run-time=10m`.

Running headlessly will add reports to `tests/load-tests/reports/<environment>/<iso-datetime>/`. 
The aim is that we record reports in this repository.

## Adding a README.md to a load test report directory

When running load tests, we should also add a README.md to the report directory to
explain the context for the test and the command the load test was run with.
