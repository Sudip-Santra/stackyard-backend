"""
Prepare demo data on a fresh or existing database — safe to run repeatedly.

    python manage.py seed_demo

Demo accounts (brief §7 "Demo accounts and local credentials"):

    role        username (default)   reads
    admin       demo_admin           EVAL_ADMIN_USERNAME / EVAL_ADMIN_PASSWORD
    auditor     demo_auditor         EVAL_AUDITOR_USERNAME / EVAL_AUDITOR_PASSWORD
    technician  demo_technician      EVAL_TECHNICIAN_USERNAME / EVAL_TECHNICIAN_PASSWORD

Rules:
  * Each demo account is created if missing, otherwise updated in place
    (role, active flag, and password when its variable is set). Never duplicated.
  * Accounts that are not demo accounts are never modified or deleted.
  * Passwords are never printed or written to the activity log.
  * A missing password is an error only when the account doesn't exist yet
    (there would be no way to sign in); otherwise the current password is kept.

Demo stock (pallets, movements, matching activity entries) is created only when
the warehouse has never held a pallet, so re-running never duplicates stock and
never overwrites real operations. The floor (25 locations) and shuttle SH-01 come
from migrations.
"""

import os
from dataclasses import dataclass
from datetime import timedelta

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.activity.services import record_activity
from apps.core.permissions import Role
from apps.shuttle.models import Shuttle
from apps.warehouse.models import Movement, Pallet

from ._demo_stock import DEPARTED, IN_STOCK


@dataclass(frozen=True)
class DemoAccount:
    role: str
    env_prefix: str
    default_username: str
    full_name: str

    @property
    def username(self) -> str:
        return (os.environ.get(f"{self.env_prefix}_USERNAME") or self.default_username).strip().lower()

    @property
    def password(self) -> str | None:
        return os.environ.get(f"{self.env_prefix}_PASSWORD") or None


DEMO_ACCOUNTS = (
    DemoAccount(Role.ADMIN, "EVAL_ADMIN", "demo_admin", "Demo Admin"),
    DemoAccount(Role.AUDITOR, "EVAL_AUDITOR", "demo_auditor", "Demo Auditor"),
    DemoAccount(Role.TECHNICIAN, "EVAL_TECHNICIAN", "demo_technician", "Demo Technician"),
)


