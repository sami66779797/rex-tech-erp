import json
from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from documents.models import Allocation, Document, DocumentLine, DocType, LandedShare, SplitMethod, INVOICE_TYPES, STOCK_TYPES, VOUCHER_TYPES
from documents.posting import StockState, compute, landed_shares, post, unpost, validate
from ledger.models import Account, AccountGroup, CompanySettings, JournalLine
from ledger.posting_map import ITEM_TYPES
from projects.models import Project
from stock.models import Item, StockMove

from . import excel, services
from .words import amount_in_words

ZERO = Decimal("0")
TYPE_HELP = {
    "SI": "Sell to a customer. Leave the customer empty for a cash sale to Cash customer.",
    "PI": "A supplier's bill. Stock items go into stock at this cost and update the average cost.",
    "RV": "Money received. Tick the invoices it pays; anything left stays on the customer's account as an advance.",
    "PV": "Money paid out: to a supplier (tick the bills it pays) or for an expense such as rent or daily wages.",
    "JV": "A manual entry. Debits must equal credits. Daily work never needs one: documents post themselves.",
    "AI": "Stock coming in without a bill: opening stock, or finished products from the workshop.",
    "AO": "Stock going out without a sale: used in our services, issued to production, damaged or lost.",
    "OB": "Balances on the day you start: cash, bank, what customers owe, what you owe suppliers, staff, loans. "
          "Whatever does not balance goes to 1210001 Opening balances (capital). Enter opening stock with a Stock in "
          "(purpose Opening stock) so quantities and costs are known.",
    "LC": "Freight, shipping, customs, delivery or bank fees paid for one or more purchase invoices. The amount is "
          "shared over their items and added to their unit cost, so the average cost includes it.",
}


def D(x, default=ZERO):
    try:
        return Decimal(str(x)) if x not in (None, "") else default
    except InvalidOperation:
        raise ValidationError(f"'{x}' is not a number.")


# ---------------------------------------------------------------- home

@login_required
def home(request):
    bal = services.balances()
    today = date.today()
    month = services.profit_by_line(since=today.replace(day=1))
    kpis = {
        "cash": services.group_total("cash", bal) + services.group_total("bank", bal),
        "customers": services.group_total("customer", bal),
        "suppliers": -services.group_total("supplier", bal),
        "stock": StockMove.objects.aggregate(v=Sum("value"))["v"] or ZERO,
        "profit": sum((r["profit"] for r in month), ZERO),
        "sales": sum((r["sales"] for r in month), ZERO),
    }
    recent = Document.objects.select_related("account").prefetch_related("lines", "stock_moves")[:10]
    return render(request, "web/home.html", {"k": kpis, "alerts": services.alerts(), "recent": recent, "tab": "home"})


# ---------------------------------------------------------------- chart of accounts

@login_required
def accounts(request):
    group = request.GET.get("group", "")
    q = request.GET.get("q", "").strip()
    show_main = ("main" in request.GET) if "f" in request.GET else True
    bal = services.balances()
    qs = Account.objects.all()
    if group:
        qs = qs.filter(group=group)
    if q:
        qs = qs.filter(Q(code__startswith=q) | Q(name__icontains=q) | Q(phone__icontains=q))
    if not show_main:
        qs = qs.filter(is_main=False)
    subs = list(Account.objects.filter(is_main=False).values_list("id", "code"))
    rows = []
    for a in qs:
        if a.is_main:
            ids = [i for i, c in subs if c.startswith(a.code)]
            d = sum((bal.get(i, (ZERO, ZERO))[0] for i in ids), ZERO)
            c = sum((bal.get(i, (ZERO, ZERO))[1] for i in ids), ZERO)
        else:
            d, c = bal.get(a.id, (ZERO, ZERO))
        rows.append({"a": a, "debit": d, "credit": c, "balance": d - c})
    return render(request, "web/accounts.html", {
        "rows": rows, "groups": AccountGroup.choices, "group": group, "q": q, "show_main": show_main, "tab": "accounts"})


