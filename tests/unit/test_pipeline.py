"""Tests for the shoot-processing pipeline (model stubbed, no network)."""

from __future__ import annotations

import io

import pytest
from PIL import Image

from gerry.models.base import FrameScore, ScoringError, Usage
from gerry.worker.pipeline import process_shoot


def jpeg(
    colour: tuple[int, int, int] = (120, 90, 60), size: int = 128, noise: bool = True
) -> bytes:
    """A real JPEG; `noise` makes it sharp enough to pass the blur check."""
    img = Image.new("RGB", (size, size), colour)
    if noise:
        px = img.load()
        for x in range(0, size, 2):
            for y in range(0, size, 2):
                px[x, y] = (255, 255, 255)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=95)
    return buf.getvalue()


class FakeScorer:
    """Returns a fixed quality score; records what it was asked to score."""

    def __init__(self, quality: float = 90.0, fail: bool = False):
        self.quality = quality
        self.fail = fail
        self.seen: list[int] = []

    model_name = "fake"
    prompt_version = "cull_v4"

    def score(self, image_bytes: bytes, media_type: str = "image/jpeg") -> FrameScore:
        self.seen.append(len(image_bytes))
        if self.fail:
            raise ScoringError("simulated failure")
        return FrameScore(
            verdict="keep",
            reason="fake",
            quality=self.quality,
            usage=Usage(input_tokens=2000, output_tokens=100, cost_usd=0.0075, latency_ms=3000),
        )


class TestThresholdApplication:
    def test_score_above_threshold_is_kept(self):
        out = process_shoot({"a.jpg": jpeg()}, FakeScorer(quality=90), keep_threshold=83)
        assert out[0].verdict == "keep"
        assert out[0].quality == 90

    def test_score_below_threshold_is_rejected(self):
        out = process_shoot({"a.jpg": jpeg()}, FakeScorer(quality=50), keep_threshold=83)
        assert out[0].verdict == "reject"

    def test_boundary_is_inclusive(self):
        out = process_shoot({"a.jpg": jpeg()}, FakeScorer(quality=83), keep_threshold=83)
        assert out[0].verdict == "keep"

    def test_our_threshold_overrides_the_model_verdict(self):
        # FakeScorer always says "keep"; a low score must still reject (ADR 0003)
        out = process_shoot({"a.jpg": jpeg()}, FakeScorer(quality=10), keep_threshold=83)
        assert out[0].verdict == "reject"


class TestPrefilterSavesMoney:
    def test_blown_out_blank_frame_is_auto_rejected_without_scoring(self):
        # auto_reject needs BOTH failures: flat AND badly exposed. A pure white
        # frame is both. (A flat mid-grey frame is only blurry, and a blurry
        # well-exposed frame may be deliberate motion blur -- so it still gets
        # scored.)
        scorer = FakeScorer()
        out = process_shoot({"white.jpg": jpeg(colour=(255, 255, 255), noise=False)}, scorer)
        assert out[0].auto_rejected
        assert out[0].verdict == "reject"
        assert scorer.seen == []  # the model was never called -> no cost
        assert out[0].cost_usd == 0.0

    def test_flat_but_well_exposed_frame_still_gets_scored(self):
        # Deliberate motion blur must not be auto-rejected on sharpness alone.
        scorer = FakeScorer()
        out = process_shoot({"flat.jpg": jpeg(noise=False)}, scorer)
        assert not out[0].auto_rejected
        assert len(scorer.seen) == 1

    def test_good_frames_do_reach_the_model(self):
        scorer = FakeScorer()
        process_shoot({"a.jpg": jpeg()}, scorer, blur_threshold=0.0)
        assert len(scorer.seen) == 1


class TestFailureHandling:
    def test_scoring_failure_becomes_unscored_not_a_verdict(self):
        out = process_shoot({"a.jpg": jpeg()}, FakeScorer(fail=True), blur_threshold=0.0)
        assert out[0].verdict == "unscored"
        assert "scoring failed" in out[0].reason

    def test_undecodable_file_is_handled(self):
        out = process_shoot({"bad.jpg": b"\xff\xd8not really a jpeg"}, FakeScorer())
        assert out[0].verdict == "reject"
        assert "undecodable" in out[0].reason

    def test_one_bad_frame_does_not_abort_the_shoot(self):
        out = process_shoot(
            {"bad.jpg": b"\xff\xd8junk", "good.jpg": jpeg()},
            FakeScorer(),
            blur_threshold=0.0,
        )
        assert len(out) == 2
        assert {r.verdict for r in out} == {"reject", "keep"}


