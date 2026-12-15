# ledger

Small library for tracking personal expenses and income.

```python
from datetime import date
from decimal import Decimal
from ledger import Ledger, Transaction

ledger = Ledger()
ledger.add(Transaction(date(2026, 1, 3), Decimal("-12.50"), "food", "lunch"))
ledger.add(Transaction(date(2026, 1, 5), Decimal("2000"), "salary"))

ledger.balance()  # Decimal('1987.50')
ledger.totals_by_category()  # {'food': Decimal('-12.50'), 'salary': Decimal('2000')}
ledger.between(date(2026, 1, 1), date(2026, 1, 4))  # transactions in range, inclusive
```

Amounts are `Decimal`: negative for expenses, positive for income.

## CSV

`ledger.csv_io` reads and writes CSV files with the header
`date,amount,category,description`, dates in ISO format (`2026-01-03`).

```python
from ledger.csv_io import load_csv, save_csv

ledger = load_csv("transactions.csv")
save_csv(ledger, "out.csv")
```

## Development

Requires Python 3.8+, no third-party dependencies.

```sh
python3 -m unittest
```
