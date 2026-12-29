"""Al Shifa Medical Company - Real Medical Management System v2.3 (desktop GUI).

OWNER RULE: no prescription required for any medicine at POS; prescriptions
are optional records. Settings compliance toggle 'require_prescription'
(default OFF) restores the gate. LEGAL CAUTION: Pakistan law may require a
prescription for Schedule B/D/controlled medicines -- owner responsibility.

Offline-first, Python standard library only (Tkinter + SQLite).
Run:  python app.py          (Windows: double-click RUN-Al-Shifa.bat)
Demo logins (change on first login): owner/owner123, pharmacist/pharma123,
salesman/sales123, accountant/accounts123,
auditor/audit123, inventory/inventory123
"""
import os, sys, uuid
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
from alshifa.core import Store, DomainError
from alshifa.invoice import save_invoice_pdf, print_pdf

TEAL, GREEN, BLUE, BG, CARD, INK, MUTED, AMBER, RED = (
    "#14532D", "#15803D", "#0369A1", "#F0FDF4", "#FFFFFF", "#14332E", "#5B7168", "#B45309", "#B91C1C")
LOGO_PNG = os.path.join(BASE, "assets", "al-shifa-logo-horizontal.png")
LOGO_JPG = os.path.join(BASE, "assets", "al-shifa-logo-horizontal.jpg")
VERSION = "2.3.0"
SESSION_TIMEOUT_MS = 45 * 60 * 1000   # auto-logout after 45 min inactive (Flash Fiber rule)

