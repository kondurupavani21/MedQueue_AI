
import os

from locust import HttpUser, task, between, events


class MedQueuePublicUser(HttpUser):
    """Exercises public, read-only endpoints."""

    weight = 1
    wait_time = between(2, 4)

    @task(3)
    def health_check(self):
        self.client.get(
            "/api/v1/health",
            name="/api/v1/health"
        )

    @task(2)
    def announcement_board(self):
        self.client.get(
            "/api/v1/announcements/board",
            name="/api/v1/announcements/board"
        )

    @task(1)
    def latest_announcement(self):
        self.client.get(
            "/api/v1/announcements/latest",
            name="/api/v1/announcements/latest"
        )


class MedQueueAuthenticatedUser(HttpUser):
    """Exercises authenticated, read-only clinical dashboard endpoints."""

    weight = 3
    wait_time = between(2, 4)

    def on_start(self):
        username = os.getenv("MEDQUEUE_TEST_USERNAME")
        password = os.getenv("MEDQUEUE_TEST_PASSWORD")

        if not username or not password:
            raise RuntimeError(
                "Set MEDQUEUE_TEST_USERNAME and "
                "MEDQUEUE_TEST_PASSWORD before running Locust."
            )

        response = self.client.post(
            "/api/v1/auth/token",
            data={
                "username": username,
                "password": password
            },
            name="/api/v1/auth/token [authentication]"
        )

        if response.status_code != 200:
            raise RuntimeError(
                f"Authentication failed: HTTP {response.status_code}"
            )

        token = response.json().get("access_token")

        if not token:
            raise RuntimeError(
                "Authentication response did not contain access_token."
            )

        self.client.headers.update({
            "Authorization": f"Bearer {token}"
        })

    @task(4)
    def get_queue(self):
        self.client.get(
            "/api/v1/queue",
            name="/api/v1/queue"
        )

    @task(3)
    def get_queue_summary(self):
        self.client.get(
            "/api/v1/queue/summary",
            name="/api/v1/queue/summary"
        )

    @task(2)
    def get_daily_statistics(self):
        self.client.get(
            "/api/v1/stats/daily",
            name="/api/v1/stats/daily"
        )

    @task(2)
    def get_model_status(self):
        self.client.get(
            "/api/v1/models/status",
            name="/api/v1/models/status"
        )


@events.test_start.add_listener
def on_test_start(environment, **kwargs):
    print("MedQueue AI performance benchmark started.")
    print("Target:", environment.host)
    print("Clinical write operations are excluded.")
