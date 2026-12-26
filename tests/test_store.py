import csv
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from store import ExpenseError, Store, parse_amount


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)
        self.cash = self.store.add_account("Cash", "1000")
        self.bank = self.store.add_account("Bank", "500")

    def balance(self, account_id):
        return next(a["balance"] for a in self.store.accounts() if a["id"] == account_id)

    def test_expense_and_income_move_money(self):
        self.store.save("Lunch", "250.50", self.cash, "Food")
        self.store.save("Pay", "2,000", self.bank, "Income", "income")
        self.assertEqual(self.balance(self.cash), 749.5)
        self.assertEqual(self.balance(self.bank), 2500)
        self.assertEqual(self.store.total(), 3249.5)

    def test_editing_moves_money_between_accounts(self):
        t = self.store.save("Lunch", "200", self.cash)
        self.store.save("Lunch", "300", self.bank, transaction_id=t)
        self.assertEqual((self.balance(self.cash), self.balance(self.bank)), (1000, 200))
        self.assertEqual(len(self.store.transactions()), 1)

    def test_failed_edit_changes_nothing(self):
        t = self.store.save("Lunch", "200", self.cash)
        with self.assertRaises(ExpenseError):
            self.store.save("Lunch", "9999", self.bank, transaction_id=t)
        self.assertEqual((self.balance(self.cash), self.balance(self.bank)), (800, 500))
        self.assertEqual(self.store.get(t)["amount"], 200)

    def test_delete_gives_the_money_back(self):
        t = self.store.save("Lunch", "200", self.cash)
        self.store.delete(t)
        self.assertEqual(self.balance(self.cash), 1000)

    def test_cannot_overspend(self):
        with self.assertRaises(ExpenseError):
            self.store.save("Car", "5000", self.cash)
        self.assertEqual(self.store.transactions(), [])

    def test_bad_input_is_refused(self):
        for bad in ["", "abc", "-5", "0", "nan", "inf"]:
            with self.assertRaises(ExpenseError, msg=bad):
                parse_amount(bad)
        for bad in [("", "5", None), ("Tea", "5", "31/01/2026")]:
            with self.assertRaises(ExpenseError):
                self.store.save(bad[0], bad[1], self.cash, day=bad[2])
        with self.assertRaises(ExpenseError):
            self.store.add_account(" cash ")

    def test_account_in_use_cannot_be_deleted(self):
        self.store.save("Lunch", "200", self.cash)
        with self.assertRaises(ExpenseError):
            self.store.delete_account(self.cash)
        self.store.delete_account(self.bank)
        self.assertEqual(len(self.store.accounts()), 1)

    def test_months_search_and_summary(self):
        self.store.save("Bus", "50", self.cash, "Transport", day="2026-01-10")
        self.store.save("Momo", "150", self.cash, "Food", day="2026-02-01")
        self.store.save("Tea", "20", self.cash, "Food", day="2026-02-02")
        self.assertEqual(self.store.months(), ["2026-02", "2026-01"])
        self.assertEqual(self.store.summary("2026-02")["by_category"], [("Food", 170)])
        self.assertEqual(self.store.summary()["out"], 220)
        self.assertEqual([t["name"] for t in self.store.transactions(search="FOOD")], ["Tea", "Momo"])
        self.assertEqual(self.store.transactions(search="100%"), [])

    def test_export(self):
        self.store.save("चिया", "20", self.cash, "Food", day="2026-02-02")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "out.csv"
            self.assertEqual(self.store.export(path), 1)
            with path.open(encoding="utf-8-sig") as f:
                rows = list(csv.reader(f))
        self.assertEqual(rows[1], ["2026-02-02", "चिया", "Food", "expense", "Cash", "20.00"])

    def test_opens_a_database_from_the_first_version(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "old.db"
            old = sqlite3.connect(path)
            old.executescript("""
                CREATE TABLE transactions (id INTEGER PRIMARY KEY, name TEXT, amount REAL, date TEXT, mode_of_payment_id,
                    FOREIGN KEY(mode_of_payment_id) REFERENCES mode_of_payment(id));
                CREATE TABLE mode_of_payments (id INTEGER PRIMARY KEY, name TEXT, balance REAL, total spent REAL DEFAULT 0);
                INSERT INTO mode_of_payments (name, balance) VALUES ('Wallet', 90);
                INSERT INTO transactions (name, amount, date, mode_of_payment_id) VALUES ('Tea', 10, '2024-07-01', 1);
            """)
            old.commit()
            old.close()
            store = Store(path)
            self.assertEqual(store.transactions()[0]["account"], "Wallet")
            store.delete(1)
            self.assertEqual(store.total(), 100)
            store.close()


if __name__ == "__main__":
    unittest.main()