class Command(BaseCommand):
    help = "Create or update demo accounts (and demo data) idempotently. Reads EVAL_* env vars."

    def handle(self, *args, **options):
        self._validate_env()
        with transaction.atomic():
            users = {account.role: self._upsert_account(account) for account in DEMO_ACCOUNTS}
            self._seed_stock(users)
        self.stdout.write(self.style.SUCCESS("Demo data ready."))

    # ------------------------------------------------------------------

    def _validate_env(self) -> None:
        usernames = [a.username for a in DEMO_ACCOUNTS]
        if len(set(usernames)) != len(usernames):
            raise CommandError("EVAL_*_USERNAME values must be different for each role.")

        problems = []
        for account in DEMO_ACCOUNTS:
            exists = User.objects.filter(username=account.username).exists()
            if account.password is None:
                if not exists:
                    problems.append(f"{account.env_prefix}_PASSWORD is not set (needed to create {account.username}).")
                continue
            try:
                validate_password(account.password)
            except ValidationError as exc:
                problems.append(f"{account.env_prefix}_PASSWORD: {' '.join(exc.messages)}")
        if problems:
            raise CommandError("Cannot seed demo accounts:\n  - " + "\n  - ".join(problems))

    def _upsert_account(self, account: DemoAccount) -> None:
        user = User.objects.filter(username=account.username).first()
        created = user is None
        if created:
            user = User(username=account.username, full_name=account.full_name)

        changes = []
        if user.role != account.role:
            changes.append({"field": "Role", "from": user.role_label if not created else None, "to": Role.LABELS[account.role]})
            user.role = account.role
        if not user.is_active:
            changes.append({"field": "Status", "from": "Access removed", "to": "Active"})
            user.is_active = True
        if not user.full_name:
            user.full_name = account.full_name
        password_set = account.password is not None and (created or not user.check_password(account.password))
        if password_set:
            user.set_password(account.password)
        user.save()

        if created:
            record_activity(
                module="users",
                action="user_created",
                summary=f"{user.full_name} added as {user.role_label} (demo setup)",
                target=("user", user.username, user.full_name),
                changes=[
                    {"field": "Username", "from": None, "to": user.username},
                    {"field": "Role", "from": None, "to": user.role_label},
                    {"field": "Password", "from": None, "to": "Set (hidden)"},
                ],
                metadata={"Source": "seed_demo"},
            )
            state = "created"
        elif changes or password_set:
            if password_set:
                changes.append({"field": "Password", "from": "(hidden)", "to": "(hidden, changed)"})
            record_activity(
                module="users",
                action="user_updated",
                summary=f"{user.full_name} updated (demo setup)",
                target=("user", user.username, user.full_name),
                changes=changes,
                metadata={"Source": "seed_demo"},
            )
            state = "updated"
        else:
            state = "unchanged"
        self.stdout.write(f"  {account.role:<10} {user.username:<20} {state}")
        return user

    # ------------------------------------------------------------------

    def _seed_stock(self, users: dict[str, User]) -> None:
        if Pallet.objects.exists():
            self.stdout.write("  stock      existing data kept (demo stock not re-seeded)")
            return

        now = timezone.now()
        ago = lambda hours: now - timedelta(hours=hours)  # noqa: E731
        shuttle = Shuttle.primary()
        events = []  # (time, kind, pallet, location, actor)

        for number, barcode, product, qty, loc, loaded_h, loader in IN_STOCK:
            pallet = Pallet.objects.create(
                pallet_number=number, barcode=barcode, product=product, quantity=qty,
                location_id=loc, loaded_at=ago(loaded_h), loaded_by=users[loader],
            )
            events.append((ago(loaded_h), "load", pallet, loc, users[loader]))

        for number, barcode, product, qty, loc, loaded_h, loader, unloaded_h in DEPARTED:
            pallet = Pallet.objects.create(
                pallet_number=number, barcode=barcode, product=product, quantity=qty,
                status=Pallet.Status.UNLOADED, location=None,
                loaded_at=ago(loaded_h), loaded_by=users[loader],
                unloaded_at=ago(unloaded_h), unloaded_by=users[loader],
            )
            events.append((ago(loaded_h), "load", pallet, loc, users[loader]))
            events.append((ago(unloaded_h), "unload", pallet, loc, users[loader]))

        for at, kind, pallet, loc, actor in sorted(events, key=lambda e: e[0]):
            Movement.objects.create(type=kind, pallet=pallet, location_id=loc, performed_by=actor, at=at)
            loading = kind == "load"
            record_activity(
                module="stock", action="pallet_loaded" if loading else "pallet_unloaded", actor=actor, at=at,
                summary=f"{pallet.pallet_number} loaded to {loc}" if loading
                else f"{pallet.pallet_number} unloaded from {loc} to A1",
                target=("pallet", pallet.pallet_number, pallet.product),
                changes=[{"field": f"Location {loc}", "from": "Free" if loading else pallet.pallet_number,
                          "to": pallet.pallet_number if loading else "Free"}],
                metadata={"Pallet number": pallet.pallet_number, "Barcode": pallet.barcode,
                          "Item": pallet.product, "Quantity": pallet.quantity, "Location": loc,
                          "Source": "seed_demo"},
            )
            record_activity(
                module="shuttle", action="shuttle_transfer", actor=actor, at=at,
                summary=f"{shuttle.code} moved {pallet.pallet_number}: "
                + (f"A1 → {loc}" if loading else f"{loc} → A1"),
                target=("pallet", pallet.pallet_number, pallet.product),
                metadata={"Shuttle": shuttle.code, "From": "A1" if loading else loc,
                          "To": loc if loading else "A1", "Reason": "Load" if loading else "Unload",
                          "Source": "seed_demo"},
            )
        self.stdout.write(f"  stock      {len(IN_STOCK)} pallets in stock, {len(events)} movements")
