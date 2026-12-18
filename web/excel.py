"""Excel template and import for items with their quantities on hand."""
from decimal import Decimal, InvalidOperation
from io import BytesIO

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from ledger.models import Account
from stock.models import Item, ItemType

ZERO = Decimal("0")

# (header, key, help, example)
COLUMNS = [
    ("Code", "code", "Leave empty for new items: the system gives the next code for the type. "
                     "Fill it to update an existing item.", ""),
    ("Description", "name", "Required. The item's name as it shows on invoices.", "PLA filament 1.75 mm black 1 kg"),
    ("Type", "type", "Merchandise, Raw material, Manufactured, Service or Project. Empty = Merchandise.", "Merchandise"),
    ("Category", "category", "Any name, e.g. Filament. New categories are created.", "Filament"),
    ("Unit", "unit", "Empty = pc.", "pc"),
    ("Price 1 (retail)", "price1", "Selling price, USD.", 12),
    ("Price 2 (wholesale)", "price2", "Second price, USD.", 10),
    ("Min stock", "min_stock", "Warn when stock falls below this.", 5),
    ("Barcode", "barcode", "", ""),
    ("Length mm", "length_mm", "Package size of one piece, for sharing sea freight by volume.", 200),
    ("Width mm", "width_mm", "", 200),
    ("Height mm", "height_mm", "", 70),
    ("Weight kg", "weight_kg", "Package weight of one piece, for sharing air freight by weight.", 1.3),
    ("Supplier code", "supplier", "Optional. The supplier's account code, e.g. 4010001.", ""),
    ("Qty on hand", "qty", "Pieces you have now. Added to stock with one Stock in (Opening stock).", 10),
    ("Unit cost", "cost", "What one piece cost you, USD. Needed when Qty on hand is filled.", 5.7),
]
NUMERIC = {"price1", "price2", "min_stock", "length_mm", "width_mm", "height_mm", "weight_kg", "qty", "cost"}
TYPE_WORDS = {
    "merch": ItemType.MERCHANDISE, "merchandise": ItemType.MERCHANDISE, "resale": ItemType.MERCHANDISE,
    "raw": ItemType.RAW, "raw material": ItemType.RAW,
    "made": ItemType.MADE, "manufactured": ItemType.MADE, "manufactured product": ItemType.MADE,
    "service": ItemType.SERVICE, "project": ItemType.PROJECT, "project work": ItemType.PROJECT,
}