class App(tk.Tk):
    def __init__(self, db_path=None, demo=False):
        super().__init__()
        self.title(f"Al Shifa Medical Company — Real Medical Management System v{VERSION}")
        self.geometry("1440x900")
        self.minsize(1180, 720)
        self.configure(bg=BG)
        self.store = Store(db_path or os.path.join(BASE, "al-shifa.db"))
        self.store.seed_if_empty()
        self.user = None
        self.cart = []          # [{product_id, name, qty, rate}]
        self.current_sale = None
        self.pages = {}
        self.page_filter = {}      # auto-filter from a clicked dashboard box
        self.current_page = None
        self.nav_buttons = {}
        self._session_timer = None
        self._style()
        if demo:
            self._seed_demo()
            self.user = {"username": "owner", "role": "owner", "must_change": False}  # demo shows every section
            self._build_main()
        else:
            self._build_login()

    def _style(self):
        st = ttk.Style(self)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        st.configure("Treeview", font=("Segoe UI", 10), rowheight=26, background=CARD,
                     fieldbackground=CARD, foreground=INK)
        st.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"),
                     background="#E7F2EC", foreground="#33584D")
        st.configure("TCombobox", font=("Segoe UI", 11))

    # ---------- helpers ----------
    def label(self, parent, text, size=11, bold=False, color=INK, bg=BG, **kw):
        return tk.Label(parent, text=text, font=("Segoe UI", size, "bold" if bold else "normal"),
                        fg=color, bg=bg, **kw)

    def button(self, parent, text, cmd, bg=GREEN, fg="white", size=11):
        return tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg, relief="flat",
                         font=("Segoe UI", size, "bold"), padx=14, pady=8, cursor="hand2",
                         activebackground=TEAL, activeforeground="white")

    def entry(self, parent, width=28, show=None, textvariable=None):
        e = tk.Entry(parent, width=width, font=("Segoe UI", 11), relief="solid", bd=1,
                     show=show or "", textvariable=textvariable)
        return e

    @staticmethod
    def _fmt_ns(ns):
        if ns < 1000:
            return f"{ns:,} ns"
        if ns < 1_000_000:
            return f"{ns:,} ns ({ns / 1000:.1f} µs)"
        return f"{ns:,} ns ({ns / 1_000_000:.2f} ms)"

    def tree(self, parent, columns, widths, height=14):
        t = ttk.Treeview(parent, columns=columns, show="headings", height=height)
        for c, w in zip(columns, widths):
            t.heading(c, text=c)
            t.column(c, width=w, anchor="w")
        t.pack(fill="both", expand=True, padx=6, pady=6)
        return t

    def err(self, e):
        messagebox.showerror("Al Shifa", str(e))

    def _seed_demo(self):
        if self.store.list_sales(1):
            return
        try:
            panadol = self.store.search_products("Panadol 500mg Tablet")[0]
            brufen = self.store.search_products("Brufen 400mg")[0]
            aug = self.store.search_products("Augmentin 625mg")[0]
            rx = self.store.create_prescription("pharmacist", "A. Khan (sample)", "Dr. Sample (recorded)",
                                                "Rx-SAMPLE-1", [(aug["id"], 12)])
            self.store.advance_prescription("pharmacist", "pharmacist", rx)
            sale = self.store.checkout(
                "pharmacist", "pharmacist",
                [{"product_id": panadol["id"], "qty": 20},
                 {"product_id": brufen["id"], "qty": 10},
                 {"product_id": aug["id"], "qty": 6}],
                customer_name="A. Khan (sample)", payment_method="Cash", paid=2000,
                prescription_id=rx, idempotency_key="demo-sale-1")
            self.current_sale = sale
            ctrl = [p for p in self.store.search_products("Rivotril", 20) if p["sellable"] > 0]
            if ctrl:
                # v2 owner rule demo: controlled sale with NO prescription;
                # register entry is auto-created, audit notes no-prescription sale.
                self.store.checkout("pharmacist", "pharmacist",
                                    [{"product_id": ctrl[0]["id"], "qty": 10}],
                                    customer_name="S. Bibi (sample)", payment_method="JazzCash",
                                    payment_ref="JC-DEMO-1", paid=5000,
                                    idempotency_key="demo-sale-2")
        except Exception as e:
            print("demo seed:", e)

    # ---------- login ----------
    def _build_login(self, logged_out=False):
        f = tk.Frame(self, bg=TEAL)
        f.pack(fill="both", expand=True)
        self.login_frame = f
        card = tk.Frame(f, bg="white", padx=44, pady=36)
        card.place(relx=0.5, rely=0.5, anchor="center")
        try:
            img = tk.PhotoImage(file=LOGO_PNG)
            img = img.subsample(3, 3)
            lbl = tk.Label(card, image=img, bg="white"); lbl.image = img; lbl.pack(pady=(0, 10))
        except tk.TclError:
            pass
        self.label(card, "Al Shifa Medical Company", 20, True, TEAL, "white").pack()
        self.label(card, "Real Medical Management System — offline-first", 11, False, MUTED, "white").pack(pady=(2, 18))
        self.label(card, "Username", 11, True, INK, "white").pack(anchor="w")
        self.login_user = self.entry(card, 34); self.login_user.pack(pady=(2, 10))
        self.login_user.insert(0, "pharmacist")
        self.label(card, "Password", 11, True, INK, "white").pack(anchor="w")
        self.login_pw = self.entry(card, 34, show="*"); self.login_pw.pack(pady=(2, 16))
        self.button(card, "Login", self._do_login).pack(fill="x")
        if logged_out:
            self.label(card, "Logged out — session ended.\nLogin again to continue.",
                       10, True, GREEN, "white", justify="center").pack(pady=(12, 0))
        self.label(card, "Demo: owner/owner123 · pharmacist/pharma123 · salesman/sales123\naccountant/accounts123 · auditor/audit123 · inventory/inventory123\nDemo passwords must be changed before real data.",
                   9, False, MUTED, "white", justify="center").pack(pady=(14, 0))
        self.login_pw.bind("<Return>", lambda e: self._do_login())

    def _do_login(self):
        try:
            self.user = self.store.login(self.login_user.get().strip(), self.login_pw.get())
        except DomainError as e:
            self.err(e); return
        if self.user["must_change"]:
            self._build_change_password()
        else:
            self.login_frame.destroy()
            self._build_main()

    def _build_change_password(self):
        for w in self.login_frame.winfo_children():
            w.destroy()
        card = tk.Frame(self.login_frame, bg="white", padx=44, pady=36)
        card.place(relx=0.5, rely=0.5, anchor="center")
        self.label(card, "Change demo password", 17, True, TEAL, "white").pack(pady=(0, 6))
        self.label(card, "Required before real-data mode (SRS REQ-058).", 11, False, MUTED, "white").pack(pady=(0, 16))
        self.new_pw = self.entry(card, 34, show="*"); self.new_pw.pack(pady=6)
        def save():
            try:
                self.store.change_password(self.user["username"], self.new_pw.get())
            except DomainError as e:
                self.err(e); return
            self.user["must_change"] = False
            self.login_frame.destroy()
            self._build_main()
        self.button(card, "Set new password & continue", save).pack(fill="x", pady=8)

    # ---------- session / logout ----------
    def _touch_session(self, _event=None):
        if not self.user:
            return
        if self._session_timer:
            self.after_cancel(self._session_timer)
        self._session_timer = self.after(SESSION_TIMEOUT_MS, lambda: self._do_logout(auto=True))

    def _do_logout(self, auto=False):
        """End the session immediately and go back to the login screen.
        User, cart, current sale, page and filters are discarded, keyboard
        shortcuts are unbound, and show() refuses every page until the
        next login — there is no 'back' into a logged-in screen."""
        if self.user and self.cart and not auto:
            if not messagebox.askyesno("Al Shifa",
                    "Logout now? The current cart will be cleared."):
                return
        username = self.user["username"] if self.user else None
        try:
            self.store.logout(username)
        except Exception:
            pass
        if self._session_timer:
            self.after_cancel(self._session_timer)
            self._session_timer = None
        self.user = None
        self.cart = []
        self.current_sale = None
        self.page_filter = {}
        self.current_page = None
        self.nav_buttons = {}
        for seq in ("<F2>", "<F9>"):
            try:
                self.unbind(seq)
            except tk.TclError:
                pass
        for w in list(self.winfo_children()):
            w.destroy()
        self._build_login(logged_out=True)
        if auto:
            messagebox.showinfo("Al Shifa", "Logged out after 45 minutes inactive.")

    def logout_button(self, parent, bg=RED):
        b = tk.Button(parent, text="⏻  Logout", command=self._do_logout,
                      bg=bg, fg="white", relief="flat",
                      font=("Segoe UI", 11, "bold"), padx=16, pady=8,
                      cursor="hand2", activebackground="#7F1D1D",
                      activeforeground="white")
        return b

    # ---------- main shell ----------
    def _build_main(self):
        side = tk.Frame(self, bg=TEAL, width=248)
        side.pack(side="left", fill="y"); side.pack_propagate(False)
        try:
            img = tk.PhotoImage(file=LOGO_PNG).subsample(6, 6)
            lbl = tk.Label(side, image=img, bg="white"); lbl.image = img
            lbl.pack(fill="x", padx=16, pady=(18, 8))
        except tk.TclError:
            self.label(side, "Al Shifa", 18, True, "white", TEAL).pack(pady=18)
        self.label(side, "OFFLINE-FIRST  •  MULTI-COUNTER", 8, True, "#8FD8BE", TEAL).pack(pady=(0, 12))
        self.nav_buttons = {}
        role = self.user["role"]
        # (section label, [(name, builder, roles allowed)]) - permission-only sidebar
        sections = [
            ("MAIN", [("Dashboard", self.page_dashboard,
                       ("owner","pharmacist","salesman","accountant","auditor","inventory_officer"))]),
            ("COUNTER", [("POS Billing", self.page_pos, ("owner","pharmacist","salesman")),
                         ("Counters & Shifts", self.page_counters,
                          ("owner","pharmacist","salesman","accountant","auditor","inventory_officer")),
                         ("Invoice & Print", self.page_invoice,
                          ("owner","pharmacist","salesman","accountant","auditor"))]),
            ("STOCK", [("Inventory", self.page_inventory,
                        ("owner","pharmacist","salesman","accountant","auditor","inventory_officer")),
                       ("Expiry & Recall", self.page_expiry,
                        ("owner","pharmacist","accountant","auditor","inventory_officer"))]),
            ("RECORDS", [("Prescriptions (Optional)", self.page_prescriptions, ("owner","pharmacist","salesman")),
                         ("Controlled Register", self.page_controlled,
                          ("owner","pharmacist","accountant","auditor"))]),
            ("ADMIN", [("Reports", self.page_reports,
                        ("owner","pharmacist","accountant","auditor","inventory_officer")),
                       ("Users & Roles", self.page_users, ("owner","auditor")),
                       ("Settings & Logo", self.page_settings, ("owner",))]),
        ]
        self.pages = {name: fn for _sec, items in sections for name, fn, _r in items}
        for section, items in sections:
            visible = [(n, f) for n, f, roles in items if role in roles]
            if not visible:
                continue
            self.label(side, section, 8, True, "#86EFAC", TEAL).pack(anchor="w", padx=24, pady=(10, 2))
            for name, fn in visible:
                b = tk.Button(side, text="   " + name, command=lambda n=name, f=fn: self.show(n, f),
                              bg=TEAL, fg="#DCFCE7", relief="flat", anchor="w",
                              font=("Segoe UI", 11), padx=14, pady=8, cursor="hand2",
                              activebackground=GREEN, activeforeground="white")
                b.pack(fill="x", padx=12, pady=2)
                self.nav_buttons[name] = b
        # Logout is always visible: sidebar bottom (every page) + page header.
        self.logout_button(side).pack(side="bottom", fill="x", padx=12, pady=(6, 16))
        self.label(side, f"{self.user['username']}  ({self.user['role']})", 10, True, "white", TEAL).pack(side="bottom", pady=(0, 2))
        self.label(side, "Sample prices = setup estimates\nEdit before selling", 8, False, "#8FD8BE", TEAL,
                   justify="center").pack(side="bottom", pady=(0, 8))
        self.content = tk.Frame(self, bg=BG)
        self.content.pack(side="left", fill="both", expand=True)
        self.bind_all("<ButtonPress>", self._touch_session, add="+")
        self.bind_all("<KeyPress>", self._touch_session, add="+")
        self._touch_session()
        self.show("Dashboard", self.page_dashboard)

    def show(self, name, builder, page_filter=None):
        if not self.user:
            return                      # logged out: no page is reachable
        if name not in self.nav_buttons:
            messagebox.showwarning("Al Shifa", "You do not have permission for that section.")
            return
        self.current_page = name
        self.page_filter = dict(page_filter or {})
        for n, b in self.nav_buttons.items():
            b.configure(bg=GREEN if n == name else TEAL, fg="white" if n == name else "#DCFCE7",
                        font=("Segoe UI", 11, "bold" if n == name else "normal"))
        for w in self.content.winfo_children():
            w.destroy()
        builder(self.content)

    def header(self, parent, title, sub):
        top = tk.Frame(parent, bg=BG); top.pack(fill="x", padx=28, pady=(20, 14))
        left = tk.Frame(top, bg=BG); left.pack(side="left", fill="x", expand=True)
        self.label(left, title, 24, True, INK, BG).pack(anchor="w")
        self.label(left, sub, 11, False, MUTED, BG).pack(anchor="w", pady=(2, 0))
        if self.user:
            self.logout_button(top).pack(side="right", padx=(12, 0))
            self.label(top, f"{self.user['username']}\n({self.user['role']})", 10, True,
                       MUTED, BG, justify="right").pack(side="right")

    def kpi_row(self, parent, items):
        """items: (label, value, sub) or (label, value, sub, target) where
        target = (nav_name, builder, page_filter) — clicking the box opens
        that screen auto-filtered to the corresponding records, like Flash
        Fiber. Boxes the role cannot open are not clickable."""
        row = tk.Frame(parent, bg=BG); row.pack(fill="x", padx=22)
        for item in items:
            label, value, sub = item[:3]
            target = item[3] if len(item) > 3 else None
            clickable = bool(target and target[0] in self.nav_buttons)
            card = tk.Frame(row, bg=CARD, padx=18, pady=14, highlightbackground="#BBF7D0",
                            highlightthickness=1, cursor="hand2" if clickable else "")
            card.pack(side="left", fill="x", expand=True, padx=6)
            self.label(card, label, 10, True, MUTED, CARD).pack(anchor="w")
            self.label(card, value, 20, True, INK, CARD).pack(anchor="w")
            hint = "  •  click to view ›" if clickable else ""
            self.label(card, sub + hint, 9, False, BLUE if clickable else MUTED, CARD).pack(anchor="w")
            if clickable:
                flt = target[2] if len(target) > 2 else None
                for w in [card] + list(card.winfo_children()):
                    w.bind("<Button-1>", lambda e, t=target, f=flt: self.show(t[0], t[1], f))
                    w.bind("<Enter>", lambda e, c=card: c.configure(highlightbackground=GREEN, highlightthickness=2))
                    w.bind("<Leave>", lambda e, c=card: c.configure(highlightbackground="#BBF7D0", highlightthickness=1))

    def filter_banner(self, parent, text, clear_target):
        """Banner on a filtered screen: what is shown + one-click clear."""
        bar = tk.Frame(parent, bg="#DBEAFE", padx=16, pady=8)
        bar.pack(fill="x", padx=28, pady=(0, 12))
        self.label(bar, text, 11, True, BLUE, "#DBEAFE").pack(side="left")
        self.button(bar, "Show all", lambda: self.show(clear_target[0], clear_target[1]),
                    BLUE, size=10).pack(side="right")

    # ---------- pages ----------
    def page_dashboard(self, p):
        self.header(p, "Dashboard", "Today at a glance — click any box to open the corresponding records")
        d = self.store.dashboard()
        # Safety boxes (were one dead banner; now each opens its records)
        self.kpi_row(p, [("⚠ Quarantined / recalled / expired", str(d['quarantined']),
                          "batches NOT sellable",
                          ("Expiry & Recall", self.page_expiry, {"expiry_state": "quarantined"})),
                         ("⚠ Near expiry (30 days)", str(d['near_expiry_batches']),
                          "FEFO action list",
                          ("Expiry & Recall", self.page_expiry, {"expiry_bucket": 30})),
                         ("Owed quantity", f"{d['owed_qty']} units",
                          "prescriptions still owed",
                          ("Prescriptions (Optional)", self.page_prescriptions, {"rx": "owed"}))])
        tk.Frame(p, bg=BG, height=12).pack()
        self.kpi_row(p, [("Today's sales", f"Rs {d['today_sales']:,.0f}", f"{d['today_invoices']} invoices today",
                          ("Invoice & Print", self.page_invoice, {"sales": "today"})),
                         ("Products in catalogue", f"{d['products']:,}", "approx. 1,000-product plan",
                          ("Inventory", self.page_inventory, {"inventory": "all"})),
                         ("Low-stock / reorder", str(d['low_stock']), "at or below minimum stock",
                          ("Inventory", self.page_inventory, {"inventory": "low_stock"})),
                         ("Near-expiry batches", str(d['near_expiry_batches']), "expiring in 0-30 days",
                          ("Expiry & Recall", self.page_expiry, {"expiry_bucket": 30}))])
        tk.Frame(p, bg=BG, height=12).pack()
        gate = "ON (compliance)" if d['require_prescription'] else "OFF — no prescription required"
        self.kpi_row(p, [("Owner alerts (unseen)", str(d['unseen_alerts']),
                          "price changes, voids, variance",
                          ("Reports", self.page_reports, {"reports": "alerts"})),
                         ("Credit outstanding", f"Rs {d['credit_outstanding']:,.0f}",
                          "credit sales to collect",
                          ("Invoice & Print", self.page_invoice, {"sales": "credit"})),
                         ("Prescription gate", gate, "owner rule at POS",
                          ("Settings & Logo", self.page_settings, {"settings": "compliance"}))])
        tk.Frame(p, bg=BG, height=12).pack()
        counter_items = []
        for c in d.get("counters", [])[:4]:
            state = f"OPEN by {c['open_by']}" if c.get("open_by") else c["status"].upper()
            counter_items.append((f"{c['code']} · {c['name']}", state,
                                  f"today Rs {c['today_sales']:,.0f} · {c['today_invoices']} invoices",
                                  ("Counters & Shifts", self.page_counters, {"counter_id": c["id"]})))
        if counter_items:
            self.kpi_row(p, counter_items)
        self.label(p, "Recent sales — click a row to open that invoice", 14, True).pack(anchor="w", padx=28, pady=(18, 4))
        box = tk.Frame(p, bg=CARD); box.pack(fill="both", expand=True, padx=28, pady=(0, 24))
        t = self.tree(box, ["ID","Invoice","Customer","Cashier","Payment","Total","Time"],
                      [45,120,230,140,130,130,190], 8)
        for s_ in d["recent_sales"]:
            t.insert("", "end", values=[s_["id"], s_["invoice_no"], s_["customer_name"], s_["cashier"],
                                        s_["payment_method"], f"Rs {s_['total']:,.2f}", s_["created_at"]])
        def open_invoice(_e=None):
            sel = t.selection()
            if sel:
                self.show("Invoice & Print", self.page_invoice,
                          {"sale_id": int(t.item(sel[0], "values")[0])})
        t.bind("<Double-Button-1>", open_invoice)
        t.bind("<<TreeviewSelect>>", open_invoice)

    def page_pos(self, p):
        self.header(p, "POS Billing Counter",
                    "Scan barcode or search brand / generic / Roman-Urdu synonym — FEFO batch allocated automatically")
        self._shift_bar(p)
        top = tk.Frame(p, bg=BG); top.pack(fill="x", padx=28)
        self.pos_search_var = tk.StringVar(value="Panadol")
        self.pos_search = self.entry(top, 52, textvariable=self.pos_search_var)
        self.pos_search.pack(side="left", ipady=6)
        self.button(top, "F2  Search", self._pos_search, BLUE).pack(side="left", padx=8)
        # Live hashed-index search: every character typed/erased updates
        # results immediately (no button, no Enter needed).
        self.pos_search_var.trace_add("write", lambda *_: self._pos_search())
        self.pos_search.bind("<Down>", lambda e: self._pos_focus_results())
        self.pos_search_status = self.label(
            p, "Live search: type and results update per character (hashed index)",
            10, False, MUTED)
        self.pos_search_status.pack(anchor="w", padx=28, pady=(4, 0))
        self.label(top, "Qty:", 11, True).pack(side="left", padx=(16, 4))
        self.pos_qty = tk.Spinbox(top, from_=1, to=10000, width=8, font=("Segoe UI", 11))
        self.pos_qty.pack(side="left", ipady=4)
        self.pos_unit_mode = ttk.Combobox(top, values=["Unit", "Strip (10)", "Box/Pack"],
                                          state="readonly", width=11, font=("Segoe UI", 11))
        self.pos_unit_mode.set("Unit"); self.pos_unit_mode.pack(side="left", padx=6)
        self.button(top, "Add to cart", self._pos_add).pack(side="left", padx=8)
        mid = tk.Frame(p, bg=BG); mid.pack(fill="both", expand=True, padx=28, pady=12)
        left = tk.Frame(mid, bg=CARD); left.pack(side="left", fill="both", expand=True)
        self.label(left, "Results — strength, form, company, sellable stock, expiry", 12, True, INK, CARD).pack(anchor="w", padx=10, pady=8)
        self.pos_results = self.tree(left, ["ID","Medicine","Company","Stock","Nearest expiry","Pack price (est.)","Flags"],
                                     [40,215,100,60,95,125,85], 13)
        right = tk.Frame(mid, bg=CARD, width=365); right.pack(side="right", fill="y", padx=(14, 0))
        right.pack_propagate(False)
        self.label(right, "Current bill", 15, True, INK, CARD).pack(anchor="w", padx=14, pady=5)
        self.cart_tree = self.tree(right, ["Medicine","Qty","Amount"], [170,45,90], 4)
        form = tk.Frame(right, bg=CARD); form.pack(fill="x", padx=14)
        self.pos_fields = {}
        for label, key, default in [("Customer", "customer", "Walk-in"), ("Discount %", "discount", "0"),
                                    ("Discount reason", "discount_reason", ""),
                                    ("Paid (Rs)", "paid", "0"), ("Payment ref", "ref", ""),
                                    ("Prescription ID (optional)", "rx", "")]:
            self.label(form, label, 10, True, MUTED, CARD).pack(anchor="w", pady=(3, 0))
            e = self.entry(form, 34); e.insert(0, default); e.pack(fill="x", ipady=2)
            self.pos_fields[key] = e
        self.label(form, "Payment method", 10, True, MUTED, CARD).pack(anchor="w", pady=(4, 0))
        self.pos_payment = ttk.Combobox(form, values=["Cash","Card","EasyPaisa","JazzCash","Credit"],
                                        state="readonly", font=("Segoe UI", 11))
        self.pos_payment.set("Cash"); self.pos_payment.pack(fill="x", ipady=3)
        self.cart_total = self.label(right, "GRAND TOTAL  Rs 0.00", 15, True, GREEN, CARD)
        self.cart_total.pack(anchor="w", padx=14, pady=7)
        btnrow = tk.Frame(right, bg=CARD); btnrow.pack(fill="x", padx=14, pady=(0, 12))
        self.button(btnrow, "F9  Checkout & Print", self._pos_checkout).pack(side="left", fill="x", expand=True)
        self.button(btnrow, "Clear", self._pos_clear, "#E7F2EC", "#14532D").pack(side="left", padx=(8, 0))
        self.pos_results.bind("<Return>", lambda e: self._pos_add())
        self.pos_results.bind("<Double-Button-1>", lambda e: self._pos_add())
        self._pos_search(); self._cart_refresh()
        self.bind("<F2>", lambda e: self._pos_search())
        self.bind("<F9>", lambda e: self._pos_checkout())

    def _pos_focus_results(self):
        kids = self.pos_results.get_children()
        if kids:
            self.pos_results.selection_set(kids[0]); self.pos_results.focus(kids[0])
            self.pos_results.focus_set()
        return "break"

    def _pos_search(self):
        if not hasattr(self, "pos_results") or not self.pos_results.winfo_exists():
            return
        for i in self.pos_results.get_children():
            self.pos_results.delete(i)
        rows = self.store.search_products(self.pos_search_var.get(), 60)
        if hasattr(self, "pos_search_status") and self.pos_search_status.winfo_exists():
            self.pos_search_status.configure(
                text=f"Live hashed-index search: {len(rows)} result(s) in "
                     f"{self._fmt_ns(self.store.last_search_ns)} — updates per character")
        for r in rows:
            flags = " ".join(x for x, on in [("Rx", r["rx_required"]), ("CONTROLLED", r["schedule"]=="controlled"),
                                             ("ANTIBIOTIC", r["schedule"]=="antibiotic"),
                                             ("COLD-CHAIN", r["cold_chain"])] if on)
            self.pos_results.insert("", "end", values=[r["id"], r["brand"], r["company"], r["sellable"],
                                                       r["nearest_expiry"] or "—",
                                                       f"Rs {r['sale_price']:,.0f}/{r['pack_size']}", flags])

    def _pos_add(self):
        sel = self.pos_results.selection()
        if not sel:
            messagebox.showinfo("Al Shifa", "Select a medicine first"); return
        vals = self.pos_results.item(sel[0], "values")
        pid, name = int(vals[0]), vals[1]
        try:
            qty = int(self.pos_qty.get())
        except ValueError:
            self.err(DomainError("Quantity must be a whole number")); return
        prod = self.store.search_products(name, 5)
        row = next((r for r in prod if r["id"] == pid), None)
        rate = row["sale_price"]/row["units_per_pack"] if row else 0
        if row:  # box/strip/unit: convert chosen mode to units
            tiers = self.store.pricing_tiers(row)
            mode = self.pos_unit_mode.get()
            per = tiers["strip_units"] if mode.startswith("Strip") else (
                tiers["box_units"] if mode.startswith("Box") else 1)
            qty = qty * per
        for line in self.cart:
            if line["product_id"] == pid:
                line["qty"] += qty; break
        else:
            self.cart.append({"product_id": pid, "name": name, "qty": qty, "rate": rate})
        self._cart_refresh()

    def _cart_refresh(self):
        if not hasattr(self, "cart_tree"):
            return
        for i in self.cart_tree.get_children():
            self.cart_tree.delete(i)
        total = 0
        for line in self.cart:
            amt = line["qty"] * line["rate"]; total += amt
            self.cart_tree.insert("", "end", values=[line["name"], line["qty"], f"Rs {amt:,.2f}"])
        self.cart_total.configure(text=f"GRAND TOTAL  Rs {total:,.2f}")

    def _pos_clear(self):
        self.cart = []; self._cart_refresh()

    def _pos_checkout(self):
        shift = self.store.current_shift(self.user["username"])
        if not shift:
            messagebox.showwarning("Al Shifa",
                "Open your counter shift first (Counters & Shifts or the shift bar above).")
            return
        try:
            f = self.pos_fields
            sale = self.store.checkout(
                self.user["username"], self.user["role"],
                [{"product_id": l["product_id"], "qty": l["qty"]} for l in self.cart],
                customer_name=f["customer"].get() or "Walk-in",
                discount_pct=float(f["discount"].get() or 0),
                discount_reason=f["discount_reason"].get(),
                payment_method=self.pos_payment.get(),
                paid=float(f["paid"].get() or 0), payment_ref=f["ref"].get(),
                prescription_id=int(f["rx"].get()) if f["rx"].get().strip() else None,
                idempotency_key=uuid.uuid4().hex,
                counter_id=shift["counter_id"], shift_id=shift["id"])
        except (DomainError, ValueError) as e:
            self.err(e); return
        self.current_sale = sale
        self.cart = []
        settings = self.store.get_settings()
        paper = settings.get("paper", "A4")
        out = os.path.join(BASE, "invoices", f"{sale['invoice_no']}-{paper}.pdf")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        save_invoice_pdf(sale, settings, out, paper, LOGO_JPG,
                         sample=settings.get("sample_data") == "1")
        ok, detail = print_pdf(out)
        self.store.record_print_job(sale["id"], paper, "printed" if ok else "failed", detail)
        messagebox.showinfo("Al Shifa",
                            f"Invoice {sale['invoice_no']}  Total Rs {sale['total']:,.2f}  Change Rs {sale['change']:,.2f}\n"
                            f"PDF saved: {out}\nPrint: {detail}")
        self.show("Invoice & Print", self.page_invoice, {"sale_id": sale["id"]})

    def page_invoice(self, p):
        self.header(p, "Invoice, Logo & Printing",
                    "One sale, identical on A4, 80 mm thermal and PDF — print failure is never hidden")
        mode = self.page_filter.get("sales")
        labels = {"today": "Showing: today's invoices only",
                  "credit": "Showing: credit sales only (amount to collect)",
                  "discounted": "Showing: discounted invoices only"}
        if self.page_filter.get("sale_id"):
            self.filter_banner(p, "Showing: the invoice you clicked on the dashboard",
                               ("Invoice & Print", self.page_invoice))
        elif mode in labels:
            self.filter_banner(p, labels[mode], ("Invoice & Print", self.page_invoice))
        mid = tk.Frame(p, bg=BG); mid.pack(fill="both", expand=True, padx=28, pady=(0, 24))
        left = tk.Frame(mid, bg=CARD, width=475); left.pack(side="left", fill="y"); left.pack_propagate(False)
        self.label(left, "Sales history — reprint = COPY (logged)", 12, True, INK, CARD).pack(anchor="w", padx=12, pady=10)
        self.inv_tree = self.tree(left, ["ID","Invoice","Customer","Total","Payment"], [42,100,145,100,95], 16)
        mode = self.page_filter.get("sales", "all")
        sales = self.store.list_sales_filtered(mode, 200)
        if self.page_filter.get("sale_id"):
            sales = [x for x in self.store.list_sales(200)
                     if x["id"] == self.page_filter["sale_id"]] or sales
        for s in sales:
            self.inv_tree.insert("", "end", values=[s["id"], s["invoice_no"], s["customer_name"],
                                                    f"Rs {s['total']:,.2f}", s["payment_method"]])
        self.inv_tree.bind("<<TreeviewSelect>>", lambda e: self._invoice_preview())
        right = tk.Frame(mid, bg=CARD); right.pack(side="right", fill="both", expand=True, padx=(14, 0))
        try:
            img = tk.PhotoImage(file=LOGO_PNG).subsample(4, 4)
            lbl = tk.Label(right, image=img, bg="white"); lbl.image = img; lbl.pack(anchor="w", padx=16, pady=12)
        except tk.TclError:
            pass
        self.inv_preview = tk.Text(right, font=("Consolas", 11), height=14, relief="flat", bg=CARD)
        self.inv_preview.pack(fill="both", expand=True, padx=16)
        controls = tk.Frame(right, bg=CARD); controls.pack(fill="x", padx=16, pady=12)
        self.inv_paper = tk.StringVar(value=self.store.get_settings().get("paper", "A4"))
        tk.Radiobutton(controls, text="A4", variable=self.inv_paper, value="A4", bg=CARD,
                       font=("Segoe UI", 11)).pack(side="left")
        tk.Radiobutton(controls, text="80 mm thermal", variable=self.inv_paper, value="thermal",
                       bg=CARD, font=("Segoe UI", 11)).pack(side="left", padx=10)
        self.button(controls, "Print invoice", lambda: self._invoice_print(False)).pack(side="left", padx=6)
        self.button(controls, "Save PDF", lambda: self._invoice_print(False, save_only=True), BLUE).pack(side="left", padx=6)
        self.button(controls, "Reprint = COPY", lambda: self._invoice_print(True), "#FEF3C7", "#92400E").pack(side="left", padx=6)
        ret = tk.Frame(right, bg="#F0FDF4", padx=12, pady=10); ret.pack(fill="x", padx=16, pady=(0, 14))
        self.label(ret, "Return against selected invoice / void bill", 11, True, INK, "#F0FDF4").pack(anchor="w")
        row = tk.Frame(ret, bg="#F0FDF4"); row.pack(fill="x", pady=6)
        self.label(row, "Medicine (name part):", 10, True, MUTED, "#F0FDF4").pack(side="left")
        self.ret_name = self.entry(row, 22); self.ret_name.pack(side="left", padx=6, ipady=3)
        self.label(row, "Qty:", 10, True, MUTED, "#F0FDF4").pack(side="left")
        self.ret_qty = self.entry(row, 7); self.ret_qty.insert(0, "1"); self.ret_qty.pack(side="left", padx=6, ipady=3)
        self.ret_sealed = tk.BooleanVar(value=True)
        tk.Checkbutton(row, text="Sealed (restock)", variable=self.ret_sealed, bg="#F0FDF4",
                       font=("Segoe UI", 10)).pack(side="left", padx=6)
        row2 = tk.Frame(ret, bg="#F0FDF4"); row2.pack(fill="x", pady=(0, 4))
        self.button(row2, "Process return", self._return_selected, BLUE).pack(side="left")
        self.button(row2, "Void selected bill", self._void_selected, "#FEF3C7", "#92400E").pack(side="left", padx=8)
        if self.page_filter.get("sale_id"):
            try:
                self._invoice_preview(sale=self.store.get_sale(self.page_filter["sale_id"]))
            except DomainError:
                pass
        elif self.current_sale:
            self._invoice_preview(sale=self.current_sale)

    def _selected_sale(self):
        sel = self.inv_tree.selection()
        if sel:
            return self.store.get_sale(int(self.inv_tree.item(sel[0], "values")[0]))
        return self.current_sale

    def _invoice_preview(self, sale=None):
        sale = sale or self._selected_sale()
        if not sale:
            return
        self.current_sale = sale
        settings = self.store.get_settings()
        lines = [settings.get("store_name", "Al Shifa Medical Company")]
        for k in ("store_address","store_phone","drug_licence","qualified_person","ntn"):
            if settings.get(k):
                lines.append(settings[k])
        lines += [f"INVOICE {sale['invoice_no']}   {sale['created_at']}",
                  f"Customer: {sale['customer_name']}   Cashier: {sale['cashier']}", "-" * 72]
        for it in sale["items"]:
            lines.append(f"{it['product_name'][:38]:38} {it['batch_no']:10} Exp {it['expiry']}  "
                         f"x{it['qty']:<5} Rs {it['amount']:,.2f}")
        lines += ["-" * 72, f"Subtotal Rs {sale['subtotal']:,.2f}   Discount Rs {sale['discount']:,.2f}",
                  f"GRAND TOTAL Rs {sale['total']:,.2f}   Paid Rs {sale['paid']:,.2f}   Change Rs {sale['change']:,.2f}",
                  f"Payment: {sale['payment_method']} {sale['payment_ref'] or ''}",
                  "Check batch and expiry at counter. Keep invoice for returns."]
        if settings.get("sample_data") == "1":
            lines.append("SAMPLE / DEMO DATA - NOT A LEGAL TAX INVOICE")
        self.inv_preview.delete("1.0", "end")
        self.inv_preview.insert("1.0", "\n".join(lines))

    def _invoice_print(self, copy, save_only=False):
        sale = self._selected_sale()
        if not sale:
            messagebox.showinfo("Al Shifa", "Select an invoice first"); return
        paper = self.inv_paper.get()
        settings = self.store.get_settings()
        out = os.path.join(BASE, "invoices",
                           f"{sale['invoice_no']}-{paper}{'-COPY' if copy else ''}.pdf")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        save_invoice_pdf(sale, settings, out, paper, LOGO_JPG, copy=copy,
                         sample=settings.get("sample_data") == "1")
        if save_only:
            messagebox.showinfo("Al Shifa", f"PDF saved with logo embedded:\n{out}")
            return
        ok, detail = print_pdf(out)
        self.store.record_print_job(sale["id"], paper, "printed" if ok else "failed", detail)
        messagebox.showinfo("Al Shifa", f"{detail}\nPDF kept at:\n{out}")

    def _return_selected(self):
        sale = self._selected_sale()
        if not sale:
            messagebox.showinfo("Al Shifa", "Select an invoice first"); return
        try:
            out = self.store.return_by_invoice(self.user["username"], self.user["role"],
                                               sale["invoice_no"], self.ret_name.get(),
                                               int(self.ret_qty.get()), self.ret_sealed.get(),
                                               "counter return")
            messagebox.showinfo("Al Shifa", f"Refund Rs {out['refund']:,.2f}  Restocked: {out['restocked']}")
        except (DomainError, ValueError) as e:
            self.err(e)

    def _void_selected(self):
        sale = self._selected_sale()
        if not sale:
            messagebox.showinfo("Al Shifa", "Select an invoice first"); return
        try:
            self.store.void_sale(self.user["username"], self.user["role"], sale["id"],
                                 "voided at counter (owner alert logged)")
            messagebox.showinfo("Al Shifa", f"{sale['invoice_no']} voided, stock restored, owner alert logged")
            self.show("Invoice & Print", self.page_invoice)
        except DomainError as e:
            self.err(e)

    def page_inventory(self, p):
        self.header(p, "Inventory & Catalogue",
                    f"{self.store.product_count():,} products — every batch has its own expiry, MRP and state. "
                    "Starter prices are setup estimates.")
        if self.page_filter.get("inventory") == "low_stock":
            self.filter_banner(p, "Showing: low-stock / reorder products only "
                                  "(sellable at or below minimum stock)",
                               ("Inventory", self.page_inventory))
        top = tk.Frame(p, bg=BG); top.pack(fill="x", padx=28)
        self.inv_search_var = tk.StringVar()
        self.inv_search = self.entry(top, 28, textvariable=self.inv_search_var)
        self.inv_search.pack(side="left", ipady=6)
        self.button(top, "Search", self._inv_refresh, BLUE).pack(side="left", padx=8)
        self.inv_search_var.trace_add("write", lambda *_: self._inv_refresh())
        self.inv_search_status = self.label(
            p, "Live search: type and results update per character (hashed index)",
            10, False, MUTED)
        self.inv_search_status.pack(anchor="w", padx=28, pady=(4, 0))
        self._inv_low_cache = None
        self.label(top, "New pack price (Rs):", 11, True).pack(side="left", padx=(16, 4))
        self.inv_price = self.entry(top, 14); self.inv_price.pack(side="left", ipady=4)
        self.button(top, "Edit price", self._inv_edit_price).pack(side="left", padx=8)
        self.button(top, "All products", lambda: self.show("Inventory", self.page_inventory,
                    {"inventory": "all"}), BLUE).pack(side="left", padx=8)
        self.button(top, "Low-stock only", lambda: self.show("Inventory", self.page_inventory,
                    {"inventory": "low_stock"}), BLUE).pack(side="left", padx=8)
        box = tk.Frame(p, bg=CARD); box.pack(fill="both", expand=True, padx=28, pady=12)
        self.inv_products = self.tree(box, ["ID","Code","Medicine","Generic","Company","Category","Stock","Pack price (est.)","Schedule"],
                                      [45,85,255,165,130,140,70,120,110], 16)
        add = tk.Frame(p, bg=CARD, padx=14, pady=10); add.pack(fill="x", padx=28, pady=(0, 22))
        self.label(add, "Add product:", 11, True, INK, CARD).pack(side="left")
        self.add_fields = {}
        for label, key, w in [("Brand name","brand",18),("Generic","generic",15),
                              ("Company","company",13),("Pack price Rs","sale_price",9)]:
            self.label(add, label, 10, True, MUTED, CARD).pack(side="left", padx=(12, 4))
            e = self.entry(add, w); e.pack(side="left", ipady=3); self.add_fields[key] = e
        self.button(add, "Add", self._inv_add).pack(side="left", padx=12)
        self._inv_refresh()

    def _inv_refresh(self):
        if not hasattr(self, "inv_products") or not self.inv_products.winfo_exists():
            return
        for i in self.inv_products.get_children():
            self.inv_products.delete(i)
        query = self.inv_search_var.get().strip()
        if self.page_filter.get("inventory") == "low_stock":
            if getattr(self, "_inv_low_cache", None) is None:
                self._inv_low_cache = self.store.low_stock_reorder(500)
            rows = self._inv_low_cache
            if query:
                q = query.lower()
                rows = [r for r in rows if q in (r["brand"] + r["generic"] + r["company"]).lower()]
            for r in rows:
                self.inv_products.insert("", "end", values=[
                    r["id"], r["code"], r["brand"], r["generic"], r["company"],
                    f"REORDER {r['suggested_reorder_units']} units", r["sellable"],
                    f"Rs {r['sale_price']:,.0f}", f"min {r['min_stock']}"])
            return
        rows = self.store.search_products(query, 120)
        if hasattr(self, "inv_search_status") and self.inv_search_status.winfo_exists():
            self.inv_search_status.configure(
                text=f"Live hashed-index search: {len(rows)} result(s) in "
                     f"{self._fmt_ns(self.store.last_search_ns)} — updates per character")
        for r in rows:
            self.inv_products.insert("", "end", values=[r["id"], r["code"], r["brand"], r["generic"],
                                                        r["company"], r["category"], r["sellable"],
                                                        f"Rs {r['sale_price']:,.0f}", r["schedule"]])

    def _inv_edit_price(self):
        sel = self.inv_products.selection()
        if not sel:
            messagebox.showinfo("Al Shifa", "Select a product first"); return
        try:
            self.store.edit_price(self.user["username"], self.user["role"],
                                  int(self.inv_products.item(sel[0], "values")[0]),
                                  float(self.inv_price.get()), "owner price check")
        except (DomainError, ValueError) as e:
            self.err(e); return
        self._inv_refresh()

    def _inv_add(self):
        try:
            data = {k: e.get() for k, e in self.add_fields.items()}
            data["sale_price"] = float(data["sale_price"])
            self.store.add_product(self.user["username"], self.user["role"], data)
        except (DomainError, ValueError) as e:
            self.err(e); return
        self._inv_refresh()

    def _low_stock_popup(self):
        win = tk.Toplevel(self); win.title("Low-stock reorder list"); win.geometry("980x560")
        win.configure(bg=BG)
        self.label(win, "Low-stock reorder list — sellable at/below minimum, suggested reorder quantity",
                   14, True).pack(anchor="w", padx=16, pady=12)
        box = tk.Frame(win, bg=CARD); box.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        t = self.tree(box, ["Medicine","Company","Sellable","Min stock","Reorder (units)","Pack","Last supplier"],
                      [300,140,90,90,130,110,180], 20)
        for r in self.store.low_stock_reorder(200):
            t.insert("", "end", values=[r["brand"], r["company"], r["sellable"], r["min_stock"],
                                        r["suggested_reorder_units"], r["pack_size"], r["supplier"] or "—"])

    def page_expiry(self, p):
        self.header(p, "Expiry, Quarantine & Recall", "Value at risk before it becomes a loss")
        rep = self.store.expiry_report()
        self.kpi_row(p, [(f"Expiring {rep['buckets'][d]['label']}", f"Rs {rep['buckets'][d]['value']:,.0f}",
                          f"{rep['buckets'][d]['batches']} batches",
                          ("Expiry & Recall", self.page_expiry, {"expiry_bucket": d}))
                         for d in (30, 60, 90)] +
                        [("Quarantined batches", str(self.store.dashboard()["quarantined"]),
                          "never sellable",
                          ("Expiry & Recall", self.page_expiry, {"expiry_state": "quarantined"}))])
        bucket = self.page_filter.get("expiry_bucket")
        state = self.page_filter.get("expiry_state")
        if state == "quarantined":
            self.filter_banner(p, "Showing: quarantined / recalled / expired batches only",
                               ("Expiry & Recall", self.page_expiry))
            rows = self.store.expiry_rows(state="quarantined")
            heading = "Quarantined / recalled / expired — never sellable"
        elif bucket in (30, 60, 90):
            lo = {30: 0, 60: 31, 90: 61}[bucket]
            self.filter_banner(p, f"Showing: batches expiring in {lo}-{bucket} days only",
                               ("Expiry & Recall", self.page_expiry))
            rows = self.store.expiry_rows(bucket=bucket)
            heading = f"Expiring in {lo}-{bucket} days — FEFO action list"
        else:
            rows = rep["rows"]
            heading = "FEFO action list — earliest expiry first (next 90 days)"
        box = tk.Frame(p, bg=CARD); box.pack(fill="both", expand=True, padx=28, pady=14)
        self.label(box, heading, 12, True, INK, CARD).pack(anchor="w", padx=10, pady=8)
        t = self.tree(box, ["Medicine","Batch","Expiry","Qty (units)","State","Company"],
                      [360,140,140,140,160,200], 16)
        for r in rows:
            t.insert("", "end", values=[r["brand"], r["batch_no"], r["expiry"], r["qty_units"],
                                        r["state"], r["company"]])
        self.label(p, "Recall: enter authority alert in code/API or quarantine the batch — matching stock stops selling instantly, "
                      "affected sales are listed, closure needs pharmacist sign-off.", 10, False, MUTED).pack(anchor="w", padx=28, pady=(0, 20))

    def page_prescriptions(self, p):
        self.header(p, "Prescriptions (Optional)",
                    "Optional record only — NOT required to sell any medicine at POS (owner rule). "
                    "Received → pharmacist-verified → filling → ready → handed out")
        if self.page_filter.get("rx") == "owed":
            self.filter_banner(p, "Showing: prescriptions with owed quantity only",
                               ("Prescriptions (Optional)", self.page_prescriptions))
        form = tk.Frame(p, bg=CARD, padx=16, pady=12); form.pack(fill="x", padx=28)
        self.rx_fields = {}
        for label, key, w in [("Patient","patient",30),("Prescriber","prescriber",30),("Reference","reference",22)]:
            self.label(form, label, 10, True, MUTED, CARD).pack(side="left", padx=(0, 6))
            e = self.entry(form, w); e.pack(side="left", padx=(0, 16), ipady=4); self.rx_fields[key] = e
        self.button(form, "Create prescription", self._rx_create).pack(side="left")
        self.button(form, "Advance selected status", self._rx_advance, BLUE).pack(side="left", padx=8)
        box = tk.Frame(p, bg=CARD); box.pack(fill="both", expand=True, padx=28, pady=14)
        self.rx_tree = self.tree(box, ["ID","Patient","Prescriber","Reference","Status","Owed qty","Date"],
                                 [55,220,220,150,190,100,130], 16)
        self._rx_refresh()

    def _rx_refresh(self):
        for i in self.rx_tree.get_children():
            self.rx_tree.delete(i)
        rows = self.store.list_prescriptions()
        if self.page_filter.get("rx") == "owed":
            rows = [r for r in rows if r["owed"] > 0]
        for r in rows:
            self.rx_tree.insert("", "end", values=[r["id"], r["patient"], r["prescriber"], r["reference"],
                                                   r["status"], r["owed"], r["rx_date"]])

    def _rx_create(self):
        try:
            rid = self.store.create_prescription(self.user["username"], self.rx_fields["patient"].get(),
                                                 self.rx_fields["prescriber"].get(),
                                                 self.rx_fields["reference"].get())
            messagebox.showinfo("Al Shifa", f"Prescription ID {rid} created — optional: attach this ID at POS if you want it on the sale record")
        except DomainError as e:
            self.err(e); return
        self._rx_refresh()

    def _rx_advance(self):
        sel = self.rx_tree.selection()
        if not sel:
            messagebox.showinfo("Al Shifa", "Select a prescription first"); return
        try:
            nxt = self.store.advance_prescription(self.user["username"], self.user["role"],
                                                  int(self.rx_tree.item(sel[0], "values")[0]))
            messagebox.showinfo("Al Shifa", f"Status: {nxt}")
        except DomainError as e:
            self.err(e); return
        self._rx_refresh()

    def page_controlled(self, p):
        self.header(p, "Controlled-Medicine Register",
                    "Generated at the moment of sale — running balance, no silent back-dating")
        box = tk.Frame(p, bg=CARD); box.pack(fill="both", expand=True, padx=28, pady=(0, 12))
        t = self.tree(box, ["Time","Patient","Prescriber","Medicine","Batch","Qty","Balance after","Qualified person"],
                      [145,165,165,245,95,55,110,140], 14)
        for r in self.store.controlled_register():
            t.insert("", "end", values=[r["created_at"], r["patient"], r["prescriber"], r["product_name"],
                                        r["batch_no"], r["qty"], r["balance_after"], r["qualified_person"]])
        rec = tk.Frame(p, bg="#ECFDF5", padx=16, pady=12); rec.pack(fill="x", padx=28, pady=(0, 22))
        lines = ["Daily reconciliation (on-hand vs sold through register):"]
        for r in self.store.controlled_reconciliation()[:8]:
            lines.append(f"• {r['brand']}: on hand {r['on_hand']} units, sold via register {r['sold']}")
        if len(lines) == 1:
            lines.append("• No controlled products stocked yet")
        self.label(rec, "\n".join(lines), 11, False, "#065F46", "#ECFDF5", justify="left").pack(anchor="w")

    def page_reports(self, p):
        self.header(p, "Reports & Accountability",
                    "Profit stays honest about discounts, refunds, expenses and stock value")
        r = self.store.reports_summary()
        self.kpi_row(p, [("Total sales", f"Rs {r['sales']:,.0f}", f"{r['invoices']} invoices",
                          ("Invoice & Print", self.page_invoice, {"sales": "all"})),
                         ("Discounts given", f"Rs {r['discounts']:,.0f}", "discounted invoices",
                          ("Invoice & Print", self.page_invoice, {"sales": "discounted"})),
                         ("Refunds", f"Rs {r['refunds']:,.0f}", "returns by invoice/batch",
                          ("Reports", self.page_reports, {"reports": "refunds"})),
                         ("Stock value (MRP est.)", f"Rs {r['stock_value_mrp']:,.0f}",
                          f"cost Rs {r['stock_value_cost']:,.0f}",
                          ("Inventory", self.page_inventory, {"inventory": "all"}))])
        if self.page_filter.get("reports") in ("alerts", "refunds"):
            kind = self.page_filter["reports"]
            self.filter_banner(p, "Showing: owner alerts" if kind == "alerts"
                               else "Showing: refunds / returns detail",
                               ("Reports", self.page_reports))
            detail = tk.Frame(p, bg="#FFFBEB" if kind == "alerts" else CARD, padx=16, pady=10)
            detail.pack(fill="x", padx=28, pady=(0, 12))
            if kind == "alerts":
                self.label(detail, "Owner alerts (newest first)", 12, True, "#92400E", "#FFFBEB").pack(anchor="w")
                for a in self.store.owner_alerts(30):
                    mark = "● " if not a["seen"] else "○ "
                    self.label(detail, f"{mark}{a['ts']}  [{a['kind']}]  {a['detail']}",
                               10, False, "#92400E", "#FFFBEB").pack(anchor="w")
                if not self.store.owner_alerts(1):
                    self.label(detail, "No owner alerts yet.", 10, False, "#92400E", "#FFFBEB").pack(anchor="w")
                self.button(detail, "Mark all alerts seen", self._mark_alerts_seen, BLUE,
                            size=10).pack(anchor="w", pady=(8, 0))
            else:
                self.label(detail, "Refunds / returns (newest first)", 12, True, INK, CARD).pack(anchor="w")
                rows = self.store.list_returns(30)
                if not rows:
                    self.label(detail, "No returns recorded yet.", 10, False, MUTED, CARD).pack(anchor="w")
                for x in rows:
                    self.label(detail, f"{x['ts']}  {x['invoice_no']}  qty {x['qty']}  "
                                       f"refund Rs {x['refund']:,.2f}  restocked={bool(x['restocked'])}  by {x['user']}",
                               10, False, INK, CARD).pack(anchor="w")
        box = tk.Frame(p, bg=CARD); box.pack(fill="both", expand=True, padx=28, pady=14)
        self.label(box, "Sales and discounts by user (leakage view)", 12, True, INK, CARD).pack(anchor="w", padx=10, pady=8)
        t = self.tree(box, ["Cashier","Invoices","Sales","Discounts"], [260,160,260,260], 4)
        for u in r["by_user"]:
            t.insert("", "end", values=[u["cashier"], u["invoices"], f"Rs {u['sales']:,.2f}",
                                        f"Rs {u['discounts']:,.2f}"])
        dc = self.store.day_close_summary()
        pay = "  •  ".join(f"{m}: Rs {v['total']:,.0f} ({v['invoices']})" for m, v in dc["by_payment"].items())
        till = tk.Frame(p, bg="#ECFDF5", padx=16, pady=12); till.pack(fill="x", padx=28, pady=(0, 12))
        self.label(till, f"Till / day-close {dc['date']}:  {dc['invoices']} invoices, gross Rs {dc['gross_sales']:,.2f}, "
                         f"discounts Rs {dc['discounts']:,.2f}, refunds Rs {dc['refunds']:,.2f}, "
                         f"expenses Rs {dc['expenses']:,.2f}, voided {dc['voided_invoices']} (Rs {dc['voided_total']:,.2f})",
                   11, True, "#065F46", "#ECFDF5").pack(anchor="w")
        self.label(till, f"By payment — {pay}", 10, False, "#065F46", "#ECFDF5").pack(anchor="w", pady=(4, 0))
        self.label(till, f"Expected cash in till: Rs {dc['expected_cash']:,.2f}  (cash sales − refunds − expenses). "
                         "Enter counted cash below, then Record day-close.", 10, True, BLUE, "#ECFDF5").pack(anchor="w", pady=(4, 0))
        alerts = self.store.owner_alerts(6)
        if alerts:
            abox = tk.Frame(p, bg="#FFFBEB", padx=16, pady=10); abox.pack(fill="x", padx=28, pady=(0, 12))
            self.label(abox, "Owner alert log (latest): price changes, bill voids, till variance, compliance toggle",
                       11, True, "#92400E", "#FFFBEB").pack(anchor="w")
            for a in alerts:
                self.label(abox, f"• {a['ts']}  [{a['kind']}]  {a['detail']}", 10, False, "#92400E", "#FFFBEB").pack(anchor="w")
        controls = tk.Frame(p, bg=BG); controls.pack(fill="x", padx=28, pady=(0, 8))
        self.button(controls, "Export sales CSV (logged)", self._export_csv).pack(side="left")
        controls2 = tk.Frame(p, bg=BG); controls2.pack(fill="x", padx=28, pady=(0, 22))
        self.label(controls2, "Blind cash — expected:", 11, True).pack(side="left", padx=(0, 4))
        self.cash_expected = self.entry(controls2, 12); self.cash_expected.pack(side="left", ipady=4)
        self.label(controls2, "counted:", 11, True).pack(side="left", padx=(10, 4))
        self.cash_counted = self.entry(controls2, 12); self.cash_counted.pack(side="left", ipady=4)
        self.label(controls2, "explanation:", 11, True).pack(side="left", padx=(10, 4))
        self.cash_note = self.entry(controls2, 20); self.cash_note.pack(side="left", ipady=4)
        self.button(controls2, "Record count", self._cash_count, BLUE).pack(side="left", padx=10)
        self.button(controls2, "Record day-close", self._day_close).pack(side="left", padx=10)

    def _mark_alerts_seen(self):
        try:
            self.store.mark_alerts_seen(self.user["username"], self.user["role"])
        except DomainError as e:
            self.err(e); return
        self.show("Reports", self.page_reports, {"reports": "alerts"})

    def _export_csv(self):
        try:
            data = self.store.export_sales_csv(self.user["username"], self.user["role"])
        except DomainError as e:
            self.err(e); return
        path = filedialog.asksaveasfilename(defaultextension=".csv", initialfile="al-shifa-sales.csv")
        if path:
            open(path, "w", newline="").write(data)
            messagebox.showinfo("Al Shifa", f"Exported to {path}")

    def _cash_count(self):
        try:
            var = self.store.blind_cash_count(self.user["username"], "Counter shift",
                                              float(self.cash_expected.get()), float(self.cash_counted.get()),
                                              self.cash_note.get())
            messagebox.showinfo("Al Shifa", f"Cash variance: Rs {var:,.2f}")
        except (DomainError, ValueError) as e:
            self.err(e)

    def _day_close(self):
        try:
            out = self.store.record_day_close(self.user["username"], self.user["role"],
                                              float(self.cash_counted.get()), self.cash_note.get())
            messagebox.showinfo("Al Shifa", f"Day-close {out['date']}: expected Rs {out['expected_cash']:,.2f}, "
                                            f"counted Rs {out['counted_cash']:,.2f}, variance Rs {out['variance']:,.2f}")
            self.show("Reports", self.page_reports)
        except (DomainError, ValueError) as e:
            self.err(e)

    # ---------- counters & shifts / users & roles (v2.2) ----------
    def _popup_form(self, title, fields, on_save):
        """fields: [(label, key, default, values_or_None)] -> dict on save."""
        win = tk.Toplevel(self); win.title(title); win.configure(bg=CARD)
        win.geometry("460x560"); win.transient(self); win.grab_set()
        self.label(win, title, 15, True, TEAL, CARD).pack(anchor="w", padx=20, pady=14)
        entries = {}
        for label, key, default, values in fields:
            self.label(win, label, 10, True, MUTED, CARD).pack(anchor="w", padx=20, pady=(6, 0))
            if values:
                e = ttk.Combobox(win, values=values, state="readonly", font=("Segoe UI", 11))
                e.set(default)
            else:
                e = self.entry(win, 42); e.insert(0, str(default))
            e.pack(fill="x", padx=20, ipady=3); entries[key] = e
        def save():
            try:
                on_save({k: e.get().strip() for k, e in entries.items()})
            except (DomainError, ValueError) as ex:
                self.err(ex); return
            win.destroy()
        row = tk.Frame(win, bg=CARD); row.pack(fill="x", padx=20, pady=18)
        self.button(row, "Save", save).pack(side="left", fill="x", expand=True)
        self.button(row, "Cancel", win.destroy, "#E7F2EC", "#14532D").pack(side="left", padx=(8, 0))
        return win

    def _shift_bar(self, p):
        bar = tk.Frame(p, bg="#ECFDF5", padx=16, pady=10)
        bar.pack(fill="x", padx=28, pady=(0, 12))
        shift = self.store.current_shift(self.user["username"])
        if shift:
            summ = self.store.shift_summary(shift["id"])
            self.label(bar, f"● SHIFT OPEN — Counter {shift['counter_id']} · since {shift['opened_at']} · "
                            f"{summ['invoices']} invoices · sales Rs {summ['sales']:,.2f} · "
                            f"expected cash Rs {summ['expected_cash_now']:,.2f}",
                       11, True, "#065F46", "#ECFDF5").pack(side="left")
            self.button(bar, "Close shift", self._close_shift_dialog, RED, size=10).pack(side="right", padx=(8, 0))
            self.button(bar, "Handover", self._handover_dialog, BLUE, size=10).pack(side="right")
        else:
            self.label(bar, "○ No open shift — open your counter shift before billing.",
                       11, True, "#92400E", "#ECFDF5").pack(side="left")
            self.button(bar, "Open shift", self._open_shift_dialog, GREEN, size=10).pack(side="right")

    def _my_counters(self):
        if self.user["role"] == "owner":
            return [c for c in self.store.list_counters() if c["status"] == "active"]
        return [c for c in self.store.user_counters(self.user["username"]) if c["status"] == "active"]

    def _open_shift_dialog(self):
        counters = self._my_counters()
        if not counters:
            messagebox.showwarning("Al Shifa", "No active counter assigned to you. Ask the Owner.")
            return
        labels = [f"{c['code']} · {c['name']}" for c in counters]
        def save(v):
            c = counters[labels.index(v["counter"])]
            self.store.open_shift(self.user["username"], self.user["role"], c["id"],
                                  float(v["opening"] or 0))
            messagebox.showinfo("Al Shifa", f"Shift opened on {c['code']} · {c['name']}")
            self.show(self.current_page, self.pages.get(self.current_page, self.page_counters)
                      if self.current_page in self.pages else self.page_counters)
        self._popup_form("Open counter shift",
                         [("Counter", "counter", labels[0], labels),
                          ("Opening cash float (Rs)", "opening", "0", None)], save)

    def _close_shift_dialog(self):
        shift = self.store.current_shift(self.user["username"])
        if not shift:
            messagebox.showinfo("Al Shifa", "No open shift."); return
        summ = self.store.shift_summary(shift["id"])
        def save(v):
            out = self.store.close_shift(self.user["username"], self.user["role"],
                                         float(v["counted"] or 0), v["note"])
            messagebox.showinfo("Al Shifa",
                f"Shift closed. Expected Rs {out['expected_cash']:,.2f}, counted "
                f"Rs {out['counted_cash']:,.2f}, variance Rs {out['variance']:,.2f}")
            self.show("Counters & Shifts", self.page_counters)
        self._popup_form("Close shift — count the cash",
                         [(f"Expected cash Rs {summ['expected_cash_now']:,.2f} — counted cash (Rs)",
                           "counted", str(summ["expected_cash_now"]), None),
                          ("Explanation (required if variance)", "note", "", None)], save)

    def _handover_dialog(self):
        users = [u["username"] for u in self.store.list_users()
                 if u["active"] and u["username"] != self.user["username"]
                 and u["role"] in ("owner", "pharmacist", "salesman")]
        if not users:
            messagebox.showinfo("Al Shifa", "No other counter user available."); return
        def save(v):
            self.store.handover_shift(self.user["username"], self.user["role"], v["next"],
                                      float(v["counted"] or 0), v["note"])
            messagebox.showinfo("Al Shifa", f"Shift handed over to {v['next']}")
            self.show("Counters & Shifts", self.page_counters)
        self._popup_form("Hand over shift",
                         [("Next user", "next", users[0], users),
                          ("Counted cash handed over (Rs)", "counted", "0", None),
                          ("Explanation (required if variance)", "note", "", None)], save)

    def page_counters(self, p):
        self.pages["Counters & Shifts"] = self.page_counters
        self.header(p, "Counters & Shifts",
                    "Multiple counters, one open shift per counter and per user — sales belong to the shift owner")
        self._shift_bar(p)
        counters = self.store.list_counters()
        items = []
        for c in counters[:4]:
            state = f"OPEN · {c['open_by']}" if c.get("open_by") else c["status"].upper()
            items.append((f"{c['code']} · {c['name']}", state,
                          f"today Rs {c['today_sales']:,.0f} · {c['today_invoices']} invoices",
                          ("Counters & Shifts", self.page_counters, {"counter_id": c["id"]})))
        if items:
            self.kpi_row(p, items)
        if self.page_filter.get("counter_id"):
            c = next((x for x in counters if x["id"] == self.page_filter["counter_id"]), None)
            if c:
                self.filter_banner(p, f"Showing shifts for {c['code']} · {c['name']} only",
                                   ("Counters & Shifts", self.page_counters))
        box = tk.Frame(p, bg=CARD); box.pack(fill="both", expand=True, padx=28, pady=14)
        self.label(box, "Counters (click a box above to filter shifts)", 12, True, INK, CARD).pack(anchor="w", padx=10, pady=8)
        t = self.tree(box, ["ID","Code","Counter","Location","Status","Open by","Today sales","Printer / paper"],
                      [40,60,170,190,100,130,130,190], 5)
        self.counter_tree = t
        for c in counters:
            t.insert("", "end", values=[c["id"], c["code"], c["name"], c["location"], c["status"],
                                        c["open_by"] or "—", f"Rs {c['today_sales']:,.2f}",
                                        f"{c['printer_name'] or 'default'} / {c['paper']}"])
        controls = tk.Frame(p, bg=BG); controls.pack(fill="x", padx=28, pady=(0, 10))
        if self.user["role"] == "owner":
            self.button(controls, "+ Add counter", self._add_counter_dialog).pack(side="left")
            self.button(controls, "Edit selected", self._edit_counter_dialog, BLUE).pack(side="left", padx=8)
        self.button(controls, "Refresh", lambda: self.show("Counters & Shifts", self.page_counters),
                    "#E7F2EC", "#14532D").pack(side="left", padx=8)
        sbox = tk.Frame(p, bg=CARD); sbox.pack(fill="both", expand=True, padx=28, pady=(0, 22))
        self.label(sbox, "Shifts — opening float, sales, expected vs counted cash, variance",
                   12, True, INK, CARD).pack(anchor="w", padx=10, pady=8)
        st = self.tree(sbox, ["Shift","Counter","User","Opened","Closed","Opening","Invoices","Sales","Expected","Counted","Variance","Status"],
                       [45,70,95,140,140,75,65,95,95,95,85,70], 7)
        for sh in self.store.list_shifts(counter_id=self.page_filter.get("counter_id"), limit=60):
            st.insert("", "end", values=[sh["id"], sh["counter_code"], sh["username"], sh["opened_at"],
                                         sh["closed_at"] or "—", f"Rs {sh['opening_cash']:,.0f}",
                                         sh["invoices"], f"Rs {sh['sales']:,.2f}",
                                         f"Rs {(sh['expected_cash'] if sh['expected_cash'] is not None else sh['expected_cash_now']):,.2f}",
                                         f"Rs {sh['counted_cash']:,.2f}" if sh["counted_cash"] is not None else "—",
                                         f"Rs {sh['variance']:,.2f}" if sh["variance"] is not None else "—",
                                         sh["status"]])

    def _selected_counter(self):
        sel = self.counter_tree.selection() if hasattr(self, "counter_tree") else ()
        if not sel:
            messagebox.showinfo("Al Shifa", "Select a counter first"); return None
        cid = int(self.counter_tree.item(sel[0], "values")[0])
        return next((c for c in self.store.list_counters() if c["id"] == cid), None)

    def _add_counter_dialog(self):
        def save(v):
            self.store.create_counter(self.user["username"], self.user["role"], v["code"], v["name"],
                                      v["location"], float(v["opening"] or 0), v["printer"], v["paper"])
            self.show("Counters & Shifts", self.page_counters)
        self._popup_form("Add counter",
                         [("Code (e.g. C4)", "code", "", None), ("Name", "name", "", None),
                          ("Location", "location", "", None),
                          ("Default opening cash (Rs)", "opening", "0", None),
                          ("Printer name (blank = default)", "printer", "", None),
                          ("Paper", "paper", "thermal", ["thermal", "A4"])], save)

    def _edit_counter_dialog(self):
        c = self._selected_counter()
        if not c:
            return
        def save(v):
            self.store.update_counter(self.user["username"], self.user["role"], c["id"],
                                      name=v["name"], location=v["location"], status=v["status"],
                                      opening_cash_default=float(v["opening"] or 0),
                                      printer_name=v["printer"], paper=v["paper"])
            self.show("Counters & Shifts", self.page_counters)
        self._popup_form(f"Edit {c['code']}",
                         [("Name", "name", c["name"], None), ("Location", "location", c["location"], None),
                          ("Status", "status", c["status"], ["active", "inactive", "maintenance"]),
                          ("Default opening cash (Rs)", "opening", c["opening_cash_default"], None),
                          ("Printer name", "printer", c["printer_name"], None),
                          ("Paper", "paper", c["paper"], ["thermal", "A4"])], save)

    def page_users(self, p):
        self.pages["Users & Roles"] = self.page_users
        self.header(p, "Users & Roles",
                    "Owner manages accounts, counter assignments and the permission matrix — non-collision rules cannot be overridden")
        users = self.store.list_users(self.user["username"], self.user["role"])
        self.kpi_row(p, [("Total users", str(len(users)), "all accounts"),
                         ("Active users", str(sum(1 for u in users if u["active"])), "can sign in"),
                         ("Roles", "6", "owner · pharmacist · salesman · accountant · auditor · inventory"),
                         ("Open shifts", str(sum(1 for u in users if u["open_shift"])), "counters running now",
                          ("Counters & Shifts", self.page_counters))])
        box = tk.Frame(p, bg=CARD); box.pack(fill="both", expand=True, padx=28, pady=14)
        self.label(box, "Users — select a row, then use the buttons below", 12, True, INK, CARD).pack(anchor="w", padx=10, pady=8)
        t = self.tree(box, ["Username","Display name","Role","Phone","Active","Counters","Shift","Last login"],
                      [130,190,140,130,70,120,80,170], 8)
        self.user_tree = t
        for u in users:
            t.insert("", "end", values=[u["username"], u["display_name"], u["role"], u["phone"] or "—",
                                        "Yes" if u["active"] else "NO", ", ".join(u["counters"]) or "—",
                                        "OPEN" if u["open_shift"] else "—", u["last_login"] or "never"])
        controls = tk.Frame(p, bg=BG); controls.pack(fill="x", padx=28, pady=(0, 10))
        if self.user["role"] == "owner":
            self.button(controls, "+ Create user", self._create_user_dialog).pack(side="left")
            self.button(controls, "Edit selected", self._edit_user_dialog, BLUE).pack(side="left", padx=8)
            self.button(controls, "Assign counters", self._assign_counters_dialog, BLUE).pack(side="left")
            self.button(controls, "Reset password", self._reset_password_dialog, AMBER).pack(side="left", padx=8)
            self.button(controls, "Unlock", self._unlock_user, "#E7F2EC", "#14532D").pack(side="left")
        else:
            self.label(controls, "Read-only view (Auditor). Only the Owner can change users and roles.",
                       11, True, MUTED).pack(side="left")
        mbox = tk.Frame(p, bg=CARD); mbox.pack(fill="both", expand=True, padx=28, pady=(0, 22))
        self.label(mbox, "Permission matrix — ✓ allowed · ✕ denied (hard non-collision denials stay denied)",
                   12, True, INK, CARD).pack(anchor="w", padx=10, pady=8)
        roles = ["owner","pharmacist","salesman","accountant","auditor","inventory_officer"]
        mt = self.tree(mbox, ["Permission"] + roles, [190] + [125]*6, 8)
        matrix = self.store.permission_matrix()
        for perm in sorted(matrix["owner"].keys()):
            mt.insert("", "end", values=[perm] + ["✓" if matrix[r][perm] else "✕" for r in roles])
        if self.user["role"] == "owner":
            row = tk.Frame(p, bg=BG); row.pack(fill="x", padx=28, pady=(0, 22))
            self.label(row, "Change permission:", 11, True).pack(side="left", padx=(0, 6))
            self.perm_role = ttk.Combobox(row, values=roles[1:], state="readonly", width=18)
            self.perm_role.set("salesman"); self.perm_role.pack(side="left")
            self.perm_name = ttk.Combobox(row, values=sorted(matrix["owner"].keys()),
                                          state="readonly", width=22)
            self.perm_name.set("reports"); self.perm_name.pack(side="left", padx=8)
            self.button(row, "Allow", lambda: self._set_permission(True), GREEN, size=10).pack(side="left")
            self.button(row, "Deny", lambda: self._set_permission(False), RED, size=10).pack(side="left", padx=8)

    def _set_permission(self, allowed):
        try:
            self.store.set_role_permission(self.user["username"], self.user["role"],
                                           self.perm_role.get(), self.perm_name.get(), allowed)
            self.show("Users & Roles", self.page_users)
        except DomainError as e:
            self.err(e)

    def _selected_user(self):
        sel = self.user_tree.selection() if hasattr(self, "user_tree") else ()
        if not sel:
            messagebox.showinfo("Al Shifa", "Select a user first"); return None
        username = self.user_tree.item(sel[0], "values")[0]
        return next((u for u in self.store.list_users() if u["username"] == username), None)

    def _create_user_dialog(self):
        roles = ["pharmacist","salesman","accountant","auditor","inventory_officer","owner"]
        def save(v):
            self.store.create_user(self.user["username"], self.user["role"], v["username"],
                                   v["password"], v["role"], v["display"], v["phone"])
            self.show("Users & Roles", self.page_users)
        self._popup_form("Create user (password change forced at first login)",
                         [("Username", "username", "", None), ("Display name", "display", "", None),
                          ("Phone", "phone", "", None), ("Role", "role", "salesman", roles),
                          ("Temporary password (min 8)", "password", "", None)], save)

    def _edit_user_dialog(self):
        u = self._selected_user()
        if not u:
            return
        roles = ["owner","pharmacist","salesman","accountant","auditor","inventory_officer"]
        def save(v):
            self.store.update_user(self.user["username"], self.user["role"], u["username"],
                                   display_name=v["display"], phone=v["phone"], new_role=v["role"],
                                   active=(v["active"] == "Yes"))
            self.show("Users & Roles", self.page_users)
        self._popup_form(f"Edit {u['username']}",
                         [("Display name", "display", u["display_name"], None),
                          ("Phone", "phone", u["phone"], None),
                          ("Role", "role", u["role"], roles),
                          ("Active", "active", "Yes" if u["active"] else "No", ["Yes", "No"])], save)

    def _assign_counters_dialog(self):
        u = self._selected_user()
        if not u:
            return
        counters = self.store.list_counters()
        current = ", ".join(u["counters"])
        def save(v):
            codes = [x.strip().upper() for x in v["codes"].split(",") if x.strip()]
            ids = []
            for code in codes:
                match = next((c for c in counters if c["code"] == code), None)
                if not match:
                    raise DomainError(f"Counter code {code} not found")
                ids.append(match["id"])
            self.store.assign_user_counters(self.user["username"], self.user["role"],
                                            u["username"], ids)
            self.show("Users & Roles", self.page_users)
        self._popup_form(f"Assign counters to {u['username']}",
                         [("Counter codes, comma separated (e.g. C1, C2) — first is primary",
                           "codes", current, None)], save)

    def _reset_password_dialog(self):
        u = self._selected_user()
        if not u:
            return
        def save(v):
            self.store.reset_user_password(self.user["username"], self.user["role"],
                                           u["username"], v["password"])
            messagebox.showinfo("Al Shifa", "Password reset. User must change it at next login.")
            self.show("Users & Roles", self.page_users)
        self._popup_form(f"Reset password — {u['username']}",
                         [("New temporary password (min 8)", "password", "", None)], save)

    def _unlock_user(self):
        u = self._selected_user()
        if not u:
            return
        try:
            self.store.unlock_user(self.user["username"], self.user["role"], u["username"])
            messagebox.showinfo("Al Shifa", f"{u['username']} unlocked")
            self.show("Users & Roles", self.page_users)
        except DomainError as e:
            self.err(e)

    def page_settings(self, p):
        self.header(p, "Settings, Logo, Users & Backup",
                    "Owner-only where it matters — store identity is owner-entered, never invented")
        if self.page_filter.get("settings") == "compliance":
            self.filter_banner(p, "Prescription gate: tick/untick \"Compliance: require "
                                  "prescription at POS\" below, then Save settings",
                               ("Settings & Logo", self.page_settings))
        mid = tk.Frame(p, bg=BG); mid.pack(fill="both", expand=True, padx=28, pady=(0, 22))
        left = tk.Frame(mid, bg=CARD, padx=18, pady=14); left.pack(side="left", fill="both", expand=True)
        self.label(left, "Store identity (prints on invoice only when filled)", 13, True, INK, CARD).pack(anchor="w", pady=(0, 10))
        settings = self.store.get_settings()
        self.set_fields = {}
        for label, key in [("Store name","store_name"),("Address","store_address"),("Phone","store_phone"),
                           ("Drug licence no.","drug_licence"),("Qualified person","qualified_person"),
                           ("NTN (optional)","ntn"),("Paper (A4 / thermal)","paper")]:
            self.label(left, label, 10, True, MUTED, CARD).pack(anchor="w", pady=(4, 0))
            e = self.entry(left, 52); e.insert(0, settings.get(key, "")); e.pack(fill="x", ipady=2)
            self.set_fields[key] = e
        self.require_rx = tk.BooleanVar(value=settings.get("require_prescription", "0") == "1")
        tk.Checkbutton(left, text="Compliance: require prescription at POS for Rx/controlled items",
                       variable=self.require_rx, bg=CARD, font=("Segoe UI", 11, "bold"),
                       fg=BLUE, wraplength=520, justify="left").pack(anchor="w", pady=(16, 2))
        self.label(left, "Default OFF per owner rule: no prescription required for any medicine at POS. "
                         "Turn ON to restore the checkout gate. Controlled sales still auto-create register "
                         "entries and no-prescription sales are audit-logged either way.",
                   10, False, MUTED, CARD, wraplength=520, justify="left").pack(anchor="w")
        warn = tk.Frame(left, bg="#FEF2F2", padx=12, pady=10); warn.pack(fill="x", pady=(12, 0))
        self.label(warn, "LEGAL CAUTION: Pakistan law may require a prescription for Schedule B/D and "
                         "controlled medicines. Selling without one is the owner's responsibility and "
                         "legal risk — this software records the sale, it does not make it lawful.",
                   10, True, "#991B1B", "#FEF2F2", wraplength=500, justify="left").pack(anchor="w")
        self.button(left, "Save settings (Owner only)", self._save_settings).pack(anchor="w", pady=14)
        right = tk.Frame(mid, bg=CARD, padx=18, pady=14, width=470)
        right.pack(side="right", fill="y", padx=(14, 0)); right.pack_propagate(False)
        self.label(right, "Logo & brand", 13, True, INK, CARD).pack(anchor="w")
        try:
            img = tk.PhotoImage(file=LOGO_PNG).subsample(3, 3)
            lbl = tk.Label(right, image=img, bg="white"); lbl.image = img; lbl.pack(pady=10)
        except tk.TclError:
            pass
        self.label(right, "Crescent + medical cross logo appears on login, sidebar,\nA4/thermal invoice, reports and PDF exports.",
                   10, False, MUTED, CARD).pack(anchor="w")
        self.label(right, "Encrypted backup (owner passphrase)", 13, True, INK, CARD).pack(anchor="w", pady=(22, 6))
        self.backup_pw = self.entry(right, 36, show="*"); self.backup_pw.pack(fill="x", ipady=4)
        row = tk.Frame(right, bg=CARD); row.pack(fill="x", pady=10)
        self.button(row, "Create backup", self._backup_create).pack(side="left")
        self.button(row, "Restore rehearsal", self._backup_verify, BLUE).pack(side="left", padx=8)
        self.label(right, "Roles: Owner (all) · Pharmacist · Salesman (counter) ·\nAccountant · Auditor (read-only) · Inventory Officer.\nManage them in Users & Roles; counters in Counters & Shifts.\n"
                          "Audit log is tamper-evident (chained hashes).",
                   10, False, MUTED, CARD).pack(anchor="w", pady=(14, 0))

    def _save_settings(self):
        try:
            values = {k: e.get() for k, e in self.set_fields.items()}
            values["require_prescription"] = "1" if self.require_rx.get() else "0"
            self.store.save_settings(self.user["username"], self.user["role"], values)
            messagebox.showinfo("Al Shifa", "Settings saved")
        except DomainError as e:
            self.err(e)

    def _backup_create(self):
        path = filedialog.asksaveasfilename(defaultextension=".alshifa-backup",
                                            initialfile="al-shifa-backup.alshifa-backup")
        if not path:
            return
        try:
            self.store.create_backup(self.user["username"], self.backup_pw.get(), path)
            messagebox.showinfo("Al Shifa", f"Encrypted backup created:\n{path}")
        except DomainError as e:
            self.err(e)

    def _backup_verify(self):
        path = filedialog.askopenfilename()
        if not path:
            return
        try:
            counts = self.store.verify_backup(self.backup_pw.get(), path)
            messagebox.showinfo("Al Shifa", f"Restore rehearsal passed. Records: {counts}\nLive data was not touched.")
        except DomainError as e:
            self.err(e)

def main():
    demo = "--demo" in sys.argv
    app = App(demo=demo)
    app.mainloop()

if __name__ == "__main__":
    main()
