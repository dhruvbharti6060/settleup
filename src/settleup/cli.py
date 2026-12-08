"""settleup command line."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .ledger import LedgerError, Result, compute, read_expenses
from .money import decimals_for, format_amount


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="settleup", description="Split shared expenses and settle up.")
    p.add_argument("csv", help="expenses CSV (paid_by, amount[, date, description, split, type]); '-' for stdin")
    p.add_argument("--currency", default="", help="currency code, e.g. EUR, INR, JPY (sets decimal places)")
    p.add_argument("--decimals", type=int, help="override decimal places (default from currency, else 2)")
    p.add_argument("--format", choices=("table", "json"), default="table")
    p.add_argument("--version", action="version", version=f"settleup {__version__}")
    return p


def render_table(result: Result, decimals: int, currency: str) -> str:
    fmt = lambda v: format_amount(v, decimals)  # noqa: E731
    unit = f" {currency.upper()}" if currency else ""
    names = list(result.balances)
    width = max([len("Person")] + [len(n) for n in names])
    lines = [f"Total spent: {fmt(result.total_spent)}{unit}", "",
             f"{'Person'.ljust(width)}  {'Paid':>12}  {'Share':>12}  {'Balance':>12}"]
    for n in names:
        b = result.balances[n]
        sign = "+" if b.net > 0 else ""
        lines.append(f"{n.ljust(width)}  {fmt(b.paid):>12}  {fmt(b.owed):>12}  {sign + fmt(b.net):>12}")
    lines.append("")
    if result.transfers:
        lines.append("To settle up:")
        lines += [f"  {t.payer} pays {t.payee} {fmt(t.amount)}{unit}" for t in result.transfers]
    else:
        lines.append("All settled - nobody owes anything.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    decimals = args.decimals if args.decimals is not None else decimals_for(args.currency)
    if not 0 <= decimals <= 4:
        print("settleup: error: --decimals must be between 0 and 4", file=sys.stderr)
        return 2
    try:
        text = sys.stdin.read() if args.csv == "-" else Path(args.csv).read_text(encoding="utf-8")
        result = compute(read_expenses(text, decimals))
    except (LedgerError, OSError) as exc:
        print(f"settleup: error: {getattr(exc, 'strerror', None) or exc}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps({
            "currency": args.currency.upper() or None,
            "decimals": decimals,
            "total_spent": format_amount(result.total_spent, decimals),
            "balances": {n: {"paid": format_amount(b.paid, decimals), "share": format_amount(b.owed, decimals),
                             "net": format_amount(b.net, decimals)} for n, b in result.balances.items()},
            "transfers": [{"from": t.payer, "to": t.payee, "amount": format_amount(t.amount, decimals)}
                          for t in result.transfers],
        }, indent=2))
    else:
        print(render_table(result, decimals, args.currency))
    return 0


if __name__ == "__main__":
    sys.exit(main())
