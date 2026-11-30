"""Tests for the pure parts of the shoot conversion tool."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

from shoot_to_jpeg import human_size, output_dir, select_frames


def raws(n: int) -> list[Path]:
    return [Path(f"DSC{i:05d}.ARW") for i in range(n)]


class TestSelectFrames:
    def test_limit_zero_returns_everything(self):
        # 0 means "all" -- the default for a real shoot, so bursts survive
        files = raws(500)
        assert select_frames(files, 0) == files

    def test_negative_limit_also_returns_everything(self):
        assert len(select_frames(raws(10), -5)) == 10

    def test_fewer_files_than_limit(self):
        assert len(select_frames(raws(5), 100)) == 5

    def test_respects_the_limit(self):
        assert len(select_frames(raws(400), 50)) == 50

    def test_spreads_across_the_shoot(self):
        picked = select_frames(raws(100), 10)
        assert picked[0] == Path("DSC00000.ARW")
        assert picked[-1].stem > "DSC00080"

    def test_is_deterministic(self):
        files = raws(200)
        assert select_frames(files, 25) == select_frames(files, 25)

    def test_no_duplicates(self):
        picked = select_frames(raws(200), 60)
        assert len(set(picked)) == len(picked)

    def test_empty_input(self):
        assert select_frames([], 10) == []


class TestOutputDir:
    def test_explicit_path_wins(self):
        out = output_dir(Path("/x/shoot"), Path("/root"), Path("/tmp/mine"))
        assert out == Path("/tmp/mine")

    def test_dated_and_named_by_default(self):
        out = output_dir(Path("/x/2026_11_07_play"), Path("/root"), None)
        assert out.parent == Path("/root")
        assert f"{date.today():%Y_%m_%d}" in out.name
        assert "2026_11_07_play" in out.name

    def test_name_signals_it_is_disposable(self):
        out = output_dir(Path("/x/shoot"), Path("/root"), None)
        assert "gerry_test" in out.name


class TestHumanSize:
    def test_bytes(self):
        assert human_size(500).endswith("B")

    def test_megabytes(self):
        assert "MB" in human_size(5 * 1024 * 1024)

    def test_gigabytes(self):
        assert "GB" in human_size(3 * 1024**3)
