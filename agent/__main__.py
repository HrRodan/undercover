"""CLI entry point for running UnderCover Claim Agents directly in parallel."""

import argparse
import sys

from dotenv import load_dotenv

from agent.runner import ClaimAgentRunner
from agent.tools import get_backend_client
from agent.tracing import flush_traces


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI options for single, grouped, capped, or full parallel claim runs."""
    parser = argparse.ArgumentParser(
        description="Run UnderCover LangGraph Claim Agents directly in parallel."
    )
    parser.add_argument(
        "claim_id",
        nargs="?",
        default=None,
        help="Optional positional claim ID (such as CLM-1001).",
    )
    parser.add_argument(
        "--claim",
        type=str,
        default=None,
        help="Run a single named claim ID (such as CLM-1001).",
    )
    parser.add_argument(
        "--claims",
        type=str,
        default=None,
        help="Comma-separated list of claim IDs to run in parallel.",
    )
    parser.add_argument(
        "--cap",
        type=int,
        default=None,
        help="Maximum number of waiting claims to process in this run.",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=25,
        help="Maximum parallel claim workers (default: 25).",
    )
    parser.add_argument(
        "--recover-only",
        action="store_true",
        help="Only recover interrupted or answered claims without starting new ones.",
    )
    return parser.parse_args(argv)


def _select_target_claims(args: argparse.Namespace) -> list[str]:
    """Resolve target claim IDs from CLI flags or waiting queue."""
    if args.claim_id:
        return [str(args.claim_id).strip()]
    if args.claim:
        return [str(args.claim).strip()]
    if args.claims:
        return [cid.strip() for cid in str(args.claims).split(",") if cid.strip()]
    with get_backend_client() as client:
        res = client.get("/api/claims")
        res.raise_for_status()
        waiting = [
            str(c["claim_id"]) for c in res.json() if c.get("status") == "waiting"
        ]
    return waiting[: args.cap] if args.cap is not None else waiting


def main_cli(argv: list[str] | None = None) -> int:
    """Recover any pending claims, then run requested claims in parallel."""
    load_dotenv(override=False)
    args = parse_args(argv)
    runner = ClaimAgentRunner(max_concurrency=args.concurrency)
    try:
        recovered = runner.recover_pending_claims()
        if recovered:
            runner.wait_all()
            print(f"Recovered {len(recovered)} claim(s): {', '.join(recovered)}")

        if not args.recover_only:
            targets = _select_target_claims(args)
            results = runner.run_claims_blocking(targets)
            for line in results:
                print(line)
    finally:
        runner.shutdown(wait_for_tasks=True)
        flush_traces()
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main_cli())