def template_bytes():
    wb = Workbook()
    ws = wb.active
    ws.title = "Items"
    dark, yellow = PatternFill("solid", fgColor="2B2B2B"), PatternFill("solid", fgColor="F5C400")
    for c, (head, key, _, ex) in enumerate(COLUMNS, 1):
        cell = ws.cell(1, c, head)
        cell.font = Font(bold=True, color="1C1C1C" if key in ("name",) else "FFFFFF")
        cell.fill = yellow if key == "name" else dark
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        ws.cell(2, c, ex if ex != "" else None)
        ws.column_dimensions[cell.column_letter].width = 30 if key == "name" else 14
    ws.freeze_panes = "B2"
    ws.row_dimensions[1].height = 32
    dv = DataValidation(type="list", formula1='"Merchandise,Raw material,Manufactured,Service,Project"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add("C2:C5000")
    h = wb.create_sheet("How to fill")
    h.append(["REX TECH ERP item import"])
    h["A1"].font = Font(bold=True, size=14)
    h.append(["One row per item. Row 2 on the Items sheet is an example: overwrite or delete it. "
              "Keep the headers in row 1 as they are."])
    h.append([])
    h.append(["Column", "What to put"])
    h["A4"].font = h["B4"].font = Font(bold=True)
    for head, _, help_, _ in COLUMNS:
        h.append([head, help_])
    h.column_dimensions["A"].width = 22
    h.column_dimensions["B"].width = 100
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def _num(v):
    if v is None or (isinstance(v, str) and not v.strip()):
        return ZERO
    try:
        return Decimal(str(v).replace(",", "").strip())
    except InvalidOperation:
        raise ValueError(f"'{v}' is not a number")


def parse(fileobj):
    """Read the upload. Returns a list of row dicts, each with 'row', 'action', 'errors' and the cleaned values."""
    try:
        wb = load_workbook(fileobj, read_only=True, data_only=True)
    except Exception:
        raise ValueError("This is not an Excel (.xlsx) file. Save it as .xlsx and try again.")
    ws = wb["Items"] if "Items" in wb.sheetnames else wb.worksheets[0]
    rows = ws.iter_rows(values_only=True)
    heads = [str(h or "").strip().lower() for h in next(rows, [])]
    want = {head.lower(): key for head, key, _, _ in COLUMNS}
    idx = {want[h]: i for i, h in enumerate(heads) if h in want}
    if "name" not in idx:
        raise ValueError("The first row must hold the template's headers (at least 'Description'). Download the template and copy your data into it.")
    by_code = {i.code: i for i in Item.objects.all()}
    by_name = {i.name.strip().lower(): i for i in Item.objects.all()}
    suppliers = set(Account.objects.filter(group="supplier", is_main=False).values_list("code", flat=True))
    out, seen = [], set()
    for n, raw in enumerate(rows, start=2):
        get = lambda k: raw[idx[k]] if k in idx and idx[k] < len(raw) else None
        if not any(v not in (None, "") for v in raw):
            continue
        r = {"row": n, "errors": []}
        for _, key, _, _ in COLUMNS:
            v = get(key)
            if key in NUMERIC:
                try:
                    r[key] = str(_num(v))
                except ValueError as e:
                    r["errors"].append(f"{key}: {e}")
                    r[key] = "0"
            else:
                r[key] = "" if v is None else str(v).strip()
                if isinstance(v, float) and v.is_integer():
                    r[key] = str(int(v))
        t = r["type"].lower()
        r["type"] = TYPE_WORDS.get(t, "") if t else ItemType.MERCHANDISE
        if not r["type"]:
            r["errors"].append(f"Unknown type '{t}'")
        existing = by_code.get(r["code"]) if r["code"] else by_name.get(r["name"].lower())
        if r["code"] and not existing:
            r["errors"].append(f"No item with code {r['code']}. Leave Code empty for new items")
        if not r["name"]:
            if existing:
                r["name"] = existing.name
            else:
                r["errors"].append("Description is empty")
        r["item_id"] = existing.id if existing else None
        r["action"] = "update" if existing else "new"
        if existing:
            r["type"] = existing.type  # an item's type fixes its code and accounts: it is never changed by import
        r["type_label"] = ItemType(r["type"]).label if r["type"] else ""
        key = r["item_id"] or r["name"].lower()
        if key in seen:
            r["errors"].append("Same item twice in the file")
        seen.add(key)
        if r["supplier"] and r["supplier"] not in suppliers:
            r["errors"].append(f"No supplier account {r['supplier']}")
        q, c = Decimal(r["qty"]), Decimal(r["cost"])
        if q < 0 or c < 0:
            r["errors"].append("Qty and unit cost can't be negative")
        if q > 0 and r["type"] not in (ItemType.MERCHANDISE, ItemType.RAW, ItemType.MADE):
            r["errors"].append("Services and project work have no stock quantity")
        if q > 0 and c == 0:
            r["errors"].append("Qty on hand needs a unit cost")
        out.append(r)
    if not out:
        raise ValueError("No item rows found under the headers.")
    return out


def apply(rows, on_date, user=None):
    """Create or update the items, then post one Stock in (Opening stock) for the quantities. Returns a summary."""
    from documents.models import Document, DocumentLine, DocType
    from documents.posting import post
    from stock.models import Category

    sup = {a.code: a for a in Account.objects.filter(group="supplier", is_main=False)}
    made = updated = 0
    stock_lines = []
    for r in rows:
        it = Item.objects.get(pk=r["item_id"]) if r["item_id"] else Item(type=r["type"])
        it.name = r["name"][:200]
        if r["category"]:
            it.category = Category.objects.get_or_create(name=r["category"][:80])[0]
        for k in ("unit", "barcode"):
            if r[k] or not it.pk:
                setattr(it, k, r[k][:50] or ("pc" if k == "unit" else ""))
        for k in ("price1", "price2", "min_stock", "length_mm", "width_mm", "height_mm", "weight_kg"):
            if Decimal(r[k]) or not it.pk:
                setattr(it, k, Decimal(r[k]))
        if r["supplier"]:
            it.supplier = sup[r["supplier"]]
        made, updated = (made + 1, updated) if not it.pk else (made, updated + 1)
        it.save()
        if Decimal(r["qty"]) > 0:
            stock_lines.append((it, Decimal(r["qty"]), Decimal(r["cost"])))
    doc = None
    if stock_lines:
        doc = Document(type=DocType.STOCK_IN, purpose=Document.Purpose.OPENING, date=on_date,
                       note="Opening stock from Excel import", created_by=user)
        doc.save()
        for it, q, c in stock_lines:
            DocumentLine.objects.create(document=doc, item=it, description=it.name, qty=q, price=c)
        post(doc)
    return {"new": made, "updated": updated, "doc": doc}


def attach_pictures(files):
    """Each file is named after an item code, an item description or a category name. Returns (matched, unmatched)."""
    from pathlib import Path

    from stock.models import Category

    items = {i.code.lower(): i for i in Item.objects.all()}
    names = {i.name.strip().lower(): i for i in Item.objects.all()}
    cats = {c.name.strip().lower(): c for c in Category.objects.all()}
    ok, missed = [], []
    for f in files:
        stem = Path(f.name).stem.strip().lower()
        try:
            from PIL import Image
            Image.open(f).verify()
            f.seek(0)
        except Exception:
            missed.append(f"{f.name} (not a picture)")
            continue
        target = items.get(stem) or names.get(stem) or cats.get(stem)
        if not target:
            missed.append(f.name)
            continue
        if target.picture:
            target.picture.delete(save=False)
        target.picture.save(Path(f.name).name, f, save=True)
        ok.append(f"{f.name} → {'category ' if isinstance(target, Category) else ''}{target}")
    return ok, missed
