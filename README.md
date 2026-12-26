# Expense Manager

A desktop app for keeping track of your money. Written in Python with tkinter and SQLite, so there is nothing to install.

![The main window, with example data](docs/screenshot.png)

- Accounts for cash, banks and wallets, with a running total
- Expenses and income, which move money in and out of those accounts
- Monthly view, search, and spending by category
- Editing or deleting a transaction puts the balances right
- Export to CSV

## Run it

Needs Python 3.9 or later.

```
python main.py
```

Your data stays on your computer, in `expenses.db` beside the app. To keep it somewhere else, give the path: `python main.py D:\money.db`.

## Code

`store.py` has the rules and the database, `main.py` has the window. Run the tests with `python -m unittest discover tests`.
