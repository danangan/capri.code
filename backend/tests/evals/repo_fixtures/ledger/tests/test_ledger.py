import os
import tempfile
import unittest
from datetime import date
from decimal import Decimal

from ledger import Ledger, Transaction
from ledger.csv_io import load_csv, save_csv


def _sample() -> Ledger:
    ledger = Ledger()
    ledger.add(Transaction(date(2026, 1, 5), Decimal(2000), "salary"))
    ledger.add(Transaction(date(2026, 1, 3), Decimal("-12.50"), "food", "lunch"))
    ledger.add(Transaction(date(2026, 1, 9), Decimal(-40), "food", "groceries"))
    return ledger


class LedgerTest(unittest.TestCase):
    def test_balance(self):
        self.assertEqual(_sample().balance(), Decimal("1947.50"))

    def test_totals_by_category(self):
        self.assertEqual(
            _sample().totals_by_category(),
            {"salary": Decimal(2000), "food": Decimal("-52.50")},
        )

    def test_between_is_inclusive_and_sorted(self):
        result = _sample().between(date(2026, 1, 3), date(2026, 1, 5))
        self.assertEqual([t.category for t in result], ["food", "salary"])


class CsvTest(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "t.csv")
            save_csv(_sample(), path)
            loaded = load_csv(path)
        self.assertEqual(list(loaded), list(_sample()))


if __name__ == "__main__":
    unittest.main()
