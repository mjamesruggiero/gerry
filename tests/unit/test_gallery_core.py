"""Tests for pure gallery helpers."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from gerry.core.gallery import expiry_from_now, make_slug, zip_filename


class TestMakeSlug:
    def test_is_url_safe(self):
        s = make_slug()
        assert all(c.isalnum() or c in "-_" for c in s)

    def test_is_unguessable_length(self):
        assert len(make_slug()) >= 10

    def test_is_unique_across_many_calls(self):
        assert len({make_slug() for _ in range(500)}) == 500

    def test_does_not_embed_anything_predictable(self):
        a, b = make_slug(), make_slug()
        assert a != b


class TestExpiry:
    def test_positive_days_gives_a_future_timestamp(self):
        now = datetime(2026, 1, 1, tzinfo=UTC)
        assert expiry_from_now(30, now=now) == now + timedelta(days=30)

    def test_zero_means_never_expires(self):
        assert expiry_from_now(0) is None

    def test_negative_means_never_expires(self):
        assert expiry_from_now(-5) is None


class TestZipFilename:
    def test_basic(self):
        assert zip_filename("Dunstan Headshots") == "dunstan-headshots.zip"

    def test_strips_punctuation(self):
        assert zip_filename("Les Misérables -- Act I!") == "les-miserables-act-i.zip"

    def test_empty_title_falls_back(self):
        assert zip_filename("!!!") == "gallery.zip"

    def test_truncates_long_titles(self):
        assert len(zip_filename("word " * 100)) <= 64

    def test_always_ends_in_zip(self):
        assert zip_filename("anything").endswith(".zip")
