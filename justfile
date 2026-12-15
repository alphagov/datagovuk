export COMPOSE_FILE := "docker-compose.local.yml"


# Default command to list all available commands.
default:
    @just --list

# init: Initialise core dependencies for working on datagovuk
init:
    @echo "Installing uv..."
    brew install uv
    @echo ""
    @echo "Installing pre-commit..."
    uv tool install pre-commit --with pre-commit-uv
    @echo ""
    @echo "Initialising pre-commit..."
    pre-commit install
    @echo ""
    @echo "Copying overrides envfile if target does not exist..."
    @test -f .envs/.local/.django-overrides || cp .envs/.local/.django-overrides.example .envs/.local/.django-overrides
    just patch-zscaler-ssl
    @echo ""
    @echo "datagovuk install is initialised for local development. Bringing up the containers with '$ just up'"
    docker network create datagovuk || true
    brew install gh
    just ghcr-login
    just up

patch-zscaler-ssl:
    @if [ ! -f zscaler.pem ]; then \
        echo "Patching zscaler SSL..."; \
        openssl s_client -showcerts -connect www.google.com:443 </dev/null 2>/dev/null | awk '/BEGIN CERTIFICATE/,/END CERTIFICATE/' > zscaler.pem; \
        echo 'REQUESTS_CA_BUNDLE="/app/zscaler.pem"' >> .envs/.local/.django-overrides; \
        echo 'SSL_CERT_FILE="/app/zscaler.pem"' >> .envs/.local/.django-overrides; \
        echo 'MONKEYPATCH_ZSCALER_SSL=true' >> .envs/.local/.django-overrides; \
        echo "Patching complete."; \
    else \
        echo "zscaler.pem already present"; \
    fi

# patch-zscaler-ssl-load-tests: Trust zscaler.pem in the load test container
patch-zscaler-ssl-load-tests:
    @test -f zscaler.pem || just patch-zscaler-ssl
    cp zscaler.pem tests/load-tests/zscaler.pem
    @grep -q '^REQUESTS_CA_BUNDLE=' .envs/.production/.load-tests || echo 'REQUESTS_CA_BUNDLE=/mnt/locust/zscaler.pem' >> .envs/.production/.load-tests
    @echo "Load tests patched for zscaler SSL."

# build: Build python image.
build *args:
    @echo "Building python image..."
    GIT_SHA=$(git rev-parse HEAD) docker compose -f docker-compose.local.yml build {{args}}

# up: Start up containers.
up *args:
    @echo "Starting up containers..."
    GIT_SHA=$(git rev-parse HEAD) docker compose -f docker-compose.local.yml up -d --remove-orphans {{args}}

# restart: Restart containers
restart *args:
    @echo "Restarting containers..."
    GIT_SHA=$(git rev-parse HEAD) docker compose -f docker-compose.local.yml restart

# down: Stop containers.
down  *args:
    @echo "Stopping containers..."
    @docker compose down {{args}}

# prune: Remove containers and their volumes.
prune *args:
    @echo "Killing containers and removing volumes..."
    @docker compose down -v {{args}}

# logs: View container logs
logs *args:
    @docker compose logs -f {{args}}

# manage: Executes `manage.py` command.
manage +args:
    @docker compose run --rm django python ./manage.py {{args}}

# shell: Executes `manage.py shell` command.
shell:
    @docker compose run --rm django python ./manage.py shell

bash:
    @docker compose run --rm django bash

# run: Executes docker compose run command
run +args:
    @docker compose run --rm {{args}}

# test: Run pytest
test *args:
    @docker compose exec django pytest -n 4 {{args}}

test-sync *args:
    @docker compose exec django pytest {{args}}

test-unit *args:
    @docker compose exec django pytest datagovuk/ {{args}}

test-e2e *args:
    @docker compose exec django pytest -n 4 tests/e2e/ {{args}}

coverage:
    @docker compose exec django coverage run -m pytest datagovuk/
    @docker compose exec django coverage html
    open htmlcov/index.html

