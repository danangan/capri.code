from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class Transaction:
    date: date
    amount: Decimal
    category: str
    description: str = ""


class Ledger:
    def __init__(self) -> None:
        self._transactions: list[Transaction] = []

    def add(self, transaction: Transaction) -> None:
        self._transactions.append(transaction)

    def __iter__(self) -> Iterator[Transaction]:
        return iter(sorted(self._transactions, key=lambda t: t.date))

    def __len__(self) -> int:
        return len(self._transactions)

    def balance(self) -> Decimal:
        return sum((t.amount for t in self._transactions), Decimal(0))

    def totals_by_category(self) -> dict[str, Decimal]:
        totals: dict[str, Decimal] = {}
        for t in self._transactions:
            totals[t.category] = totals.get(t.category, Decimal(0)) + t.amount
        return totals

    def between(self, start: date, end: date) -> list[Transaction]:
        return [t for t in self if start <= t.date <= end]
