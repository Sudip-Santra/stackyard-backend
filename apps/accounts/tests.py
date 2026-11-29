from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.activity.models import ActivityEntry
from apps.core.permissions import Role

from .models import AuthToken, User

PASSWORD = "correct-horse-battery"


def make_user(username, role, *, active=True, full_name=None):
    user = User(username=username, full_name=full_name or username.title(), role=role, is_active=active)
    user.set_password(PASSWORD)
    user.save()
    return user


class Base(TestCase):
    def setUp(self):
        self.admin = make_user("admin1", Role.ADMIN, full_name="Ada Admin")
        self.auditor = make_user("auditor1", Role.AUDITOR)
        self.tech = make_user("tech1", Role.TECHNICIAN)
        self.client = APIClient()

    def login(self, username, password=PASSWORD):
        return self.client.post("/api/auth/login", {"username": username, "password": password}, format="json")

    def as_user(self, user) -> APIClient:
        _, raw = AuthToken.issue(user)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {raw}")
        return client

    def last_activity(self) -> ActivityEntry:
        return ActivityEntry.objects.order_by("-id").first()


class LoginTests(Base):
    def test_login_success_returns_token_and_user(self):
        res = self.login("admin1")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["user"]["username"], "admin1")
        self.assertEqual(body["user"]["role"], "admin")
        self.assertNotIn("password", body["user"])
        # Token works and is stored hashed, never in plain text.
        self.assertFalse(AuthToken.objects.filter(key_hash=body["token"]).exists())
        me = APIClient()
        me.credentials(HTTP_AUTHORIZATION=f"Bearer {body['token']}")
        self.assertEqual(me.get("/api/auth/me").json()["username"], "admin1")
        entry = self.last_activity()
        self.assertEqual((entry.action, entry.outcome, entry.actor_id), ("login", "success", self.admin.id))
        self.assertTrue(entry.session_ref.startswith("ses_"))

    def test_username_is_case_insensitive(self):
        self.assertEqual(self.login("  ADMIN1 ").status_code, 200)

    def test_wrong_password_is_rejected_and_logged(self):
        res = self.login("admin1", "nope-nope-nope")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json(), {"detail": "Incorrect username or password.", "fieldErrors": {}})
        entry = self.last_activity()
        self.assertEqual((entry.action, entry.outcome), ("login_failed", "failure"))
        self.assertEqual(entry.metadata["Reason"], "Wrong password")

    def test_unknown_user_gets_same_message(self):
        res = self.login("ghost")
        self.assertEqual(res.json()["detail"], "Incorrect username or password.")
        entry = self.last_activity()
        self.assertIsNone(entry.actor)
        self.assertEqual(entry.attempted_username, "ghost")

    def test_removed_user_cannot_sign_in(self):
        make_user("gone", Role.AUDITOR, active=False)
        res = self.login("gone")
        self.assertEqual(res.status_code, 403)
        self.assertEqual(res.json()["detail"], "Access for this account has been removed.")

    def test_missing_fields_return_field_errors(self):
        res = self.client.post("/api/auth/login", {}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(set(res.json()["fieldErrors"]), {"username", "password"})


class TokenTests(Base):
    def test_no_token_is_401(self):
        res = self.client.get("/api/auth/me")
        self.assertEqual(res.status_code, 401)
        self.assertIn("detail", res.json())

    def test_garbage_token_is_401(self):
        self.client.credentials(HTTP_AUTHORIZATION="Bearer not-a-real-token")
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

    def test_expired_token_is_401(self):
        token, raw = AuthToken.issue(self.admin)
        AuthToken.objects.filter(pk=token.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {raw}")
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

    def test_logout_revokes_token(self):
        client = self.as_user(self.tech)
        self.assertEqual(client.post("/api/auth/logout").status_code, 204)
        self.assertEqual(client.get("/api/auth/me").status_code, 401)
        self.assertEqual(self.last_activity().action, "logout")

    def test_request_id_header_is_returned_and_logged(self):
        res = self.login("admin1")
        self.assertTrue(res["X-Request-ID"].startswith("req_"))
        self.assertEqual(self.last_activity().request_id, res["X-Request-ID"])


class RoleAccessTests(Base):
    """User administration is admin-only; auditors and technicians get 403."""

    def test_every_role_can_read_me(self):
        for user in (self.admin, self.auditor, self.tech):
            self.assertEqual(self.as_user(user).get("/api/auth/me").status_code, 200)

    def test_only_admin_can_list_users(self):
        self.assertEqual(self.as_user(self.admin).get("/api/users").status_code, 200)
        for user in (self.auditor, self.tech):
            res = self.as_user(user).get("/api/users")
            self.assertEqual(res.status_code, 403, user.role)

    def test_non_admin_cannot_create_user_and_denial_is_logged(self):
        res = self.as_user(self.tech).post(
            "/api/users",
            {"username": "sneaky", "fullName": "S", "role": "admin", "password": "a-long-password-1"},
            format="json",
        )
        self.assertEqual(res.status_code, 403)
        self.assertFalse(User.objects.filter(username="sneaky").exists())
        entry = self.last_activity()
        self.assertEqual((entry.action, entry.actor_id), ("permission_denied", self.tech.id))
        self.assertIn("manage users", entry.summary)


class UserAdminTests(Base):
    def setUp(self):
        super().setUp()
        self.api = self.as_user(self.admin)

    def test_create_user(self):
        res = self.api.post(
            "/api/users",
            {"username": "New.User", "fullName": " New User ", "role": "auditor", "password": "a-long-password-1"},
            format="json",
        )
        self.assertEqual(res.status_code, 201, res.content)
        body = res.json()
        self.assertEqual((body["username"], body["fullName"], body["role"]), ("new.user", "New User", "auditor"))
        self.assertEqual(self.login("new.user", "a-long-password-1").status_code, 200)

    def test_duplicate_username_is_409(self):
        res = self.api.post(
            "/api/users",
            {"username": "tech1", "fullName": "X", "role": "technician", "password": "a-long-password-1"},
            format="json",
        )
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json()["fieldErrors"], {"username": "Username is already taken"})
        self.assertEqual(self.last_activity().action, "user_create_failed")

    def test_password_policy(self):
        for bad, msg in (("short", "At least 12 characters."), ("has a space in it", "No spaces allowed.")):
            res = self.api.post(
                "/api/users",
                {"username": "pw.test", "fullName": "P", "role": "technician", "password": bad},
                format="json",
            )
            self.assertEqual(res.status_code, 400)
            self.assertEqual(res.json()["fieldErrors"]["password"], msg)

    def test_invalid_username_and_role(self):
        res = self.api.post(
            "/api/users",
            {"username": "a b", "fullName": "", "role": "superuser", "password": "a-long-password-1"},
            format="json",
        )
        self.assertEqual(res.status_code, 400)
        self.assertEqual(set(res.json()["fieldErrors"]), {"username", "fullName", "role"})

    def test_update_name_and_role_records_changes(self):
        res = self.api.patch(f"/api/users/{self.tech.id}", {"fullName": "Tech Two", "role": "auditor"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["role"], "auditor")
        entry = self.last_activity()
        self.assertEqual(entry.action, "user_updated")
        self.assertEqual({c["field"] for c in entry.changes}, {"Full name", "Role"})

    def test_admin_cannot_change_own_role(self):
        res = self.api.patch(f"/api/users/{self.admin.id}", {"role": "auditor"}, format="json")
        self.assertEqual(res.status_code, 400)
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.role, Role.ADMIN)

    def test_last_active_admin_cannot_be_demoted_by_another_admin(self):
        other = make_user("admin2", Role.ADMIN)
        self.as_user(other).post(f"/api/users/{self.admin.id}/access", {"isActive": False}, format="json")
        # admin2 is now the only active admin; admin1 can't sign in to demote them,
        # and admin2 can't demote themselves.
        res = self.as_user(other).patch(f"/api/users/{other.id}", {"role": "auditor"}, format="json")
        self.assertEqual(res.status_code, 400)

    def test_remove_access_revokes_sessions(self):
        tech_client = self.as_user(self.tech)
        res = self.api.post(f"/api/users/{self.tech.id}/access", {"isActive": False}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.json()["isActive"])
        self.assertEqual(tech_client.get("/api/auth/me").status_code, 401)
        self.assertEqual(self.login("tech1").status_code, 403)
        # Restore.
        self.api.post(f"/api/users/{self.tech.id}/access", {"isActive": True}, format="json")
        self.assertEqual(self.login("tech1").status_code, 200)

    def test_cannot_remove_own_access(self):
        res = self.api.post(f"/api/users/{self.admin.id}/access", {"isActive": False}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(self.last_activity().outcome, "failure")

    def test_reset_password_signs_user_out(self):
        tech_client = self.as_user(self.tech)
        res = self.api.post(f"/api/users/{self.tech.id}/password", {"password": "brand-new-password"}, format="json")
        self.assertEqual(res.status_code, 204)
        self.assertEqual(tech_client.get("/api/auth/me").status_code, 401)
        self.assertEqual(self.login("tech1", "brand-new-password").status_code, 200)
        self.assertEqual(self.login("tech1").status_code, 400)

    def test_reset_own_password_keeps_current_session(self):
        res = self.api.post(f"/api/users/{self.admin.id}/password", {"password": "brand-new-password"}, format="json")
        self.assertEqual(res.status_code, 204)
        self.assertEqual(self.api.get("/api/auth/me").status_code, 200)

    def test_unknown_user_is_404(self):
        self.assertEqual(self.api.get("/api/users/99999").status_code, 404)
