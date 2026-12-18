"""Posting engine: turns a document into its journal entry and stock moves.

Rules (same as the clickable draft):
- Sales invoice: debit the customer (or cash box) with the net; credit each line's sales
  account by item type; stocked items also move cost at average cost from stock to cost of
  sales. A header discount is debited to 7090001, split across business lines.
- Purchase invoice: credit the supplier; debit stock (stocked items, which updates the
  average cost) or the purchase account (services, project work). A header discount
  lowers each line's cost in proportion.
- Receipt: debit cash/bank, credit the party. Payment: debit the party, credit cash/bank.
- Journal entry: its own lines. Stock in / out: stock against the offset account.

Average cost is company-wide and running. Posting or un-posting a document that moves
stock re-posts every later stock document, so back-dated entries stay correct.
"""

from collections import defaultdict
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

from ledger.models import Account, CompanySettings, JournalEntry, JournalLine
from ledger.posting_map import DISCOUNT_GIVEN, ITEM_TYPES, OPENING_BALANCES
from stock.models import StockMove

from .models import STOCK_TYPES, DocumentLine, VOUCHER_TYPES, Document, DocType, SplitMethod

ZERO = Decimal("0")
CENT = Decimal("0.01")


def q2(x):
    return Decimal(x).quantize(CENT)


class StockState:
    """Running quantity and value per item."""

    def __init__(self):
        self.qty = defaultdict(lambda: ZERO)
        self.value = defaultdict(lambda: ZERO)

    @classmethod
    def before(cls, date):
        s = cls()
        for m in StockMove.objects.filter(date__lt=date).values("item_id", "qty", "value"):
            s.qty[m["item_id"]] += m["qty"]
            s.value[m["item_id"]] += m["value"]
        return s

    def avg(self, item_id):
        q = self.qty[item_id]
        return self.value[item_id] / q if q > 0 else ZERO

    def take(self, item_id, qty):
        cost = q2(self.avg(item_id) * qty)
        self.qty[item_id] -= qty
        self.value[item_id] -= cost
        return cost

    def add(self, item_id, qty, cost):
        self.qty[item_id] += qty
        self.value[item_id] += cost


_accounts = {}


def acc(code):
    a = _accounts.get(code)
    if a is None:
        a = _accounts[code] = Account.objects.get(code=code)
    return a


def stock_date(doc):
    """Date a document's stock effect belongs to. A landed cost belongs to its purchases' date,
    so sales made after the purchase carry the full unit cost."""
    if doc.type == DocType.LANDED_COST:
        dates = [d for d in doc.landed_invoices.values_list("date", flat=True)]
        return min(dates) if dates else doc.date
    return doc.date


def landed_shares(doc):
    """[(purchase invoice line, share of doc.amount)] for a landed cost document."""
    lines = list(DocumentLine.objects.filter(document__in=doc.landed_invoices.all())
                 .select_related("item", "document").order_by("document__date", "document_id", "id"))
    if not lines:
        raise ValidationError("Pick the purchase invoice(s) this cost was paid for.")
    m = doc.split_method
    if m == SplitMethod.MANUAL:
        pct = {s.invoice_line_id: s.percent for s in doc.landed_shares.all()}
        if sum(pct.values(), ZERO) != 100:
            raise ValidationError(f"Manual percentages add up to {sum(pct.values(), ZERO)}%, not 100%.")
        basis = [pct.get(l.id, ZERO) for l in lines]
    elif m == SplitMethod.VOLUME:
        missing = sorted({l.item.name for l in lines if l.item.volume_m3 <= 0})
        if missing:
            raise ValidationError("Package size is missing on: " + ", ".join(missing) + ". Add it on the item, or split another way.")
        basis = [l.qty * l.item.volume_m3 for l in lines]
    elif m == SplitMethod.WEIGHT:
        missing = sorted({l.item.name for l in lines if l.item.weight_kg <= 0})
        if missing:
            raise ValidationError("Package weight is missing on: " + ", ".join(missing) + ". Add it on the item, or split another way.")
        basis = [l.qty * l.item.weight_kg for l in lines]
    elif m == SplitMethod.QUANTITY:
        basis = [l.qty for l in lines]
    elif m == SplitMethod.VALUE:
        basis = [l.net() for l in lines]
    else:
        raise ValidationError("Choose how to share the cost.")
    total = sum(basis, ZERO)
    if total <= 0:
        raise ValidationError("Nothing to share the cost over.")
    shares, left = [], doc.amount
    for i, (l, b) in enumerate(zip(lines, basis)):
        s = left if i == len(lines) - 1 else q2(doc.amount * b / total)
        left -= s
        shares.append((l, s))
    return shares


