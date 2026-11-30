#!/usr/bin/env python3
"""Convert a RAW shoot to web-sized JPEGs for testing Gerry.

Gerry only ingests JPEG in v1, but shoots live on disk as ARW/NEF/RAF.
macOS `sips` converts them natively, so no Adobe round-trip is needed.

Output lands in a dated folder under ~/Desktop/debris by default, so it's
easy to find and easy to bin afterwards.

    # convert a whole shoot
    python tools/shoot_to_jpeg.py /Volumes/scrappy/photos/2026/2026_11_07_you_cant_take_it_with_you

    # cap the count and watch the estimated model spend
    python tools/shoot_to_jpeg.py <shoot> --limit 200

    # see what it would do, convert nothing
    python tools/shoot_to_jpeg.py <shoot> --dry-run

Resumable: files already converted are skipped, so re-running is cheap.
"""

from __future__ import annotations

import argparse
import logging
import subprocess
import sys
from datetime import date
from pathlib import Path

logger = logging.getLogger("shoot_to_jpeg")

RAW_SUFFIXES = {".arw", ".nef", ".raf", ".cr2", ".cr3", ".dng", ".orf", ".rw2"}

# Measured against the live API: ~$0.0083 per 2048px frame at Sonnet rates.
COST_PER_FRAME_USD = 0.0083

DEFAULT_OUT_ROOT = Path.home() / "Desktop" / "debris"


def find_raw_files(shoot: Path) -> list[Path]:
    """Every RAW frame under `shoot`, sorted for determinism. Pure-ish (reads dir)."""
    return sorted(p for p in shoot.rglob("*") if p.is_file() and p.suffix.lower() in RAW_SUFFIXES)


def select_frames(files: list[Path], limit: int) -> list[Path]:
    """Take up to `limit` frames, evenly spaced across the shoot. Pure.

    NOTE: even spacing deliberately spreads coverage, but it also means
    consecutive burst frames are rarely both included. That mattered when
    building the eval golden set (see ADR 0002) -- for a *real* shoot test
    you usually want `--limit 0` (everything) so bursts are represented.
    """
    if limit <= 0 or not files:
        return list(files)
    if len(files) <= limit:
        return list(files)
    step = len(files) / limit
    return [files[int(i * step)] for i in range(limit)]


def output_dir(shoot: Path, out_root: Path, explicit: Path | None) -> Path:
    """Dated, named folder so it's findable and obviously disposable."""
    if explicit is not None:
        return explicit
    return out_root / f"{date.today():%Y_%m_%d}_gerry_test_{shoot.name}"


def convert(src: Path, dest: Path, max_px: int) -> bool:
    """RAW -> JPEG via macOS sips. Returns True on success."""
    result = subprocess.run(
        ["sips", "-s", "format", "jpeg", "-Z", str(max_px), str(src), "--out", str(dest)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        logger.warning("failed %s: %s", src.name, result.stderr.strip()[:140])
        return False
    return True


def human_size(total_bytes: int) -> str:
    size = float(total_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:,.1f} {unit}"
        size /= 1024
    return f"{size:,.1f} GB"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("shoot", type=Path, help="Shoot directory containing RAW files")
    ap.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output directory (default: ~/Desktop/debris/<date>_gerry_test_<shoot>)",
    )
    ap.add_argument(
        "--out-root", type=Path, default=DEFAULT_OUT_ROOT, help="Where the dated folder is created"
    )
    ap.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Max frames; 0 = all (recommended, keeps bursts intact)",
    )
    ap.add_argument(
        "--max-px",
        type=int,
        default=2048,
        help="Longest edge of the JPEG. Image size drives model cost.",
    )
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(message)s",
    )

    if sys.platform != "darwin":
        logger.error("requires macOS (uses sips)")
        return 2
    if not args.shoot.is_dir():
        logger.error("no such directory: %s", args.shoot)
        return 2

    raws = find_raw_files(args.shoot)
    if not raws:
        logger.error("no RAW files found under %s", args.shoot)
        return 1

    picked = select_frames(raws, args.limit)
    dest_dir = output_dir(args.shoot, args.out_root, args.out)

    logger.info("shoot      : %s", args.shoot)
    logger.info("raw frames : %d found, %d selected", len(raws), len(picked))
    logger.info("output     : %s", dest_dir)
    logger.info("est. model spend if all are scored: $%.2f", len(picked) * COST_PER_FRAME_USD)

    if args.dry_run:
        logger.info("dry run -- nothing written")
        return 0

    dest_dir.mkdir(parents=True, exist_ok=True)
    ok = failed = skipped = 0
    for i, src in enumerate(picked, start=1):
        dest = dest_dir / f"{src.stem}.jpg"
        if dest.exists():
            skipped += 1
            continue
        if convert(src, dest, args.max_px):
            ok += 1
        else:
            failed += 1
        if i % 50 == 0:
            logger.info("  %d/%d", i, len(picked))

    written = sum(p.stat().st_size for p in dest_dir.glob("*.jpg"))
    logger.info("converted %d (skipped %d, failed %d)", ok, skipped, failed)
    logger.info("total on disk: %s in %s", human_size(written), dest_dir)
    print(f"\n  Upload from: {dest_dir}")
    print(f"  Frames: {len(list(dest_dir.glob('*.jpg')))}")
    print(f"  Estimated spend when scored: ${len(picked) * COST_PER_FRAME_USD:.2f}")
    print(f"\n  Delete afterwards with:  rm -rf '{dest_dir}'\n")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
