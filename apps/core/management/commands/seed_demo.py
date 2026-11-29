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

Warehouse, shuttle and occupancy-history seeding is added here as those apps land.
"""

import os
from dataclasses import dataclass

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import User
from apps.activity.services import record_activity
from apps.core.permissions import Role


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
            for account in DEMO_ACCOUNTS:
                self._upsert_account(account)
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