class TestGroupingAndAccounting:
    def test_identical_frames_share_a_duplicate_group(self):
        data = jpeg()
        out = process_shoot({"a.jpg": data, "b.jpg": data}, FakeScorer(), blur_threshold=0.0)
        groups = {r.duplicate_group for r in out}
        assert groups != {None}
        assert len({r.duplicate_group for r in out}) == 1

    def test_grouping_does_not_change_verdicts(self):
        # ADR 0002: grouping is presentation metadata, not a verdict
        data = jpeg()
        out = process_shoot(
            {"a.jpg": data, "b.jpg": data},
            FakeScorer(quality=90),
            blur_threshold=0.0,
            keep_threshold=83,
        )
        assert all(r.verdict == "keep" for r in out)

    def test_cost_is_recorded_per_frame(self):
        out = process_shoot(
            {"a.jpg": jpeg(), "b.jpg": jpeg((10, 20, 30))}, FakeScorer(), blur_threshold=0.0
        )
        assert sum(r.cost_usd for r in out) == pytest.approx(0.015)

    def test_results_are_sorted_and_complete(self):
        out = process_shoot(
            {"c.jpg": jpeg(), "a.jpg": jpeg(), "b.jpg": jpeg()}, FakeScorer(), blur_threshold=0.0
        )
        assert [r.filename for r in out] == ["a.jpg", "b.jpg", "c.jpg"]

    def test_empty_shoot(self):
        assert process_shoot({}, FakeScorer()) == []


class TestIncrementalPersistence:
    """A job interrupted near the end must not lose everything it scored."""

    def test_on_result_fires_for_every_frame(self):
        seen = []
        process_shoot(
            {"a.jpg": jpeg(), "b.jpg": jpeg((10, 20, 30)), "c.jpg": jpeg((40, 50, 60))},
            FakeScorer(),
            blur_threshold=0.0,
            on_result=seen.append,
        )
        assert {r.filename for r in seen} == {"a.jpg", "b.jpg", "c.jpg"}

    def test_on_result_fires_for_auto_rejected_frames_too(self):
        seen = []
        process_shoot(
            {"white.jpg": jpeg(colour=(255, 255, 255), noise=False)},
            FakeScorer(),
            on_result=seen.append,
        )
        assert len(seen) == 1
        assert seen[0].auto_rejected

    def test_on_result_fires_for_failures(self):
        seen = []
        process_shoot(
            {"a.jpg": jpeg()}, FakeScorer(fail=True), blur_threshold=0.0, on_result=seen.append
        )
        assert seen[0].verdict == "unscored"

    def test_a_failing_callback_does_not_kill_the_job(self):
        # A database blip must not abort scoring that's already paid for.
        def boom(_r):
            raise RuntimeError("db down")

        out = process_shoot(
            {"a.jpg": jpeg(), "b.jpg": jpeg((9, 9, 9))},
            FakeScorer(),
            blur_threshold=0.0,
            on_result=boom,
        )
        assert len(out) == 2

    def test_results_carry_scores_when_callback_used(self):
        seen = []
        process_shoot(
            {"a.jpg": jpeg()},
            FakeScorer(quality=91),
            blur_threshold=0.0,
            keep_threshold=83,
            on_result=seen.append,
        )
        assert seen[0].quality == 91
        assert seen[0].verdict == "keep"


class TestConcurrency:
    def test_all_frames_are_scored_concurrently(self):
        frames = {f"f{i}.jpg": jpeg((i * 7 % 255, 80, 90)) for i in range(12)}
        scorer = FakeScorer()
        out = process_shoot(frames, scorer, blur_threshold=0.0, concurrency=4)
        assert len(out) == 12
        assert len(scorer.seen) == 12

    def test_concurrency_of_one_still_works(self):
        out = process_shoot({"a.jpg": jpeg()}, FakeScorer(), blur_threshold=0.0, concurrency=1)
        assert len(out) == 1

    def test_output_order_is_stable_regardless_of_completion_order(self):
        frames = {f"f{i:02d}.jpg": jpeg((i * 11 % 255, 60, 70)) for i in range(8)}
        a = [
            r.filename
            for r in process_shoot(frames, FakeScorer(), blur_threshold=0.0, concurrency=5)
        ]
        assert a == sorted(frames)


class TestProviderErrors:
    """A provider outage must degrade gracefully, not kill the shoot.

    A retired model (404 from the API) once took down an entire 151-frame
    job because only ScoringError was caught.
    """

    class ExplodingScorer:
        model_name = "gone"
        prompt_version = "cull_v4"

        def __init__(self, exc: Exception):
            self.exc = exc

        def score(self, image_bytes: bytes, media_type: str = "image/jpeg"):
            raise self.exc

    def test_provider_404_becomes_unscored(self):
        scorer = self.ExplodingScorer(RuntimeError("model was not found"))
        out = process_shoot({"a.jpg": jpeg()}, scorer, blur_threshold=0.0)
        assert out[0].verdict == "unscored"
        assert "provider error" in out[0].reason

    def test_shoot_completes_despite_total_provider_failure(self):
        scorer = self.ExplodingScorer(RuntimeError("503"))
        frames = {f"f{i}.jpg": jpeg((i * 9 % 255, 70, 80)) for i in range(6)}
        out = process_shoot(frames, scorer, blur_threshold=0.0)
        assert len(out) == 6
        assert all(r.verdict == "unscored" for r in out)

    def test_results_still_persisted_on_provider_failure(self):
        seen = []
        scorer = self.ExplodingScorer(RuntimeError("boom"))
        process_shoot({"a.jpg": jpeg()}, scorer, blur_threshold=0.0, on_result=seen.append)
        assert len(seen) == 1

    def test_no_cost_recorded_for_a_failed_call(self):
        scorer = self.ExplodingScorer(RuntimeError("boom"))
        out = process_shoot({"a.jpg": jpeg()}, scorer, blur_threshold=0.0)
        assert out[0].cost_usd == 0.0
