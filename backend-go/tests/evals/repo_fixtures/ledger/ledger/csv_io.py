import csv
from datetime import date
from decimal import Decimal

from .ledger import Ledger, Transaction

FIELDS = ["date", "amount", "category", "description"]


def load_csv(path: str) -> Ledger:
    ledger = Ledger()
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            ledger.add(
                Transaction(
                    date=date.fromisoformat(row["date"]),
                    amount=Decimal(row["amount"]),
                    category=row["category"],
                    description=row.get("description") or "",
                )
            )
    return ledger


def save_csv(ledger: Ledger, path: str) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        for t in ledger:
            writer.writerow(
                {
                    "date": t.date.isoformat(),
                    "amount": str(t.amount),
                    "category": t.category,
                    "description": t.description,
                }
            )