def validate(doc):
    lock = CompanySettings.get().lock_date
    if lock and doc.date <= lock:
        raise ValidationError(f"{doc.number}: the period up to {lock} is locked.")
    lines = list(doc.lines.all())
    for a in (doc.account, doc.cash_account, doc.offset_account):
        if a and a.is_main:
            raise ValidationError(f"{a} is a main account heading; post to a sub-account.")
    if doc.type in (DocType.SALES_INVOICE, DocType.PURCHASE_INVOICE):
        if not doc.account:
            raise ValidationError("Choose the customer or supplier.")
    if doc.type in STOCK_TYPES and doc.type != DocType.LANDED_COST:
        if not lines or any(l.item_id is None for l in lines):
            raise ValidationError("Every line needs an item.")
        if any(l.qty <= 0 for l in lines):
            raise ValidationError("Quantities must be above zero.")
        if not doc.warehouse_id:
            raise ValidationError("Choose the warehouse.")
    if doc.type in (DocType.STOCK_IN, DocType.STOCK_OUT) and not doc.offset_account:
        raise ValidationError("Choose the other account for this stock adjustment.")
    if doc.type in VOUCHER_TYPES:
        if not (doc.account and doc.cash_account):
            raise ValidationError("Choose both the party and the cash box or bank.")
        if doc.amount <= 0:
            raise ValidationError("Enter the amount.")
        allocated = sum((a.amount for a in doc.allocations.all()), ZERO)
        if allocated > doc.amount:
            raise ValidationError("More is allocated to invoices than the amount.")
        want = DocType.SALES_INVOICE if doc.type == DocType.RECEIPT else DocType.PURCHASE_INVOICE
        for a in doc.allocations.select_related("invoice"):
            inv = a.invoice
            if inv.type != want or inv.account_id != doc.account_id or inv.status != Document.Status.POSTED:
                raise ValidationError(f"{inv.number} can't be settled by this {doc.get_type_display().lower()}.")
            other = sum((x.amount for x in inv.settled_by.exclude(payment=doc)
                         .filter(payment__status=Document.Status.POSTED)), ZERO)
            if a.amount > inv.total() - other:
                raise ValidationError(f"Allocation on {inv.number} is more than what is open on it.")
    if doc.type == DocType.LANDED_COST:
        if not doc.account:
            raise ValidationError("Choose who was paid: the freight company (as a supplier) or the cash box.")
        if doc.amount <= 0:
            raise ValidationError("Enter the amount.")
        if doc.landed_invoices.exclude(type=DocType.PURCHASE_INVOICE, status=Document.Status.POSTED).exists():
            raise ValidationError("Only posted purchase invoices can carry a landed cost.")
        landed_shares(doc)
    if doc.type == DocType.OPENING and not any(l.debit or l.credit for l in lines):
        raise ValidationError("Enter at least one opening balance.")
    if doc.type == DocType.JOURNAL:
        if len(lines) < 2 or any(l.account_id is None or l.account.is_main for l in lines):
            raise ValidationError("A journal entry needs at least two lines on sub-accounts.")
        if sum((l.debit for l in lines), ZERO) != sum((l.credit for l in lines), ZERO):
            raise ValidationError("Debit and credit must be equal.")


