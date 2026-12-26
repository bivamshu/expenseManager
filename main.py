"""Expense Manager: the window. Run with: python main.py"""

import sys
from datetime import date
from pathlib import Path
from tkinter import Canvas, StringVar, Tk, Toplevel, filedialog, messagebox, ttk

from store import CATEGORIES, ExpenseError, Store

ALL = "All time"
INK, MUTED, PAPER, BAR = "#22303c", "#6b7a86", "#f6f7f9", "#2a9d8f"


def money(amount):
    return f"{amount or 0:,.2f}"


class Form(Toplevel):
    """A small window with fields. save(values) raises ExpenseError if something needs fixing."""

    def __init__(self, parent, title, fields, save):
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.transient(parent)
        self.save, self.values = save, {}
        body = ttk.Frame(self, padding=18)
        body.grid()
        for row, (key, label, value, choices) in enumerate(fields):
            ttk.Label(body, text=label).grid(row=row, column=0, sticky="w", pady=5, padx=(0, 12))
            var = self.values[key] = StringVar(self, value)
            if choices:
                box = ttk.Combobox(body, textvariable=var, values=choices, state="readonly", width=26)
            else:
                box = ttk.Entry(body, textvariable=var, width=29)
            box.grid(row=row, column=1, pady=5)
            if row == 0:
                box.focus_set()
        self.error = ttk.Label(body, foreground="#b3261e", wraplength=300)
        self.error.grid(row=90, column=0, columnspan=2, sticky="w")
        buttons = ttk.Frame(body)
        buttons.grid(row=91, column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(buttons, text="Cancel", command=self.destroy).grid(row=0, column=0, padx=6)
        ttk.Button(buttons, text="Save", command=self.submit).grid(row=0, column=1)
        self.bind("<Return>", lambda _: self.submit())
        self.bind("<Escape>", lambda _: self.destroy())
        self.grab_set()

    def submit(self):
        try:
            self.save({key: var.get() for key, var in self.values.items()})
        except ExpenseError as problem:
            self.error.config(text=str(problem))
        else:
            self.destroy()


class App:
    def __init__(self, root, store):
        self.root, self.store = root, store
        root.title("Expense Manager")
        root.geometry("1060x640")
        root.minsize(900, 520)
        root.configure(background=PAPER)
        self.style()
        self.month = StringVar(root, date.today().strftime("%Y-%m"))
        self.search = StringVar(root)
        self.search.trace_add("write", lambda *_: self.show_transactions())
        root.columnconfigure(1, weight=1)
        root.rowconfigure(0, weight=1)
        self.build_side()
        self.build_main()
        self.refresh()

    def style(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 10), background=PAPER, foreground=INK)
        style.configure("Big.TLabel", font=("Segoe UI Semibold", 24))
        style.configure("Head.TLabel", font=("Segoe UI Semibold", 12))
        style.configure("Muted.TLabel", foreground=MUTED)
        style.configure("Treeview", rowheight=28, fieldbackground="white", background="white", borderwidth=0)
        style.configure("Treeview.Heading", font=("Segoe UI Semibold", 10))
        style.map("Treeview", background=[("selected", "#d5ebe8")], foreground=[("selected", INK)])

    def build_side(self):
        side = ttk.Frame(self.root, padding=18)
        side.grid(row=0, column=0, sticky="ns")
        ttk.Label(side, text="Total balance", style="Muted.TLabel").grid(sticky="w")
        self.total = ttk.Label(side, style="Big.TLabel")
        self.total.grid(sticky="w", pady=(0, 16))
        ttk.Label(side, text="Accounts", style="Head.TLabel").grid(sticky="w", pady=(0, 6))
        self.accounts = ttk.Treeview(side, columns=("balance",), show="tree", height=7, selectmode="browse")
        self.accounts.column("#0", width=140)
        self.accounts.column("balance", width=110, anchor="e")
        self.accounts.grid(sticky="w")
        self.accounts.bind("<Double-1>", lambda _: self.edit_account())
        row = ttk.Frame(side)
        row.grid(sticky="ew", pady=8)
        for i, (text, command) in enumerate(
            [("Add", self.add_account), ("Edit", self.edit_account), ("Delete", self.delete_account)]
        ):
            ttk.Button(row, text=text, command=command, width=8).grid(row=0, column=i, padx=(0, 6))
        self.spending = ttk.Label(side, style="Head.TLabel")
        self.spending.grid(sticky="w", pady=(16, 6))
        self.chart = Canvas(side, width=250, height=210, background=PAPER, highlightthickness=0)
        self.chart.grid(sticky="w")

    def build_main(self):
        main = ttk.Frame(self.root, padding=(0, 18, 18, 18))
        main.grid(row=0, column=1, sticky="nsew")
        main.columnconfigure(0, weight=1)
        main.rowconfigure(1, weight=1)
        bar = ttk.Frame(main)
        bar.grid(sticky="ew", pady=(0, 10))
        bar.columnconfigure(4, weight=1)
        ttk.Button(bar, text="Add expense", command=lambda: self.edit(kind="expense")).grid(row=0, column=0)
        ttk.Button(bar, text="Add income", command=lambda: self.edit(kind="income")).grid(row=0, column=1, padx=6)
        self.months = ttk.Combobox(bar, textvariable=self.month, state="readonly", width=11)
        self.months.grid(row=0, column=2, padx=6)
        self.months.bind("<<ComboboxSelected>>", lambda _: self.refresh())
        ttk.Label(bar, text="Search").grid(row=0, column=3, padx=(8, 4))
        ttk.Entry(bar, textvariable=self.search, width=20).grid(row=0, column=4, sticky="w")
        ttk.Button(bar, text="Export CSV", command=self.export).grid(row=0, column=5)

        columns = {"date": ("Date", 115), "name": ("Name", 200), "category": ("Category", 100), "account": ("Account", 110), "amount": ("Amount", 110)}
        self.table = ttk.Treeview(main, columns=list(columns), show="headings", selectmode="browse")
        for key, (label, width) in columns.items():
            anchor = "e" if key == "amount" else "w"
            self.table.heading(key, text=label, anchor=anchor)
            self.table.column(key, width=width, anchor=anchor, stretch=key == "name")
        self.table.tag_configure("income", foreground="#1f7a4d")
        self.table.grid(row=1, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(main, command=self.table.yview)
        scroll.grid(row=1, column=1, sticky="ns")
        self.table.configure(yscrollcommand=scroll.set)
        self.table.bind("<Double-1>", lambda e: self.table.identify_row(e.y) and self.edit_selected())
        self.table.bind("<Delete>", lambda _: self.delete_selected())

        foot = ttk.Frame(main)
        foot.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        foot.columnconfigure(0, weight=1)
        self.status = ttk.Label(foot, style="Muted.TLabel")
        self.status.grid(row=0, column=0, sticky="w")
        ttk.Button(foot, text="Edit", command=self.edit_selected).grid(row=0, column=1, padx=6)
        ttk.Button(foot, text="Delete", command=self.delete_selected).grid(row=0, column=2)

    # Showing things

    def chosen_month(self):
        return None if self.month.get() == ALL else self.month.get()

    def refresh(self):
        now = date.today().strftime("%Y-%m")
        self.months["values"] = [ALL, *sorted({now, *self.store.months()}, reverse=True)]
        self.total.config(text=money(self.store.total()))
        self.accounts.delete(*self.accounts.get_children())
        for a in self.store.accounts():
            self.accounts.insert("", "end", iid=a["id"], text=a["name"], values=(money(a["balance"]),))
        self.show_transactions()
        self.show_chart()

    def show_transactions(self):
        self.table.delete(*self.table.get_children())
        rows = self.store.transactions(self.chosen_month(), self.search.get())
        for r in rows:
            sign = "+" if r["kind"] == "income" else "−"
            self.table.insert("", "end", iid=r["id"], tags=(r["kind"],),
                              values=(r["date"], r["name"], r["category"], r["account"], f"{sign}{money(r['amount'])}"))
        s = self.store.summary(self.chosen_month())
        if rows:
            self.status.config(text=f"In {money(s['in'])}   Out {money(s['out'])}   Kept {money(s['in'] - s['out'])}")
        elif not self.store.accounts():
            self.status.config(text="Add an account to start, such as Cash or a bank.")
        else:
            self.status.config(text="Nothing here yet.")

    def show_chart(self):
        self.spending.config(text="Spending, " + (self.month.get() if self.chosen_month() else "all time"))
        self.chart.delete("all")
        spent = self.store.summary(self.chosen_month())["by_category"][:6]
        if not spent:
            self.chart.create_text(0, 10, anchor="w", text="No spending.", fill=MUTED, font=("Segoe UI", 10))
        for i, (category, amount) in enumerate(spent):
            y = i * 34
            self.chart.create_text(0, y + 8, anchor="w", text=category, fill=INK, font=("Segoe UI", 9))
            self.chart.create_text(250, y + 8, anchor="e", text=money(amount), fill=MUTED, font=("Segoe UI", 9))
            self.chart.create_rectangle(0, y + 18, max(3, 250 * amount / spent[0][1]), y + 25, fill=BAR, width=0)

    # Changing things

    def then_refresh(self, action):
        def run(values):
            action(values)
            self.refresh()
        return run

    def attempt(self, action):
        try:
            action()
        except ExpenseError as problem:
            messagebox.showerror("Expense Manager", str(problem), parent=self.root)
        self.refresh()

    def selected_account(self):
        chosen = self.accounts.selection()
        return next((a for a in self.store.accounts() if chosen and a["id"] == int(chosen[0])), None)

    def add_account(self):
        fields = [("name", "Name", "", None), ("balance", "Money in it now", "0", None)]
        return Form(self.root, "Add account", fields, self.then_refresh(lambda v: self.store.add_account(v["name"], v["balance"])))

    def edit_account(self):
        account = self.selected_account()
        if account:
            fields = [("name", "Name", account["name"], None), ("balance", "Balance", f"{account['balance'] or 0:.2f}", None)]
            return Form(self.root, "Edit account", fields,
                        self.then_refresh(lambda v: self.store.edit_account(account["id"], v["name"], v["balance"])))

    def delete_account(self):
        account = self.selected_account()
        if account and messagebox.askyesno("Delete account", f"Delete {account['name']}?", parent=self.root):
            self.attempt(lambda: self.store.delete_account(account["id"]))

    def edit(self, kind="expense", row=None):
        accounts = {a["name"]: a["id"] for a in self.store.accounts()}
        if not accounts:
            return self.add_account()
        kind = row["kind"] if row else kind
        account = row["account"] if row and row["account"] in accounts else next(iter(accounts))
        category = row["category"] if row else ("Income" if kind == "income" else "Food")
        fields = [
            ("name", "What for" if kind == "expense" else "Where from", row["name"] if row else "", None),
            ("amount", "Amount", f"{row['amount']:.2f}" if row else "", None),
            ("category", "Category", category, CATEGORIES),
            ("account", "Account", account, list(accounts)),
            ("date", "Date", row["date"] if row else date.today().isoformat(), None),
        ]
        return Form(self.root, f"{'Edit' if row else 'Add'} {kind}", fields, self.then_refresh(
            lambda v: self.store.save(v["name"], v["amount"], accounts[v["account"]], v["category"], kind, v["date"],
                                      row["id"] if row else None)))

    def edit_selected(self):
        if self.table.selection():
            return self.edit(row=self.store.get(int(self.table.selection()[0])))

    def delete_selected(self):
        if self.table.selection():
            chosen = int(self.table.selection()[0])
            name = self.table.item(chosen, "values")[1]
            if messagebox.askyesno("Delete", f"Delete {name}? The money goes back to the account.", parent=self.root):
                self.attempt(lambda: self.store.delete(chosen))

    def export(self):
        path = filedialog.asksaveasfilename(parent=self.root, defaultextension=".csv", initialfile="expenses.csv",
                                            filetypes=[("CSV", "*.csv")])
        if path:
            try:
                count = self.store.export(path, self.chosen_month())
            except OSError as problem:
                messagebox.showerror("Expense Manager", f"Could not save the file: {problem.strerror}", parent=self.root)
            else:
                self.status.config(text=f"Saved {count} transactions to {Path(path).name}.")


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else Path(__file__).with_name("expenses.db")
    store = Store(path)
    root = Tk()
    App(root, store)
    root.mainloop()
    store.close()


if __name__ == "__main__":
    main()
