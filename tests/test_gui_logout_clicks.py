"""GUI tests v2.1: logout visible on every page, session truly ends,
dashboard boxes open auto-filtered screens. Needs a display (Windows /
Xvfb); skipped headless."""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
try:
    import tkinter as tk
    _root = tk.Tk(); _root.destroy()
    HAS_DISPLAY = True
except Exception:
    HAS_DISPLAY = False

@unittest.skipUnless(HAS_DISPLAY, "no display")
class GuiLogoutClickTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app import App
        cls.tmp = tempfile.TemporaryDirectory()
        cls.app = App(db_path=os.path.join(cls.tmp.name, "gui.db"), demo=True)
        cls.app.update_idletasks()

    @classmethod
    def tearDownClass(cls):
        try:
            cls.app.destroy()
        except Exception:
            pass
        cls.tmp.cleanup()

    def widgets(self, w=None):
        w = w or self.app
        out = [w]
        for c in w.winfo_children():
            out += self.widgets(c)
        return out

    def logout_buttons(self):
        return [w for w in self.widgets()
                if w.winfo_class() == "Button" and "Logout" in str(w.cget("text"))]

    def click_label(self, text):
        for w in self.widgets():
            if w.winfo_class() == "Label" and str(w.cget("text")).startswith(text):
                w.event_generate("<Button-1>")
                self.app.update_idletasks()
                return True
        return False

    def test_01_logout_visible_on_every_page(self):
        pages = [("Dashboard", self.app.page_dashboard),
                 ("POS Billing", self.app.page_pos),
                 ("Invoice & Print", self.app.page_invoice),
                 ("Inventory", self.app.page_inventory),
                 ("Expiry & Recall", self.app.page_expiry),
                 ("Prescriptions (Optional)", self.app.page_prescriptions),
                 ("Controlled Register", self.app.page_controlled),
                 ("Counters & Shifts", self.app.page_counters),
                 ("Reports", self.app.page_reports),
                 ("Users & Roles", self.app.page_users),
                 ("Settings & Logo", self.app.page_settings)]
        for name, builder in pages:
            self.app.show(name, builder)
            self.app.update_idletasks()
            self.assertGreaterEqual(len(self.logout_buttons()), 2,
                                    f"logout missing on {name}")

    def test_02_dashboard_boxes_open_filtered_screens(self):
        self.app.show("Dashboard", self.app.page_dashboard)
        self.app.update_idletasks()
        self.assertTrue(self.click_label("Low-stock / reorder"))
        self.assertEqual(self.app.current_page, "Inventory")
        self.assertEqual(self.app.page_filter.get("inventory"), "low_stock")
        self.app.show("Dashboard", self.app.page_dashboard)
        self.app.update_idletasks()
        self.assertTrue(self.click_label("Today's sales"))
        self.assertEqual(self.app.current_page, "Invoice & Print")
        self.assertEqual(self.app.page_filter.get("sales"), "today")
        self.app.show("Dashboard", self.app.page_dashboard)
        self.app.update_idletasks()
        self.assertTrue(self.click_label("Near-expiry batches"))
        self.assertEqual(self.app.current_page, "Expiry & Recall")
        self.assertEqual(self.app.page_filter.get("expiry_bucket"), 30)


    def test_02b_boxes_role_cannot_open_are_not_clickable(self):
        # salesman has no Reports/Settings/Expiry sections
        self.app.user = {"username": "salesman", "role": "salesman", "must_change": False}
        for w in list(self.app.winfo_children()):
            w.destroy()
        self.app._build_main()
        self.app.update_idletasks()
        self.assertNotIn("Reports", self.app.nav_buttons)
        self.assertNotIn("Users & Roles", self.app.nav_buttons)
        self.assertIn("Counters & Shifts", self.app.nav_buttons)
        self.assertTrue(self.click_label("Owner alerts (unseen)"))
        self.assertEqual(self.app.current_page, "Dashboard")   # stayed put
        self.assertTrue(self.click_label("Prescription gate"))
        self.assertEqual(self.app.current_page, "Dashboard")
        # but a permitted box still works, and logout is still visible
        self.assertGreaterEqual(len(self.logout_buttons()), 2)
        self.assertTrue(self.click_label("Low-stock / reorder"))
        self.assertEqual(self.app.current_page, "Inventory")
        # restore owner for the logout test
        self.app.user = {"username": "owner", "role": "owner", "must_change": False}
        for w in list(self.app.winfo_children()):
            w.destroy()
        self.app._build_main()
        self.app.update_idletasks()

    def test_02c_live_search_updates_per_character(self):
        # POS: typing character by character updates results with no
        # Search-button click / Enter (hashed-index live search, v2.3).
        self.app.show("POS Billing", self.app.page_pos)
        self.app.update_idletasks()
        counts = []
        for q in ("p", "pa", "pan", "panadol"):
            self.app.pos_search_var.set(q)
            self.app.update_idletasks()
            counts.append(len(self.app.pos_results.get_children()))
            self.assertIn("ns", str(self.app.pos_search_status.cget("text")))
        self.assertGreater(counts[0], counts[-1])
        first = self.app.pos_results.item(
            self.app.pos_results.get_children()[0], "values")[1]
        self.assertTrue(str(first).startswith("Panadol"))
        # Inventory search is live too.
        self.app.show("Inventory", self.app.page_inventory)
        self.app.update_idletasks()
        self.app.inv_search_var.set("augmentin")
        self.app.update_idletasks()
        self.assertGreater(len(self.app.inv_products.get_children()), 0)
        self.assertIn("ns", str(self.app.inv_search_status.cget("text")))

    def test_03_logout_ends_session_back_to_login(self):
        self.app.cart = [{"product_id": 1, "name": "x", "qty": 1, "rate": 1}]
        # confirm dialog auto-yes
        import app as appmod
        orig = appmod.messagebox.askyesno
        appmod.messagebox.askyesno = lambda *a, **k: True
        try:
            self.app._do_logout()
        finally:
            appmod.messagebox.askyesno = orig
        self.app.update_idletasks()
        self.assertIsNone(self.app.user)
        self.assertEqual(self.app.cart, [])
        self.assertIsNone(self.app.current_sale)
        self.assertEqual(self.logout_buttons(), [])
        texts = [str(w.cget("text")) for w in self.widgets()
                 if w.winfo_class() in ("Label", "Button")]
        self.assertTrue(any("Logged out" in t for t in texts))
        # no page reachable after logout (no 'back' into the app)
        self.app.show("Dashboard", self.app.page_dashboard)
        self.app.update_idletasks()
        self.assertIsNone(self.app.current_page)
        self.assertEqual(self.logout_buttons(), [])

if __name__ == "__main__":
    unittest.main()