def compute(doc, state):
    """Return (journal lines, stock moves) for doc, updating state. Lines are dicts."""
    jl, moves = [], []
    proj = doc.project_id

    def J(account, dr=ZERO, cr=ZERO, memo="", line=""):
        dr, cr = q2(dr), q2(cr)
        if dr or cr:
            jl.append(dict(account=account, debit=dr, credit=cr, memo=memo[:250], project_id=proj, business_line=line))

    lines = list(doc.lines.select_related("item", "account"))
    t = doc.type
    if t == DocType.SALES_INVOICE:
        J(doc.account, dr=doc.total(), memo=f"Invoice {doc.number}")
        by_line = defaultdict(lambda: ZERO)
        for l in lines:
            m = ITEM_TYPES[l.item.type]
            J(acc(m["sales"]), cr=l.net(), memo=l.description or l.item.name, line=m["line"])
            by_line[m["line"]] += l.net()
            if l.item.is_stocked:
                cost = state.take(l.item_id, l.qty)
                moves.append(dict(item_id=l.item_id, qty=-l.qty, value=-cost))
                J(acc(m["cogs"]), dr=cost, memo=f"Cost of {l.item.name}", line=m["line"])
                J(acc(m["stock"]), cr=cost, memo=f"Cost of {l.item.name}", line=m["line"])
        if doc.header_discount:
            sub, left = doc.subtotal(), doc.header_discount
            keys = list(by_line)
            for i, k in enumerate(keys):
                part = left if i == len(keys) - 1 else q2(doc.header_discount * by_line[k] / sub)
                left -= part
                J(acc(DISCOUNT_GIVEN), dr=part, memo="Invoice discount", line=k)
    elif t == DocType.PURCHASE_INVOICE:
        sub = doc.subtotal()
        factor = (sub - doc.header_discount) / sub if sub else Decimal(1)
        J(doc.account, cr=doc.total(), memo=f"Bill {doc.number}" + (f" / {doc.reference}" if doc.reference else ""))
        costs = [q2(l.net() * factor) for l in lines]
        costs[-1] += doc.total() - sum(costs)  # rounding goes on the last line
        for l, cost in zip(lines, costs):
            m = ITEM_TYPES[l.item.type]
            if l.item.is_stocked:
                state.add(l.item_id, l.qty, cost)
                moves.append(dict(item_id=l.item_id, qty=l.qty, value=cost))
                J(acc(m["stock"]), dr=cost, memo=l.item.name, line=m["line"])
            else:
                J(acc(m["purchase"]), dr=cost, memo=l.item.name, line=m["line"])
    elif t == DocType.RECEIPT:
        J(doc.cash_account, dr=doc.amount, memo=f"Receipt from {doc.account.name}")
        J(doc.account, cr=doc.amount, memo=doc.note or f"Receipt {doc.number}")
    elif t == DocType.PAYMENT:
        line = "projects" if (proj and doc.account.group == "expense") else ""
        J(doc.account, dr=doc.amount, memo=doc.note or f"Payment {doc.number}", line=line)
        J(doc.cash_account, cr=doc.amount, memo=f"Paid to {doc.account.name}")
    elif t == DocType.JOURNAL:
        for l in lines:
            J(l.account, dr=l.debit, cr=l.credit, memo=l.memo or doc.note)
    elif t == DocType.OPENING:
        for l in lines:
            J(l.account, dr=l.debit, cr=l.credit, memo=l.memo or "Opening balance")
        diff = sum((l.debit - l.credit for l in lines), ZERO)
        if diff:
            J(acc(OPENING_BALANCES), dr=-diff if diff < 0 else ZERO, cr=diff if diff > 0 else ZERO,
              memo="Opening balances, other side")
    elif t == DocType.LANDED_COST:
        J(doc.account, cr=doc.amount, memo=doc.note or f"Landed cost {doc.number}")
        sd = stock_date(doc)
        for l, share in landed_shares(doc):
            m = ITEM_TYPES[l.item.type]
            memo = f"{doc.note or 'Landed cost'} on {l.document.number} {l.item.name}"
            if l.item.is_stocked:
                state.add(l.item_id, ZERO, share)
                moves.append(dict(item_id=l.item_id, qty=ZERO, value=share, date=sd, warehouse_id=l.document.warehouse_id))
                J(acc(m["stock"]), dr=share, memo=memo, line=m["line"])
            else:
                J(acc(m["purchase"]), dr=share, memo=memo, line=m["line"])
    elif t in (DocType.STOCK_IN, DocType.STOCK_OUT):
        for l in lines:
            if not l.item.is_stocked:
                continue
            m = ITEM_TYPES[l.item.type]
            if t == DocType.STOCK_IN:
                cost = q2(l.qty * l.price)
                state.add(l.item_id, l.qty, cost)
                moves.append(dict(item_id=l.item_id, qty=l.qty, value=cost))
                J(acc(m["stock"]), dr=cost, memo=l.item.name, line=m["line"])
                J(doc.offset_account, cr=cost, memo=l.item.name)
            else:
                cost = state.take(l.item_id, l.qty)
                moves.append(dict(item_id=l.item_id, qty=-l.qty, value=-cost))
                J(acc(m["stock"]), cr=cost, memo=l.item.name, line=m["line"])
                use_line = ("projects" if proj else "services") if doc.purpose == "internal" else ""
                J(doc.offset_account, dr=cost, memo=l.item.name, line=use_line)
    dr = sum((x["debit"] for x in jl), ZERO)
    cr = sum((x["credit"] for x in jl), ZERO)
    if dr != cr:
        raise ValidationError(f"{doc.number} does not balance ({dr} vs {cr}).")
    return jl, moves