@login_required
def account_form(request, code=None):
    a = get_object_or_404(Account, code=code) if code else Account(group=request.GET.get("group") or "customer")
    error = None
    if request.method == "POST":
        f = request.POST
        if not code:
            a.group = f.get("group", "customer")
            a.is_main = f.get("is_main") == "1"
            a.code = f.get("code", "").strip()
            pc = f.get("parent", "").strip()
            a.parent = Account.objects.filter(code=pc, is_main=True).first() if pc else None
        a.name = f.get("name", "").strip()
        for k in ("phone", "email", "address", "contact", "notes"):
            setattr(a, k, f.get(k, "").strip())
        try:
            a.payment_days = int(f.get("payment_days") or 0)
            a.credit_limit = D(f.get("credit_limit"))
            a.active = f.get("active") == "1"
            if not a.name:
                raise ValidationError("Give the account a name.")
            a.full_clean()
            a.save()
            messages.success(request, f"Saved {a.code} {a.name}.")
            return redirect(request.GET.get("next") or "accounts")
        except ValidationError as e:
            error = " ".join(e.messages)
    mains = Account.objects.filter(is_main=True)
    return render(request, "web/account_form.html", {
        "a": a, "new": not code, "mains": mains, "groups": AccountGroup.choices, "error": error, "tab": "accounts"})


@login_required
def statement(request, code):
    a = get_object_or_404(Account, code=code)
    since = request.GET.get("from") or ""
    upto = request.GET.get("to") or ""
    qs = JournalLine.objects.select_related("entry", "entry__document", "project")
    qs = qs.filter(account__code__startswith=a.code) if a.is_main else qs.filter(account=a)
    opening = ZERO
    if since:
        o = qs.filter(entry__date__lt=since).aggregate(d=Sum("debit"), c=Sum("credit"))
        opening = (o["d"] or ZERO) - (o["c"] or ZERO)
        qs = qs.filter(entry__date__gte=since)
    if upto:
        qs = qs.filter(entry__date__lte=upto)
    run = opening
    rows = []
    for l in qs.order_by("entry__date", "entry_id", "id"):
        run += l.debit - l.credit
        rows.append({"l": l, "run": run})
    opens = services.open_invoices(account=a) if a.group in ("customer", "supplier") else []
    return render(request, "web/statement.html", {
        "a": a, "rows": rows, "opening": opening, "closing": run, "since": since, "upto": upto, "opens": opens,
        "dr": sum((r["l"].debit for r in rows), ZERO), "cr": sum((r["l"].credit for r in rows), ZERO), "tab": "accounts"})


# ---------------------------------------------------------------- documents

@login_required
def documents(request):
    t = request.GET.get("type", "")
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    qs = Document.objects.select_related("account", "project").prefetch_related("lines", "stock_moves")
    if t:
        qs = qs.filter(type=t)
    if status:
        qs = qs.filter(status=status)
    if q:
        qs = qs.filter(Q(number__icontains=q) | Q(account__name__icontains=q) | Q(note__icontains=q) | Q(reference__icontains=q))
    paid = services.paid_map()
    rows = []
    for d in qs[:500]:
        total = d.total()
        open_ = None
        if d.type in INVOICE_TYPES and d.status == "posted":
            open_ = ZERO if (d.account and d.account.group in ("cash", "bank")) else total - paid[d.id]
        rows.append({"d": d, "total": total, "open": open_})
    return render(request, "web/documents.html", {
        "rows": rows, "types": DocType.choices, "type": t, "q": q, "status": status, "tab": "documents"})


def _acc(code, label):
    if not code:
        return None
    a = Account.objects.filter(code=str(code).strip()).first()
    if not a:
        raise ValidationError(f"{label}: no account with code {code}.")
    return a


