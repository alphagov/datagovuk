import base64
import os
import random

from locust import HttpUser, between, task

AUTH_USERNAME = os.getenv("BASIC_AUTH_USERNAME", None)
AUTH_PASSWORD = os.getenv("BASIC_AUTH_PASSWORD", None)

SEARCH_QUERIES = [
    "crime",
    "house prices",
    "population",
    "air quality",
    "schools",
    "covid",
    "transport",
    "road traffic",
    "bus",
    "railway stations",
    "flood risk",
    "census 2021",
    "unemployment",
    "gp practices",
    "hospital waiting times",
    "planning applications",
    "spending over 25000",
    "land registry",
    "companies house",
    "postcodes",
    "local authority boundaries",
    "council tax",
    "deprivation",
    "electricity consumption",
    "carbon emissions",
    "renewable energy",
    "river water quality",
    "tree preservation orders",
    "public toilets",
    "car parks",
    "electric vehicle charging points",
    "road accidents",
    "cycling",
    "footpaths",
    "listed buildings",
    "conservation areas",
    "ordnance survey",
    "lidar",
    "contaminated land",
    "waste recycling",
    "fly tipping",
    "libraries",
    "allotments",
    "parking fines",
    "noise complaints",
    "food hygiene ratings",
    "school census",
    "universities",
    "immigration",
    "national lottery",
]


class DatagovukAppUser(HttpUser):
    wait_time = between(1, 3)

    def on_start(self):
        # Locust disables trust_env on its client, so requests ignores REQUESTS_CA_BUNDLE unless passed explicitly
        self.client.verify = os.getenv("REQUESTS_CA_BUNDLE") or True
        credentials = f"{AUTH_USERNAME}:{AUTH_PASSWORD}"
        encoded_credentials = base64.b64encode(credentials.encode("ascii")).decode("ascii")
        self.client.headers.update(
            {
                "Authorization": f"Basic {encoded_credentials}",
            },
        )

    @task(3)
    def view_homepage(self):
        self.client.get("/")

    @task(1)
    def view_version(self):
        self.client.get("/version/")

    @task(3)
    def view_base_search(self):
        self.client.get("/v2/search?query=")

    @task(1)
    def view_search_filtered(self):
        self.client.get(
            "/v2/search?query=&publisher=natural-england&topic=towns-and-cities&open_government_licence_only=on&format=html",
        )

    @task(3)
    def view_search_query(self):
        query = random.choice(SEARCH_QUERIES)  # noqa: S311
        self.client.get("/v2/search", params={"query": query}, name="/v2/search?query=[query]")
