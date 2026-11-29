from datetime import timedelta

from django.conf import settings
from django.test import TestCase, override_settings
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
    def test_login_sets_httponly_cookie_and_returns_user_without_token(self):
        res = self.login("admin1")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["user"]["username"], "admin1")
        self.assertEqual(body["user"]["role"], "admin")
        self.assertNotIn("password", body["user"])
        self.assertNotIn("token", body)  # never exposed to JavaScript

        cookie = res.cookies[settings.AUTH_COOKIE_NAME]
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["samesite"], "Lax")
        self.assertAlmostEqual(int(cookie["max-age"]), 7 * 24 * 3600, delta=5)
        # Stored hashed, never in plain text.
        self.assertFalse(AuthToken.objects.filter(key_hash=cookie.value).exists())
        # The client now carries the cookie: authenticated without any header.
        self.assertEqual(self.client.get("/api/auth/me").json()["username"], "admin1")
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

    def test_cannot_create_admin(self):
        res = self.api.post(
            "/api/users",
            {"username": "boss2", "fullName": "B", "role": "admin", "password": "a-long-password-1"},
            format="json",
        )
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["fieldErrors"]["role"], "Only Auditor or Technician can be assigned.")
        self.assertFalse(User.objects.filter(username="boss2").exists())

    def test_cannot_promote_to_admin(self):
        res = self.api.patch(f"/api/users/{self.tech.id}", {"role": "admin"}, format="json")
        self.assertEqual(res.status_code, 400)
        self.tech.refresh_from_db()
        self.assertEqual(self.tech.role, Role.TECHNICIAN)

    def test_cannot_change_another_admins_role(self):
        other = make_user("admin2", Role.ADMIN)
        res = self.api.patch(f"/api/users/{other.id}", {"role": "auditor"}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("provisioned at setup", res.json()["detail"])
        other.refresh_from_db()
        self.assertEqual(other.role, Role.ADMIN)
        self.assertEqual(self.last_activity().action, "user_update_failed")

    def test_admin_name_can_still_be_edited(self):
        other = make_user("admin2", Role.ADMIN)
        res = self.api.patch(f"/api/users/{other.id}", {"fullName": "Second Admin"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["role"], "admin")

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


class CookieSessionTests(Base):
    UI = "http://127.0.0.1:5173"

    def cookie_client(self, user=None):
        """A browser-like client holding only the session cookie."""
        c = APIClient()
        if user is not None:
            _, raw = AuthToken.issue(user)
            c.cookies[settings.AUTH_COOKIE_NAME] = raw
        return c

    def test_token_lifetime_comes_from_settings(self):
        token, _ = AuthToken.issue(self.admin)
        days = (token.expires_at - token.created_at).total_seconds() / 86400
        self.assertAlmostEqual(days, settings.AUTH_TOKEN_TTL_DAYS, places=2)

    @override_settings(AUTH_TOKEN_TTL_DAYS=2)
    def test_ttl_is_configurable(self):
        res = self.login("admin1")
        self.assertAlmostEqual(int(res.cookies[settings.AUTH_COOKIE_NAME]["max-age"]), 2 * 24 * 3600, delta=5)

    def test_cookie_authenticates_reads_without_origin(self):
        self.assertEqual(self.cookie_client(self.admin).get("/api/users").status_code, 200)

    def test_cookie_write_requires_trusted_origin(self):
        c = self.cookie_client(self.admin)
        body = {"username": "x.user", "fullName": "X", "role": "auditor", "password": "a-long-password-1"}
        # No Origin/Referer: rejected (could be a forged cross-site form post).
        self.assertEqual(c.post("/api/users", body, format="json").status_code, 403)
        # Foreign site: rejected.
        res = c.post("/api/users", body, format="json", HTTP_ORIGIN="https://evil.example")
        self.assertEqual(res.status_code, 403)
        self.assertFalse(User.objects.filter(username="x.user").exists())
        # Our UI: accepted.
        self.assertEqual(c.post("/api/users", body, format="json", HTTP_ORIGIN=self.UI).status_code, 201)

    def test_bearer_header_needs_no_origin(self):
        # Not ambient (the caller must attach it explicitly), so not CSRF-able.
        res = self.as_user(self.admin).post(
            "/api/users",
            {"username": "y.user", "fullName": "Y", "role": "auditor", "password": "a-long-password-1"},
            format="json",
        )
        self.assertEqual(res.status_code, 201)

    def test_login_from_untrusted_origin_is_rejected(self):
        res = self.client.post("/api/auth/login", {"username": "admin1", "password": PASSWORD},
                               format="json", HTTP_ORIGIN="https://evil.example")
        self.assertEqual(res.status_code, 403)
        self.assertNotIn(settings.AUTH_COOKIE_NAME, res.cookies)

    def test_logout_clears_cookie_and_revokes_session(self):
        self.login("admin1")
        res = self.client.post("/api/auth/logout", HTTP_ORIGIN=self.UI)
        self.assertEqual(res.status_code, 204)
        self.assertEqual(res.cookies[settings.AUTH_COOKIE_NAME].value, "")
        self.assertEqual(AuthToken.objects.filter(user=self.admin).count(), 0)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
