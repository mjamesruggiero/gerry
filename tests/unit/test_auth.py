"""Tests for access control.

Galleries are public by unguessable link; everything else is private.
Getting this boundary wrong means a client sees other clients' work.
"""

from __future__ import annotations

from gerry.app.auth import (
    check_password,
    cloudflare_user,
    cookie_valid,
    is_public,
    make_serializer,
)

SECRET = "test-secret-key"


class TestPublicPaths:
    def test_galleries_are_public(self):
        assert is_public("/g/abc123")
        assert is_public("/g/abc123/download")

    def test_healthz_is_public(self):
        assert is_public("/healthz")

    def test_login_is_public(self):
        assert is_public("/login")

    def test_admin_routes_are_private(self):
        for path in ("/shoots", "/costs", "/shoots/abc", "/frames/x/override"):
            assert not is_public(path), path

    def test_root_is_private(self):
        # / redirects to /shoots, so it must not be public
        assert not is_public("/")

    def test_a_path_merely_starting_with_g_is_not_public(self):
        # "/galleries" must not be mistaken for the "/g/" prefix
        assert not is_public("/galleries")
        assert not is_public("/gerry-admin")


class TestCloudflareHeader:
    def test_reads_the_access_header(self):
        headers = {"Cf-Access-Authenticated-User-Email": "me@example.com"}
        assert cloudflare_user(headers) == "me@example.com"

    def test_is_case_insensitive(self):
        headers = {"cf-access-authenticated-user-email": "me@example.com"}
        assert cloudflare_user(headers) == "me@example.com"

    def test_absent_header_returns_none(self):
        assert cloudflare_user({}) is None

    def test_empty_header_returns_none(self):
        assert cloudflare_user({"Cf-Access-Authenticated-User-Email": ""}) is None


class TestPassword:
    def test_correct_password(self):
        assert check_password("hunter2", "hunter2")

    def test_wrong_password(self):
        assert not check_password("wrong", "hunter2")

    def test_empty_expected_never_matches(self):
        # An unset ADMIN_PASSWORD must not mean "any password works".
        assert not check_password("", "")
        assert not check_password("anything", "")

    def test_is_not_a_prefix_match(self):
        assert not check_password("hunter", "hunter2")
        assert not check_password("hunter22", "hunter2")


class TestSessionCookie:
    def test_valid_cookie_is_accepted(self):
        raw = make_serializer(SECRET).dumps({"ok": True})
        assert cookie_valid(raw, SECRET)

    def test_missing_cookie_is_rejected(self):
        assert not cookie_valid(None, SECRET)

    def test_garbage_cookie_is_rejected(self):
        assert not cookie_valid("not-a-real-cookie", SECRET)

    def test_cookie_signed_with_another_secret_is_rejected(self):
        raw = make_serializer("different-secret").dumps({"ok": True})
        assert not cookie_valid(raw, SECRET)

    def test_tampered_payload_is_rejected(self):
        raw = make_serializer(SECRET).dumps({"ok": False})
        assert not cookie_valid(raw, SECRET)
