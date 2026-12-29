"""Al Shifa Medical Company - core business logic (stdlib only, offline-first).

Safety rules are enforced here in the business layer, not only hidden in the
GUI (SRS REQ-001): expired/quarantined/recalled stock can never be sold,
FEFO allocation, batch-MRP ceiling, controlled register generated at sale
time, discount/payment integrity, idempotent checkout, tamper-evident audit
chain, encrypted backup.

OWNER RULE (v2): NO prescription is required for any medicine at POS.
A prescription is an optional attachment/record only. The owner may turn the
Settings compliance toggle ``require_prescription`` ON, which restores the
checkout gate for Rx/controlled items; it is OFF by default per owner.
LEGAL CAUTION: Pakistan law may require a prescription for Schedule B/D and
controlled medicines. Whether to sell without one, and the legal consequence,
is the owner's responsibility -- this software records such sales in the
controlled register and audit log, it does not make them lawful.
"""
import csv, hashlib, hmac, io, json, os, secrets, sqlite3, time
from datetime import date, datetime, timedelta
from .catalogue import generate_catalogue
from .search_index import HashedSearchIndex

ROLES = ("owner", "pharmacist", "salesman", "accountant", "auditor", "inventory_officer")
DISCOUNT_LIMIT = {"owner": 100.0, "pharmacist": 10.0, "salesman": 0.0, "accountant": 0.0,
                  "auditor": 0.0, "inventory_officer": 0.0}
PERMISSIONS = ("dashboard", "sell", "discount", "returns", "void_bill", "invoice_view",
               "inventory_view", "inventory_edit", "price_edit", "stock_receive", "stock_adjust",
               "quarantine_recall", "expiry_view", "prescriptions", "controlled_view",
               "reports", "export", "day_close", "counters_view", "counters_manage",
               "shift_open_close", "users_view", "users_manage", "roles_manage", "settings")
ROLE_PERMISSIONS = {
    "owner": set(PERMISSIONS),
    "pharmacist": {"dashboard","sell","discount","returns","void_bill","invoice_view",
                   "inventory_view","inventory_edit","price_edit","stock_receive","stock_adjust",
                   "quarantine_recall","expiry_view","prescriptions","controlled_view",
                   "reports","export","day_close","counters_view","shift_open_close"},
    "salesman": {"dashboard","sell","returns","invoice_view","inventory_view",
                 "prescriptions","counters_view","shift_open_close"},
    "accountant": {"dashboard","invoice_view","inventory_view","expiry_view",
                   "controlled_view","reports","export","counters_view"},
    "auditor": {"dashboard","invoice_view","inventory_view","expiry_view",
                "controlled_view","reports","counters_view","users_view"},
    "inventory_officer": {"dashboard","inventory_view","inventory_edit","stock_receive",
                          "stock_adjust","quarantine_recall","expiry_view","reports",
                          "counters_view"},
}
# Non-collision hard rules: even an Owner-edited role matrix cannot grant these.
HARD_DENIED = {
    "pharmacist": {"users_manage","roles_manage","settings","counters_manage"},
    "salesman": {"discount","void_bill","price_edit","inventory_edit","stock_receive",
                 "reports","export","day_close","users_view","users_manage","roles_manage",
                 "settings","counters_manage","controlled_view"},
    "accountant": {"sell","discount","returns","void_bill","inventory_edit","price_edit",
                   "stock_receive","stock_adjust","quarantine_recall","prescriptions",
                   "day_close","shift_open_close","users_manage","roles_manage","settings",
                   "counters_manage"},
    "auditor": {"sell","discount","returns","void_bill","inventory_edit","price_edit",
                "stock_receive","stock_adjust","quarantine_recall","prescriptions",
                "export","day_close","shift_open_close","users_manage","roles_manage",
                "settings","counters_manage"},
    "inventory_officer": {"sell","discount","returns","void_bill","price_edit","prescriptions",
                          "controlled_view","export","day_close","shift_open_close",
                          "users_view","users_manage","roles_manage","settings","counters_manage"},
}
ADJUST_APPROVAL_THRESHOLD = 5000.0

class DomainError(Exception):
    pass

def _now():
    return datetime.now().isoformat(timespec="seconds")

def _hash_pw(password, salt=None):
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 120_000)
    return salt, dk.hex()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE, role TEXT,
  salt TEXT, pw_hash TEXT, must_change INTEGER DEFAULT 1, failed INTEGER DEFAULT 0, locked_until REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, code TEXT UNIQUE, brand TEXT, generic TEXT,
  strength TEXT, form TEXT, category TEXT, company TEXT, pack_size TEXT, units_per_pack INTEGER,
  unit_type TEXT, barcode TEXT UNIQUE, purchase_price REAL, sale_price REAL, min_stock INTEGER,
  storage TEXT, cold_chain INTEGER, rx_required INTEGER, schedule TEXT, high_alert INTEGER,
  rack TEXT, synonyms TEXT, price_note TEXT, status TEXT DEFAULT 'active');
CREATE TABLE IF NOT EXISTS batches(id INTEGER PRIMARY KEY, product_id INTEGER REFERENCES products(id),
  batch_no TEXT, expiry TEXT, qty_units INTEGER, mrp_pack REAL, cost_pack REAL,
  state TEXT DEFAULT 'active', supplier TEXT, UNIQUE(product_id,batch_no));
CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY, name TEXT, phone TEXT, city TEXT,
  allergy TEXT, credit_limit REAL DEFAULT 0, credit_balance REAL DEFAULT 0, consent INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS prescriptions(id INTEGER PRIMARY KEY, patient TEXT, prescriber TEXT,
  rx_date TEXT, reference TEXT, status TEXT DEFAULT 'Received', created_by TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS prescription_lines(id INTEGER PRIMARY KEY, prescription_id INTEGER,
  product_id INTEGER, authorised_qty INTEGER, dispensed_qty INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS sales(id INTEGER PRIMARY KEY, invoice_no TEXT UNIQUE, idempotency_key TEXT UNIQUE,
  customer_id INTEGER, customer_name TEXT, cashier TEXT, subtotal REAL, discount REAL, tax REAL,
  total REAL, paid REAL, change REAL, payment_method TEXT, payment_ref TEXT, prescription_id INTEGER,
  status TEXT DEFAULT 'completed', created_at TEXT);
CREATE TABLE IF NOT EXISTS sale_items(id INTEGER PRIMARY KEY, sale_id INTEGER, product_id INTEGER,
  batch_id INTEGER, product_name TEXT, batch_no TEXT, expiry TEXT, qty INTEGER, rate REAL, amount REAL,
  returned_qty INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS controlled_register(id INTEGER PRIMARY KEY, sale_id INTEGER, patient TEXT,
  prescriber TEXT, product_id INTEGER, product_name TEXT, batch_no TEXT, qty INTEGER,
  balance_after INTEGER, qualified_person TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS audit_log(id INTEGER PRIMARY KEY, ts TEXT, user TEXT, action TEXT,
  detail TEXT, prev_hash TEXT, hash TEXT);
CREATE TABLE IF NOT EXISTS price_history(id INTEGER PRIMARY KEY, product_id INTEGER, old_price REAL,
  new_price REAL, user TEXT, reason TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS returns(id INTEGER PRIMARY KEY, sale_id INTEGER, sale_item_id INTEGER,
  qty INTEGER, refund REAL, sealed INTEGER, restocked INTEGER, reason TEXT, user TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS credit_ledger(id INTEGER PRIMARY KEY, customer_id INTEGER, sale_id INTEGER,
  amount REAL, kind TEXT, note TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS expenses(id INTEGER PRIMARY KEY, category TEXT, amount REAL, note TEXT, user TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS stock_adjustments(id INTEGER PRIMARY KEY, batch_id INTEGER, delta INTEGER,
  reason TEXT, value REAL, maker TEXT, checker TEXT, status TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS recall_cases(id INTEGER PRIMARY KEY, authority_ref TEXT, product_id INTEGER,
  batch_no TEXT, status TEXT DEFAULT 'open', contact_notes TEXT, signed_off_by TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS cold_chain_logs(id INTEGER PRIMARY KEY, fridge TEXT, temp_c REAL,
  logged_by TEXT, ts TEXT, excursion INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS print_jobs(id INTEGER PRIMARY KEY, sale_id INTEGER, paper TEXT,
  status TEXT, detail TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS held_bills(id INTEGER PRIMARY KEY, label TEXT, cart_json TEXT, user TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS cash_counts(id INTEGER PRIMARY KEY, shift TEXT, expected REAL,
  counted REAL, variance REAL, explanation TEXT, user TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS suppliers(id INTEGER PRIMARY KEY, name TEXT, phone TEXT, balance REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS purchases(id INTEGER PRIMARY KEY, supplier TEXT, invoice_no TEXT,
  total REAL, status TEXT, ts TEXT, UNIQUE(supplier,invoice_no));
CREATE TABLE IF NOT EXISTS owner_alerts(id INTEGER PRIMARY KEY, ts TEXT, kind TEXT,
  detail TEXT, user TEXT, seen INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS counters(id INTEGER PRIMARY KEY, code TEXT UNIQUE, name TEXT,
  location TEXT DEFAULT '', status TEXT DEFAULT 'active', opening_cash_default REAL DEFAULT 0,
  printer_name TEXT DEFAULT '', paper TEXT DEFAULT 'thermal', notes TEXT DEFAULT '',
  created_by TEXT, created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS user_counter_assignments(user_id INTEGER, counter_id INTEGER,
  is_primary INTEGER DEFAULT 0, assigned_by TEXT, assigned_at TEXT,
  PRIMARY KEY(user_id,counter_id));
CREATE TABLE IF NOT EXISTS shifts(id INTEGER PRIMARY KEY, counter_id INTEGER, user_id INTEGER,
  username TEXT, role TEXT, opened_at TEXT, closed_at TEXT, opening_cash REAL DEFAULT 0,
  expected_cash REAL, counted_cash REAL, variance REAL, status TEXT DEFAULT 'open',
  close_explanation TEXT DEFAULT '', handover_to TEXT DEFAULT '', approved_by TEXT DEFAULT '');
CREATE INDEX IF NOT EXISTS idx_batches_product_state_expiry
  ON batches(product_id, state, expiry);
CREATE INDEX IF NOT EXISTS idx_products_brand ON products(brand);
CREATE TABLE IF NOT EXISTS role_permissions(role TEXT, permission TEXT, allowed INTEGER,
  updated_by TEXT, updated_at TEXT, PRIMARY KEY(role,permission));
"""

class Store:
    def __init__(self, db_path):
        self.db_path = str(db_path)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)
        self._migrate_v22()
        # v2 migration/default: prescription gate OFF per owner (see module docstring)
        self.conn.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('require_prescription','0')")
        self.conn.commit()
        self._search_index = None      # hashed live-search index (v2.3)
        self._search_dirty = True
        self.last_search_ns = 0        # measured time of last search_products
        self.last_search_count = 0

    def close(self):
        self.conn.close()

    # ---------- audit ----------
    def audit(self, user, action, detail=""):
        prev = self.conn.execute("SELECT hash FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
        prev_hash = prev["hash"] if prev else "GENESIS"
        ts = _now()
        h = hashlib.sha256(f"{prev_hash}|{ts}|{user}|{action}|{detail}".encode()).hexdigest()
        self.conn.execute("INSERT INTO audit_log(ts,user,action,detail,prev_hash,hash) VALUES(?,?,?,?,?,?)",
                          (ts, user, action, detail, prev_hash, h))
        return h

    def verify_audit_chain(self):
        prev = "GENESIS"
        for r in self.conn.execute("SELECT * FROM audit_log ORDER BY id"):
            expect = hashlib.sha256(f"{prev}|{r['ts']}|{r['user']}|{r['action']}|{r['detail']}".encode()).hexdigest()
            if r["prev_hash"] != prev or r["hash"] != expect:
                return False
            prev = r["hash"]
        return True

    def require_prescription(self):
        r = self.conn.execute("SELECT value FROM settings WHERE key='require_prescription'").fetchone()
        return bool(r and str(r["value"]).strip().lower() in ("1","true","yes","on"))

    def _alert(self, user, kind, detail):
        self.conn.execute("INSERT INTO owner_alerts(ts,kind,detail,user) VALUES(?,?,?,?)",
                          (_now(), kind, detail, user))

    def owner_alerts(self, limit=100, unseen_only=False):
        q = "SELECT * FROM owner_alerts" + (" WHERE seen=0" if unseen_only else "") + " ORDER BY id DESC LIMIT ?"
        return [dict(r) for r in self.conn.execute(q, (limit,))]

    def mark_alerts_seen(self, user, role):
        if role != "owner":
            raise DomainError("Only Owner can clear owner alerts")
        with self.conn:
            self.conn.execute("UPDATE owner_alerts SET seen=1 WHERE seen=0")
            self.audit(user, "owner_alerts_seen", "")

    @staticmethod
    def _require_known_role(role):
        if role not in ROLES:
            raise DomainError("Not logged in / unknown role: action blocked")

    def _migrate_v22(self):
        """v2.2 counters/shifts/users migration for existing databases."""
        additions = {
            "users": [("display_name","TEXT DEFAULT ''"),("phone","TEXT DEFAULT ''"),
                      ("active","INTEGER DEFAULT 1"),("created_at","TEXT"),
                      ("created_by","TEXT DEFAULT ''"),("last_login","TEXT")],
            "sales": [("counter_id","INTEGER"),("shift_id","INTEGER")],
            "returns": [("counter_id","INTEGER"),("shift_id","INTEGER")],
            "expenses": [("counter_id","INTEGER"),("shift_id","INTEGER")],
            "cash_counts": [("counter_id","INTEGER"),("shift_id","INTEGER")],
        }
        for table, cols in additions.items():
            have = {r["name"] for r in self.conn.execute(f"PRAGMA table_info({table})")}
            for name, decl in cols:
                if name not in have:
                    self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
        if not self.conn.execute("SELECT COUNT(*) c FROM counters").fetchone()["c"]:
            for i, (name, loc) in enumerate([("Counter 1","Main entrance"),
                                             ("Counter 2","Prescription desk"),
                                             ("Counter 3","Night / overflow")], 1):
                self.conn.execute(
                    "INSERT INTO counters(code,name,location,status,opening_cash_default,paper,created_by,created_at,updated_at)"
                    " VALUES(?,?,?,'active',0,'thermal','system',?,?)",
                    (f"C{i}", name, loc, _now(), _now()))
        # Assign existing counter staff to Counter 1 so upgraded installs work at once.
        c1 = self.conn.execute("SELECT id FROM counters WHERE code='C1'").fetchone()
        if c1:
            for u in self.conn.execute(
                    "SELECT id FROM users WHERE role IN ('owner','pharmacist','salesman')"):
                self.conn.execute(
                    "INSERT OR IGNORE INTO user_counter_assignments(user_id,counter_id,is_primary,assigned_by,assigned_at)"
                    " VALUES(?,?,1,'system',?)", (u["id"], c1["id"], _now()))
        self.conn.commit()

    # ---------- permissions (non-collision) ----------
    def has_permission(self, role, permission):
        if role == "owner":
            return permission in PERMISSIONS
        if role not in ROLES or permission not in PERMISSIONS:
            return False
        if permission in HARD_DENIED.get(role, set()):
            return False
        row = self.conn.execute(
            "SELECT allowed FROM role_permissions WHERE role=? AND permission=?",
            (role, permission)).fetchone()
        if row is not None:
            return bool(row["allowed"])
        return permission in ROLE_PERMISSIONS.get(role, set())

    def require_permission(self, role, permission, message=None):
        self._require_known_role(role)
        if not self.has_permission(role, permission):
            raise DomainError(message or f"Role '{role}' does not have permission '{permission}'")

    def permission_matrix(self):
        return {role: {perm: self.has_permission(role, perm) for perm in PERMISSIONS}
                for role in ROLES}

    def set_role_permission(self, user, role, target_role, permission, allowed):
        self.require_permission(role, "roles_manage", "Only Owner can manage role permissions")
        if target_role == "owner":
            raise DomainError("Owner permissions cannot be reduced")
        if target_role not in ROLES or permission not in PERMISSIONS:
            raise DomainError("Unknown role or permission")
        if allowed and permission in HARD_DENIED.get(target_role, set()):
            raise DomainError(
                f"Non-collision rule: '{target_role}' can never be granted '{permission}'")
        with self.conn:
            self.conn.execute(
                "INSERT INTO role_permissions(role,permission,allowed,updated_by,updated_at) VALUES(?,?,?,?,?)"
                " ON CONFLICT(role,permission) DO UPDATE SET allowed=excluded.allowed,"
                " updated_by=excluded.updated_by, updated_at=excluded.updated_at",
                (target_role, permission, 1 if allowed else 0, user, _now()))
            self.audit(user, "role_permission",
                       f"{target_role}.{permission}={'ON' if allowed else 'OFF'}")
        return self.permission_matrix()

    # ---------- seeding ----------
    def seed_if_empty(self, target=1042):
        n = self.conn.execute("SELECT COUNT(*) c FROM products").fetchone()["c"]
        if n:
            return n
        products = generate_catalogue(target)
        with self.conn:
            for p in products:
                self.conn.execute(
                    "INSERT INTO products(code,brand,generic,strength,form,category,company,pack_size,"
                    "units_per_pack,unit_type,barcode,purchase_price,sale_price,min_stock,storage,cold_chain,"
                    "rx_required,schedule,high_alert,rack,synonyms,price_note) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (p["code"],p["brand"],p["generic"],p["strength"],p["form"],p["category"],p["company"],
                     p["pack_size"],p["units_per_pack"],p["unit_type"],p["barcode"],p["purchase_price"],
                     p["sale_price"],p["min_stock"],p["storage"],p["cold_chain"],p["rx_required"],
                     p["schedule"],p["high_alert"],p["rack"],p["synonyms"],p["price_note"]))
            for username, role, pw, display in [
                    ("owner","owner","owner123","Store Owner"),
                    ("pharmacist","pharmacist","pharma123","Pharmacist"),
                    ("salesman","salesman","sales123","Counter Salesman"),
                    ("accountant","accountant","accounts123","Accountant"),
                    ("auditor","auditor","audit123","Auditor (read-only)"),
                    ("inventory","inventory_officer","inventory123","Inventory Officer")]:
                salt, h = _hash_pw(pw)
                self.conn.execute(
                    "INSERT INTO users(username,role,salt,pw_hash,must_change,display_name,active,created_at,created_by)"
                    " VALUES(?,?,?,?,1,?,1,?,'system')", (username, role, salt, h, display, _now()))
            # default counters + assignments (migration also covers old DBs)
            self._migrate_v22()
            today = date.today()
            rows = self.conn.execute("SELECT id,units_per_pack,sale_price,purchase_price,schedule FROM products ORDER BY id").fetchall()
            for i, r in enumerate(rows):
                # deterministic sample stock: most products stocked, a few low/near-expiry/expired
                if i % 17 == 16:
                    continue  # out of stock examples
                packs = 2 + (i % 9)
                expiry = today + timedelta(days=180 + (i % 540))
                state = "active"
                if i % 61 == 30:
                    expiry = today + timedelta(days=18)   # near expiry
                if i % 97 == 50:
                    expiry = today - timedelta(days=20); state = "expired"
                if i % 131 == 70:
                    state = "quarantined"
                self.conn.execute(
                    "INSERT INTO batches(product_id,batch_no,expiry,qty_units,mrp_pack,cost_pack,state,supplier)"
                    " VALUES(?,?,?,?,?,?,?,?)",
                    (r["id"], f"B{1000+i}", expiry.isoformat(), packs * r["units_per_pack"],
                     r["sale_price"], r["purchase_price"], state, "Sample supplier (setup)"))
                if i % 5 == 0:  # second, later-expiry batch for FEFO demonstration
                    self.conn.execute(
                        "INSERT INTO batches(product_id,batch_no,expiry,qty_units,mrp_pack,cost_pack,state,supplier)"
                        " VALUES(?,?,?,?,?,?,?,?)",
                        (r["id"], f"B{5000+i}", (expiry + timedelta(days=240)).isoformat(),
                         3 * r["units_per_pack"], r["sale_price"], r["purchase_price"], "active",
                         "Sample supplier (setup)"))
            for key, val in [("store_name","Al Shifa Medical Company"),("store_address",""),
                             ("store_phone",""),("drug_licence",""),("qualified_person",""),
                             ("ntn",""),("paper","A4"),("require_prescription","0"),
                             ("logo_path","assets/al-shifa-logo-horizontal.png"),
                             ("sample_data","1")]:
                self.conn.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)",(key,val))
            self.conn.execute("INSERT INTO customers(name,phone,city,allergy,credit_limit,consent)"
                              " VALUES('Walk-in','','','',0,0)")
            self.audit("system","seed",f"{len(products)} products, sample batches (setup estimates)")
        self._invalidate_search()
        return len(products)

    # ---------- auth ----------
    def login(self, username, password):
        r = self.conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        if not r:
            raise DomainError("Invalid username or password")
        if not r["active"]:
            raise DomainError("Account is deactivated. Contact the Owner.")
        if r["locked_until"] and r["locked_until"] > time.time():
            raise DomainError("Account locked after repeated failures. Try again later.")
        _, h = _hash_pw(password, r["salt"])
        if not hmac.compare_digest(h, r["pw_hash"]):
            failed = r["failed"] + 1
            locked = time.time() + 300 if failed >= 5 else 0
            with self.conn:
                self.conn.execute("UPDATE users SET failed=?,locked_until=? WHERE id=?",(failed,locked,r["id"]))
            raise DomainError("Invalid username or password")
        with self.conn:
            self.conn.execute("UPDATE users SET failed=0,locked_until=0,last_login=? WHERE id=?",
                              (_now(), r["id"]))
            self.audit(username,"login",r["role"])
        return {"id": r["id"], "username": r["username"], "role": r["role"],
                "display_name": r["display_name"] or r["username"],
                "must_change": bool(r["must_change"]),
                "permissions": sorted(p for p in PERMISSIONS if self.has_permission(r["role"], p)),
                "assigned_counters": self.user_counters(r["username"])}

    def change_password(self, username, new_password):
        if len(new_password) < 8:
            raise DomainError("Password must be at least 8 characters")
        salt, h = _hash_pw(new_password)
        with self.conn:
            self.conn.execute("UPDATE users SET salt=?,pw_hash=?,must_change=0 WHERE username=?",(salt,h,username))
            self.audit(username,"password_change","")

    def logout(self, username):
        """End a session. Desktop app holds no server token, so logout is
        audited here and the GUI discards user/cart/page state and returns
        to the login screen; no page is reachable until next login."""
        if username:
            with self.conn:
                self.audit(username, "logout", "")
        return True

    # ---------- catalogue / inventory ----------
    def _invalidate_search(self):
        """Product/price/stock changed: rebuild hashed index on next search."""
        self._search_dirty = True

    def _ensure_search_index(self):
        if self._search_index is None or self._search_dirty:
            rows = self.conn.execute(
                "SELECT p.*, COALESCE(SUM(CASE WHEN b.state='active' AND b.expiry>=date('now')"
                " THEN b.qty_units ELSE 0 END),0) sellable,"
                " MIN(CASE WHEN b.state='active' AND b.expiry>=date('now') THEN b.expiry END)"
                " nearest_expiry FROM products p LEFT JOIN batches b ON b.product_id=p.id"
                " WHERE p.status='active' GROUP BY p.id").fetchall()
            self._search_index = HashedSearchIndex([dict(r) for r in rows])
            self._search_dirty = False
        return self._search_index

    def search_index_stats(self):
        return self._ensure_search_index().stats()

    def search_products(self, query, limit=50):
        """Live hashed-index search: O(1) bucket lookup per keystroke.

        ``p`` -> ``pa`` -> ``pan`` each fetch one precomputed hash bucket;
        no catalogue scan and no SQL per character. Measured duration of
        the lookup is kept in ``last_search_ns`` for the GUI status line.
        """
        index = self._ensure_search_index()
        start = time.perf_counter_ns()
        rows = index.search(query, limit)
        self.last_search_ns = time.perf_counter_ns() - start
        self.last_search_count = len(rows)
        return rows

    def product_count(self):
        return self.conn.execute("SELECT COUNT(*) c FROM products").fetchone()["c"]

    def add_product(self, user, role, data):
        self.require_permission(role, "inventory_edit", "Only Owner/Pharmacist can add products")
        code = data.get("code") or f"MED-{self.product_count()+1:04d}"
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO products(code,brand,generic,strength,form,category,company,pack_size,units_per_pack,"
                "unit_type,barcode,purchase_price,sale_price,min_stock,storage,cold_chain,rx_required,schedule,"
                "high_alert,rack,synonyms,price_note) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (code,data["brand"],data.get("generic",""),data.get("strength",""),data.get("form","Tablet"),
                 data.get("category","Tablets"),data.get("company",""),data.get("pack_size","10 tablets"),
                 int(data.get("units_per_pack",10)),data.get("unit_type","tablet"),
                 data.get("barcode") or f"896{int(time.time())%10**9:09d}0",
                 float(data.get("purchase_price",0)),float(data["sale_price"]),int(data.get("min_stock",10)),
                 "Room temperature",0,1 if data.get("rx_required") else 0,data.get("schedule","ordinary"),
                 0,"A-1","","owner-entered"))
            self.audit(user,"product_add",f"{code} {data['brand']}")
        self._invalidate_search()
        return cur.lastrowid

    def edit_price(self, user, role, product_id, new_price, reason=""):
        self.require_permission(role, "price_edit", "Only Owner/Pharmacist can edit prices")
        if new_price <= 0:
            raise DomainError("Price must be positive")
        r = self.conn.execute("SELECT sale_price,brand FROM products WHERE id=?",(product_id,)).fetchone()
        if not r:
            raise DomainError("Product not found")
        with self.conn:
            self.conn.execute("UPDATE products SET sale_price=? WHERE id=?",(new_price,product_id))
            self.conn.execute("INSERT INTO price_history(product_id,old_price,new_price,user,reason,ts)"
                              " VALUES(?,?,?,?,?,?)",(product_id,r["sale_price"],new_price,user,reason,_now()))
            self.audit(user,"price_edit",f"{r['brand']} {r['sale_price']}->{new_price} {reason}")
            self._alert(user,"price_change",f"{r['brand']}: Rs {r['sale_price']} -> Rs {new_price} by {user} {reason}")
        self._invalidate_search()

    def receive_batch(self, user, role, product_id, batch_no, expiry, packs, mrp_pack, cost_pack, supplier=""):
        self.require_permission(role, "stock_receive", "Only Owner/Pharmacist/Inventory can receive stock")
        if packs <= 0 or mrp_pack <= 0:
            raise DomainError("Packs and MRP must be positive")
        if date.fromisoformat(expiry) < date.today():
            raise DomainError("Expired stock cannot be received as sellable")
        p = self.conn.execute("SELECT units_per_pack FROM products WHERE id=?",(product_id,)).fetchone()
        if not p:
            raise DomainError("Product not found")
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO batches(product_id,batch_no,expiry,qty_units,mrp_pack,cost_pack,state,supplier)"
                " VALUES(?,?,?,?,?,?,'active',?)",
                (product_id,batch_no,expiry,int(packs)*p["units_per_pack"],mrp_pack,cost_pack,supplier))
            self.audit(user,"batch_receive",f"product {product_id} batch {batch_no} x{packs}")
        self._invalidate_search()
        return cur.lastrowid

    def adjust_stock(self, user, role, batch_id, delta, reason, checker=None):
        self.require_permission(role, "stock_adjust", "This role cannot adjust stock")
        if not reason:
            raise DomainError("Stock adjustment requires a reason code")
        b = self.conn.execute("SELECT b.*,p.sale_price,p.units_per_pack FROM batches b JOIN products p ON p.id=b.product_id WHERE b.id=?",(batch_id,)).fetchone()
        if not b:
            raise DomainError("Batch not found")
        if b["qty_units"] + delta < 0:
            raise DomainError("Adjustment would make stock negative")
        value = abs(delta) * (b["sale_price"]/max(b["units_per_pack"],1))
        if value > ADJUST_APPROVAL_THRESHOLD:
            if not checker:
                raise DomainError("Adjustment above threshold needs a second-person checker (maker-checker)")
            if checker == user:
                raise DomainError("Maker cannot approve their own adjustment")
        with self.conn:
            self.conn.execute("UPDATE batches SET qty_units=qty_units+? WHERE id=?",(delta,batch_id))
            self.conn.execute("INSERT INTO stock_adjustments(batch_id,delta,reason,value,maker,checker,status,ts)"
                              " VALUES(?,?,?,?,?,?, 'applied',?)",(batch_id,delta,reason,round(value,2),user,checker,_now()))
            self.audit(user,"stock_adjust",f"batch {b['batch_no']} delta {delta} {reason} checker={checker}")
        self._invalidate_search()

    def expiry_report(self):
        today = date.today()
        buckets = {}
        for lo, days in ((0,30),(30,60),(60,90)):  # disjoint 0-30 / 31-60 / 61-90
            r = self.conn.execute(
                "SELECT COUNT(*) batches, COALESCE(SUM(b.qty_units*(p.sale_price/p.units_per_pack)),0) value"
                " FROM batches b JOIN products p ON p.id=b.product_id"
                " WHERE b.state='active' AND b.expiry>date('now',?) AND b.expiry<=date('now',?)",
                (f"+{lo} days", f"+{days} days")).fetchone()
            if lo == 0:  # include expiring today in first bucket
                r = self.conn.execute(
                    "SELECT COUNT(*) batches, COALESCE(SUM(b.qty_units*(p.sale_price/p.units_per_pack)),0) value"
                    " FROM batches b JOIN products p ON p.id=b.product_id"
                    " WHERE b.state='active' AND b.expiry>=date('now') AND b.expiry<=date('now','+30 days')").fetchone()
            buckets[days] = {"batches": r["batches"], "value": round(r["value"],2),
                             "label": f"{lo+1 if lo else 0}-{days} days"}
        rows = self.conn.execute(
            "SELECT p.brand,b.batch_no,b.expiry,b.qty_units,b.state,p.company FROM batches b"
            " JOIN products p ON p.id=b.product_id WHERE b.expiry<=date('now','+90 days')"
            " ORDER BY b.expiry LIMIT 200").fetchall()
        return {"buckets": buckets, "rows": [dict(r) for r in rows]}

    def expiry_rows(self, bucket=None, state=None):
        """Rows for a clicked dashboard/expiry box (Flash-Fiber style
        auto-filter). bucket: 30/60/90 disjoint windows; state:
        'quarantined' = quarantined/recalled/expired or active-but-expired."""
        base = ("SELECT p.brand,b.batch_no,b.expiry,b.qty_units,b.state,p.company "
                "FROM batches b JOIN products p ON p.id=b.product_id WHERE ")
        if state == "quarantined":
            q = base + ("(b.state IN ('quarantined','recalled','expired') "
                        "OR (b.state='active' AND b.expiry<date('now'))) ORDER BY b.expiry")
            args = ()
        elif bucket in (30, 60, 90):
            lo = {30: -1, 60: 30, 90: 60}[bucket]
            q = base + ("b.state='active' AND b.expiry>date('now',?) "
                        "AND b.expiry<=date('now',?) ORDER BY b.expiry")
            args = (f"+{lo} days", f"+{bucket} days")
        else:
            q = base + "b.expiry<=date('now','+90 days') ORDER BY b.expiry"
            args = ()
        return [dict(r) for r in self.conn.execute(q, args)]

    def quarantine_batch(self, user, role, batch_id, reason=""):
        self.require_permission(role, "quarantine_recall", "Only Owner/Pharmacist/Inventory can quarantine stock")
        with self.conn:
            self.conn.execute("UPDATE batches SET state='quarantined' WHERE id=?",(batch_id,))
            self.audit(user,"quarantine",f"batch_id {batch_id} {reason}")
        self._invalidate_search()

    def start_recall(self, user, role, authority_ref, product_id, batch_no):
        self.require_permission(role, "quarantine_recall", "Only Owner/Pharmacist/Inventory can start a recall")
        with self.conn:
            self.conn.execute("UPDATE batches SET state='recalled' WHERE product_id=? AND batch_no=?",
                              (product_id,batch_no))
            cur = self.conn.execute("INSERT INTO recall_cases(authority_ref,product_id,batch_no,ts) VALUES(?,?,?,?)",
                                    (authority_ref,product_id,batch_no,_now()))
            self.audit(user,"recall_start",f"{authority_ref} batch {batch_no}")
        affected = self.conn.execute(
            "SELECT s.invoice_no,s.customer_name,si.qty FROM sale_items si JOIN sales s ON s.id=si.sale_id"
            " WHERE si.product_id=? AND si.batch_no=?",(product_id,batch_no)).fetchall()
        self._invalidate_search()
        return {"recall_id": cur.lastrowid, "affected_sales": [dict(r) for r in affected]}

    # ---------- prescriptions ----------
    def create_prescription(self, user, patient, prescriber, reference="", lines=None):
        if not patient.strip() or not prescriber.strip():
            raise DomainError("Patient and prescriber are required")
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO prescriptions(patient,prescriber,rx_date,reference,status,created_by,created_at)"
                " VALUES(?,?,?,?, 'Received',?,?)",(patient,prescriber,date.today().isoformat(),reference,user,_now()))
            for product_id, qty in (lines or []):
                self.conn.execute("INSERT INTO prescription_lines(prescription_id,product_id,authorised_qty)"
                                  " VALUES(?,?,?)",(cur.lastrowid,product_id,int(qty)))
            self.audit(user,"prescription_create",f"Rx-{cur.lastrowid} {patient}")
        return cur.lastrowid

    def advance_prescription(self, user, role, prescription_id):
        order = ["Received","Pharmacist-verified","Filling","Ready","Handed out"]
        r = self.conn.execute("SELECT status FROM prescriptions WHERE id=?",(prescription_id,)).fetchone()
        if not r:
            raise DomainError("Prescription not found")
        i = order.index(r["status"])
        if i >= len(order)-1:
            raise DomainError("Prescription already handed out")
        nxt = order[i+1]
        if nxt == "Pharmacist-verified" and role not in ("owner","pharmacist"):
            raise DomainError("Only Pharmacist/Owner can verify a prescription")
        with self.conn:
            self.conn.execute("UPDATE prescriptions SET status=? WHERE id=?",(nxt,prescription_id))
            self.audit(user,"prescription_status",f"Rx-{prescription_id} -> {nxt}")
        return nxt

    def list_prescriptions(self):
        rows = self.conn.execute(
            "SELECT rx.*, COALESCE(SUM(pl.authorised_qty-pl.dispensed_qty),0) owed FROM prescriptions rx"
            " LEFT JOIN prescription_lines pl ON pl.prescription_id=rx.id GROUP BY rx.id ORDER BY rx.id DESC").fetchall()
        return [dict(r) for r in rows]

    # ---------- checkout ----------
    def _fefo(self, product_id, qty):
        batches = self.conn.execute(
            "SELECT * FROM batches WHERE product_id=? AND state='active' AND expiry>=date('now')"
            " AND qty_units>0 ORDER BY expiry ASC, id ASC",(product_id,)).fetchall()
        alloc, remaining = [], qty
        for b in batches:
            take = min(remaining, b["qty_units"])
            if take:
                alloc.append((b, take)); remaining -= take
            if not remaining:
                break
        if remaining:
            raise DomainError(f"Insufficient sellable stock (short {remaining}). Expired/quarantined stock is never sold.")
        return alloc

    def checkout(self, user, role, cart, customer_name="Walk-in", customer_id=None, discount_pct=0,
                 discount_reason="", payment_method="Cash", paid=0, payment_ref="",
                 prescription_id=None, idempotency_key=None, counter_id=None, shift_id=None):
        self.require_permission(role, "sell", "This role cannot sell at the counter")
        shift = self._validate_shift_for_sale(user, role, counter_id, shift_id)
        if shift:
            counter_id, shift_id = shift["counter_id"], shift["id"]
        customer_name = (customer_name or "").strip() or "Walk-in"
        if not cart:
            raise DomainError("Cart is empty")
        if idempotency_key:
            existing = self.conn.execute("SELECT * FROM sales WHERE idempotency_key=?",(idempotency_key,)).fetchone()
            if existing:
                return self.get_sale(existing["id"])
        if discount_pct < 0 or discount_pct > 100:
            raise DomainError("Discount percentage must be between 0 and 100")
        if discount_pct > DISCOUNT_LIMIT.get(role,0):
            raise DomainError(f"Discount {discount_pct}% exceeds {role} limit {DISCOUNT_LIMIT.get(role,0)}%")
        if discount_pct > 0 and not discount_reason:
            raise DomainError("Discount requires a reason")
        if payment_method not in ("Cash","Card","EasyPaisa","JazzCash","Credit"):
            raise DomainError("Unknown payment method")
        if payment_method in ("Card","EasyPaisa","JazzCash") and not payment_ref.strip():
            raise DomainError(f"{payment_method} payment reference is mandatory")

        lines, subtotal, no_rx_items = [], 0.0, []
        rx_info = None
        if prescription_id:
            rx_info = self.conn.execute("SELECT * FROM prescriptions WHERE id=?",(prescription_id,)).fetchone()
            if not rx_info:
                raise DomainError("Prescription not found")
        for item in cart:
            pid, qty = item["product_id"], item["qty"]
            if not isinstance(qty, int) or isinstance(qty, bool) or qty <= 0:
                raise DomainError("Quantity must be a positive whole number of units")
            p = self.conn.execute("SELECT * FROM products WHERE id=? AND status='active'",(pid,)).fetchone()
            if not p:
                raise DomainError("Product not found or inactive")
            # OWNER RULE: no prescription required at POS. Gate only if the
            # owner has switched the compliance toggle ON in Settings.
            if (p["rx_required"] or p["schedule"] == "controlled") and not prescription_id:
                if self.require_prescription():
                    raise DomainError(f"{p['brand']} requires a prescription record before checkout "
                                      "(Settings compliance toggle 'require_prescription' is ON)")
                if p["brand"] not in no_rx_items:
                    no_rx_items.append(p["brand"])
            unit_rate = round(p["sale_price"] / p["units_per_pack"], 4)
            for batch, take in self._fefo(pid, qty):
                batch_unit_mrp = batch["mrp_pack"] / p["units_per_pack"]
                if unit_rate > batch_unit_mrp + 0.005:
                    raise DomainError(f"Sale rate exceeds batch MRP for {p['brand']} batch {batch['batch_no']}")
                amount = round(unit_rate * take, 2)
                subtotal += amount
                lines.append({"product": p, "batch": batch, "qty": take, "rate": unit_rate, "amount": amount})
        subtotal = round(subtotal, 2)
        discount = round(subtotal * discount_pct / 100.0, 2)
        if discount > subtotal:
            raise DomainError("Discount can never exceed the bill")
        total = round(subtotal - discount, 2)
        if total < 0:
            raise DomainError("Total can never be negative")
        if payment_method != "Credit" and paid < total:
            raise DomainError("Amount paid is less than total. Use Credit for udhaar (ledger entry is created).")
        if payment_method == "Credit" and not customer_id:
            raise DomainError("Credit sale needs a customer account for the udhaar ledger")
        change = round(max(paid - total, 0), 2) if payment_method != "Credit" else 0.0

        with self.conn:
            seq = self.conn.execute("SELECT COUNT(*) c FROM sales").fetchone()["c"] + 1
            invoice_no = f"INV-{1000+seq}"
            cur = self.conn.execute(
                "INSERT INTO sales(invoice_no,idempotency_key,customer_id,customer_name,cashier,subtotal,discount,"
                "tax,total,paid,change,payment_method,payment_ref,prescription_id,created_at,counter_id,shift_id)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (invoice_no,idempotency_key,customer_id,customer_name,user,subtotal,discount,0,total,
                 paid,change,payment_method,payment_ref,prescription_id,_now(),counter_id,shift_id))
            sale_id = cur.lastrowid
            for ln in lines:
                p, batch = ln["product"], ln["batch"]
                upd = self.conn.execute(
                    "UPDATE batches SET qty_units=qty_units-? WHERE id=? AND qty_units>=? AND state='active'",
                    (ln["qty"], batch["id"], ln["qty"]))
                if upd.rowcount != 1:
                    raise DomainError("Stock changed during checkout; sale rolled back")
                self.conn.execute(
                    "INSERT INTO sale_items(sale_id,product_id,batch_id,product_name,batch_no,expiry,qty,rate,amount)"
                    " VALUES(?,?,?,?,?,?,?,?,?)",
                    (sale_id,p["id"],batch["id"],p["brand"],batch["batch_no"],batch["expiry"],
                     ln["qty"],ln["rate"],ln["amount"]))
                if p["schedule"] == "controlled":
                    balance = self.conn.execute(
                        "SELECT COALESCE(SUM(qty_units),0) s FROM batches WHERE product_id=? AND state='active'",
                        (p["id"],)).fetchone()["s"]
                    self.conn.execute(
                        "INSERT INTO controlled_register(sale_id,patient,prescriber,product_id,product_name,"
                        "batch_no,qty,balance_after,qualified_person,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (sale_id, rx_info["patient"] if rx_info else (customer_name or "Walk-in"),
                         rx_info["prescriber"] if rx_info else "", p["id"], p["brand"],
                         batch["batch_no"], ln["qty"], balance, user, _now()))
                if prescription_id:
                    self.conn.execute(
                        "UPDATE prescription_lines SET dispensed_qty=dispensed_qty+?"
                        " WHERE prescription_id=? AND product_id=?",(ln["qty"],prescription_id,p["id"]))
            if payment_method == "Credit":
                owed = round(total - paid, 2)
                if owed > 0:
                    cust = self.conn.execute("SELECT credit_limit,credit_balance FROM customers WHERE id=?",
                                             (customer_id,)).fetchone()
                    if not cust:
                        raise DomainError("Customer not found")
                    if cust["credit_balance"] + owed > cust["credit_limit"] and cust["credit_limit"] > 0:
                        raise DomainError("Credit limit exceeded for this customer")
                    self.conn.execute("UPDATE customers SET credit_balance=credit_balance+? WHERE id=?",
                                      (owed,customer_id))
                    self.conn.execute("INSERT INTO credit_ledger(customer_id,sale_id,amount,kind,note,ts)"
                                      " VALUES(?,?,?,'credit','udhaar from sale',?)",(customer_id,sale_id,owed,_now()))
            self.audit(user,"sale",f"{invoice_no} total {total} {payment_method} discount {discount} {discount_reason} counter={counter_id} shift={shift_id}")
            if no_rx_items:
                self.audit(user,"sale_no_prescription",
                           f"{invoice_no} Rx/controlled sold WITHOUT prescription (owner rule, "
                           f"require_prescription=OFF) to {customer_name}: {', '.join(no_rx_items)}")
        self._invalidate_search()
        return self.get_sale(sale_id)

    def get_sale(self, sale_id):
        s = self.conn.execute("SELECT * FROM sales WHERE id=?",(sale_id,)).fetchone()
        if not s:
            raise DomainError("Sale not found")
        items = self.conn.execute("SELECT * FROM sale_items WHERE sale_id=? ORDER BY id",(sale_id,)).fetchall()
        d = dict(s); d["items"] = [dict(i) for i in items]
        return d

    def list_sales(self, limit=100):
        return [dict(r) for r in self.conn.execute("SELECT * FROM sales ORDER BY id DESC LIMIT ?",(limit,))]

    def list_sales_filtered(self, mode="all", limit=200):
        """Sales for a clicked box: today / credit / discounted / all."""
        where = {"today": "date(created_at)=date('now') AND status='completed'",
                 "credit": "payment_method='Credit' AND status='completed'",
                 "discounted": "discount>0 AND status='completed'",
                 "all": "1=1"}.get(mode, "1=1")
        return [dict(r) for r in self.conn.execute(
            f"SELECT * FROM sales WHERE {where} ORDER BY id DESC LIMIT ?", (limit,))]

    def list_returns(self, limit=200):
        return [dict(r) for r in self.conn.execute(
            "SELECT r.*, s.invoice_no FROM returns r JOIN sales s ON s.id=r.sale_id "
            "ORDER BY r.id DESC LIMIT ?", (limit,))]

    def process_return(self, user, role, sale_item_id, qty, sealed, reason=""):
        self.require_permission(role, "returns", "This role cannot process returns")
        if not isinstance(qty,int) or qty <= 0:
            raise DomainError("Return quantity must be positive")
        item = self.conn.execute("SELECT * FROM sale_items WHERE id=?",(sale_item_id,)).fetchone()
        if not item:
            raise DomainError("Sale line not found")
        if item["returned_qty"] + qty > item["qty"]:
            raise DomainError("Over-return: quantity exceeds quantity sold on this line")
        refund = round(item["rate"] * qty, 2)
        batch = self.conn.execute("SELECT * FROM batches WHERE id=?",(item["batch_id"],)).fetchone()
        restock = bool(sealed) and batch and batch["state"] == "active" and batch["expiry"] >= date.today().isoformat()
        with self.conn:
            self.conn.execute("UPDATE sale_items SET returned_qty=returned_qty+? WHERE id=?",(qty,sale_item_id))
            if restock:
                self.conn.execute("UPDATE batches SET qty_units=qty_units+? WHERE id=?",(qty,item["batch_id"]))
            sale_row = self.conn.execute("SELECT counter_id,shift_id FROM sales WHERE id=?",
                                         (item["sale_id"],)).fetchone()
            cur = self.conn.execute(
                "INSERT INTO returns(sale_id,sale_item_id,qty,refund,sealed,restocked,reason,user,ts,counter_id,shift_id)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?)",(item["sale_id"],sale_item_id,qty,refund,1 if sealed else 0,
                1 if restock else 0,reason,user,_now(),
                sale_row["counter_id"] if sale_row else None,
                sale_row["shift_id"] if sale_row else None))
            self.audit(user,"return",f"item {sale_item_id} qty {qty} refund {refund} restocked={restock}")
        self._invalidate_search()
        return {"return_id": cur.lastrowid, "refund": refund, "restocked": restock}

    def find_sale_by_invoice(self, invoice_no):
        r = self.conn.execute("SELECT id FROM sales WHERE invoice_no=?", (str(invoice_no).strip(),)).fetchone()
        if not r:
            raise DomainError("Invoice not found")
        return self.get_sale(r["id"])

    def return_by_invoice(self, user, role, invoice_no, product_name, qty, sealed, reason=""):
        """Return against the original invoice line (batch/refund from that sale)."""
        sale = self.find_sale_by_invoice(invoice_no)
        if sale["status"] == "voided":
            raise DomainError("Cannot return against a voided bill")
        match = [i for i in sale["items"] if product_name.lower() in i["product_name"].lower()
                 and i["returned_qty"] < i["qty"]]
        if not match:
            raise DomainError("No returnable line matching that medicine on this invoice")
        return self.process_return(user, role, match[0]["id"], qty, sealed, reason)

    def void_sale(self, user, role, sale_id, reason=""):
        self.require_permission(role, "void_bill", "Only Owner/Pharmacist can void a bill")
        if not reason.strip():
            raise DomainError("Bill void requires a reason")
        sale = self.get_sale(sale_id)
        if sale["status"] == "voided":
            raise DomainError("Bill already voided")
        with self.conn:
            for it in sale["items"]:
                back = it["qty"] - it["returned_qty"]
                if back > 0:
                    self.conn.execute("UPDATE batches SET qty_units=qty_units+? WHERE id=? AND state='active'",
                                      (back, it["batch_id"]))
            if sale["payment_method"] == "Credit" and sale["customer_id"]:
                owed = round(sale["total"] - sale["paid"], 2)
                if owed > 0:
                    self.conn.execute("UPDATE customers SET credit_balance=MAX(credit_balance-?,0) WHERE id=?",
                                      (owed, sale["customer_id"]))
                    self.conn.execute("INSERT INTO credit_ledger(customer_id,sale_id,amount,kind,note,ts)"
                                      " VALUES(?,?,?,'void',?,?)",(sale["customer_id"],sale_id,-owed,reason,_now()))
            self.conn.execute("UPDATE sales SET status='voided' WHERE id=?",(sale_id,))
            self.audit(user,"bill_void",f"{sale['invoice_no']} total {sale['total']} reason: {reason}")
            self._alert(user,"bill_void",f"{sale['invoice_no']} Rs {sale['total']} voided by {user}: {reason}")
        self._invalidate_search()
        return self.get_sale(sale_id)

    def low_stock_reorder(self, limit=100):
        rows = self.conn.execute(
            "SELECT p.id,p.code,p.brand,p.generic,p.company,p.min_stock,p.pack_size,p.sale_price,"
            " COALESCE(SUM(CASE WHEN b.state='active' AND b.expiry>=date('now') THEN b.qty_units ELSE 0 END),0) sellable,"
            " (SELECT supplier FROM batches WHERE product_id=p.id ORDER BY id DESC LIMIT 1) supplier"
            " FROM products p LEFT JOIN batches b ON b.product_id=p.id WHERE p.status='active'"
            " GROUP BY p.id HAVING sellable<=p.min_stock ORDER BY sellable ASC, p.brand LIMIT ?",(limit,)).fetchall()
        out=[]
        for r in rows:
            d=dict(r); d["suggested_reorder_units"]=max(d["min_stock"]*2-d["sellable"], d["min_stock"])
            out.append(d)
        return out

    @staticmethod
    def pricing_tiers(product):
        """Box / strip / unit pricing derived from the pack price. Strip = 10 units
        when the pack holds at least 10, otherwise the whole pack."""
        units=max(int(product["units_per_pack"]),1); pack=float(product["sale_price"])
        strip_units=10 if units>=10 else units
        return {"unit": round(pack/units,2), "strip_units": strip_units,
                "strip": round(pack/units*strip_units,2), "box_units": units, "box": round(pack,2)}

    def day_close_summary(self, day=None):
        day = day or date.today().isoformat()
        by_pay={m:{"invoices":0,"total":0.0} for m in ("Cash","Card","EasyPaisa","JazzCash","Credit")}
        for r in self.conn.execute(
                "SELECT payment_method,COUNT(*) n,COALESCE(SUM(total),0) t FROM sales"
                " WHERE date(created_at)=? AND status='completed' GROUP BY payment_method",(day,)):
            by_pay[r["payment_method"]]={"invoices":r["n"],"total":round(r["t"],2)}
        q=lambda sql:self.conn.execute(sql,(day,)).fetchone()
        s=q("SELECT COUNT(*) n,COALESCE(SUM(total),0) total,COALESCE(SUM(discount),0) discounts,"
            "COALESCE(SUM(CASE WHEN payment_method='Cash' THEN paid-change ELSE 0 END),0) cash_in"
            " FROM sales WHERE date(created_at)=? AND status='completed'")
        refunds=q("SELECT COALESCE(SUM(refund),0) t FROM returns WHERE date(ts)=?")["t"]
        expenses=q("SELECT COALESCE(SUM(amount),0) t FROM expenses WHERE date(ts)=?")["t"]
        voided=q("SELECT COUNT(*) n,COALESCE(SUM(total),0) t FROM sales WHERE date(created_at)=? AND status='voided'")
        return {"date":day,"invoices":s["n"],"gross_sales":round(s["total"],2),
                "discounts":round(s["discounts"],2),"by_payment":by_pay,
                "expected_cash":round(s["cash_in"]-refunds-expenses,2),
                "refunds":round(refunds,2),"expenses":round(expenses,2),
                "voided_invoices":voided["n"],"voided_total":round(voided["t"],2),
                "net":round(s["total"]-refunds-expenses,2)}

    def record_day_close(self, user, role, counted_cash, explanation=""):
        self.require_permission(role, "day_close", "This role cannot close the till")
        summary=self.day_close_summary()
        variance=self.blind_cash_count(user,f"Day close {summary['date']}",
                                       summary["expected_cash"],float(counted_cash),explanation)
        with self.conn:
            self.audit(user,"day_close",f"{summary['date']} expected {summary['expected_cash']} "
                                        f"counted {counted_cash} variance {variance}")
            if variance!=0:
                self._alert(user,"till_variance",f"Day close {summary['date']}: variance Rs {variance} "
                                                 f"by {user}. {explanation}")
        summary["counted_cash"]=float(counted_cash); summary["variance"]=variance
        return summary

    # ---------- registers / reports ----------
    def controlled_register(self, limit=200):
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM controlled_register ORDER BY id DESC LIMIT ?",(limit,))]

    def controlled_reconciliation(self):
        rows = self.conn.execute(
            "SELECT p.brand, COALESCE(SUM(CASE WHEN b.state='active' THEN b.qty_units ELSE 0 END),0) on_hand,"
            " COALESCE((SELECT SUM(qty) FROM controlled_register cr WHERE cr.product_id=p.id),0) sold"
            " FROM products p LEFT JOIN batches b ON b.product_id=p.id"
            " WHERE p.schedule='controlled' GROUP BY p.id ORDER BY p.brand").fetchall()
        return [dict(r) for r in rows]

    def dashboard(self):
        today = date.today().isoformat()
        q = lambda sql, args=(): self.conn.execute(sql,args).fetchone()
        sales = q("SELECT COUNT(*) invoices, COALESCE(SUM(total),0) total FROM sales WHERE date(created_at)=? AND status='completed'",(today,))
        stock = q("SELECT (SELECT COUNT(*) FROM products) products,"
                  " (SELECT COUNT(*) FROM batches WHERE state='active' AND expiry<date('now')) expired_active,"
                  " (SELECT COUNT(*) FROM batches WHERE state IN ('quarantined','recalled','expired')) quarantined,"
                  " (SELECT COUNT(*) FROM batches WHERE state='active' AND expiry BETWEEN date('now') AND date('now','+30 days')) near_expiry")
        credit = q("SELECT COALESCE(SUM(credit_balance),0) total FROM customers")
        owed = q("SELECT COALESCE(SUM(authorised_qty-dispensed_qty),0) owed FROM prescription_lines WHERE authorised_qty>dispensed_qty")
        return {"today_invoices": sales["invoices"], "today_sales": round(sales["total"],2),
                "products": stock["products"], "expired_active": stock["expired_active"],
                "quarantined": stock["quarantined"], "near_expiry_batches": stock["near_expiry"],
                "credit_outstanding": round(credit["total"],2), "owed_qty": owed["owed"],
                "low_stock": len(self.low_stock_reorder(100000)),
                "unseen_alerts": len(self.owner_alerts(100000, unseen_only=True)),
                "require_prescription": self.require_prescription(),
                "counters": self.list_counters(),
                "open_shifts": self.list_shifts(status="open"),
                "recent_sales": self.list_sales(8)}

    def reports_summary(self):
        q = lambda sql: self.conn.execute(sql).fetchone()
        s = q("SELECT COUNT(*) invoices, COALESCE(SUM(total),0) sales, COALESCE(SUM(discount),0) discounts FROM sales WHERE status='completed'")
        r = q("SELECT COALESCE(SUM(refund),0) refunds FROM returns")
        e = q("SELECT COALESCE(SUM(amount),0) expenses FROM expenses")
        val = q("SELECT COALESCE(SUM(b.qty_units*(p.sale_price/p.units_per_pack)),0) mrp_value,"
                " COALESCE(SUM(b.qty_units*(p.purchase_price/p.units_per_pack)),0) cost_value"
                " FROM batches b JOIN products p ON p.id=b.product_id WHERE b.state='active' AND b.expiry>=date('now')")
        by_user = [dict(x) for x in self.conn.execute(
            "SELECT cashier, COUNT(*) invoices, SUM(total) sales, SUM(discount) discounts FROM sales WHERE status='completed' GROUP BY cashier")]
        return {"invoices": s["invoices"], "sales": round(s["sales"],2), "discounts": round(s["discounts"],2),
                "refunds": round(r["refunds"],2), "expenses": round(e["expenses"],2),
                "stock_value_mrp": round(val["mrp_value"],2), "stock_value_cost": round(val["cost_value"],2),
                "by_user": by_user, "by_counter": self.sales_by_counter(),
                "by_shift": self.sales_by_shift(),
                "expiry": self.expiry_report()["buckets"]}

    def export_sales_csv(self, user, role):
        if not self.has_permission(role, "export"):
            raise DomainError("Salesman can export only own shift (use Reports with owner/pharmacist/accountant)")
        out = io.StringIO(); w = csv.writer(out)
        w.writerow(["invoice_no","created_at","customer","cashier","total","discount","payment","ref"])
        for s in self.list_sales(100000):
            w.writerow([s["invoice_no"],s["created_at"],s["customer_name"],s["cashier"],s["total"],
                        s["discount"],s["payment_method"],s["payment_ref"]])
        with self.conn:
            self.audit(user,"export_sales_csv","")
        return out.getvalue()

    def blind_cash_count(self, user, shift, expected, counted, explanation=""):
        variance = round(counted - expected, 2)
        if variance != 0 and not explanation:
            raise DomainError("Cash variance requires an explanation")
        with self.conn:
            self.conn.execute("INSERT INTO cash_counts(shift,expected,counted,variance,explanation,user,ts)"
                              " VALUES(?,?,?,?,?,?,?)",(shift,expected,counted,variance,explanation,user,_now()))
            self.audit(user,"cash_count",f"{shift} expected {expected} counted {counted} var {variance}")
        return variance

    def log_fridge_temp(self, user, fridge, temp_c):
        excursion = 1 if temp_c < 2 or temp_c > 8 else 0
        with self.conn:
            self.conn.execute("INSERT INTO cold_chain_logs(fridge,temp_c,logged_by,ts,excursion) VALUES(?,?,?,?,?)",
                              (fridge,temp_c,user,_now(),excursion))
            if excursion:
                self.conn.execute(
                    "UPDATE batches SET state='quarantined' WHERE state='active' AND product_id IN"
                    " (SELECT id FROM products WHERE cold_chain=1)")
            self.audit(user,"fridge_temp",f"{fridge} {temp_c}C excursion={excursion}")
        if excursion:
            self._invalidate_search()
        return {"excursion": bool(excursion)}

    # ---------- counters, shifts, users & roles (v2.2) ----------
    def _user_row(self, username):
        return self.conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()

    def list_counters(self, include_inactive=True):
        q = ("SELECT c.*, (SELECT username FROM shifts WHERE counter_id=c.id AND status='open' LIMIT 1) open_by,"
             " (SELECT id FROM shifts WHERE counter_id=c.id AND status='open' LIMIT 1) open_shift_id,"
             " (SELECT COUNT(*) FROM sales WHERE counter_id=c.id AND date(created_at)=date('now')"
             "   AND status='completed') today_invoices,"
             " (SELECT COALESCE(SUM(total),0) FROM sales WHERE counter_id=c.id"
             "   AND date(created_at)=date('now') AND status='completed') today_sales"
             " FROM counters c")
        if not include_inactive:
            q += " WHERE c.status='active'"
        return [dict(r) for r in self.conn.execute(q + " ORDER BY c.code")]

    def create_counter(self, user, role, code, name, location="", opening_cash_default=0,
                       printer_name="", paper="thermal", notes=""):
        self.require_permission(role, "counters_manage", "Only Owner can manage counters")
        code = str(code or "").strip().upper(); name = str(name or "").strip()
        if not code or not name:
            raise DomainError("Counter code and name are required")
        if paper not in ("A4", "thermal"):
            raise DomainError("Counter paper must be A4 or thermal")
        if float(opening_cash_default) < 0:
            raise DomainError("Opening cash cannot be negative")
        try:
            with self.conn:
                cur = self.conn.execute(
                    "INSERT INTO counters(code,name,location,status,opening_cash_default,printer_name,paper,notes,"
                    "created_by,created_at,updated_at) VALUES(?,?,?,'active',?,?,?,?,?,?,?)",
                    (code, name, location, float(opening_cash_default), printer_name, paper, notes,
                     user, _now(), _now()))
                self.audit(user, "counter_create", f"{code} {name}")
        except Exception as e:
            if "UNIQUE" in str(e):
                raise DomainError(f"Counter code {code} already exists")
            raise
        return cur.lastrowid

    def update_counter(self, user, role, counter_id, **fields):
        self.require_permission(role, "counters_manage", "Only Owner can manage counters")
        row = self.conn.execute("SELECT * FROM counters WHERE id=?", (counter_id,)).fetchone()
        if not row:
            raise DomainError("Counter not found")
        allowed = {"name","location","status","opening_cash_default","printer_name","paper","notes"}
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates:
            raise DomainError("Nothing to update")
        if updates.get("status") not in (None, "active", "inactive", "maintenance"):
            raise DomainError("Counter status must be active, inactive or maintenance")
        if updates.get("status") in ("inactive", "maintenance") and self._open_shift(counter_id=counter_id):
            raise DomainError("Close the open shift before taking this counter out of service")
        if updates.get("paper") not in (None, "A4", "thermal"):
            raise DomainError("Counter paper must be A4 or thermal")
        with self.conn:
            for k, v in updates.items():
                self.conn.execute(f"UPDATE counters SET {k}=? WHERE id=?", (v, counter_id))
            self.conn.execute("UPDATE counters SET updated_at=? WHERE id=?", (_now(), counter_id))
            self.audit(user, "counter_update", f"{row['code']} {updates}")
        return [c for c in self.list_counters() if c["id"] == counter_id][0]

    def user_counters(self, username):
        return [dict(r) for r in self.conn.execute(
            "SELECT c.*, a.is_primary FROM counters c JOIN user_counter_assignments a ON a.counter_id=c.id"
            " JOIN users u ON u.id=a.user_id WHERE u.username=? ORDER BY a.is_primary DESC, c.code",
            (username,))]

    def assign_user_counters(self, user, role, username, counter_ids, primary_counter_id=None):
        self.require_permission(role, "users_manage", "Only Owner can assign counters to users")
        target = self._user_row(username)
        if not target:
            raise DomainError("User not found")
        ids = []
        for cid in counter_ids or []:
            if not self.conn.execute("SELECT id FROM counters WHERE id=?", (cid,)).fetchone():
                raise DomainError(f"Counter {cid} not found")
            ids.append(int(cid))
        if target["role"] in ("salesman", "pharmacist") and not ids:
            raise DomainError("Counter staff must be assigned to at least one counter")
        primary = primary_counter_id or (ids[0] if ids else None)
        with self.conn:
            self.conn.execute("DELETE FROM user_counter_assignments WHERE user_id=?", (target["id"],))
            for cid in ids:
                self.conn.execute(
                    "INSERT INTO user_counter_assignments(user_id,counter_id,is_primary,assigned_by,assigned_at)"
                    " VALUES(?,?,?,?,?)", (target["id"], cid, 1 if cid == primary else 0, user, _now()))
            self.audit(user, "user_counters_assign", f"{username} counters={ids} primary={primary}")
        return self.user_counters(username)

    def _open_shift(self, counter_id=None, username=None):
        q = "SELECT * FROM shifts WHERE status='open'"
        args = []
        if counter_id is not None:
            q += " AND counter_id=?"; args.append(counter_id)
        if username is not None:
            q += " AND username=?"; args.append(username)
        return self.conn.execute(q + " ORDER BY id DESC LIMIT 1", args).fetchone()

    def current_shift(self, username):
        r = self._open_shift(username=username)
        return dict(r) if r else None

    def list_shifts(self, status=None, counter_id=None, username=None, limit=200):
        q = ("SELECT sh.*, c.code counter_code, c.name counter_name FROM shifts sh"
             " JOIN counters c ON c.id=sh.counter_id WHERE 1=1")
        args = []
        if status: q += " AND sh.status=?"; args.append(status)
        if counter_id: q += " AND sh.counter_id=?"; args.append(counter_id)
        if username: q += " AND sh.username=?"; args.append(username)
        rows = []
        for r in self.conn.execute(q + " ORDER BY sh.id DESC LIMIT ?", args + [limit]):
            d = dict(r); d.update(self.shift_summary(d["id"])); rows.append(d)
        return rows

    def shift_summary(self, shift_id):
        s = self.conn.execute(
            "SELECT COUNT(*) invoices, COALESCE(SUM(total),0) sales,"
            " COALESCE(SUM(CASE WHEN payment_method='Cash' THEN paid-change ELSE 0 END),0) cash_in,"
            " COALESCE(SUM(discount),0) discounts FROM sales WHERE shift_id=? AND status='completed'",
            (shift_id,)).fetchone()
        refunds = self.conn.execute(
            "SELECT COALESCE(SUM(refund),0) t FROM returns WHERE shift_id=?", (shift_id,)).fetchone()["t"]
        sh = self.conn.execute("SELECT opening_cash FROM shifts WHERE id=?", (shift_id,)).fetchone()
        opening = sh["opening_cash"] if sh else 0
        return {"invoices": s["invoices"], "sales": round(s["sales"], 2),
                "discounts": round(s["discounts"], 2), "refunds": round(refunds, 2),
                "expected_cash_now": round(opening + s["cash_in"] - refunds, 2)}

    def open_shift(self, user, role, counter_id, opening_cash=None):
        self.require_permission(role, "shift_open_close", "This role cannot open a counter shift")
        counter = self.conn.execute("SELECT * FROM counters WHERE id=?", (counter_id,)).fetchone()
        if not counter:
            raise DomainError("Counter not found")
        if counter["status"] != "active":
            raise DomainError(f"{counter['name']} is {counter['status']} and cannot open a shift")
        if self._open_shift(username=user):
            raise DomainError("You already have an open shift. Close or hand it over first.")
        busy = self._open_shift(counter_id=counter_id)
        if busy:
            raise DomainError(f"{counter['name']} already has an open shift by {busy['username']}")
        if role != "owner" and counter_id not in [c["id"] for c in self.user_counters(user)]:
            raise DomainError("You are not assigned to this counter. Ask the Owner to assign you.")
        opening = counter["opening_cash_default"] if opening_cash is None else float(opening_cash)
        if opening < 0:
            raise DomainError("Opening cash cannot be negative")
        acct = self._user_row(user)
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO shifts(counter_id,user_id,username,role,opened_at,opening_cash,status)"
                " VALUES(?,?,?,?,?,?,'open')",
                (counter_id, acct["id"] if acct else None, user, role, _now(), opening))
            self.audit(user, "shift_open", f"{counter['code']} opening Rs {opening}")
        return [x for x in self.list_shifts(status="open") if x["id"] == cur.lastrowid][0]

    def close_shift(self, user, role, counted_cash, explanation="", shift_id=None, force=False):
        self.require_permission(role, "shift_open_close" if not force else "counters_manage",
                                "This role cannot close a counter shift")
        sh = (self.conn.execute("SELECT * FROM shifts WHERE id=? AND status='open'", (shift_id,)).fetchone()
              if shift_id else self._open_shift(username=user))
        if not sh:
            raise DomainError("No open shift to close")
        if sh["username"] != user and not (force and role == "owner"):
            raise DomainError("Only the shift owner can close this shift (Owner may force-close)")
        summary = self.shift_summary(sh["id"])
        expected = summary["expected_cash_now"]
        counted = float(counted_cash)
        variance = round(counted - expected, 2)
        if variance != 0 and not str(explanation).strip():
            raise DomainError("Cash variance requires an explanation before closing the shift")
        with self.conn:
            self.conn.execute(
                "UPDATE shifts SET closed_at=?,expected_cash=?,counted_cash=?,variance=?,status='closed',"
                "close_explanation=?,approved_by=? WHERE id=?",
                (_now(), expected, counted, variance, explanation,
                 user if force and sh["username"] != user else "", sh["id"]))
            self.conn.execute(
                "INSERT INTO cash_counts(shift,expected,counted,variance,explanation,user,ts,counter_id,shift_id)"
                " VALUES(?,?,?,?,?,?,?,?,?)",
                (f"Shift {sh['id']} counter {sh['counter_id']}", expected, counted, variance,
                 explanation, user, _now(), sh["counter_id"], sh["id"]))
            self.audit(user, "shift_close",
                       f"shift {sh['id']} counter {sh['counter_id']} expected {expected} counted {counted} var {variance}")
            if variance != 0:
                self._alert(user, "till_variance",
                            f"Shift {sh['id']} (counter {sh['counter_id']}, {sh['username']}): "
                            f"variance Rs {variance}. {explanation}")
        return [x for x in self.list_shifts() if x["id"] == sh["id"]][0]

    def handover_shift(self, user, role, next_username, counted_cash, explanation=""):
        """Close my shift with a cash count and open the next user's shift on
        the same counter with that counted cash as opening float."""
        sh = self._open_shift(username=user)
        if not sh:
            raise DomainError("You have no open shift to hand over")
        nxt = self._user_row(next_username)
        if not nxt or not nxt["active"]:
            raise DomainError("Next user not found or deactivated")
        if not self.has_permission(nxt["role"], "shift_open_close"):
            raise DomainError(f"Role '{nxt['role']}' cannot run a counter shift")
        if self._open_shift(username=next_username):
            raise DomainError(f"{next_username} already has an open shift")
        if nxt["role"] != "owner" and sh["counter_id"] not in [c["id"] for c in self.user_counters(next_username)]:
            raise DomainError(f"{next_username} is not assigned to this counter")
        counter_id = sh["counter_id"]
        closed = self.close_shift(user, role, counted_cash, explanation, shift_id=sh["id"])
        with self.conn:
            self.conn.execute("UPDATE shifts SET handover_to=? WHERE id=?", (next_username, sh["id"]))
        opened = self.open_shift(next_username, nxt["role"], counter_id, opening_cash=float(counted_cash))
        with self.conn:
            self.audit(user, "shift_handover", f"counter {counter_id} {user} -> {next_username}")
        return {"closed": closed, "opened": opened}

    def _validate_shift_for_sale(self, user, role, counter_id, shift_id):
        """If a counter/shift is supplied (the GUI always supplies one), the
        sale must belong to that user's own open shift on that counter.
        Legacy/core calls without a counter remain allowed for compatibility."""
        if counter_id is None and shift_id is None:
            return None
        sh = (self.conn.execute("SELECT * FROM shifts WHERE id=? AND status='open'", (shift_id,)).fetchone()
              if shift_id else self._open_shift(counter_id=counter_id))
        if not sh:
            raise DomainError("No open shift on this counter. Open your shift before billing.")
        if counter_id is not None and sh["counter_id"] != counter_id:
            raise DomainError("Shift does not belong to the selected counter")
        if sh["username"] != user:
            raise DomainError(f"This counter shift belongs to {sh['username']}. "
                              "Only the shift owner can bill on it (non-collision).")
        return sh

    def sales_by_counter(self):
        return [dict(r) for r in self.conn.execute(
            "SELECT c.code, c.name, COUNT(s.id) invoices, COALESCE(SUM(s.total),0) sales,"
            " COALESCE(SUM(s.discount),0) discounts FROM counters c"
            " LEFT JOIN sales s ON s.counter_id=c.id AND s.status='completed'"
            " GROUP BY c.id ORDER BY c.code")]

    def sales_by_shift(self, limit=50):
        return self.list_shifts(limit=limit)

    # ---------- user administration ----------
    def list_users(self, user=None, role=None):
        if role is not None:
            self.require_permission(role, "users_view", "This role cannot view users")
        out = []
        for r in self.conn.execute(
                "SELECT id,username,display_name,phone,role,active,must_change,failed,locked_until,"
                "created_at,created_by,last_login FROM users ORDER BY role,username"):
            d = dict(r)
            d["counters"] = [c["code"] for c in self.user_counters(d["username"])]
            d["open_shift"] = bool(self._open_shift(username=d["username"]))
            out.append(d)
        return out

    def create_user(self, user, role, username, password, new_role, display_name="",
                    phone="", counter_ids=None):
        self.require_permission(role, "users_manage", "Only Owner can create users")
        username = str(username or "").strip().lower()
        if not username or " " in username:
            raise DomainError("Username is required and cannot contain spaces")
        if new_role not in ROLES:
            raise DomainError("Unknown role")
        if len(password or "") < 8:
            raise DomainError("Password must be at least 8 characters")
        if self._user_row(username):
            raise DomainError(f"Username {username} already exists")
        salt, h = _hash_pw(password)
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO users(username,role,salt,pw_hash,must_change,display_name,phone,active,created_at,created_by)"
                " VALUES(?,?,?,?,1,?,?,1,?,?)",
                (username, new_role, salt, h, display_name or username, phone, _now(), user))
            self.audit(user, "user_create", f"{username} role={new_role}")
        if counter_ids:
            self.assign_user_counters(user, role, username, counter_ids)
        elif new_role in ("salesman", "pharmacist"):
            c1 = self.conn.execute("SELECT id FROM counters WHERE code='C1'").fetchone()
            if c1:
                self.assign_user_counters(user, role, username, [c1["id"]])
        return cur.lastrowid

    def _active_owner_count(self):
        return self.conn.execute(
            "SELECT COUNT(*) c FROM users WHERE role='owner' AND active=1").fetchone()["c"]

    def update_user(self, user, role, username, display_name=None, phone=None,
                    new_role=None, active=None):
        self.require_permission(role, "users_manage", "Only Owner can manage users")
        target = self._user_row(username)
        if not target:
            raise DomainError("User not found")
        if username == user and (active is False or (new_role and new_role != "owner")):
            raise DomainError("You cannot deactivate or demote your own Owner account")
        if target["role"] == "owner" and target["active"] and self._active_owner_count() <= 1:
            if active is False or (new_role and new_role != "owner"):
                raise DomainError("The last active Owner cannot be deactivated or demoted")
        if new_role is not None and new_role not in ROLES:
            raise DomainError("Unknown role")
        if active is False and self._open_shift(username=username):
            raise DomainError("Close this user's open shift before deactivating the account")
        with self.conn:
            if display_name is not None:
                self.conn.execute("UPDATE users SET display_name=? WHERE username=?", (display_name, username))
            if phone is not None:
                self.conn.execute("UPDATE users SET phone=? WHERE username=?", (phone, username))
            if new_role is not None:
                self.conn.execute("UPDATE users SET role=? WHERE username=?", (new_role, username))
            if active is not None:
                self.conn.execute("UPDATE users SET active=? WHERE username=?",
                                  (1 if active else 0, username))
            self.audit(user, "user_update",
                       f"{username} role={new_role} active={active} display={display_name} phone={phone}")
        return [u for u in self.list_users() if u["username"] == username][0]

    def reset_user_password(self, user, role, username, new_password):
        self.require_permission(role, "users_manage", "Only Owner can reset passwords")
        if not self._user_row(username):
            raise DomainError("User not found")
        if len(new_password or "") < 8:
            raise DomainError("Password must be at least 8 characters")
        salt, h = _hash_pw(new_password)
        with self.conn:
            self.conn.execute(
                "UPDATE users SET salt=?,pw_hash=?,must_change=1,failed=0,locked_until=0 WHERE username=?",
                (salt, h, username))
            self.audit(user, "user_password_reset", username)
        return True

    def unlock_user(self, user, role, username):
        self.require_permission(role, "users_manage", "Only Owner can unlock users")
        with self.conn:
            self.conn.execute("UPDATE users SET failed=0,locked_until=0 WHERE username=?", (username,))
            self.audit(user, "user_unlock", username)
        return True

    # ---------- settings / print jobs ----------
    def get_settings(self):
        return {r["key"]: r["value"] for r in self.conn.execute("SELECT * FROM settings")}

    def save_settings(self, user, role, values):
        self.require_permission(role, "settings", "Only Owner can change store settings")
        with self.conn:
            for k, v in values.items():
                self.conn.execute("INSERT INTO settings(key,value) VALUES(?,?)"
                                  " ON CONFLICT(key) DO UPDATE SET value=excluded.value",(k,str(v)))
            self.audit(user,"settings_save",",".join(sorted(values)))
            if "require_prescription" in values:
                on = str(values["require_prescription"]).strip().lower() in ("1","true","yes","on")
                self.audit(user,"require_prescription_toggle",f"{'ON' if on else 'OFF'} by {user}")
                self._alert(user,"compliance_toggle",
                            f"require_prescription turned {'ON' if on else 'OFF'} by {user}")

    def record_print_job(self, sale_id, paper, status, detail=""):
        with self.conn:
            cur = self.conn.execute("INSERT INTO print_jobs(sale_id,paper,status,detail,ts) VALUES(?,?,?,?,?)",
                                    (sale_id,paper,status,detail,_now()))
        return cur.lastrowid

    # ---------- encrypted backup ----------
    def _backup_key(self, passphrase, salt):
        return hashlib.pbkdf2_hmac("sha256", passphrase.encode(), salt, 200_000, dklen=64)

    def create_backup(self, user, passphrase, out_path):
        if len(passphrase) < 8:
            raise DomainError("Backup passphrase must be at least 8 characters")
        tmp = str(out_path) + ".tmpdb"
        dest = sqlite3.connect(tmp)
        try:
            self.conn.backup(dest)
        finally:
            dest.close()
        plain = open(tmp,"rb").read(); os.remove(tmp)  # noqa
        salt, nonce = secrets.token_bytes(16), secrets.token_bytes(16)
        key = self._backup_key(passphrase, salt)
        enc_key, mac_key = key[:32], key[32:]
        stream = b"".join(hmac.new(enc_key, nonce + i.to_bytes(8,"big"), hashlib.sha256).digest()
                           for i in range((len(plain)//32)+1))[:len(plain)]
        cipher = bytes(a ^ b for a, b in zip(plain, stream))
        tag = hmac.new(mac_key, salt + nonce + cipher, hashlib.sha256).digest()
        with open(out_path,"wb") as f:
            f.write(b"ALSHIFA-BACKUP-1\n" + salt + nonce + tag + cipher)
        with self.conn:
            self.audit(user,"backup_create",str(out_path))
        return str(out_path)

    def verify_backup(self, passphrase, path):
        """Restore rehearsal: decrypt + open + count records. Never touches live data."""
        data = open(path,"rb").read()
        header = b"ALSHIFA-BACKUP-1\n"
        if not data.startswith(header):
            raise DomainError("Not an Al Shifa backup file")
        body = data[len(header):]
        salt, nonce, tag, cipher = body[:16], body[16:32], body[32:64], body[64:]
        key = self._backup_key(passphrase, salt)
        enc_key, mac_key = key[:32], key[32:]
        expect = hmac.new(mac_key, salt + nonce + cipher, hashlib.sha256).digest()
        if not hmac.compare_digest(tag, expect):
            raise DomainError("Backup authentication failed (wrong passphrase or tampered file)")
        stream = b"".join(hmac.new(enc_key, nonce + i.to_bytes(8,"big"), hashlib.sha256).digest()
                           for i in range((len(cipher)//32)+1))[:len(cipher)]
        plain = bytes(a ^ b for a, b in zip(cipher, stream))
        tmp = str(path) + ".rehearsal.db"
        open(tmp,"wb").write(plain)
        try:
            c = sqlite3.connect(tmp)
            counts = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                      for t in ("products","batches","sales","controlled_register","audit_log")}
            integrity = c.execute("PRAGMA integrity_check").fetchone()[0]
            c.close()
        finally:
            os.remove(tmp)
        if integrity != "ok":
            raise DomainError("Backup database integrity check failed")
        return counts