def _write(doc, state):
    jl, moves = compute(doc, state)
    entry = JournalEntry.objects.create(date=doc.date, number=doc.number, memo=doc.note, document=doc)
    JournalLine.objects.bulk_create(JournalLine(entry=entry, **x) for x in jl)
    StockMove.objects.bulk_create(
        StockMove(document=doc, **{"date": doc.date, "warehouse_id": doc.warehouse_id, **m}) for m in moves
    )


def _clear(doc):
    JournalEntry.objects.filter(document=doc).delete()
    StockMove.objects.filter(document=doc).delete()


def _repost_stock_from(date, include=None):
    """Re-post every posted stock document dated on or after `date`, in order."""
    docs = [d for d in Document.objects.filter(status=Document.Status.POSTED, type__in=STOCK_TYPES)
            if stock_date(d) >= date]
    if include is not None and include not in docs:
        docs.append(include)
    docs.sort(key=lambda d: (stock_date(d), d.type == DocType.LANDED_COST, d.pk))
    for d in docs:
        _clear(d)
    state = StockState.before(date)
    for d in docs:
        _write(d, state)


@transaction.atomic
def post(doc):
    _accounts.clear()
    if doc.status == Document.Status.POSTED:
        _clear(doc)
    validate(doc)
    doc.status = Document.Status.POSTED
    doc.save(update_fields=["status", "updated_at"])
    if doc.type in STOCK_TYPES:
        _repost_stock_from(stock_date(doc), include=doc)
    else:
        _write(doc, StockState())


@transaction.atomic
def unpost(doc):
    lock = CompanySettings.get().lock_date
    if lock and doc.date <= lock:
        raise ValidationError(f"The period up to {lock} is locked.")
    if doc.type in (DocType.SALES_INVOICE, DocType.PURCHASE_INVOICE) and doc.settled_by.filter(
            payment__status=Document.Status.POSTED).exists():
        raise ValidationError(f"{doc.number} is settled by a receipt or payment; un-post that first.")
    lc = doc.landed_costs.filter(status=Document.Status.POSTED).first()
    if lc:
        raise ValidationError(f"Landed cost {lc.number} is spread over {doc.number}; un-post it first.")
    sd = stock_date(doc)
    _clear(doc)
    doc.status = Document.Status.DRAFT
    doc.save(update_fields=["status", "updated_at"])
    if doc.type in STOCK_TYPES:
        _repost_stock_from(sd)


@transaction.atomic
def repost_all():
    """Rebuild every journal entry and stock move from the posted documents."""
    _accounts.clear()
    JournalEntry.objects.filter(document__isnull=False).delete()
    StockMove.objects.all().delete()
    state = StockState()
    docs = list(Document.objects.filter(status=Document.Status.POSTED))
    docs.sort(key=lambda d: (stock_date(d), d.type == DocType.LANDED_COST, d.pk))
    for d in docs:
        _write(d, state)
