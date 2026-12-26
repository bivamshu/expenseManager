"""Everything the expense manager remembers. No user interface in here."""

import csv
import sqlite3
from datetime import date

CATEGORIES = ["Food", "Transport", "Home", "Bills", "Health", "Study", "Fun", "Income", "Other"]


class ExpenseError(Exception):
    """Something the user can put right. The message is shown to them."""


def parse_amount(text, allow_zero=False):
    try:
        amount = round(float(str(text).replace(",", "").strip()), 2)
    except ValueError:
        raise ExpenseError("Enter the amount as a number, such as 250 or 99.50.") from None
    if not (abs(amount) < 1e12):  # also catches nan and inf
        raise ExpenseError("That amount is too large.")
    if amount < 0 or (amount == 0 and not allow_zero):
        raise ExpenseError("The amount has to be more than zero.")
    return amount


def parse_date(text):
    try:
        return date.fromisoformat(text.strip()).isoformat()
    except ValueError:
        raise ExpenseError("Enter the date as YYYY-MM-DD, such as 2026-01-31.") from None


class Store:
    """Accounts hold money. Each transaction takes money out of an account, or puts it in."""

    def __init__(self, path="expenses.db"):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self._migrate()

    def close(self):
        self.db.close()

    def _migrate(self):
        # Table names are from the first version, so older databases open unchanged.
        with self.db:
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS mode_of_payments (id INTEGER PRIMARY KEY, name TEXT, balance REAL)"
            )
            self.db.execute(
                """CREATE TABLE IF NOT EXISTS transactions (
                    id INTEGER PRIMARY KEY, name TEXT, amount REAL, date TEXT, mode_of_payment_id INTEGER)"""
            )
            columns = {row["name"] for row in self.db.execute("PRAGMA table_info(transactions)")}
            if "category" not in columns:
                self.db.execute("ALTER TABLE transactions ADD COLUMN category TEXT NOT NULL DEFAULT 'Other'")
            if "kind" not in columns:
                self.db.execute("ALTER TABLE transactions ADD COLUMN kind TEXT NOT NULL DEFAULT 'expense'")

    # Accounts

    def accounts(self):
        return self.db.execute("SELECT id, name, balance FROM mode_of_payments ORDER BY name COLLATE NOCASE").fetchall()

    def total(self):
        return round(sum(a["balance"] or 0 for a in self.accounts()), 2)

    def _account_name(self, name, ignore=None):
        name = name.strip()
        if not name:
            raise ExpenseError("Give the account a name.")
        if any(a["name"].lower() == name.lower() and a["id"] != ignore for a in self.accounts()):
            raise ExpenseError(f"You already have an account called {name}.")
        return name

    def add_account(self, name, balance="0"):
        name, balance = self._account_name(name), parse_amount(balance or "0", allow_zero=True)
        with self.db:
            return self.db.execute(
                "INSERT INTO mode_of_payments (name, balance) VALUES (?, ?)", (name, balance)
            ).lastrowid

    def edit_account(self, account_id, name, balance):
        name, balance = self._account_name(name, account_id), parse_amount(balance, allow_zero=True)
        with self.db:
            self.db.execute("UPDATE mode_of_payments SET name = ?, balance = ? WHERE id = ?", (name, balance, account_id))

    def delete_account(self, account_id):
        used = self.db.execute(
            "SELECT COUNT(*) FROM transactions WHERE mode_of_payment_id = ?", (account_id,)
        ).fetchone()[0]
        if used:
            raise ExpenseError("This account has transactions. Delete those first.")
        with self.db:
            self.db.execute("DELETE FROM mode_of_payments WHERE id = ?", (account_id,))

    # Transactions

    def _move(self, account_id, change):
        account = self.db.execute("SELECT name, balance FROM mode_of_payments WHERE id = ?", (account_id,)).fetchone()
        if account is None:
            raise ExpenseError("Choose an account.")
        balance = round((account["balance"] or 0) + change, 2)
        if balance < 0:
            raise ExpenseError(f"{account['name']} only has {account['balance']:,.2f}.")
        self.db.execute("UPDATE mode_of_payments SET balance = ? WHERE id = ?", (balance, account_id))

    def _undo(self, row):
        """Puts the money back as if the transaction never happened."""
        change = row["amount"] if row["kind"] == "expense" else -row["amount"]
        if self.db.execute("SELECT 1 FROM mode_of_payments WHERE id = ?", (row["mode_of_payment_id"],)).fetchone():
            self._move(row["mode_of_payment_id"], change)

    def get(self, transaction_id):
        row = self.db.execute(
            """SELECT t.*, COALESCE(a.name, 'Deleted account') AS account
               FROM transactions t LEFT JOIN mode_of_payments a ON a.id = t.mode_of_payment_id WHERE t.id = ?""",
            (transaction_id,),
        ).fetchone()
        if row is None:
            raise ExpenseError("That transaction no longer exists.")
        return row

    def save(self, name, amount, account_id, category="Other", kind="expense", day=None, transaction_id=None):
        """Adds a transaction, or changes one if transaction_id is given."""
        name, amount = name.strip(), parse_amount(amount)
        day = parse_date(day) if day else date.today().isoformat()
        if not name:
            raise ExpenseError("Say what it was for.")
        if kind not in ("expense", "income"):
            raise ExpenseError("Choose expense or income.")
        # One database transaction: if any part fails, balances go back to what they were.
        with self.db:
            if transaction_id is not None:
                self._undo(self.get(transaction_id))
            self._move(account_id, -amount if kind == "expense" else amount)
            values = (name, amount, day, account_id, category, kind)
            if transaction_id is None:
                return self.db.execute(
                    "INSERT INTO transactions (name, amount, date, mode_of_payment_id, category, kind) VALUES (?,?,?,?,?,?)",
                    values,
                ).lastrowid
            self.db.execute(
                "UPDATE transactions SET name=?, amount=?, date=?, mode_of_payment_id=?, category=?, kind=? WHERE id=?",
                (*values, transaction_id),
            )
            return transaction_id

    def delete(self, transaction_id):
        with self.db:
            self._undo(self.get(transaction_id))
            self.db.execute("DELETE FROM transactions WHERE id = ?", (transaction_id,))

    def transactions(self, month=None, search=""):
        """Newest first. month is 'YYYY-MM'."""
        return self.db.execute(
            """SELECT t.*, COALESCE(a.name, 'Deleted account') AS account
               FROM transactions t LEFT JOIN mode_of_payments a ON a.id = t.mode_of_payment_id
               WHERE (? IS NULL OR substr(t.date, 1, 7) = ?)
                 AND (? = '' OR instr(lower(t.name || ' ' || t.category), lower(?)))
               ORDER BY t.date DESC, t.id DESC""",
            (month, month, search.strip(), search.strip()),
        ).fetchall()

    def months(self):
        rows = self.db.execute("SELECT DISTINCT substr(date, 1, 7) AS m FROM transactions ORDER BY m DESC")
        return [r["m"] for r in rows if r["m"]]

    def summary(self, month=None):
        """Money in, money out, and spending by category, largest first."""
        rows = self.transactions(month)
        spent = {}
        for r in rows:
            if r["kind"] == "expense":
                spent[r["category"]] = round(spent.get(r["category"], 0) + r["amount"], 2)
        return {
            "in": round(sum(r["amount"] for r in rows if r["kind"] == "income"), 2),
            "out": round(sum(spent.values()), 2),
            "by_category": sorted(spent.items(), key=lambda pair: -pair[1]),
        }

    def export(self, path, month=None):
        rows = self.transactions(month)
        # utf-8-sig so that Excel shows names in Nepali correctly.
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            out = csv.writer(f)
            out.writerow(["Date", "Name", "Category", "Type", "Account", "Amount"])
            for r in rows:
                out.writerow([r["date"], r["name"], r["category"], r["kind"], r["account"], f"{r['amount']:.2f}"])
        return len(rows)