def apply_payload(doc, p):
    """Fill doc from the editor's JSON and save it with its lines and allocations."""
    doc.date = date.fromisoformat(p.get("date") or date.today().isoformat())
    doc.due_date = date.fromisoformat(p["due_date"]) if p.get("due_date") else None
    doc.account = _acc(p.get("account"), "Party")
    doc.cash_account = _acc(p.get("cash_account"), "Cash box or bank")
    doc.offset_account = _acc(p.get("offset_account"), "Other account")
    doc.purpose = p.get("purpose") or ""
    doc.project = Project.objects.filter(code=p["project"]).first() if p.get("project") else None
    if p.get("project") and not doc.project:
        raise ValidationError(f"No project with code {p['project']}.")
    doc.price_category = int(p.get("price_category") or 1)
    doc.reference = (p.get("reference") or "")[:60]
    doc.note = (p.get("note") or "")[:250]
    doc.header_discount = D(p.get("header_discount"))
    doc.amount = D(p.get("amount"))
    if doc.type == DocType.LANDED_COST:
        doc.split_method = p.get("split_method") or SplitMethod.VOLUME
        if doc.split_method not in SplitMethod.values:
            raise ValidationError("Choose how to share the cost.")
    doc.save()
    doc.lines.all().delete()
    if doc.type == DocType.LANDED_COST:
        ids = [int(x) for x in p.get("landed_invoices", []) if str(x).isdigit()]
        doc.landed_invoices.set(Document.objects.filter(pk__in=ids, type=DocType.PURCHASE_INVOICE))
        doc.landed_shares.all().delete()
        if doc.split_method == SplitMethod.MANUAL:
            ok = set(DocumentLine.objects.filter(document__in=ids).values_list("id", flat=True))
            for x in p.get("shares", []):
                pct = D(x.get("percent"))
                if pct and int(x.get("line", 0)) in ok:
                    LandedShare.objects.create(document=doc, invoice_line_id=int(x["line"]), percent=pct)
    for l in p.get("lines", []):
        if doc.type in (DocType.JOURNAL, DocType.OPENING):
            if not (l.get("account") or D(l.get("debit")) or D(l.get("credit"))):
                continue
            DocumentLine.objects.create(document=doc, account=_acc(l.get("account"), "Line"),
                                        debit=D(l.get("debit")), credit=D(l.get("credit")), memo=(l.get("memo") or "")[:200])
        else:
            if not l.get("item"):
                continue
            it = Item.objects.filter(code=str(l["item"]).strip()).first()
            if not it:
                raise ValidationError(f"No item with code {l['item']}.")
            DocumentLine.objects.create(document=doc, item=it, description=(l.get("description") or it.name)[:200],
                                        qty=D(l.get("qty"), Decimal(1)), price=D(l.get("price")),
                                        discount_pct=D(l.get("discount_pct")))
    doc.allocations.all().delete()
    if doc.type in VOUCHER_TYPES:
        for x in p.get("allocs", []):
            amt = D(x.get("amount"))
            if amt > 0:
                inv = Document.objects.filter(pk=x.get("invoice")).first()
                if inv:
                    Allocation.objects.create(payment=doc, invoice=inv, amount=amt)
    return doc


def _editor_context(doc, payload, error=None):
    accounts = list(Account.objects.filter(is_main=False, active=True).values("code", "name", "group", "payment_days"))
    items = []
    agg = {r["item_id"]: (r["q"], r["v"]) for r in StockMove.objects.exclude(document=doc if doc.pk else None)
           .values("item_id").annotate(q=Sum("qty"), v=Sum("value"))}
    for it in Item.objects.filter(active=True):
        q, v = agg.get(it.id, (ZERO, ZERO))
        items.append({"code": it.code, "name": it.name, "type": it.type, "stocked": it.is_stocked,
                      "p1": str(it.price1), "p2": str(it.price2), "onhand": str(q),
                      "avg": str((v / q).quantize(Decimal("0.0001")) if q > 0 else ZERO)})
    opens = []
    if doc.type in VOUCHER_TYPES:
        for r in services.open_invoices(DocType.SALES_INVOICE if doc.type == DocType.RECEIPT else DocType.PURCHASE_INVOICE,
                                        exclude_payment=doc.pk):
            d = r["doc"]
            opens.append({"id": d.id, "number": d.number, "account": d.account.code, "date": d.date.isoformat(),
                          "due": d.due_date.isoformat() if d.due_date else "", "total": str(r["total"]), "open": str(r["open"])})
    pis = []
    if doc.type == DocType.LANDED_COST:
        chosen = set(payload.get("landed_invoices", []))
        qs = Document.objects.filter(type=DocType.PURCHASE_INVOICE, status=Document.Status.POSTED).select_related("account")
        recent = set(qs.order_by("-date", "-id").values_list("id", flat=True)[:60])
        for d in qs.filter(pk__in=recent | chosen).prefetch_related("lines__item", "landed_costs").order_by("-date", "-id"):
            pis.append({"id": d.id, "number": d.number, "date": d.date.isoformat(), "supplier": d.account.name if d.account else "",
                        "ref": d.reference, "total": str(d.total()),
                        "other_costs": [c.number for c in d.landed_costs.all() if c.pk != doc.pk],
                        "lines": [{"id": l.id, "item": l.item.code if l.item else "", "name": l.description or (l.item.name if l.item else ""),
                                   "qty": str(l.qty), "net": str(l.net()), "stocked": bool(l.item and l.item.is_stocked),
                                   "vol": str(l.item.volume_m3) if l.item else "0", "kg": str(l.item.weight_kg) if l.item else "0"}
                                  for l in d.lines.all()]})
    data = {
        "doc": payload, "accounts": accounts, "items": items, "opens": opens, "pis": pis,
        "splits": SplitMethod.choices,
        "projects": list(Project.objects.values("code", "name")),
        "itemTypes": {k: v["line"] for k, v in ITEM_TYPES.items()},
        "purposes": Document.Purpose.choices,
    }
    return {"d": doc, "data": data, "error": error, "help": TYPE_HELP[doc.type], "tab": "documents",
            "posted": doc.status == Document.Status.POSTED, "entry": getattr(doc, "journal_entry", None) if doc.pk else None}