# e2e-install-playwright: Install playwright locally
e2e-install-playwright:
    SSL_CERT_FILE="" uv sync --system-certs
    uv run playwright install --with-deps || { \
        echo ""; \
        echo "Playwright browser download failed."; \
        echo "If the error was 'Request to ... timed out', your network may have broken IPv6 connectivity"; \
        echo "(Playwright tries IPv6 first and the connection hangs; check with: curl -6 -m 10 https://www.google.com)."; \
        echo "Disable IPv6 temporarily and retry:"; \
        echo ""; \
        echo "  sudo networksetup -setv6off Wi-Fi"; \
        echo "  just e2e-install-playwright"; \
        echo "  sudo networksetup -setv6automatic Wi-Fi"; \
        echo ""; \
        exit 1; \
    }

# e2e-codegen: Generate a new end to end test with playwright recorder
e2e-codegen +args:
    uv run playwright codegen --target python-pytest -o tests/e2e/{{args}} http://localhost:8000

# e2e-debug: Run e2e test in debug mode (local/host, no Docker)
# Requires: just e2e-install-playwright (one-time setup)
e2e-debug *args:
    PWDEBUG=1 uv run pytest {{args}}

# e2e-show-trace: show a playwright trace
e2e-show-trace +args:
    uv run playwright show-trace {{args}}

# lint: Run pre-commit checks without the commit
lint *args:
    pre-commit run {{args}}

# compress: Compress CSS/JS files referenced in templates with compress tags.  See https://github.com/django-compressor/django-compressor
compress:
    @docker compose run --rm django python ./manage.py compress --force --engine jinja2 --extension .jinja

# collectstatic: Collect static assets in to a single location for serving in non-local environments
collectstatic:
    @docker compose run --rm django python ./manage.py collectstatic

# Build production docker image
prod-build *args:
    @echo "Building production python image..."
    docker compose -f docker-compose.production.yml build --build-arg GIT_SHA=$(git rev-parse HEAD) {{args}}

# Bring up production docker container
prod-up *args:
    @echo "Starting up production containers..."
    docker compose -f docker-compose.production.yml up -d --remove-orphans {{args}}

# Bring down production docker container
prod-down *args:
    @echo "Stopping production containers..."
    docker compose -f docker-compose.production.yml down {{args}}

pentest:
    just prod-build
    just prod-up
    docker compose -f docker-compose.production.yml run --rm zap zap-baseline.py -t http://django:8000 -r zap-report.html

load-test-interactive:
    just prod-up
    @echo "Locust up and running at http://localhost:8089/ - go there to run load tests."

[arg("root_url", long="root-url")]
[arg("users", long="users")]
[arg("spawn_rate", long="spawn-rate")]
[arg("run_time", long="run-time")]
load-test root_url="http://django:8000" users="50" spawn_rate="5" run_time="1m":
    #!/usr/bin/env bash
    set -euo pipefail

    case "{{root_url}}" in
        http://django*|http://localhost*|http://127.0.0.1*)
            env_name="local"
            ;;
        *staging*)
            env_name="staging"
            ;;
        *integration*)
            env_name="integration"
            ;;
        *)
            # Fallback: extract hostname from URL (e.g. https://api.example.com -> api.example.com)
            env_name=$(echo "{{root_url}}" | sed -E 's|^https?://([^/:]+).*|\1|')
            ;;
    esac

    timestamp=$(date -u +"%Y-%m-%dT%H:%M:%SZ")
    report_dir="${env_name}/${timestamp}"

    # Pre-create on host so your user owns the folder (not root inside Docker)
    mkdir -p "tests/load-tests/reports/${report_dir}"

    just prod-up
    docker compose -f docker-compose.production.yml run --rm --entrypoint locust locust -f /mnt/locust/locustfile.py --host {{root_url}} --headless --users={{users}} --spawn-rate={{spawn_rate}} --run-time={{run_time}} --html=/mnt/reports/${report_dir}/report.html --csv=/mnt/reports/${report_dir}/run

ghcr-login:
    SSL_CERT_FILE= gh auth login -h github.com -p https -w -s read:packages
    SSL_CERT_FILE= gh auth token | SSL_CERT_FILE= docker login ghcr.io -u "$(SSL_CERT_FILE= gh api user -q .login)" --password-stdin
