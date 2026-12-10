"""``market-cycle`` command-line entry point."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from market_cycle.client import NiftyIndicesClient, NiftyIndicesError
from market_cycle.export import ExportError, export_indices


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="market-cycle",
        description="Export Nifty index valuation-cycle data as versioned JSON artifacts.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    export_parser = subparsers.add_parser(
        "export", help="Fetch indices and write JSON artifacts to a directory."
    )
    export_parser.add_argument("--out", required=True, help="Output directory for JSON artifacts.")
    export_parser.add_argument(
        "--years",
        type=int,
        default=10,
        help="Years of history to export (default: 10).",
    )
    export_parser.add_argument(
        "--indices",
        default=None,
        help="Comma-separated index names to export instead of the curated universe.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "export":
        if args.years < 1:
            parser.error("--years must be at least 1")
        indices = None
        if args.indices:
            indices = [name.strip() for name in args.indices.split(",") if name.strip()]
            if not indices:
                parser.error("--indices must name at least one index")
        client = NiftyIndicesClient()
        try:
            manifest = export_indices(client, args.out, years=args.years, indices=indices)
        except (ExportError, NiftyIndicesError, ValueError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(
            f"Exported {len(manifest['indices'])} indices to {args.out} "
            f"(generated_at={manifest['generated_at']})"
        )
        return 0

    parser.error(f"Unknown command: {args.command}")
    return 2
