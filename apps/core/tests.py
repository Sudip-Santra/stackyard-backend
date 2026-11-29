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
