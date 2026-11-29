from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import AuthToken, User
from apps.core.permissions import Role
from apps.warehouse.models import Movement, Pallet

from . import services

TZ = ZoneInfo("UTC")
NOW = datetime(2026, 11, 29, 12, 0, tzinfo=TZ)


def client_for(role):
    user = User.objects.create(username=f"u_{role}", full_name=role, role=role)
    _, raw = AuthToken.issue(user)
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {raw}")
    return c


def pallet(n, loc, loaded, unloaded=None):
    return Pallet.objects.create(
        pallet_number=f"P-{n}", barcode=f"BC{n:06d}", product=f"Item {n}", quantity=10 * n,
        status="unloaded" if unloaded else "in_stock", location_id=None if unloaded else loc,
        loaded_at=loaded, unloaded_at=unloaded,
    )


@override_settings(WAREHOUSE_TIME_ZONE="UTC")
class HistoryTests(TestCase):
    def test_end_of_day_definition(self):
        day = lambda d, h=12: datetime(2026, 11, d, h, tzinfo=TZ)  # noqa: E731
        pallet(1, "B2", day(20))                       # in stock all week
        pallet(2, "C3", day(24), unloaded=day(26))     # present end of 24 and 25 only
        pallet(3, "D4", day(27, 23), unloaded=day(28, 1))  # present at end of 27 only
        pallet(4, "E5", day(28, 10), unloaded=day(28, 20))  # in and out within 28: never counted
        pallet(5, "B3", day(29, 8))                    # loaded today → only live value

        points = services.occupancy_history(now=NOW)
        self.assertEqual([str(p["date"]) for p in points][0], "2026-11-23")
        self.assertEqual([p["occupied"] for p in points], [1, 2, 2, 1, 2, 1, 2])
        self.assertTrue(points[-1]["live"])
        self.assertTrue(all(p["occupied"] + p["free"] == 24 for p in points))

    def test_today_equals_current_stock(self):
        pallet(1, "B2", NOW - timedelta(days=3))
        pallet(2, "C2", NOW - timedelta(days=2), unloaded=NOW - timedelta(hours=1))
        self.assertEqual(services.occupancy_history(now=NOW)[-1]["occupied"],
                         Pallet.objects.filter(status="in_stock").count())

    @override_settings(WAREHOUSE_TIME_ZONE="Asia/Kolkata")
    def test_day_boundary_uses_warehouse_time_zone(self):
        # 2026-11-27 20:00 UTC is already 28 Nov 01:30 in Kolkata.
        pallet(1, "B2", datetime(2026, 11, 27, 20, 0, tzinfo=TZ))
        points = services.occupancy_history(now=NOW)
        by_date = {str(p["date"]): p["occupied"] for p in points}
        self.assertEqual((by_date["2026-11-27"], by_date["2026-11-28"]), (0, 1))


class SummaryTests(TestCase):
    def test_summary_figures(self):
        now = NOW
        pallet(1, "B1", now - timedelta(days=5))
        pallet(2, "C1", now - timedelta(hours=2))
        p3 = pallet(3, "D2", now - timedelta(days=1))
        gone = pallet(4, "E2", now - timedelta(days=2), unloaded=now - timedelta(hours=3))
        Movement.objects.create(type="load", pallet=p3, location_id="D2", at=now - timedelta(hours=2))
        Movement.objects.create(type="unload", pallet=gone, location_id="E2", at=now - timedelta(hours=3))
        Movement.objects.create(type="load", pallet=gone, location_id="E2", at=now - timedelta(days=2))

        s = services.summary(now=now)
        self.assertEqual((s["occupied"], s["free"], s["unitsInStock"]), (3, 21, 60))
        self.assertEqual(s["utilization"], 12.5)
        self.assertEqual(s["movements24h"], {"loads": 1, "unloads": 1})
        self.assertEqual({r["row"]: r["occupied"] for r in s["byRow"]}, {1: 2, 2: 1, 3: 0, 4: 0, 5: 0})
        self.assertEqual(s["byRow"][0]["capacity"], 4)  # row 1 excludes A1
        self.assertEqual(s["oldestPallet"]["palletNumber"], "P-1")


class AccessTests(TestCase):
    def test_auditor_and_admin_only(self):
        for role, expected in ((Role.ADMIN, 200), (Role.AUDITOR, 200), (Role.TECHNICIAN, 403)):
            c = client_for(role)
            for url in ("/api/dashboard", "/api/dashboard/history"):
                self.assertEqual(c.get(url).status_code, expected, (role, url))

    def test_history_shape(self):
        body = client_for(Role.AUDITOR).get("/api/dashboard/history").json()
        self.assertEqual(len(body["points"]), 7)
        self.assertEqual(body["capacity"], 24)
        self.assertIn("end of the day", body["definition"])
