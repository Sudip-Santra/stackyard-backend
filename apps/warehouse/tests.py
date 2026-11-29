from unittest import mock

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AuthToken, User
from apps.activity.models import ActivityEntry
from apps.core.permissions import Role
from apps.shuttle.models import Shuttle

from .layout import STORAGE_CAPACITY
from .models import Location, Movement, Pallet


def make_user(username, role):
    user = User(username=username, full_name=username.title(), role=role)
    user.set_password("correct-horse-battery")
    user.save()
    return user


def client_for(user) -> APIClient:
    _, raw = AuthToken.issue(user)
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {raw}")
    return c


LOAD = {"palletNumber": "plt-2001", "barcode": "8901234599999", "product": "Test cartons", "quantity": 40, "location": "c3"}


class FloorSetupTests(TestCase):
    def test_migrations_create_floor_and_shuttle(self):
        self.assertEqual(Location.objects.count(), 25)
        self.assertEqual(Location.objects.filter(kind="storage").count(), STORAGE_CAPACITY)
        self.assertEqual(Location.objects.get(code="A1").kind, "transfer")
        shuttle = Shuttle.primary()
        self.assertEqual((shuttle.code, shuttle.position_id), ("SH-01", "A1"))


class Base(TestCase):
    def setUp(self):
        self.admin = make_user("admin1", Role.ADMIN)
        self.auditor = make_user("auditor1", Role.AUDITOR)
        self.tech = make_user("tech1", Role.TECHNICIAN)
        self.api = client_for(self.tech)

    def load(self, client=None, **overrides):
        return (client or self.api).post("/api/warehouse/load", {**LOAD, **overrides}, format="json")

    def last(self, module=None):
        qs = ActivityEntry.objects.order_by("-id")
        return (qs.filter(module=module) if module else qs).first()


class AccessTests(Base):
    def test_all_roles_can_view_floor_shuttle_and_movements(self):
        for user in (self.admin, self.auditor, self.tech):
            c = client_for(user)
            for url in ("/api/warehouse", "/api/shuttle", "/api/warehouse/movements"):
                self.assertEqual(c.get(url).status_code, 200, (user.role, url))

    def test_anonymous_is_401(self):
        self.assertEqual(APIClient().get("/api/warehouse").status_code, 401)

    def test_admin_and_technician_can_load(self):
        self.assertEqual(self.load().status_code, 201)
        self.assertEqual(self.load(client_for(self.admin), palletNumber="P-2", barcode="1111111", location="B2").status_code, 201)

    def test_auditor_is_read_only(self):
        auditor = client_for(self.auditor)
        self.assertEqual(self.load(auditor).status_code, 403)
        self.assertEqual(self.last().action, "permission_denied")
        self.load()
        self.assertEqual(auditor.post("/api/warehouse/locations/C3/unload").status_code, 403)
        self.assertTrue(Pallet.objects.filter(status="in_stock", location="C3").exists())