def doc_payload(doc):
    if not doc.pk:
        doc.fill_defaults()
    p = {
        "type": doc.type, "date": (doc.date or date.today()).isoformat(),
        "due_date": doc.due_date.isoformat() if doc.due_date else "",
        "account": doc.account.code if doc.account else "", "cash_account": doc.cash_account.code if doc.cash_account else "",
        "offset_account": doc.offset_account.code if doc.offset_account else "", "purpose": doc.purpose,
        "project": doc.project.code if doc.project else "", "price_category": doc.price_category,
        "reference": doc.reference, "note": doc.note, "header_discount": str(doc.header_discount), "amount": str(doc.amount),
        "lines": [], "allocs": [], "split_method": doc.split_method, "landed_invoices": [], "shares": [],
    }
    if doc.pk:
        for l in doc.lines.select_related("item", "account"):
            p["lines"].append({"item": l.item.code if l.item else "", "description": l.description, "qty": str(l.qty.normalize()),
                               "price": str(l.price.normalize()), "discount_pct": str(l.discount_pct.normalize()),
                               "account": l.account.code if l.account else "", "debit": str(l.debit), "credit": str(l.credit),
                               "memo": l.memo})
        p["allocs"] = [{"invoice": a.invoice_id, "amount": str(a.amount)} for a in doc.allocations.all()]
        p["landed_invoices"] = list(doc.landed_invoices.values_list("id", flat=True))
        p["shares"] = [{"line": s.invoice_line_id, "percent": str(s.percent.normalize())} for s in doc.landed_shares.all()]
    return p


@login_required
def doc_edit(request, pk=None, type=None):
    if pk:
        doc = get_object_or_404(Document, pk=pk)
    else:
        if type not in DocType.values:
            raise Http404
        doc = Document(type=type, date=date.today())
        if request.GET.get("account"):
            doc.account = Account.objects.filter(code=request.GET["account"], is_main=False).first()
    if request.method == "POST":
        try:
            payload = json.loads(request.POST.get("payload", "{}"))
        except json.JSONDecodeError:
            payload = {}
        action = request.POST.get("action", "post")
        try:
            with transaction.atomic():
                was_posted = doc.status == Document.Status.POSTED
                apply_payload(doc, payload)
                if action == "post" or was_posted:
                    post(doc)
            messages.success(request, f"{doc.get_type_display()} {doc.number} {'posted' if doc.status == 'posted' else 'saved as draft'}.")
            if request.POST.get("then") == "new":
                return redirect("doc_new", type=doc.type)
            if request.POST.get("then") == "print":
                return redirect(reverse("doc_print", args=[doc.pk]) + "?auto=1")
            return redirect("doc_edit", pk=doc.pk)
        except (ValidationError, ValueError) as e:
            if pk:
                doc.refresh_from_db()
            else:
                doc.pk = None
                doc.number = ""
            msg = " ".join(e.messages) if isinstance(e, ValidationError) else str(e)
            return render(request, "web/doc_edit.html", _editor_context(doc, payload, msg))
    return render(request, "web/doc_edit.html", _editor_context(doc, doc_payload(doc)))


