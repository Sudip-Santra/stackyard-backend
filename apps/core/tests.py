from unittest import mock

from django.db import OperationalError
from django.test import TestCase


class HealthTests(TestCase):
    def test_ok_when_database_reachable(self):
        res = self.client.get("/health/")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["checks"]["database"]["status"], "up")
        self.assertIn("latency_ms", body["checks"]["database"])

    def test_503_when_database_unreachable(self):
        with mock.patch(
            "apps.core.views.connection.cursor",
            side_effect=OperationalError("connection refused"),
        ):
            res = self.client.get("/health/")
        self.assertEqual(res.status_code, 503)
        body = res.json()
        self.assertEqual(body["status"], "degraded")
        self.assertEqual(body["checks"]["database"]["status"], "down")
        self.assertNotIn("connection refused", res.content.decode())

    def test_no_auth_required(self):
        self.assertEqual(self.client.get("/health/").status_code, 200)


class HealthHostTests(TestCase):
    def test_health_answers_for_unlisted_host(self):
        # e.g. a platform health checker calling the instance's internal address
        res = self.client.get("/health/", HTTP_HOST="10.0.0.12:10000")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "ok")

    def test_other_paths_still_validate_host(self):
        res = self.client.get("/api/auth/me", HTTP_HOST="evil.example")
        self.assertEqual(res.status_code, 400)


class HomePageTests(TestCase):
    def test_html_landing_page(self):
        res = self.client.get("/", HTTP_ACCEPT="text/html")
        self.assertEqual(res.status_code, 200)
        html = res.content.decode()
        self.assertIn("Welcome to the Stackyard API", html)
        self.assertIn('href="/docs"', html)
        self.assertIn("/api/warehouse/load", html)  # generated from the schema
        self.assertIn("Operational", html)

    def test_json_for_api_clients(self):
        res = self.client.get("/", HTTP_ACCEPT="application/json")
        body = res.json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["links"]["docs"], "/docs")
        self.assertIn("POST /api/auth/login", body["endpoints"]["Auth"])
