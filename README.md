# Al Shifa Medical Company — Real Medical Management System v2.3

![Al Shifa logo](assets/al-shifa-logo-horizontal.png)

Working, offline-first desktop software for a medical store: POS billing,
invoice printing with logo (A4 + 80 mm thermal + PDF), inventory with batch/
expiry control, optional prescription records, controlled-medicine register,
reports, settings, users/roles, encrypted backup and tamper-evident audit log.

## Owner rule: no prescription required at POS

**No prescription is required for any medicine at checkout.** A prescription
is an optional attachment/record only ("Prescriptions (Optional)" in the
sidebar; "Prescription ID (optional)" at POS). Rx and controlled items sell
without one; controlled sales still auto-create a register entry at sale time
(patient = customer name, or "Walk-in"), and every no-prescription Rx/
controlled sale is written to the audit log.

The owner can restore the gate any time: **Settings → "Compliance: require
prescription at POS"** (setting `require_prescription`, **default OFF**).
When ON, Rx/controlled checkout without a prescription ID is blocked again.

> **LEGAL CAUTION:** Pakistan law may require a prescription for Schedule B/D
> and controlled medicines. Selling without one is the **owner's
> responsibility and legal risk** — this software records such sales in the
> controlled register and audit log; it does not make them lawful.

## Run it (Windows)

1. Install Python 3 from python.org (tick "Add Python to PATH").
2. Double-click **`RUN-Al-Shifa.bat`**.
   - **First run only:** creates a `.venv` virtual environment and a Desktop
     shortcut ("Al Shifa Medical System v2.3"), then launches.
   - **Later runs:** setup is skipped; the app opens directly.
3. It opens at the **login screen** (real session). Demo view with sample
   sales and no login: `.venv\Scripts\python.exe app.py --demo`

No internet, no extra packages: Python standard library only (Tkinter + SQLite).

Demo logins (normal mode): `owner/owner123`, `pharmacist/pharma123`,
`salesman/sales123`, `accountant/accounts123`, `auditor/audit123`,
`inventory/inventory123`.
**Demo passwords must be changed before real-data mode — the software forces it.**

## What is inside

- **Catalogue:** 1,042 products (real brand/generic names, strengths, forms,
  Pakistani companies, pack sizes, 14 categories). Every starter price is a
  **setup estimate only** — never claimed as market/MRP price. Owner edits
  prices manually; price history is kept and issued invoices never change.
- **POS live search (v2.3):** hashed-index search updates on **every
  character** typed or erased — `p` → `pa` → `pan` → `panadol` narrows
  instantly, no Search button or Enter needed (Inventory search is live
  too). Exact/prefix/n-gram hash buckets answer each keystroke in
  nanoseconds-to-microseconds (status line under the search box shows
  the measured time, e.g. `13,420 ns (13.4 µs)`); run
  `python benchmark_search.py` for the full table. Search by brand,
  generic, barcode, code, substring or Roman-Urdu synonym
  (e.g. "bukhar"), FEFO batch allocation, **Unit / Strip (10) / Box-Pack**
  quantity modes, discount by role with reason, Cash/Card/EasyPaisa/JazzCash/
  Credit (udhaar ledger), payment reference mandatory for non-cash,
  prescription ID optional (see owner rule above).
- **Safety enforced in code, not just hidden in UI:** expired/recalled/
  quarantined stock can never be sold; batch MRP is the price ceiling;
  controlled sales generate register entries with running balance at sale
  time; discount can never exceed the bill; underpaid "paid" sales are
  impossible; duplicate checkout (same idempotency key) never double-sells;
  logged-out/unknown roles cannot sell, return or void.
- **Invoice & printing:** Al Shifa logo embedded on A4 and 80 mm thermal PDFs,
  batch + expiry on every line, totals/paid/change, reprint marked COPY,
  print failure is reported honestly and the PDF is kept.
  Store address/phone/licence/qualified-person print only when the owner
  enters them in Settings — nothing is invented.
- **Returns & voids:** returns against the original invoice line (batch and
  refund from that sale, over-return blocked, sealed-only restock); bill void
  (Owner/Pharmacist, reason required) restores stock, reverses credit, and
  logs an owner alert. Voided bills are excluded from sales/day-close totals.
- **Inventory & expiry:** batch states, disjoint **0–30 / 31–60 / 61–90 day**
  expiry value-at-risk buckets, **low-stock reorder list** (sellable vs
  minimum, suggested reorder quantity, last supplier), quarantine, recall
  workflow listing affected sales, cold-chain fridge log with excursion
  quarantine, stock adjustment with reason + maker-checker.
- **Records & money:** optional prescription queue (Received → Verified →
  Filling → Ready → Handed out) with owed quantities, controlled register
  with daily reconciliation, **till / day-close summary** (invoices, gross,
  discounts, refunds, expenses, voided bills, totals by Cash/Card/EasyPaisa/
  JazzCash/Credit, expected cash), blind cash count, reports with leakage
  view and CSV export (logged).
