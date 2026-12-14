"""Command line: `image-compressor compress|estimate|gui`."""
from __future__ import annotations

import argparse
import json
import sys
from contextlib import redirect_stdout

from . import __version__
from .api import BG_QUALITIES, compress_images, estimate_images
from .engine import FORMATS
from .performance import MODES

EXIT_OK, EXIT_SOME_FAILED, EXIT_USAGE = 0, 1, 2


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="image-compressor",
        description="Compress images: max file size, format conversion, AI background removal. "
                    "Originals are never overwritten. Run with no arguments to open the desktop app.",
        epilog="Exit codes: 0 success, 1 at least one image failed, 2 invalid arguments.",
    )
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command")
    sub.add_parser("gui", help="open the desktop app")
    for name, text in (("compress", "compress images"), ("estimate", "predict output sizes and time")):
        c = sub.add_parser(name, help=text, description=text)
        c.add_argument("inputs", nargs="+", help="image files and/or folders")
        c.add_argument("-f", "--format", default="keep", help=f"{', '.join(FORMATS)} (default: keep)")
        c.add_argument("-m", "--max-size", help="largest allowed output, e.g. 200KB or 1.5MB")
        c.add_argument("-q", "--quality", type=int, default=80, help="10-95, used without --max-size (default: 80)")
        c.add_argument("--remove-bg", action="store_true", help="make the background transparent")
        c.add_argument("--bg-quality", choices=BG_QUALITIES, default="better")
        c.add_argument("--person", action="store_true", help="subject is a person (portrait model)")
        c.add_argument("--performance", choices=MODES, default="balanced")
        c.add_argument("-o", "--out-dir", help="output folder (default: next to each original)")
        c.add_argument("-r", "--recursive", action="store_true", help="include sub-folders")
        c.add_argument("--json", action="store_true", help="print one JSON object to stdout")
    return p


def _kb(n: int) -> str:
    return f"{n / 1024:.1f} KB"


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command in (None, "gui"):
        from .app import main as gui
        gui()
        return EXIT_OK

    options = dict(format=args.format, max_size=args.max_size, quality=args.quality,
                   remove_background=args.remove_bg, background_quality=args.bg_quality,
                   person=args.person, performance=args.performance, output_dir=args.out_dir)

    def progress(done: int, total: int, row: dict) -> None:
        what = row["error"] or f"{_kb(row['output_bytes'])} -> {row['output']}"
        print(f"[{done}/{total}] {row['source']}: {what}", file=sys.stderr, flush=True)

    try:
        with redirect_stdout(sys.stderr):  # keep stdout clean for --json
            if args.command == "estimate":
                report = estimate_images(args.inputs, args.recursive, **options)
            else:
                report = compress_images(args.inputs, args.recursive, progress, **options)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT_USAGE

    failed = any(f.get("error") for f in report["files"])
    if args.json:
        print(json.dumps(report))  # ASCII-escaped: safe on any console encoding
    elif args.command == "estimate":
        for f in report["files"]:
            print(f"{f['source']}: {f.get('error') or '~' + _kb(f['estimated_bytes'])}")
        print(f"About {report['estimated_seconds']} seconds for {report['count']} image(s).")
    else:
        print(f"{report['succeeded']} compressed, {report['failed']} failed: "
              f"{_kb(report['original_bytes'])} -> {_kb(report['output_bytes'])}")
    return EXIT_SOME_FAILED if failed else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
