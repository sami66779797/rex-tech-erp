"""Read-side helpers: balances, open invoices, alerts. All figures come from posted lines."""

from collections import defaultdict
from datetime import date
from decimal import Decimal

from django.db.models import Q, Sum

from documents.models import Allocation, Document, DocType
from ledger.models import Account, JournalLine
from stock.models import Item, StockMove

ZERO = Decimal("0")


def balances(upto=None, since=None):
    """{account_id: (debit, credit)} over posted lines."""
    qs = JournalLine.objects.all()
    if upto:
        qs = qs.filter(entry__date__lte=upto)
    if since:
        qs = qs.filter(entry__date__gte=since)
    out = {}
    for r in qs.values("account_id").annotate(d=Sum("debit"), c=Sum("credit")):
        out[r["account_id"]] = (r["d"] or ZERO, r["c"] or ZERO)
    return out


def group_total(group, bal=None):
    bal = bal if bal is not None else balances()
    ids = Account.objects.filter(group=group, is_main=False).values_list("id", flat=True)
    return sum((bal.get(i, (ZERO, ZERO))[0] - bal.get(i, (ZERO, ZERO))[1] for i in ids), ZERO)


def paid_map():
    """{invoice_id: amount settled by posted receipts/payments}."""
    out = defaultdict(lambda: ZERO)
    for r in (Allocation.objects.filter(payment__status=Document.Status.POSTED)
              .values("invoice_id").annotate(s=Sum("amount"))):
        out[r["invoice_id"]] = r["s"]
    return out


def open_invoices(doc_type=None, account=None, exclude_payment=None):
    """Posted invoices with something still open, oldest due first."""
    qs = Document.objects.filter(status=Document.Status.POSTED, type__in=[DocType.SALES_INVOICE, DocType.PURCHASE_INVOICE])
    if doc_type:
        qs = qs.filter(type=doc_type)
    if account:
        qs = qs.filter(account=account)
    qs = qs.exclude(account__group__in=["cash", "bank"]).select_related("account").prefetch_related("lines")
    allocs = Allocation.objects.filter(payment__status=Document.Status.POSTED)
    if exclude_payment:
        allocs = allocs.exclude(payment_id=exclude_payment)
    paid = defaultdict(lambda: ZERO)
    for r in allocs.values("invoice_id").annotate(s=Sum("amount")):
        paid[r["invoice_id"]] = r["s"]
    rows = []
    for d in qs:
        total = d.total()
        open_ = total - paid[d.id]
        if open_ > 0:
            rows.append({"doc": d, "total": total, "open": open_,
                         "late": (date.today() - d.due_date).days if d.due_date and d.due_date < date.today() else 0})
    rows.sort(key=lambda r: (r["doc"].due_date or r["doc"].date, r["doc"].id))
    return rows


def stock_rows():
    agg = {r["item_id"]: (r["q"], r["v"]) for r in StockMove.objects.values("item_id").annotate(q=Sum("qty"), v=Sum("value"))}
    rows = []
    for it in Item.objects.filter(active=True).select_related("category"):
        q, v = agg.get(it.id, (ZERO, ZERO))
        rows.append({"item": it, "qty": q, "value": v, "avg": (v / q) if q > 0 else ZERO,
                     "low": it.is_stocked and (q < 0 or (it.min_stock and q < it.min_stock))})
    return rows


def alerts():
    out = []
    for r in open_invoices(DocType.SALES_INVOICE):
        if r["late"] > 0:
            out.append(f"{r['doc'].number} for {r['doc'].account.name} is {r['late']} days late: {r['open']:,.2f} open")
    for r in stock_rows():
        if not r["item"].is_stocked:
            continue
        if r["qty"] < 0:
            out.append(f"{r['item'].name} is below zero ({r['qty']:g}): a sale was saved without enough stock")
        elif r["item"].min_stock and r["qty"] < r["item"].min_stock:
            out.append(f"{r['item'].name}: {r['qty']:g} left, minimum is {r['item'].min_stock:g}")
    bal = balances()
    for a in Account.objects.filter(credit_limit__gt=0):
        d, c = bal.get(a.id, (ZERO, ZERO))
        if d - c > a.credit_limit:
            out.append(f"{a.name} owes {d - c:,.2f}, over the credit limit of {a.credit_limit:,.2f}")
    drafts = Document.objects.filter(status=Document.Status.DRAFT).count()
    if drafts:
        out.append(f"{drafts} document{'s' if drafts > 1 else ''} saved as draft, not posted yet")
    return out


BUSINESS_LINES = [("retail", "Retail"), ("manufacturing", "Manufacturing"), ("services", "Services"),
                  ("projects", "Projects"), ("", "General")]


def profit_by_line(since=None, upto=None):
    qs = JournalLine.objects.filter(Q(account__code__startswith="6") | Q(account__code__startswith="7"))
    if since:
        qs = qs.filter(entry__date__gte=since)
    if upto:
        qs = qs.filter(entry__date__lte=upto)
    r = {k: {"sales": ZERO, "disc": ZERO, "cogs": ZERO, "other": ZERO} for k, _ in BUSINESS_LINES}
    for l in qs.values("account__code", "business_line").annotate(d=Sum("debit"), c=Sum("credit")):
        k = l["business_line"] if l["business_line"] in r else ""
        v = l["c"] - l["d"]
        code = l["account__code"]
        key = "disc" if code.startswith("709") else "sales" if code.startswith("7") else "cogs" if code.startswith("605") else "other"
        r[k][key] += v
    rows = []
    for k, n in BUSINESS_LINES:
        x = r[k]
        rows.append({"key": k, "name": n, **x, "profit": x["sales"] + x["disc"] + x["cogs"] + x["other"]})
    return rows
