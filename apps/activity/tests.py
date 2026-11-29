from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AuthToken, User
from apps.core.permissions import Role

from .models import ActivityEntry
from .services import record_activity


def client_for(user):
    _, raw = AuthToken.issue(user)
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {raw}")
    return c


class ActivityApiTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create(username="admin1", full_name="Ada Admin", role=Role.ADMIN)
        self.auditor = User.objects.create(username="auditor1", full_name="Aud Itor", role=Role.AUDITOR)
        self.tech = User.objects.create(username="tech1", full_name="Tech One", role=Role.TECHNICIAN)
        now = timezone.now()
        self.old = record_activity(
            module="stock", action="pallet_loaded", actor=self.tech, summary="PLT-1 loaded to B2",
            target=("pallet", "PLT-1", "Bolts"), metadata={"Barcode": "8901234500011"},
            at=now - timedelta(days=10),
        )
        self.fail = record_activity(
            module="stock", action="load_failed", outcome="failure", actor=self.tech,
            summary="Load of PLT-2 to C3 failed", message="C3 is no longer free", at=now - timedelta(hours=2),
        )
        self.login = record_activity(
            module="auth", action="login_failed", outcome="failure",
            summary='Sign-in failed for unknown user "ghost"', attempted_username="ghost",
            at=now - timedelta(hours=1),
        )
        self.user = record_activity(
            module="users", action="user_created", actor=self.admin,
            summary="Tech One added as Technician", at=now - timedelta(minutes=5),
        )
        self.api = client_for(self.auditor)

    def get(self, **params):
        res = self.api.get("/api/activity", params)
        self.assertEqual(res.status_code, 200, res.content)
        return res.json()

    def ids(self, body):
        return [e["id"] for e in body["items"]]

    def test_access(self):
        self.assertEqual(client_for(self.admin).get("/api/activity").status_code, 200)
        self.assertEqual(client_for(self.tech).get("/api/activity").status_code, 403)
        self.assertEqual(APIClient().get("/api/activity").status_code, 401)

    def test_newest_first_with_total_and_shape(self):
        body = self.get()
        self.assertEqual(body["total"], ActivityEntry.objects.count())
        self.assertEqual(body["items"][0]["id"], ActivityEntry.objects.order_by("-at", "-id").first().id)
        entry = next(e for e in body["items"] if e["id"] == self.old.id)
        self.assertEqual(
            entry["actor"], {"id": self.tech.id, "username": "tech1", "fullName": "Tech One", "role": "technician"}
        )
        self.assertEqual(entry["target"], {"type": "pallet", "id": "PLT-1", "label": "Bolts"})
        self.assertEqual(set(entry["client"]), {"requestId", "sessionId", "ip", "device"})
        anon = next(e for e in body["items"] if e["id"] == self.login.id)
        self.assertIsNone(anon["actor"])
        self.assertEqual(anon["attemptedUsername"], "ghost")

    def test_time_range(self):
        since = (timezone.now() - timedelta(days=1)).isoformat()
        body = self.get(**{"from": since})
        self.assertNotIn(self.old.id, self.ids(body))
        self.assertIn(self.fail.id, self.ids(body))
        until = (timezone.now() - timedelta(days=5)).isoformat()
        self.assertEqual(self.ids(self.get(to=until)), [self.old.id])

    def test_module_filter_and_counts(self):
        body = self.get(modules="stock,users")
        self.assertEqual({e["module"] for e in body["items"]}, {"stock", "users"})
        # Counts ignore the module filter so every chip shows its own number.
        self.assertEqual(body["moduleCounts"]["auth"], ActivityEntry.objects.filter(module="auth").count())

    def test_outcome_filter(self):
        failures = set(ActivityEntry.objects.filter(outcome="failure").values_list("id", flat=True))
        self.assertEqual(set(self.ids(self.get(outcome="failure"))), failures)
        self.assertTrue({self.fail.id, self.login.id} <= failures)

    def test_search_across_fields(self):
        self.assertEqual(self.ids(self.get(q="ghost")), [self.login.id])  # attempted username
        self.assertIn(self.old.id, self.ids(self.get(q="8901234500011")))  # metadata value
        self.assertIn(self.fail.id, self.ids(self.get(q="no longer free")))  # error message
        self.assertEqual(self.ids(self.get(q=f"#{self.user.id}"))[0], self.user.id)  # event id
        self.assertEqual(self.get(q="nothing-matches-this")["total"], 0)

    def test_pagination(self):
        body = self.get(limit=2, offset=1)
        self.assertEqual(len(body["items"]), 2)
        self.assertEqual(body["total"], ActivityEntry.objects.count())

    def test_invalid_filters(self):
        cases = (
            ({"modules": "stock,nope"}, "modules"),
            ({"outcome": "maybe"}, "outcome"),
            ({"from": "yesterday"}, "from"),
            ({"limit": 0}, "limit"),
        )
        for params, field in cases:
            res = self.api.get("/api/activity", params)
            self.assertEqual(res.status_code, 400, params)
            self.assertIn(field, res.json()["fieldErrors"])
        res = self.api.get("/api/activity", {"from": "2026-11-29T00:00:00Z", "to": "2026-11-01T00:00:00Z"})
        self.assertEqual(res.status_code, 400)
