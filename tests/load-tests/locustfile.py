from locust import HttpUser, between, task


class DatagovukAppUser(HttpUser):
    wait_time = between(1, 3)

    @task(3)
    def view_homepage(self):
        self.client.get("/")

    @task(1)
    def view_version(self):
        self.client.get("/version/")