@login_required
@require_POST
def doc_preview(request):
    """The journal entry the editor's current content would post. Nothing is kept."""
    p = json.loads(request.body or "{}")
    pk = p.get("id")
    try:
        with transaction.atomic():
            doc = Document.objects.get(pk=pk) if pk else Document(type=p.get("type"))
            if doc.type not in DocType.values:
                raise ValidationError("Unknown document type.")
            apply_payload(doc, p)
            validate(doc)
            state = StockState()
            for m in StockMove.objects.filter(date__lte=doc.date).exclude(document=doc).values("item_id", "qty", "value"):
                state.add(m["item_id"], m["qty"], m["value"])
            jl, _ = compute(doc, state)
            out = [{"code": x["account"].code, "name": x["account"].name, "debit": str(x["debit"]),
                    "credit": str(x["credit"]), "memo": x["memo"], "line": x["business_line"]} for x in jl]
            transaction.set_rollback(True)
        return JsonResponse({"lines": out})
    except (ValidationError, ValueError) as e:
        return JsonResponse({"error": " ".join(e.messages) if isinstance(e, ValidationError) else str(e)})


@login_required
@require_POST
def doc_unpost(request, pk):
    doc = get_object_or_404(Document, pk=pk)
    try:
        unpost(doc)
        messages.success(request, f"{doc.number} is back to draft; its entry was removed.")
    except ValidationError as e:
        messages.error(request, " ".join(e.messages))
    return redirect("doc_edit", pk=pk)


@login_required
@require_POST
def doc_delete(request, pk):
    doc = get_object_or_404(Document, pk=pk)
    if doc.status != Document.Status.DRAFT:
        messages.error(request, "Un-post the document before deleting it.")
        return redirect("doc_edit", pk=pk)
    if doc.settled_by.exists():
        messages.error(request, "A receipt or payment refers to this invoice. Remove that first.")
        return redirect("doc_edit", pk=pk)
    n = doc.number
    doc.delete()
    messages.success(request, f"{n} deleted.")
    return redirect("documents")


@login_required
def doc_print(request, pk):
    doc = get_object_or_404(Document.objects.select_related("account", "project", "cash_account"), pk=pk)
    lines = list(doc.lines.select_related("item", "account"))
    ctx = {"d": doc, "lines": lines, "co": CompanySettings.get(), "total": doc.total(), "auto": request.GET.get("auto") == "1"}
    ctx["words"] = amount_in_words(ctx["total"])
    if doc.type in (DocType.JOURNAL, DocType.OPENING):
        ctx["dr"] = sum((l.debit for l in lines), ZERO)
        ctx["cr"] = sum((l.credit for l in lines), ZERO)
        diff = ctx["dr"] - ctx["cr"]
        if doc.type == DocType.OPENING and diff:
            ctx["ob"] = {"debit": -diff if diff < 0 else ZERO, "credit": diff if diff > 0 else ZERO}
            ctx["dr"] = ctx["cr"] = max(ctx["dr"], ctx["cr"])
    if doc.type == DocType.LANDED_COST:
        try:
            ctx["shares"] = [{"l": l, "share": s, "unit": (l.net() / l.qty if l.qty else ZERO),
                              "new_unit": ((l.net() + s) / l.qty if l.qty else ZERO)} for l, s in landed_shares(doc)]
        except ValidationError as e:
            ctx["share_error"] = " ".join(e.messages)
    return render(request, "web/doc_print.html", ctx)


# ---------------------------------------------------------------- stock and reports

@login_required
def stock(request):
    q = request.GET.get("q", "").strip().lower()
    rows = [r for r in services.stock_rows() if not q or q in (r["item"].code + " " + r["item"].name + " " + (r["item"].category.name if r["item"].category else "")).lower()]
    total = sum((r["value"] for r in rows), ZERO)
    return render(request, "web/stock.html", {"rows": rows, "q": q, "total": total, "tab": "stock"})


