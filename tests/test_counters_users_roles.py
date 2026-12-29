"""v2.2 counters, shifts, users & roles (non-collision) tests."""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from alshifa.core import Store, DomainError, PERMISSIONS, ROLES

class CounterUserRoleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(os.path.join(self.tmp.name, "t.db"))
        self.store.seed_if_empty()
        self.panadol = self.store.search_products("Panadol 500mg Tablet")[0]
        self.counters = {c["code"]: c for c in self.store.list_counters()}

    def tearDown(self):
        self.store.close(); self.tmp.cleanup()

    def sell(self, user="salesman", role="salesman", qty=10, paid=1000, **kw):
        return self.store.checkout(user, role, [{"product_id": self.panadol["id"], "qty": qty}],
                                   payment_method="Cash", paid=paid, **kw)

    # counters
    def test_default_three_counters_seeded(self):
        self.assertEqual(sorted(self.counters), ["C1", "C2", "C3"])
        self.assertTrue(all(c["status"] == "active" for c in self.counters.values()))

    def test_owner_creates_counter_others_cannot(self):
        cid = self.store.create_counter("owner", "owner", "C4", "Counter 4", "Back door")
        self.assertGreater(cid, 0)
        with self.assertRaises(DomainError):
            self.store.create_counter("salesman", "salesman", "C5", "Counter 5")
        with self.assertRaises(DomainError):  # duplicate code
            self.store.create_counter("owner", "owner", "C4", "Again")

    def test_counter_out_of_service_blocked_with_open_shift(self):
        self.store.open_shift("salesman", "salesman", self.counters["C1"]["id"], 500)
        with self.assertRaises(DomainError):
            self.store.update_counter("owner", "owner", self.counters["C1"]["id"], status="inactive")

    # shifts
    def test_open_shift_assignment_and_uniqueness(self):
        sh = self.store.open_shift("salesman", "salesman", self.counters["C1"]["id"], 1000)
        self.assertEqual(sh["status"], "open")
        with self.assertRaises(DomainError):  # same user twice
            self.store.open_shift("salesman", "salesman", self.counters["C2"]["id"], 0)
        with self.assertRaises(DomainError):  # same counter, other user
            self.store.open_shift("pharmacist", "pharmacist", self.counters["C1"]["id"], 0)
        with self.assertRaises(DomainError):  # not assigned to C2
            self.store.open_shift("pharmacist", "pharmacist", self.counters["C2"]["id"], 0)

    def test_accountant_auditor_inventory_cannot_open_shift(self):
        for user, role in [("accountant", "accountant"), ("auditor", "auditor"),
                           ("inventory", "inventory_officer")]:
            with self.assertRaises(DomainError):
                self.store.open_shift(user, role, self.counters["C1"]["id"], 0)

    def test_sale_belongs_to_shift_and_counter(self):
        sh = self.store.open_shift("salesman", "salesman", self.counters["C1"]["id"], 1000)
        sale = self.sell(counter_id=self.counters["C1"]["id"], shift_id=sh["id"])
        self.assertEqual(sale["counter_id"], self.counters["C1"]["id"])
        self.assertEqual(sale["shift_id"], sh["id"])
        summ = self.store.shift_summary(sh["id"])
        self.assertEqual(summ["invoices"], 1)
        self.assertAlmostEqual(summ["expected_cash_now"], 1000 + sale["total"], places=2)

    def test_other_user_cannot_bill_on_my_shift(self):
        sh = self.store.open_shift("salesman", "salesman", self.counters["C1"]["id"], 0)
        with self.assertRaises(DomainError):
            self.sell(user="pharmacist", role="pharmacist",
                      counter_id=self.counters["C1"]["id"], shift_id=sh["id"])
        with self.assertRaises(DomainError):  # no open shift on C2
            self.sell(counter_id=self.counters["C2"]["id"])

    def test_close_shift_variance_needs_explanation_and_alerts(self):
        sh = self.store.open_shift("salesman", "salesman", self.counters["C1"]["id"], 1000)
        sale = self.sell(counter_id=self.counters["C1"]["id"], shift_id=sh["id"])
        expected = 1000 + sale["total"]
        with self.assertRaises(DomainError):
            self.store.close_shift("salesman", "salesman", expected - 100)
        out = self.store.close_shift("salesman", "salesman", expected - 100, "Rs 100 note missing")
        self.assertEqual(out["status"], "closed")
        self.assertEqual(out["variance"], -100)
        self.assertTrue(any(a["kind"] == "till_variance" for a in self.store.owner_alerts()))
        self.assertIsNone(self.store.current_shift("salesman"))

    def test_only_shift_owner_closes_owner_can_force(self):
        sh = self.store.open_shift("salesman", "salesman", self.counters["C1"]["id"], 200)
        with self.assertRaises(DomainError):
            self.store.close_shift("pharmacist", "pharmacist", 200, shift_id=sh["id"])
        out = self.store.close_shift("owner", "owner", 200, shift_id=sh["id"], force=True)
        self.assertEqual(out["approved_by"], "owner")

    def test_handover_closes_and_opens_next_user(self):
        self.store.assign_user_counters("owner", "owner", "pharmacist", [self.counters["C1"]["id"]])
        self.store.open_shift("salesman", "salesman", self.counters["C1"]["id"], 500)
        result = self.store.handover_shift("salesman", "salesman", "pharmacist", 500)
        self.assertEqual(result["closed"]["status"], "closed")
        self.assertEqual(result["opened"]["username"], "pharmacist")
        self.assertEqual(result["opened"]["opening_cash"], 500)
        self.assertIsNone(self.store.current_shift("salesman"))

    def test_handover_to_unassigned_or_non_counter_role_blocked(self):
        self.store.open_shift("salesman", "salesman", self.counters["C1"]["id"], 0)
        with self.assertRaises(DomainError):
            self.store.handover_shift("salesman", "salesman", "accountant", 0)

    # users
    def test_create_user_login_and_assignment(self):
        self.store.create_user("owner", "owner", "ali.counter", "temp12345", "salesman",
                               "Ali Raza", "0300-0000000", [self.counters["C2"]["id"]])
        user = self.store.login("ali.counter", "temp12345")
        self.assertEqual(user["display_name"], "Ali Raza")
        self.assertTrue(user["must_change"])
        self.assertEqual([c["code"] for c in user["assigned_counters"]], ["C2"])
        sh = self.store.open_shift("ali.counter", "salesman", self.counters["C2"]["id"], 300)
        self.assertEqual(sh["username"], "ali.counter")

    def test_create_user_validation(self):
        with self.assertRaises(DomainError):  # duplicate
            self.store.create_user("owner", "owner", "salesman", "temp12345", "salesman")
        with self.assertRaises(DomainError):  # short password
            self.store.create_user("owner", "owner", "new.user", "short", "salesman")
        with self.assertRaises(DomainError):  # non-owner
            self.store.create_user("pharmacist", "pharmacist", "new.user", "temp12345", "salesman")

    def test_deactivated_user_cannot_login(self):
        self.store.update_user("owner", "owner", "salesman", active=False)
        with self.assertRaises(DomainError):
            self.store.login("salesman", "sales123")

    def test_last_owner_and_self_protection(self):
        with self.assertRaises(DomainError):
            self.store.update_user("owner", "owner", "owner", active=False)
        with self.assertRaises(DomainError):
            self.store.update_user("owner", "owner", "owner", new_role="salesman")

    def test_deactivate_blocked_with_open_shift(self):
        self.store.open_shift("salesman", "salesman", self.counters["C1"]["id"], 0)
        with self.assertRaises(DomainError):
            self.store.update_user("owner", "owner", "salesman", active=False)

    def test_reset_password_and_unlock(self):
        self.store.reset_user_password("owner", "owner", "salesman", "newtemp123")
        user = self.store.login("salesman", "newtemp123")
        self.assertTrue(user["must_change"])
        with self.assertRaises(DomainError):
            self.store.reset_user_password("salesman", "salesman", "pharmacist", "newtemp123")

    def test_assign_counters_requires_one_for_counter_staff(self):
        with self.assertRaises(DomainError):
            self.store.assign_user_counters("owner", "owner", "salesman", [])

    # roles / non-collision
    def test_permission_matrix_non_collision_defaults(self):
        m = self.store.permission_matrix()
        self.assertTrue(all(m["owner"][p] for p in PERMISSIONS))
        self.assertFalse(m["accountant"]["sell"])
        self.assertFalse(m["auditor"]["sell"])
        self.assertFalse(m["salesman"]["users_manage"])
        self.assertFalse(m["salesman"]["price_edit"])
        self.assertFalse(m["pharmacist"]["settings"])
        self.assertFalse(m["inventory_officer"]["sell"])
        self.assertTrue(m["inventory_officer"]["stock_receive"])
        self.assertTrue(m["auditor"]["users_view"])
        for role in ROLES:
            self.assertEqual(set(m[role]), set(PERMISSIONS))

    def test_hard_denied_cannot_be_granted(self):
        for role, perm in [("accountant", "sell"), ("auditor", "void_bill"),
                           ("salesman", "users_manage"), ("pharmacist", "settings"),
                           ("inventory_officer", "sell")]:
            with self.assertRaises(DomainError):
                self.store.set_role_permission("owner", "owner", role, perm, True)

    def test_owner_can_tune_soft_permission(self):
        self.assertFalse(self.store.has_permission("salesman", "expiry_view"))
        self.store.set_role_permission("owner", "owner", "salesman", "expiry_view", True)
        self.assertTrue(self.store.has_permission("salesman", "expiry_view"))
        self.store.set_role_permission("owner", "owner", "salesman", "expiry_view", False)
        self.assertFalse(self.store.has_permission("salesman", "expiry_view"))
        with self.assertRaises(DomainError):  # owner cannot be reduced
            self.store.set_role_permission("owner", "owner", "owner", "sell", False)
        with self.assertRaises(DomainError):  # non-owner cannot edit matrix
            self.store.set_role_permission("pharmacist", "pharmacist", "salesman", "expiry_view", True)

    def test_new_roles_enforced_in_business_layer(self):
        with self.assertRaises(DomainError):
            self.sell(user="auditor", role="auditor")
        with self.assertRaises(DomainError):
            self.sell(user="inventory", role="inventory_officer")
        # inventory officer CAN receive stock; salesman cannot edit price
        pid = self.panadol["id"]
        bid = self.store.receive_batch("inventory", "inventory_officer", pid, "INV-1",
                                       "2030-01-01", 1, 500, 400, "Supplier")
        self.assertGreater(bid, 0)

    def test_reports_by_counter_and_shift(self):
        sh = self.store.open_shift("salesman", "salesman", self.counters["C1"]["id"], 0)
        self.sell(counter_id=self.counters["C1"]["id"], shift_id=sh["id"])
        by_counter = {c["code"]: c for c in self.store.sales_by_counter()}
        self.assertEqual(by_counter["C1"]["invoices"], 1)
        self.assertEqual(by_counter["C2"]["invoices"], 0)
        report = self.store.reports_summary()
        self.assertIn("by_counter", report); self.assertIn("by_shift", report)
        dash = self.store.dashboard()
        self.assertEqual(len(dash["counters"]), 3)
        self.assertEqual(len(dash["open_shifts"]), 1)

    def test_audit_chain_covers_counter_user_shift_actions(self):
        self.store.create_counter("owner", "owner", "C9", "Counter 9")
        self.store.create_user("owner", "owner", "temp.user", "temp12345", "auditor")
        self.store.open_shift("salesman", "salesman", self.counters["C1"]["id"], 0)
        self.store.close_shift("salesman", "salesman", 0)
        self.assertTrue(self.store.verify_audit_chain())
        actions = {r[0] for r in self.store.conn.execute("SELECT action FROM audit_log")}
        self.assertTrue({"counter_create", "user_create", "shift_open", "shift_close"} <= actions)

if __name__ == "__main__":
    unittest.main()
