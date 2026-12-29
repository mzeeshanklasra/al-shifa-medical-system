"""Branded invoice PDF (A4 + 80mm thermal) with embedded Al Shifa logo.

Stdlib only: the PDF is written directly and the logo JPEG is embedded as a
DCTDecode image XObject, so printing/PDF works on a plain Windows Python.
"""
import os, struct, subprocess, sys

def _jpeg_size(data):
    i = 2
    while i < len(data) - 9:
        if data[i] != 0xFF:
            i += 1; continue
        marker = data[i+1]
        if marker in (0xC0, 0xC1, 0xC2):
            h, w = struct.unpack(">HH", data[i+5:i+9])
            return w, h
        length = struct.unpack(">H", data[i+2:i+4])[0]
        i += 2 + length
    raise ValueError("Could not read JPEG dimensions")

def _esc(s):
    return str(s).replace("\\","\\\\").replace("(","\\(").replace(")","\\)")

def _pdf(pages, logo_jpeg):
    """pages: list of (width_pt, height_pt, content_stream_bytes)."""
    objects = []
    def add(body):
        objects.append(body if isinstance(body, bytes) else body.encode())
        return len(objects)
    logo_id = None
    if logo_jpeg and os.path.exists(logo_jpeg):
        data = open(logo_jpeg,"rb").read()
        w, h = _jpeg_size(data)
        logo_id = add(b"<< /Type /XObject /Subtype /Image /Width %d /Height %d "
                      b"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length %d >>\nstream\n"
                      % (w, h, len(data)) + data + b"\nendstream")
    font_id = add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    font_b = add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")
    page_ids = []
    for (pw, ph, content) in pages:
        cid = add(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
        resources = f"<< /Font << /F1 {font_id} 0 R /F2 {font_b} 0 R >>"
        if logo_id:
            resources += f" /XObject << /Logo {logo_id} 0 R >>"
        resources += " >>"
        pid = add(f"<< /Type /Page /Parent PAGES_ID 0 R /MediaBox [0 0 {pw} {ph}] "
                  f"/Resources {resources} /Contents {cid} 0 R >>")
        page_ids.append(pid)
    pages_id = add("<< /Type /Pages /Kids [" + " ".join(f"{p} 0 R" for p in page_ids) +
                   f"] /Count {len(page_ids)} >>")
    catalog_id = add(f"<< /Type /Catalog /Pages {pages_id} 0 R >>")
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objects, start=1):
        body = body.replace(b"PAGES_ID", str(pages_id).encode())
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects)+1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objects)+1} /Root {catalog_id} 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode()
    return bytes(out)

def _text(x, y, s, size=10, bold=False, color="0.08 0.20 0.18"):
    return (f"BT /{'F2' if bold else 'F1'} {size} Tf {color} rg {x} {y} Td ({_esc(s)}) Tj ET\n").encode()

def _line(x1, y1, x2, y2):
    return f"0.75 0.85 0.80 RG 0.7 w {x1} {y1} m {x2} {y2} l S\n".encode()

def _identity_lines(settings):
    lines = [settings.get("store_name","Al Shifa Medical Company")]
    for key, label in [("store_address",""),("store_phone","Phone: "),
                       ("drug_licence","Drug Licence: "),("qualified_person","Qualified Person: "),
                       ("ntn","NTN: ")]:
        v = (settings.get(key) or "").strip()
        if v:
            lines.append(label + v)
    return lines

