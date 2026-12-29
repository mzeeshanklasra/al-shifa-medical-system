"""Functional + attack tests. Run: python -m unittest discover -s tests -v"""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from alshifa.core import Store, DomainError
from alshifa.invoice import invoice_pdf_bytes, save_invoice_pdf

BASE = os.path.join(os.path.dirname(__file__), "..")
LOGO = os.path.join(BASE, "assets", "al-shifa-logo-horizontal.jpg")

class AlShifaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(os.path.join(self.tmp.name, "test.db"))
        self.store.seed_if_empty()
        self.panadol = self.store.search_products("Panadol 500mg Tablet")[0]
        self.aug = self.store.search_products("Augmentin 625mg")[0]

    def tearDown(self):
        self.store.close(); self.tmp.cleanup()

    def buy_panadol(self, qty=20, **kw):
        kw.setdefault("paid", 10000)
        return self.store.checkout("pharmacist", "pharmacist",
                                   [{"product_id": self.panadol["id"], "qty": qty}], **kw)

    # catalogue
    def test_catalogue_about_1000_unique(self):
        self.assertGreaterEqual(self.store.product_count(), 1000)
        rows = self.store.conn.execute(
            "SELECT COUNT(DISTINCT brand||company||pack_size) c FROM products").fetchone()
        self.assertEqual(rows["c"], self.store.product_count())

    def test_prices_labelled_setup_estimates(self):
        r = self.store.conn.execute("SELECT DISTINCT price_note FROM products").fetchall()
        self.assertTrue(all("setup estimate" in x["price_note"] for x in r))

    def test_search_brand_generic_synonym_barcode(self):
        self.assertTrue(self.store.search_products("Panadol"))
        self.assertTrue(self.store.search_products("paracetamol"))
        self.assertTrue(self.store.search_products("bukhar"))
        self.assertTrue(self.store.search_products(self.panadol["barcode"]))

    def test_sql_injection_search_safe(self):
        self.assertEqual(self.store.search_products("' OR 1=1 --"), [])
        self.assertGreater(self.store.product_count(), 1000)

    # checkout happy path + integrity
    def test_checkout_totals_change_stock(self):
        before = self.store.search_products("Panadol 500mg Tablet")[0]["sellable"]
        sale = self.buy_panadol(20, paid=100)
        self.assertAlmostEqual(sale["total"], 64.0, places=1)
        self.assertAlmostEqual(sale["change"], 36.0, places=1)
        after = self.store.search_products("Panadol 500mg Tablet")[0]["sellable"]
        self.assertEqual(before - after, 20)
        self.assertTrue(sale["invoice_no"].startswith("INV-"))
        self.assertTrue(sale["items"][0]["batch_no"])
        self.assertTrue(sale["items"][0]["expiry"])

    def test_fefo_earliest_expiry_first(self):
        batches = self.store.conn.execute(
            "SELECT * FROM batches WHERE product_id=? AND state='active' AND expiry>=date('now')"
            " ORDER BY expiry", (self.panadol["id"],)).fetchall()
        sale = self.buy_panadol(5)
        self.assertEqual(sale["items"][0]["batch_no"], batches[0]["batch_no"])

    def test_idempotent_checkout_no_double_sale(self):
        a = self.buy_panadol(10, idempotency_key="same-key")
        stock = self.store.search_products("Panadol 500mg Tablet")[0]["sellable"]
        b = self.buy_panadol(10, idempotency_key="same-key")
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(stock, self.store.search_products("Panadol 500mg Tablet")[0]["sellable"])

    def test_negative_and_fractional_qty_blocked(self):
        for bad in (-5, 0, 2.5, "10", True):
            with self.assertRaises(DomainError):
                self.store.checkout("pharmacist", "pharmacist",
                                    [{"product_id": self.panadol["id"], "qty": bad}], paid=10000)

    def test_discount_over_bill_and_role_limit_blocked(self):
        with self.assertRaises(DomainError):
            self.buy_panadol(10, discount_pct=150, discount_reason="x")
        with self.assertRaises(DomainError):  # salesman limit 0%
            self.store.checkout("salesman", "salesman",
                                [{"product_id": self.panadol["id"], "qty": 10}],
                                discount_pct=5, discount_reason="x", paid=10000)
        with self.assertRaises(DomainError):  # no reason
            self.buy_panadol(10, discount_pct=5)

    def test_underpaid_cash_blocked(self):
        with self.assertRaises(DomainError):
            self.buy_panadol(100, paid=10)

    def test_noncash_reference_mandatory(self):
        with self.assertRaises(DomainError):
            self.buy_panadol(10, payment_method="EasyPaisa", paid=10000, payment_ref="")
        sale = self.buy_panadol(10, payment_method="EasyPaisa", paid=10000, payment_ref="EP-123")
        self.assertEqual(sale["payment_ref"], "EP-123")

    def test_accountant_cannot_sell(self):
        with self.assertRaises(DomainError):
            self.store.checkout("accountant", "accountant",
                                [{"product_id": self.panadol["id"], "qty": 1}], paid=100)

    def test_rx_sale_without_prescription_succeeds_owner_rule(self):
        # v2 OWNER RULE: no prescription required for any medicine at POS
        self.assertFalse(self.store.require_prescription())  # toggle default OFF
        sale = self.store.checkout("pharmacist", "pharmacist",
                                   [{"product_id": self.aug["id"], "qty": 6}],
                                   customer_name="Walk-in Buyer", paid=10000)
        self.assertGreater(sale["total"], 0)
        self.assertIsNone(sale["prescription_id"])
        audit = self.store.conn.execute(
            "SELECT detail FROM audit_log WHERE action='sale_no_prescription'").fetchall()
        self.assertTrue(any("WITHOUT prescription" in a["detail"] for a in audit))
        self.assertTrue(self.store.verify_audit_chain())

    def test_compliance_toggle_on_blocks_then_off_allows(self):
        self.store.save_settings("owner", "owner", {"require_prescription": "1"})
        self.assertTrue(self.store.require_prescription())
        with self.assertRaises(DomainError):
            self.store.checkout("pharmacist", "pharmacist",
                                [{"product_id": self.aug["id"], "qty": 6}], paid=10000)
        ctrl = [p for p in self.store.search_products("Rivotril", 20) if p["sellable"] > 0][0]
        with self.assertRaises(DomainError):
            self.store.checkout("pharmacist", "pharmacist",
                                [{"product_id": ctrl["id"], "qty": 5}], paid=10000)
        # with a prescription attached the gate passes
        rx = self.store.create_prescription("pharmacist", "Patient T", "Dr T", "RT", [(self.aug["id"], 6)])
        sale = self.store.checkout("pharmacist", "pharmacist",
                                   [{"product_id": self.aug["id"], "qty": 6}],
                                   paid=10000, prescription_id=rx)
        self.assertGreater(sale["total"], 0)
        self.store.save_settings("owner", "owner", {"require_prescription": "0"})
        sale = self.store.checkout("pharmacist", "pharmacist",
                                   [{"product_id": self.aug["id"], "qty": 6}], paid=10000)
        self.assertGreater(sale["total"], 0)
        # toggle changes are owner-alerted
        kinds = [a["kind"] for a in self.store.owner_alerts()]
        self.assertIn("compliance_toggle", kinds)

    def test_rx_sale_with_prescription_and_owed(self):
        rx = self.store.create_prescription("pharmacist", "Patient A", "Dr B", "R1",
                                            [(self.aug["id"], 12)])
        sale = self.store.checkout("pharmacist", "pharmacist",
                                   [{"product_id": self.aug["id"], "qty": 6}],
                                   paid=10000, prescription_id=rx)
        self.assertGreater(sale["total"], 0)
        owed = [r for r in self.store.list_prescriptions() if r["id"] == rx][0]["owed"]
        self.assertEqual(owed, 6)

    def test_controlled_sale_creates_register(self):
        ctrl = [p for p in self.store.search_products("Rivotril", 20) if p["sellable"] > 0][0]
        rx = self.store.create_prescription("pharmacist", "Patient C", "Dr D", "R2", [(ctrl["id"], 10)])
        self.store.checkout("pharmacist", "pharmacist", [{"product_id": ctrl["id"], "qty": 10}],
                            paid=10000, prescription_id=rx)
        reg = self.store.controlled_register()
        self.assertTrue(reg)
        self.assertEqual(reg[0]["qty"], 10)
        self.assertIsNotNone(reg[0]["balance_after"])

    def test_controlled_without_prescription_register_and_audit(self):
        ctrl = [p for p in self.store.search_products("Rivotril", 20) if p["sellable"] > 0][0]
        sale = self.store.checkout("salesman", "salesman", [{"product_id": ctrl["id"], "qty": 7}],
                                   paid=10000)  # no customer name, no prescription
        self.assertEqual(sale["customer_name"], "Walk-in")
        reg = self.store.controlled_register()
        self.assertEqual(reg[0]["qty"], 7)
        self.assertEqual(reg[0]["patient"], "Walk-in")
        self.assertIsNotNone(reg[0]["balance_after"])
        audit = self.store.conn.execute(
            "SELECT detail FROM audit_log WHERE action='sale_no_prescription'").fetchall()
        self.assertTrue(any(sale["invoice_no"] in a["detail"] for a in audit))
        # named customer becomes the register patient
        self.store.checkout("pharmacist", "pharmacist", [{"product_id": ctrl["id"], "qty": 3}],
                            customer_name="Named Buyer", paid=10000)
        self.assertEqual(self.store.controlled_register()[0]["patient"], "Named Buyer")

    def test_expired_and_quarantined_never_sold(self):
        # quarantine every panadol batch -> checkout must fail, stock untouched
        with self.store.conn:
            self.store.conn.execute("UPDATE batches SET state='quarantined' WHERE product_id=?",
                                    (self.panadol["id"],))
        with self.assertRaises(DomainError):
            self.buy_panadol(1)
        with self.store.conn:
            self.store.conn.execute(
                "UPDATE batches SET state='active', expiry=date('now','-1 day') WHERE product_id=?",
                (self.panadol["id"],))
        with self.assertRaises(DomainError):
            self.buy_panadol(1)

    def test_batch_mrp_ceiling(self):
        self.store.edit_price("owner", "owner", self.panadol["id"], 99999, "attack test")
        with self.assertRaises(DomainError):
            self.buy_panadol(1)

    def test_price_edit_history_and_old_invoice_unchanged(self):
        sale = self.buy_panadol(10)
        self.store.edit_price("owner", "owner", self.panadol["id"],
                              self.panadol["sale_price"] * 1.1, "owner check")
        again = self.store.get_sale(sale["id"])
        self.assertEqual(again["total"], sale["total"])
        hist = self.store.conn.execute("SELECT COUNT(*) c FROM price_history").fetchone()["c"]
        self.assertEqual(hist, 1)
        with self.assertRaises(DomainError):
            self.store.edit_price("salesman", "salesman", self.panadol["id"], 100)

    # returns / credit / cash
    def test_return_restock_and_over_return_blocked(self):
        sale = self.buy_panadol(20)
        item = sale["items"][0]
        out = self.store.process_return("pharmacist", "pharmacist", item["id"], 5, sealed=True)
        self.assertTrue(out["restocked"]); self.assertGreater(out["refund"], 0)
        with self.assertRaises(DomainError):
            self.store.process_return("pharmacist", "pharmacist", item["id"], 16, sealed=True)

    def test_unsealed_return_not_restocked(self):
        sale = self.buy_panadol(10)
        out = self.store.process_return("pharmacist", "pharmacist", sale["items"][0]["id"], 2, sealed=False)
        self.assertFalse(out["restocked"])

    def test_credit_sale_creates_ledger_and_limit(self):
        with self.store.conn:
            cur = self.store.conn.execute(
                "INSERT INTO customers(name,phone,credit_limit) VALUES('Udhaar Customer','0300',100)")
            cid = cur.lastrowid
        with self.assertRaises(DomainError):  # over limit
            self.store.checkout("pharmacist", "pharmacist",
                                [{"product_id": self.panadol["id"], "qty": 100}],
                                customer_id=cid, customer_name="Udhaar Customer",
                                payment_method="Credit", paid=0)
        sale = self.store.checkout("pharmacist", "pharmacist",
                                   [{"product_id": self.panadol["id"], "qty": 10}],
                                   customer_id=cid, customer_name="Udhaar Customer",
                                   payment_method="Credit", paid=0)
        bal = self.store.conn.execute("SELECT credit_balance FROM customers WHERE id=?",
                                      (cid,)).fetchone()["credit_balance"]
        self.assertAlmostEqual(bal, sale["total"], places=1)

    def test_blind_cash_variance_needs_explanation(self):
        with self.assertRaises(DomainError):
            self.store.blind_cash_count("pharmacist", "Morning", 1000, 900)
        self.assertEqual(self.store.blind_cash_count("pharmacist", "Morning", 1000, 900, "recounted"), -100)

    # inventory controls
    def test_adjustment_reason_and_maker_checker(self):
        batch = self.store.conn.execute(
            "SELECT * FROM batches WHERE product_id=? AND state='active' ORDER BY expiry",
            (self.panadol["id"],)).fetchone()
        with self.assertRaises(DomainError):
            self.store.adjust_stock("pharmacist", "pharmacist", batch["id"], -1, "")
        with self.assertRaises(DomainError):  # huge value, no checker
            self.store.adjust_stock("pharmacist", "pharmacist", batch["id"], -100000, "damage")
        self.store.adjust_stock("pharmacist", "pharmacist", batch["id"], -2, "breakage")

    def test_receive_expired_batch_blocked(self):
        with self.assertRaises(DomainError):
            self.store.receive_batch("pharmacist", "pharmacist", self.panadol["id"],
                                     "OLD-1", "2020-01-01", 1, 320, 250)

    def test_expiry_buckets_and_recall_quarantine(self):
        rep = self.store.expiry_report()
        self.assertIn(30, rep["buckets"]); self.assertIn(90, rep["buckets"])
        sale = self.buy_panadol(5)
        batch_no = sale["items"][0]["batch_no"]
        out = self.store.start_recall("pharmacist", "pharmacist", "DRAP-TEST-1",
                                      self.panadol["id"], batch_no)
        self.assertTrue(out["affected_sales"])
        state = self.store.conn.execute(
            "SELECT state FROM batches WHERE product_id=? AND batch_no=?",
            (self.panadol["id"], batch_no)).fetchone()["state"]
        self.assertEqual(state, "recalled")

    def test_fridge_excursion_quarantines_cold_chain(self):
        out = self.store.log_fridge_temp("pharmacist", "Fridge 1", 12.5)
        self.assertTrue(out["excursion"])
        n = self.store.conn.execute(
            "SELECT COUNT(*) c FROM batches b JOIN products p ON p.id=b.product_id"
            " WHERE p.cold_chain=1 AND b.state='active'").fetchone()["c"]
        self.assertEqual(n, 0)

    # prescriptions workflow
    def test_prescription_queue_and_role_gate(self):
        rx = self.store.create_prescription("salesman", "Patient E", "Dr F")
        with self.assertRaises(DomainError):
            self.store.advance_prescription("salesman", "salesman", rx)
        self.assertEqual(self.store.advance_prescription("pharmacist", "pharmacist", rx),
                         "Pharmacist-verified")

    # auth / audit / backup
    def test_login_lockout_and_password_change(self):
        user = self.store.login("pharmacist", "pharma123")
        self.assertTrue(user["must_change"])
        for _ in range(5):
            with self.assertRaises(DomainError):
                self.store.login("salesman", "wrong")
        with self.assertRaises(DomainError):
            self.store.login("salesman", "sales123")  # locked now
        self.store.change_password("pharmacist", "newpassword1")
        self.assertFalse(self.store.login("pharmacist", "newpassword1")["must_change"])

    def test_audit_chain_tamper_detected(self):
        self.buy_panadol(5)
        self.assertTrue(self.store.verify_audit_chain())
        with self.store.conn:
            self.store.conn.execute("UPDATE audit_log SET detail='tampered' WHERE id=1")
        self.assertFalse(self.store.verify_audit_chain())

    def test_encrypted_backup_rehearsal_wrong_pass_and_tamper(self):
        self.buy_panadol(5)
        path = os.path.join(self.tmp.name, "backup.alshifa-backup")
        self.store.create_backup("owner", "correct-passphrase", path)
        counts = self.store.verify_backup("correct-passphrase", path)
        self.assertGreaterEqual(counts["products"], 1000)
        self.assertGreaterEqual(counts["sales"], 1)
        with self.assertRaises(DomainError):
            self.store.verify_backup("wrong-passphrase", path)
        data = bytearray(open(path, "rb").read()); data[-1] ^= 1
        open(path, "wb").write(bytes(data))
        with self.assertRaises(DomainError):
            self.store.verify_backup("correct-passphrase", path)

    def test_settings_owner_only_no_invented_licence(self):
        settings = self.store.get_settings()
        self.assertEqual(settings["drug_licence"], "")
        with self.assertRaises(DomainError):
            self.store.save_settings("salesman", "salesman", {"store_phone": "123"})
        self.store.save_settings("owner", "owner", {"store_phone": "0300-0000000"})
        self.assertEqual(self.store.get_settings()["store_phone"], "0300-0000000")

    # v2 improvements + attack tests
    def test_oversell_blocked_stock_untouched(self):
        before = self.store.search_products("Panadol 500mg Tablet")[0]["sellable"]
        with self.assertRaises(DomainError):
            self.buy_panadol(before + 1000)
        self.assertEqual(before, self.store.search_products("Panadol 500mg Tablet")[0]["sellable"])

    def test_logged_out_and_unknown_role_blocked(self):
        for role in (None, "", "guest", "admin"):
            with self.assertRaises(DomainError):
                self.store.checkout("nobody", role, [{"product_id": self.panadol["id"], "qty": 1}], paid=100)
            with self.assertRaises(DomainError):
                self.store.process_return("nobody", role, 1, 1, sealed=True)
            with self.assertRaises(DomainError):
                self.store.void_sale("nobody", role, 1, "x")

    def test_void_bill_restores_stock_alerts_and_double_void_blocked(self):
        before = self.store.search_products("Panadol 500mg Tablet")[0]["sellable"]
        sale = self.buy_panadol(20)
        with self.assertRaises(DomainError):  # salesman cannot void
            self.store.void_sale("salesman", "salesman", sale["id"], "mistake")
        with self.assertRaises(DomainError):  # reason required
            self.store.void_sale("owner", "owner", sale["id"], "")
        voided = self.store.void_sale("owner", "owner", sale["id"], "wrong medicine billed")
        self.assertEqual(voided["status"], "voided")
        self.assertEqual(before, self.store.search_products("Panadol 500mg Tablet")[0]["sellable"])
        self.assertIn("bill_void", [a["kind"] for a in self.store.owner_alerts()])
        with self.assertRaises(DomainError):
            self.store.void_sale("owner", "owner", sale["id"], "again")
        # voided sale excluded from day-close gross
        self.assertEqual(self.store.day_close_summary()["gross_sales"], 0)

    def test_price_change_owner_alert(self):
        self.store.edit_price("owner", "owner", self.panadol["id"],
                              self.panadol["sale_price"] * 1.05, "market check")
        alerts = [a for a in self.store.owner_alerts() if a["kind"] == "price_change"]
        self.assertTrue(alerts)
        self.assertIn("Panadol", alerts[0]["detail"])

    def test_low_stock_reorder_and_pricing_tiers(self):
        rows = self.store.low_stock_reorder(50)
        self.assertTrue(rows)
        for r in rows:
            self.assertLessEqual(r["sellable"], r["min_stock"])
            self.assertGreater(r["suggested_reorder_units"], 0)
        tiers = self.store.pricing_tiers(self.panadol)
        self.assertAlmostEqual(tiers["box"], self.panadol["sale_price"], places=2)
        self.assertLess(tiers["unit"], tiers["strip"])
        self.assertLessEqual(tiers["strip"], tiers["box"])

    def test_day_close_by_payment_jazzcash_easypaisa(self):
        self.buy_panadol(20, paid=100)  # Cash
        self.buy_panadol(10, payment_method="JazzCash", paid=10000, payment_ref="JC-1")
        self.buy_panadol(10, payment_method="EasyPaisa", paid=10000, payment_ref="EP-1")
        dc = self.store.day_close_summary()
        self.assertEqual(dc["invoices"], 3)
        self.assertGreater(dc["by_payment"]["JazzCash"]["total"], 0)
        self.assertGreater(dc["by_payment"]["EasyPaisa"]["total"], 0)
        self.assertGreater(dc["expected_cash"], 0)
        with self.assertRaises(DomainError):  # variance needs explanation
            self.store.record_day_close("pharmacist", "pharmacist", dc["expected_cash"] - 50)
        out = self.store.record_day_close("pharmacist", "pharmacist",
                                          dc["expected_cash"] - 50, "short, recounted")
        self.assertEqual(out["variance"], -50)
        self.assertIn("till_variance", [a["kind"] for a in self.store.owner_alerts()])

    def test_return_by_original_invoice(self):
        sale = self.buy_panadol(20)
        out = self.store.return_by_invoice("pharmacist", "pharmacist",
                                           sale["invoice_no"], "Panadol", 5, sealed=True)
        self.assertTrue(out["restocked"])
        with self.assertRaises(DomainError):
            self.store.return_by_invoice("pharmacist", "pharmacist",
                                         sale["invoice_no"], "Panadol", 99, sealed=True)
        with self.assertRaises(DomainError):
            self.store.return_by_invoice("pharmacist", "pharmacist",
                                         "INV-999999", "Panadol", 1, sealed=True)

    def test_expiry_buckets_disjoint_labels(self):
        rep = self.store.expiry_report()
        self.assertEqual(rep["buckets"][30]["label"], "0-30 days")
        self.assertEqual(rep["buckets"][60]["label"], "31-60 days")
        self.assertEqual(rep["buckets"][90]["label"], "61-90 days")

    # invoice PDF
    def test_invoice_pdf_a4_and_thermal_with_logo(self):
        rx = self.store.create_prescription("pharmacist", "Patient A", "Dr B", "R1",
                                            [(self.aug["id"], 6)])
        sale = self.store.checkout("pharmacist", "pharmacist",
                                   [{"product_id": self.panadol["id"], "qty": 20},
                                    {"product_id": self.aug["id"], "qty": 6}],
                                   customer_name="Patient A", paid=5000, prescription_id=rx)
        settings = self.store.get_settings()
        for paper in ("A4", "thermal"):
            pdf = invoice_pdf_bytes(sale, settings, paper, LOGO, sample=True)
            self.assertTrue(pdf.startswith(b"%PDF"))
            self.assertIn(b"/Subtype /Image", pdf)          # logo embedded
            self.assertIn(b"Al Shifa Medical Company", pdf)
            self.assertIn(sale["invoice_no"].encode(), pdf)
            self.assertIn(b"GRAND TOTAL", pdf)
            self.assertIn(b"SAMPLE", pdf)
            out = os.path.join(self.tmp.name, f"inv-{paper}.pdf")
            save_invoice_pdf(sale, settings, out, paper, LOGO, sample=True)
            self.assertGreater(os.path.getsize(out), 5000)

    def test_dashboard_and_reports(self):
        self.buy_panadol(20)
        d = self.store.dashboard()
        self.assertGreaterEqual(d["products"], 1000)
        self.assertGreater(d["today_sales"], 0)
        r = self.store.reports_summary()
        self.assertGreater(r["stock_value_mrp"], 0)
        csv_data = self.store.export_sales_csv("accountant", "accountant")
        self.assertIn("invoice_no", csv_data)
        with self.assertRaises(DomainError):
            self.store.export_sales_csv("salesman", "salesman")

    # v2.1: logout + clickable-box auto-filters
    def test_logout_audited(self):
        self.store.login("owner", "owner123")
        self.assertTrue(self.store.logout("owner"))
        actions = [r["action"] for r in self.store.conn.execute(
            "SELECT action FROM audit_log ORDER BY id DESC LIMIT 3")]
        self.assertIn("logout", actions)
        self.assertTrue(self.store.verify_audit_chain())

    def test_sales_filters_today_credit_discounted(self):
        self.buy_panadol(20)
        with self.store.conn:
            cid = self.store.conn.execute(
                "INSERT INTO customers(name,phone,credit_limit) VALUES('Credit Cust','0300',10000)").lastrowid
        self.store.checkout("pharmacist", "pharmacist",
                            [{"product_id": self.panadol["id"], "qty": 10}],
                            customer_id=cid,
                            customer_name="Credit Cust", payment_method="Credit",
                            paid=0, discount_pct=5, discount_reason="regular")
        today = self.store.list_sales_filtered("today")
        credit = self.store.list_sales_filtered("credit")
        disc = self.store.list_sales_filtered("discounted")
        self.assertEqual(len(today), 2)
        self.assertEqual(len(credit), 1)
        self.assertEqual(credit[0]["payment_method"], "Credit")
        self.assertTrue(disc and all(x["discount"] > 0 for x in disc))

    def test_expiry_rows_bucket_and_quarantined_filters(self):
        rows30 = self.store.expiry_rows(bucket=30)
        self.assertTrue(all(r["state"] == "active" for r in rows30))
        batch = self.store.conn.execute(
            "SELECT id FROM batches WHERE state='active' LIMIT 1").fetchone()["id"]
        self.store.quarantine_batch("pharmacist", "pharmacist", batch, "test")
        q = self.store.expiry_rows(state="quarantined")
        self.assertTrue(q)
        self.assertTrue(all(r["state"] in ("quarantined", "recalled", "expired")
                            or r["expiry"] < __import__("datetime").date.today().isoformat()
                            for r in q))

    def test_list_returns_for_refunds_box(self):
        sale = self.buy_panadol(20)
        item = sale["items"][0]
        self.store.process_return("pharmacist", "pharmacist", item["id"], 5, True, "changed mind")
        rows = self.store.list_returns()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["invoice_no"], sale["invoice_no"])
        self.assertGreater(rows[0]["refund"], 0)


if __name__ == "__main__":
    unittest.main()