class LoadTests(Base):
    def test_load_stores_pallet_records_movement_activity_and_parks_shuttle(self):
        res = self.load()
        self.assertEqual(res.status_code, 201, res.content)
        body = res.json()
        self.assertEqual((body["palletNumber"], body["location"], body["loadedBy"]), ("PLT-2001", "C3", "tech1"))
        snap = self.api.get("/api/warehouse").json()
        self.assertEqual((snap["occupied"], snap["free"]), (1, 23))
        self.assertEqual(snap["pallets"][0]["location"], "C3")
        self.assertEqual(Movement.objects.get().type, "load")
        self.assertEqual(self.last("stock").action, "pallet_loaded")
        self.assertEqual(self.last("shuttle").summary, "SH-01 moved PLT-2001: A1 → C3")
        self.assertEqual(Shuttle.primary().position_id, "A1")

    def test_occupied_location_is_409_and_logged(self):
        self.load()
        res = self.load(palletNumber="PLT-2002", barcode="2222222")
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json()["fieldErrors"], {"location": "C3 is no longer free"})
        entry = self.last()
        self.assertEqual((entry.action, entry.outcome), ("load_failed", "failure"))

    def test_duplicate_pallet_number_or_barcode_in_stock_is_409(self):
        self.load()
        res = self.load(location="D4")
        self.assertEqual(res.status_code, 409)
        self.assertEqual(set(res.json()["fieldErrors"]), {"palletNumber", "barcode"})

    def test_same_pallet_can_be_reloaded_after_unload(self):
        self.load()
        self.api.post("/api/warehouse/locations/C3/unload")
        self.assertEqual(self.load(location="E5").status_code, 201)

    def test_cannot_load_to_transfer_point_or_unknown_location(self):
        res = self.load(location="A1")
        self.assertEqual(res.status_code, 400)
        self.assertIn("location", res.json()["fieldErrors"])
        self.assertEqual(self.load(location="Z9").status_code, 400)

    def test_field_validation(self):
        res = self.load(palletNumber="x", barcode="12", product="  ", quantity=0)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(set(res.json()["fieldErrors"]), {"palletNumber", "barcode", "product", "quantity"})
        self.assertEqual(self.load(quantity=100_001).status_code, 400)
        self.assertEqual(self.load(quantity=2.5).status_code, 400)
        self.assertEqual(Pallet.objects.count(), 0)

    def test_shuttle_fault_blocks_operations(self):
        Shuttle.objects.update(status=Shuttle.Status.FAULT)
        res = self.load()
        self.assertEqual(res.status_code, 409)
        self.assertIn("fault", res.json()["detail"])
        self.assertEqual(Pallet.objects.count(), 0)

    def test_lost_race_is_turned_into_409_and_nothing_partial_is_saved(self):
        # Simulate a concurrent writer winning between our checks and our insert.
        with mock.patch("apps.warehouse.services.Pallet.objects.create", side_effect=IntegrityError("dup")):
            res = self.load()
        self.assertEqual(res.status_code, 409)
        self.assertEqual(Movement.objects.count(), 0)
        self.assertFalse(ActivityEntry.objects.filter(action="pallet_loaded").exists())
        self.assertEqual(self.last().action, "load_failed")


class UnloadTests(Base):
    def test_unload_frees_location_and_keeps_history(self):
        self.load()
        res = self.api.post("/api/warehouse/locations/c3/unload")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual((res.json()["location"], res.json()["status"]), ("C3", "unloaded"))
        snap = self.api.get("/api/warehouse").json()
        self.assertEqual((snap["occupied"], snap["pallets"]), (0, []))
        pallet = Pallet.objects.get()
        self.assertEqual((pallet.status, pallet.location_id, pallet.unloaded_by), ("unloaded", None, self.tech))
        self.assertEqual(list(Movement.objects.values_list("type", flat=True)), ["unload", "load"])
        self.assertEqual(self.last("shuttle").summary, "SH-01 moved PLT-2001: C3 → A1")

    def test_unload_empty_location_is_409(self):
        res = self.api.post("/api/warehouse/locations/B2/unload")
        self.assertEqual(res.status_code, 409)
        self.assertEqual(self.last().action, "unload_failed")

    def test_unload_transfer_point_and_unknown(self):
        self.assertEqual(self.api.post("/api/warehouse/locations/A1/unload").status_code, 400)
        self.assertEqual(self.api.post("/api/warehouse/locations/Q7/unload").status_code, 404)


class ConstraintTests(TestCase):
    """The database itself rejects invalid states, independent of the service checks."""

    def setUp(self):
        self.now = timezone.now()

    def pallet(self, **kw):
        defaults = dict(pallet_number="P-1", barcode="1234567", product="x", quantity=1,
                        location_id="B2", loaded_at=self.now)
        return Pallet.objects.create(**{**defaults, **kw})

    def assertRejected(self, **kw):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.pallet(**kw)

    def test_one_in_stock_pallet_per_location(self):
        self.pallet()
        self.assertRejected(pallet_number="P-2", barcode="7654321")

    def test_pallet_number_and_barcode_unique_in_stock(self):
        self.pallet()
        self.assertRejected(location_id="C3", barcode="7654321")
        self.assertRejected(location_id="C3", pallet_number="P-9")

    def test_never_in_stock_at_transfer_point_or_nowhere(self):
        self.assertRejected(location_id="A1")
        self.assertRejected(location_id=None)

    def test_unloaded_pallets_do_not_block(self):
        self.pallet(status="unloaded", location_id=None)
        self.pallet()  # same number/barcode, now in stock: allowed

    def test_quantity_range(self):
        self.assertRejected(quantity=0)
        self.assertRejected(quantity=100_001)
