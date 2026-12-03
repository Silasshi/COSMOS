"""cosmos command-line entry point: the phenomenon collection steps (step a).

The later steps have their own commands: cosmos-deduce, cosmos-generate, cosmos-questions, cosmos-eval.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import config
from .paths import A_COLLECTION_PROMPTS, pages_dir


def prompts_dir() -> Path:
    """The folder of the collection prompts."""
    return A_COLLECTION_PROMPTS


def _client(ws: Path):
    from .wiki import WikiClient

    return WikiClient(pages_dir(ws))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cosmos")
    loc = config.location_options(False)
    sub = parser.add_subparsers(dest="command", required=True)

    p_collect = sub.add_parser("collect", parents=[loc], help="run phenomenon enumeration")
    p_collect.add_argument("--cells", default=None, help="comma-separated cell ids (smoke runs)")
    p_collect.add_argument("--workers", type=int, default=4, help="cells enumerated in parallel")
    p_collect.add_argument("--finalize", action="store_true")

    p_filter = sub.add_parser("filter", parents=[loc], help="run domain filtering")
    p_filter.add_argument("--limit", type=int, default=None)
    p_filter.add_argument("--ids", default=None, help="comma-separated phen_ids (targeted pilot)")
    p_filter.add_argument("--finalize", action="store_true")

    p_pair = sub.add_parser("pair", parents=[loc], help="run phenomenon-law pairing")
    p_pair.add_argument("--limit", type=int, default=None)
    p_pair.add_argument("--ids", default=None, help="comma-separated phen_ids (targeted pilot)")
    p_pair.add_argument(
        "--provisional",
        action="store_true",
        help="consume already-judged admits from the filtering ledger before that layer freezes",
    )
    p_pair.add_argument("--finalize", action="store_true")

    p_spot = sub.add_parser("spotcheck", parents=[loc], help="serve the human spot-check page for a layer")
    p_spot.add_argument("layer", choices=["01-collecting", "02-domain-filtering", "03-law-pairing"])
    p_spot.add_argument("--port", type=int, default=8377)

    sub.add_parser("check", parents=[loc], help="recompute cross-layer consistency checks")

    args = parser.parse_args(argv)
    config.apply_location_options(args)
    ws = config.workspace()

    if args.command == "collect":
        from construction.a_collection import collecting

        if args.finalize:
            print(collecting.finalize(ws, prompts_dir()))
        else:
            cells = set(args.cells.split(",")) if args.cells else None
            print(collecting.run(ws, _client(ws), prompts_dir(), cells=cells, workers=args.workers))
        return 0

    if args.command == "filter":
        from construction.a_collection import domain_filtering

        if args.finalize:
            print(domain_filtering.finalize(ws))
        else:
            ids = set(args.ids.split(",")) if args.ids else None
            print(domain_filtering.run(ws, _client(ws), prompts_dir(), limit=args.limit, ids=ids))
        return 0

    if args.command == "pair":
        from construction.a_collection import law_pairing

        if args.finalize:
            print(law_pairing.finalize(ws))
        else:
            ids = set(args.ids.split(",")) if args.ids else None
            print(
                law_pairing.run(
                    ws, _client(ws), prompts_dir(), limit=args.limit, ids=ids,
                    provisional=args.provisional,
                )
            )
        return 0

    if args.command == "spotcheck":
        from construction.a_collection.spotcheck import server

        server.serve(ws, args.layer, port=args.port)
        return 0

    if args.command == "check":
        from construction.a_collection import checks

        failures = 0
        for name, problem in checks.run_all(ws, _client(ws)):
            status = "ok" if problem is None else f"FAIL: {problem}"
            print(f"{name:22s} {status}")
            failures += problem is not None
        return 1 if failures else 0

    return 2


if __name__ == "__main__":
    sys.exit(main())