- **Owner alert log:** price changes, bill voids, till variance and
  compliance-toggle changes are recorded for the owner (Reports page,
  unseen count on Dashboard).
- **Dashboard (v2.2):** every box is clickable and opens the corresponding
  screen **auto-filtered** (Flash-Fiber style): Today's sales → today's
  invoices, Low-stock → low-stock inventory only, Near-expiry/Quarantined →
  filtered expiry list, Owner alerts → alert log, Credit outstanding →
  credit invoices, Prescription gate → compliance setting, owed qty →
  owed prescriptions; recent-sale row click opens that invoice. Blue
  filter banner with "Show all" clears it. Boxes a role cannot open are
  not clickable. Labelled sidebar sections
  (MAIN / COUNTER / STOCK / RECORDS / ADMIN) showing only the sections the
  signed-in role may use. Pharmacy green `#15803D`, trust blue `#0369A1`,
  background `#F0FDF4`.

- **Counters, shifts, users & roles (v2.2):** multiple counters (C1/C2/C3
  seeded, Owner adds/edits code, name, location, status, default opening
  cash, printer and paper); each counter user is assigned to counters and
  opens **one shift on one counter** with an opening cash float — a counter
  can have only one open shift and a user only one open shift. POS billing
  requires the signed-in user's own open shift; every sale/return is stamped
  with counter + shift, and nobody can bill on another user's shift.
  Closing a shift counts cash against expected (opening + cash sales −
  refunds), variance needs an explanation and raises an owner alert;
  **handover** closes one user and opens the next on the same counter with
  the counted cash. Dashboard counter boxes click through to that counter's
  shifts; Reports break sales down by user, counter and shift.
  **Users & Roles** (Owner; Auditor read-only): create/edit/deactivate users,
  reset passwords (change forced at next login), unlock accounts, assign
  counters, and tune a 25-permission matrix for six roles — Owner,
  Pharmacist, Salesman, Accountant, Auditor (read-only), Inventory Officer.
  **Non-collision hard rules** cannot be overridden even by the Owner:
  Accountant/Auditor/Inventory can never sell, Salesman can never manage
  users/edit prices/void, Pharmacist can never change settings or users,
  and the last active Owner cannot be deactivated or demoted.
- **Security:** role permissions, login lockout, forced demo-password change,
  **Logout button on every page** (sidebar bottom + header top-right) ending
  the session immediately back to the login screen (cart cleared, no page
  reachable until next login, logout audit-logged), auto-logout after
  45 minutes inactive,
  encrypted backup with owner passphrase + restore rehearsal that never
  touches live data, tamper-evident audit log (chained hashes).

## Tests

Double-click `RUN-Tests.bat`, or:

```
python -m unittest discover -s tests -v
```

75 functional + attack + GUI tests: catalogue size/uniqueness, FEFO, expired/
quarantined blocking, **Rx sale without prescription succeeds + audit**,
**controlled sale without prescription succeeds + register (Walk-in/named
patient) + audit**, **compliance toggle ON blocks Rx/controlled, OFF allows**,
discount/payment integrity, idempotent checkout, oversell, negative/
fractional quantity, discount over bill, logged-out/unknown-role gates,
returns (incl. by original invoice), bill void + double-void, credit limits,
maker-checker, expiry buckets, low-stock reorder, pricing tiers, day-close
by payment method, owner alerts, audit tampering, backup wrong-passphrase/
tamper, invoice PDF logo on A4 + thermal, SQL-injection search, login lockout, **logout visible on all 9 pages + session-end/back-to-login,
dashboard boxes opening auto-filtered screens, role-blocked boxes,
**counter/shift open-close-handover, shift-owner billing, cash variance,
user create/deactivate/reset, counter assignment, permission matrix and
hard non-collision denials**.

## Folders

| Path | Contents |
|---|---|
| `RUN-Al-Shifa.bat` | One-time setup (venv + Desktop shortcut), then launch |
| `START-HERE.txt` | First-run steps and the owner rule in plain words |
| `app.py` | Desktop GUI (Tkinter) |
| `alshifa/core.py` | Business rules, SQLite, backup, audit |
| `alshifa/catalogue.py` | 1,042-product starter catalogue plan |
| `alshifa/invoice.py` | Branded A4/thermal invoice PDF + printing |
| `assets/` | Al Shifa logo (PNG + JPG for PDF embedding) |
| `screenshots/` | Real screenshots of the running v2.2 software |
| `invoices/` | Sample A4 + thermal invoice PDFs (demo data) |
| `tests/` | 75 automated tests |

The database (`al-shifa.db`) is created on first run next to `app.py`.
Back it up from Settings with your own passphrase and keep the passphrase safe.