@login_required
def trial_balance(request):
    upto = request.GET.get("to") or ""
    bal = services.balances(upto=upto or None)
    classes = {"1": "Capital", "2": "Fixed assets", "3": "Stock and work in progress", "4": "Third parties",
               "5": "Cash and banks", "6": "Expenses", "7": "Revenue"}
    groups, td, tc = [], ZERO, ZERO
    accs = Account.objects.filter(is_main=False)
    for k, n in classes.items():
        rows = []
        for a in accs.filter(code__startswith=k):
            d, c = bal.get(a.id, (ZERO, ZERO))
            b = d - c
            if d or c:
                rows.append({"a": a, "dr": b if b > 0 else ZERO, "cr": -b if b < 0 else ZERO})
        if rows:
            sd, sc = sum((r["dr"] for r in rows), ZERO), sum((r["cr"] for r in rows), ZERO)
            td, tc = td + sd, tc + sc
            groups.append({"k": k, "name": n, "rows": rows, "dr": sd, "cr": sc})
    return render(request, "web/report_tb.html", {"groups": groups, "td": td, "tc": tc, "upto": upto, "tab": "reports", "rep": "tb"})


@login_required
def profit(request):
    since = request.GET.get("from") or ""
    upto = request.GET.get("to") or ""
    rows = services.profit_by_line(since or None, upto or None)
    tot = {k: sum((r[k] for r in rows), ZERO) for k in ("sales", "disc", "cogs", "other", "profit")}
    mx = max([r["sales"] for r in rows] + [Decimal(1)])
    for r in rows:
        r["w_sales"] = float(max(r["sales"], ZERO) / mx * 100)
        r["w_profit"] = float(max(min(r["profit"], r["sales"]), ZERO) / mx * 100)
    return render(request, "web/report_pl.html", {"rows": rows, "tot": tot, "since": since, "upto": upto, "tab": "reports", "rep": "pl"})


@login_required
def open_invoices(request):
    cust = services.open_invoices(DocType.SALES_INVOICE)
    sup = services.open_invoices(DocType.PURCHASE_INVOICE)
    return render(request, "web/report_dues.html", {
        "cust": cust, "sup": sup, "ct": sum((r["open"] for r in cust), ZERO), "st": sum((r["open"] for r in sup), ZERO),
        "tab": "reports", "rep": "dues"})


@login_required
def journal(request):
    since = request.GET.get("from") or date.today().replace(day=1).isoformat()
    upto = request.GET.get("to") or ""
    qs = JournalLine.objects.select_related("entry", "entry__document", "account", "project").filter(entry__date__gte=since)
    if upto:
        qs = qs.filter(entry__date__lte=upto)
    return render(request, "web/report_gl.html", {"lines": qs.order_by("entry__date", "entry_id", "id")[:3000],
                                                  "since": since, "upto": upto, "tab": "reports", "rep": "gl"})


# ---------------------------------------------------------------- Excel import and pictures

@login_required
def import_template(request):
    resp = HttpResponse(excel.template_bytes(),
                        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = 'attachment; filename="rex-tech-items-template.xlsx"'
    return resp


@login_required
def import_items(request):
    ctx = {"tab": "stock", "date": request.POST.get("date") or date.today().isoformat(), "columns": excel.COLUMNS}
    if request.method == "POST":
        step = request.POST.get("step")
        if step == "check":
            f = request.FILES.get("file")
            if not f:
                ctx["error"] = "Choose the Excel file first."
            else:
                try:
                    rows = excel.parse(f)
                    request.session["import_rows"] = rows
                    ctx.update(rows=rows, bad=sum(1 for r in rows if r["errors"]), file=f.name,
                               qty_rows=sum(1 for r in rows if D(r["qty"]) > 0),
                               stock_value=sum((D(r["qty"]) * D(r["cost"]) for r in rows), ZERO))
                except ValueError as e:
                    ctx["error"] = str(e)
        elif step == "apply":
            rows = request.session.get("import_rows")
            if not rows or any(r["errors"] for r in rows):
                ctx["error"] = "Check the file again before importing."
            else:
                try:
                    with transaction.atomic():
                        res = excel.apply(rows, date.fromisoformat(ctx["date"]), request.user)
                    del request.session["import_rows"]
                    msg = f"{res['new']} new items, {res['updated']} updated."
                    if res["doc"]:
                        msg += f" Quantities posted on Stock in {res['doc'].number}."
                    messages.success(request, msg)
                    return redirect("stock")
                except (ValidationError, ValueError) as e:
                    ctx["error"] = " ".join(e.messages) if isinstance(e, ValidationError) else str(e)
        elif step == "pictures":
            files = request.FILES.getlist("pictures")
            ok, missed = excel.attach_pictures(files)
            ctx.update(pics_ok=ok, pics_missed=missed)
    return render(request, "web/import.html", ctx)
