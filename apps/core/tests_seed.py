import os
from io import StringIO
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import TestCase

from apps.accounts.models import User
from apps.activity.models import ActivityEntry
from apps.core.permissions import Role

ENV = {
    "EVAL_ADMIN_USERNAME": "demo_admin",
    "EVAL_ADMIN_PASSWORD": "admin-pass-123456",
    "EVAL_AUDITOR_USERNAME": "demo_auditor",
    "EVAL_AUDITOR_PASSWORD": "auditor-pass-123456",
    "EVAL_TECHNICIAN_USERNAME": "demo_technician",
    "EVAL_TECHNICIAN_PASSWORD": "tech-pass-1234567",
}


def seed(env=ENV):
    out = StringIO()
    clean = {k: v for k, v in os.environ.items() if not k.startswith("EVAL_")}
    with mock.patch.dict(os.environ, {**clean, **env}, clear=True):
        call_command("seed_demo", stdout=out)
    return out.getvalue()


class SeedDemoTests(TestCase):
    def test_creates_three_accounts_with_roles_and_passwords(self):
        seed()
        for username, role, key in (
            ("demo_admin", Role.ADMIN, "EVAL_ADMIN_PASSWORD"),
            ("demo_auditor", Role.AUDITOR, "EVAL_AUDITOR_PASSWORD"),
            ("demo_technician", Role.TECHNICIAN, "EVAL_TECHNICIAN_PASSWORD"),
        ):
            user = User.objects.get(username=username)
            self.assertEqual(user.role, role)
            self.assertTrue(user.is_active)
            self.assertTrue(user.check_password(ENV[key]))

    def test_is_idempotent(self):
        seed()
        output = seed()
        self.assertEqual(User.objects.count(), 3)
        self.assertEqual(output.count("unchanged"), 3)

    def test_rerun_updates_password_role_and_access(self):
        seed()
        admin = User.objects.get(username="demo_admin")
        admin.role, admin.is_active = Role.AUDITOR, False
        admin.save()
        seed({**ENV, "EVAL_ADMIN_PASSWORD": "a-brand-new-pass-1"})
        admin.refresh_from_db()
        self.assertEqual((admin.role, admin.is_active), (Role.ADMIN, True))
        self.assertTrue(admin.check_password("a-brand-new-pass-1"))

    def test_non_demo_users_are_untouched(self):
        other = User(username="real.person", full_name="Real", role=Role.TECHNICIAN, is_active=False)
        other.set_password("their-own-password")
        other.save()
        seed()
        other.refresh_from_db()
        self.assertFalse(other.is_active)
        self.assertTrue(other.check_password("their-own-password"))

    def test_custom_usernames_from_env(self):
        seed({**ENV, "EVAL_ADMIN_USERNAME": "Boss"})
        self.assertTrue(User.objects.filter(username="boss", role=Role.ADMIN).exists())

    def test_missing_password_for_new_account_fails_without_partial_writes(self):
        env = {k: v for k, v in ENV.items() if k != "EVAL_AUDITOR_PASSWORD"}
        with self.assertRaisesMessage(CommandError, "EVAL_AUDITOR_PASSWORD is not set"):
            seed(env)
        self.assertEqual(User.objects.count(), 0)

    def test_missing_password_for_existing_account_keeps_old_one(self):
        seed()
        env = {k: v for k, v in ENV.items() if k != "EVAL_AUDITOR_PASSWORD"}
        seed(env)
        self.assertTrue(User.objects.get(username="demo_auditor").check_password(ENV["EVAL_AUDITOR_PASSWORD"]))

    def test_rejects_password_that_breaks_policy(self):
        with self.assertRaisesMessage(CommandError, "EVAL_ADMIN_PASSWORD"):
            seed({**ENV, "EVAL_ADMIN_PASSWORD": "has spaces in it"})

    def test_passwords_never_logged(self):
        output = seed()
        logged = " ".join(str(e.__dict__) for e in ActivityEntry.objects.all())
        for key in ("EVAL_ADMIN_PASSWORD", "EVAL_AUDITOR_PASSWORD", "EVAL_TECHNICIAN_PASSWORD"):
            self.assertNotIn(ENV[key], output)
            self.assertNotIn(ENV[key], logged)


class SeedStockTests(TestCase):
    def test_seeds_stock_once_and_never_duplicates(self):
        from apps.warehouse.models import Movement, Pallet

        seed()
        in_stock = Pallet.objects.filter(status="in_stock").count()
        moves = Movement.objects.count()
        self.assertEqual(in_stock, 11)
        self.assertGreater(moves, in_stock)
        seed()
        self.assertEqual(Pallet.objects.filter(status="in_stock").count(), in_stock)
        self.assertEqual(Movement.objects.count(), moves)

    def test_existing_stock_is_never_touched(self):
        from django.utils import timezone

        from apps.warehouse.models import Pallet

        Pallet.objects.create(pallet_number="REAL-1", barcode="9999999", product="Real", quantity=1,
                              location_id="C3", loaded_at=timezone.now())
        seed()
        self.assertEqual(list(Pallet.objects.values_list("pallet_number", flat=True)), ["REAL-1"])
