"""Reading expenses, splitting them exactly, and computing who owes whom."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field

from .money import MoneyError, parse_amount


class LedgerError(ValueError):
    pass


@dataclass(frozen=True)
class Expense:
    line: int
    date: str
    description: str
    paid_by: str
    amount: int  # minor units
    split: tuple[tuple[str, int], ...] | None  # (name, weight) pairs; None = everyone
    payment: bool = False  # a repayment between people, not spending


@dataclass
class Balance:
    paid: int = 0
    owed: int = 0

    @property
    def net(self) -> int:
        return self.paid - self.owed


@dataclass(frozen=True)
class Transfer:
    payer: str
    payee: str
    amount: int


@dataclass
class Result:
    balances: dict[str, Balance] = field(default_factory=dict)
    transfers: list[Transfer] = field(default_factory=list)
    total_spent: int = 0


_ALIASES = {
    "paid_by": ("paid_by", "payer", "paid by", "who"),
    "amount": ("amount", "cost", "total"),
    "split": ("split", "split_among", "for", "shared_with"),
    "description": ("description", "item", "what", "note"),
    "date": ("date", "when"),
    "type": ("type", "kind"),
}


def _col(row: dict[str, str], key: str) -> str:
    for alias in _ALIASES[key]:
        if alias in row and row[alias] is not None:
            return row[alias].strip()
    return ""


def parse_split(text: str, line: int) -> tuple[tuple[str, int], ...] | None:
    text = text.strip()
    if text == "" or text.lower() == "all":
        return None
    parts: list[tuple[str, int]] = []
    seen: set[str] = set()
    for chunk in text.split(";"):
        chunk = chunk.strip()
        if not chunk:
            continue
        name, sep, weight_text = chunk.partition(":")
        name = name.strip()
        try:
            weight = int(weight_text) if sep else 1
        except ValueError as exc:
            raise LedgerError(f"line {line}: weight for {name!r} must be a whole number") from exc
        if not name or weight <= 0:
            raise LedgerError(f"line {line}: invalid split entry {chunk!r}")
        if name.lower() in seen:
            raise LedgerError(f"line {line}: {name!r} appears twice in the split")
        seen.add(name.lower())
        parts.append((name, weight))
    if not parts:
        raise LedgerError(f"line {line}: empty split")
    return tuple(parts)


def read_expenses(text: str, decimals: int = 2) -> list[Expense]:
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if reader.fieldnames is None:
        raise LedgerError("CSV is empty")
    reader.fieldnames = [f.strip().lower() for f in reader.fieldnames]
    names = set(reader.fieldnames)
    if not names & set(_ALIASES["paid_by"]) or not names & set(_ALIASES["amount"]):
        raise LedgerError("CSV needs 'paid_by' and 'amount' columns (optional: date, description, split, type)")
    out: list[Expense] = []
    for line, row in enumerate(reader, start=2):
        if not any((v or "").strip() for v in row.values() if isinstance(v, str)):
            continue
        payer = _col(row, "paid_by")
        if not payer:
            raise LedgerError(f"line {line}: paid_by is empty")
        try:
            amount = parse_amount(_col(row, "amount"), decimals)
        except MoneyError as exc:
            raise LedgerError(f"line {line}: {exc}") from exc
        kind = _col(row, "type").lower()
        if kind not in ("", "expense", "payment"):
            raise LedgerError(f"line {line}: type must be 'expense' or 'payment', got {kind!r}")
        split = parse_split(_col(row, "split"), line)
        if kind == "payment" and (split is None or len(split) != 1):
            raise LedgerError(f"line {line}: a payment needs exactly one recipient in 'split'")
        out.append(Expense(line, _col(row, "date"), _col(row, "description"), payer, amount, split,
                           payment=kind == "payment"))
    if not out:
        raise LedgerError("no expenses found")
    return out


def split_exactly(amount: int, weights: list[tuple[str, int]]) -> dict[str, int]:
    """Divide ``amount`` by weight with no lost cents (largest-remainder method)."""
    total_weight = sum(w for _, w in weights)
    shares = {n: amount * w // total_weight for n, w in weights}
    leftover = amount - sum(shares.values())
    order = sorted(weights, key=lambda nw: (-(amount * nw[1] % total_weight), nw[0].lower()))
    for name, _ in order[:leftover]:
        shares[name] += 1
    return shares


def compute(expenses: list[Expense]) -> Result:
    # Canonical spelling = first spelling seen; matching is case-insensitive.
    canon: dict[str, str] = {}

    def canonical(name: str) -> str:
        return canon.setdefault(name.lower(), name)

    for e in expenses:
        canonical(e.paid_by)
        for n, _ in e.split or ():
            canonical(n)
    everyone = sorted(canon.values(), key=str.lower)

    result = Result(balances={n: Balance() for n in everyone})
    for e in expenses:
        payer = canonical(e.paid_by)
        weights = [(canonical(n), w) for n, w in e.split] if e.split else [(n, 1) for n in everyone]
        shares = split_exactly(e.amount, weights)
        result.balances[payer].paid += e.amount
        for name, share in shares.items():
            result.balances[name].owed += share
        if not e.payment:
            result.total_spent += e.amount
    result.transfers = settle({n: b.net for n, b in result.balances.items()})
    return result


def settle(nets: dict[str, int]) -> list[Transfer]:
    """Greedy settlement: the biggest debtor pays the biggest creditor.

    Uses at most (people - 1) payments. (The true minimum is NP-hard; this is the standard practical answer.)
    """
    creditors = sorted(((v, n) for n, v in nets.items() if v > 0), key=lambda t: (-t[0], t[1].lower()))
    debtors = sorted(((-v, n) for n, v in nets.items() if v < 0), key=lambda t: (-t[0], t[1].lower()))
    transfers: list[Transfer] = []
    while creditors and debtors:
        credit, creditor = creditors[0]
        debt, debtor = debtors[0]
        pay = min(credit, debt)
        transfers.append(Transfer(debtor, creditor, pay))
        creditors[0], debtors[0] = (credit - pay, creditor), (debt - pay, debtor)
        if creditors[0][0] == 0:
            creditors.pop(0)
        if debtors[0][0] == 0:
            debtors.pop(0)
        creditors.sort(key=lambda t: (-t[0], t[1].lower()))
        debtors.sort(key=lambda t: (-t[0], t[1].lower()))
    return transfers