def invoice_pdf_bytes(sale, settings, paper="A4", logo_jpeg=None, copy=False, sample=False):
    ident = _identity_lines(settings)
    if paper == "thermal":
        pw, ph = 227, 620  # 80mm wide
        c = bytearray()
        if logo_jpeg:
            c += b"q 150 0 0 45 38 552 cm /Logo Do Q\n"
        y = 536
        for i, ln in enumerate(ident):
            c += _text(20, y, ln[:38], 10 if i == 0 else 8, bold=(i == 0)); y -= 13
        c += _text(20, y, f"Invoice {sale['invoice_no']}" + ("  COPY" if copy else ""), 10, True); y -= 13
        c += _text(20, y, f"{sale['created_at']}  Cashier: {sale['cashier']}", 8); y -= 11
        c += _text(20, y, f"Customer: {sale['customer_name']}", 8); y -= 8
        c += _line(16, y, 211, y); y -= 15
        for it in sale["items"]:
            c += _text(16, y, it["product_name"][:34], 8.5, True); y -= 11
            c += _text(16, y, f"  {it['batch_no']} Exp {it['expiry']}  x{it['qty']}  Rs {it['amount']:.2f}", 8); y -= 13
        c += _line(16, y, 211, y); y -= 16
        for label, val in [("Subtotal", sale["subtotal"]), ("Discount", sale["discount"]),
                           ("GRAND TOTAL", sale["total"]), ("Paid", sale["paid"]), ("Change", sale["change"])]:
            c += _text(16, y, f"{label}: Rs {val:.2f}", 10 if label == "GRAND TOTAL" else 9,
                       bold=(label == "GRAND TOTAL")); y -= 14
        c += _text(16, y, f"Payment: {sale['payment_method']} {sale['payment_ref'] or ''}", 8); y -= 16
        c += _text(16, y, "Check batch and expiry at counter.", 8); y -= 11
        c += _text(16, y, "Keep invoice for returns.", 8); y -= 14
        if sample:
            c += _text(16, y, "SAMPLE - NOT A TAX INVOICE", 8, True, "0.71 0.33 0.04")
        return _pdf([(pw, ph, bytes(c))], logo_jpeg)
    # A4
    pw, ph = 595, 842
    c = bytearray()
    if logo_jpeg:
        c += b"q 210 0 0 63 48 748 cm /Logo Do Q\n"
    c += _text(430, 792, "INVOICE" + ("  COPY" if copy else ""), 22, True, "0.03 0.20 0.18")
    c += _text(430, 770, sale["invoice_no"], 12, True)
    c += _text(430, 754, sale["created_at"], 10)
    y = 726
    for i, ln in enumerate(ident):
        c += _text(48, y, ln, 13 if i == 0 else 10, bold=(i == 0)); y -= 16
    if len(ident) == 1:
        c += _text(48, y, "(Address / phone / licence print here once owner enters them in Settings)",
                   9, False, "0.45 0.52 0.50"); y -= 16
    y -= 6
    c += _text(48, y, f"Customer: {sale['customer_name']}     Cashier: {sale['cashier']}", 10); y -= 14
    c += _line(48, y, 547, y); y -= 20
    for x, h in [(48,"Medicine"),(300,"Batch"),(372,"Expiry"),(438,"Qty"),(478,"Rate"),(512,"Amount")]:
        c += _text(x, y, h, 10, True)
    y -= 8; c += _line(48, y, 547, y); y -= 18
    for it in sale["items"]:
        c += _text(48, y, it["product_name"][:46], 10)
        c += _text(300, y, it["batch_no"], 10)
        c += _text(372, y, it["expiry"], 10)
        c += _text(438, y, str(it["qty"]), 10)
        c += _text(478, y, f"{it['rate']:.2f}", 10)
        c += _text(512, y, f"{it['amount']:.2f}", 10)
        y -= 17
    y -= 4; c += _line(48, y, 547, y); y -= 22
    for label, val, bold, size in [("Subtotal",sale["subtotal"],False,11),
                                   ("Discount",sale["discount"],False,11),
                                   ("Tax",sale["tax"],False,11),
                                   ("GRAND TOTAL",sale["total"],True,15),
                                   ("Amount Paid",sale["paid"],False,11),
                                   ("Change",sale["change"],False,11)]:
        c += _text(380, y, label, size, bold)
        c += _text(500, y, f"Rs {val:.2f}", size, bold)
        y -= 20 if bold else 17
    y -= 8
    c += _text(48, y, f"Payment: {sale['payment_method']}" +
               (f"  Ref: {sale['payment_ref']}" if sale["payment_ref"] else ""), 10); y -= 26
    c += _text(48, y, "Check batch and expiry at counter. Keep invoice for returns.", 10, True); y -= 16
    c += _text(48, y, "Thank you for choosing Al Shifa Medical Company.", 10); y -= 22
    if sample:
        c += _text(48, y, "SAMPLE / DEMO DATA - NOT A LEGAL TAX INVOICE", 11, True, "0.71 0.33 0.04")
    return _pdf([(pw, ph, bytes(c))], logo_jpeg)

def save_invoice_pdf(sale, settings, out_path, paper="A4", logo_jpeg=None, copy=False, sample=False):
    data = invoice_pdf_bytes(sale, settings, paper, logo_jpeg, copy, sample)
    with open(out_path, "wb") as f:
        f.write(data)
    return out_path

def print_pdf(pdf_path):
    """Send PDF to the OS default printer. Returns (ok, detail) honestly."""
    try:
        if sys.platform.startswith("win"):
            os.startfile(pdf_path, "print")  # noqa: S606 - Windows shell print verb
            return True, "Sent to Windows default printer"
        # Linux/macOS: try lp/cups, else open for manual print
        for cmd in (["lp", pdf_path], ["lpr", pdf_path]):
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
                if r.returncode == 0:
                    return True, f"Sent via {cmd[0]}: {r.stdout.strip()}"
            except FileNotFoundError:
                continue
        return False, "No printer command available (lp/lpr not found). PDF kept for manual printing."
    except Exception as e:
        return False, f"Print failed: {e}. PDF kept - sale is safe, retry printing."
