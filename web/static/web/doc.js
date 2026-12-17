/* Document editor: one state object (the payload), redrawn on change, sent as JSON on save. */
{
const DATA = JSON.parse(document.getElementById("doc-data").textContent);
const S = DATA.doc;
const T = S.type;
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const num = v => { const n = parseFloat(v); return isFinite(n) ? n : 0; };
const r2 = n => Math.round(n * 100) / 100;
const fmt = n => r2(n).toLocaleString("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2});
const ACC = Object.fromEntries(DATA.accounts.map(a => [a.code, a]));
const ITEM = Object.fromEntries(DATA.items.map(i => [i.code, i]));
const isInv = T === "SI" || T === "PI", isV = T === "RV" || T === "PV", isAdj = T === "AI" || T === "AO";
const tip = t => `<span class="tip" tabindex="0" data-tip="${esc(t)}">i</span>`;

/* datalists */
document.body.insertAdjacentHTML("beforeend",
  `<datalist id="dl-acc">${DATA.accounts.map(a => `<option value="${esc(a.code)}">${esc(a.name)}</option>`).join("")}</datalist>` +
  `<datalist id="dl-item">${DATA.items.map(i => `<option value="${esc(i.code)}">${esc(i.name)}</option>`).join("")}</datalist>` +
  `<datalist id="dl-proj">${DATA.projects.map(p => `<option value="${esc(p.code)}">${esc(p.name)}</option>`).join("")}</datalist>`);
/* suggestions per field: shown in the account list first */
const groupList = groups => `<datalist id="dl-${groups.join("-")}">${DATA.accounts.filter(a => groups.includes(a.group)).map(a => `<option value="${esc(a.code)}">${esc(a.name)}</option>`).join("")}</datalist>`;
const LISTS = {SI: ["customer", "cash", "bank"], PI: ["supplier", "cash", "bank"], RV: ["customer", "other"], PV: ["supplier", "expense", "employee", "other"]};
const CASHL = ["cash", "bank"];
document.body.insertAdjacentHTML("beforeend", (LISTS[T] ? groupList(LISTS[T]) : "") + groupList(CASHL));

const accField = (key, label, help, list) => `<div class="span2"><label>${label} ${tip(help)}</label>
  <input data-k="${key}" list="${list || "dl-acc"}" value="${esc(S[key])}" placeholder="type a code or pick from the list" autocomplete="off">
  <div class="accname">${esc(ACC[S[key]] ? ACC[S[key]].name : (S[key] ? "unknown account" : ""))}</div></div>`;

function lineNet(l) { return r2(num(l.qty) * num(l.price) * (1 - num(l.discount_pct) / 100)); }

function draw() {
  let h = `<div class="form"><div><label>Date</label><input type="date" data-k="date" value="${esc(S.date)}"></div>`;
  if (isInv) h += `<div><label>Due date ${tip("Filled from the party's payment days. Change it if this invoice has other terms.")}</label><input type="date" data-k="due_date" value="${esc(S.due_date)}"></div>`;
  if (T === "SI") h += accField("account", "Customer", "Pick the customer. For a walk-in cash sale keep 4110001 Cash customer, or pick a cash box to record it as paid at once.", "dl-" + LISTS.SI.join("-"));
  if (T === "PI") h += accField("account", "Supplier", "Pick the supplier. Pick a cash box instead if you paid on the spot.", "dl-" + LISTS.PI.join("-"));
  if (T === "RV") h += accField("account", "Received from", "Usually a customer. Its open invoices appear below so you can tick what is paid.", "dl-" + LISTS.RV.join("-"));
  if (T === "PV") h += accField("account", "Paid to", "A supplier (its open bills appear below), or an expense such as 6250001 Rent, 6260001 Electricity, 6310002 Daily wages.", "dl-" + LISTS.PV.join("-"));
  if (isV) {
    h += `<div><label>${T === "RV" ? "Into" : "From"} cash box or bank ${tip("Which cash box or bank account the money moved through.")}</label><input data-k="cash_account" list="dl-cash-bank" value="${esc(S.cash_account)}"><div class="accname">${esc((ACC[S.cash_account] || {}).name || "")}</div></div>`;
    h += `<div><label>Amount (USD)</label><input type="number" step="0.01" data-k="amount" value="${esc(S.amount)}"></div>`;
  }
  if (isAdj) {
    const opts = DATA.purposes.filter(([k]) => T === "AO" ? ["internal", "production", "write_off"].includes(k) : ["opening", "finished", "write_off"].includes(k));
    h += `<div class="span2"><label>Purpose ${tip("Decides the other account. Used in our services: filament or parts you consume yourself (6050003). Production: raw materials to the workshop (3310001). Damaged or count difference: 6550001.")}</label>
      <select data-k="purpose">${opts.map(([k, n]) => `<option value="${k}" ${S.purpose === k ? "selected" : ""}>${esc(n)}</option>`).join("")}</select></div>`;
    h += accField("offset_account", "Other account", "Filled from the purpose. Change only if you know you need another account.");
  }
  if (T === "SI") h += `<div><label>Price list</label><select data-k="price_category"><option value="1" ${S.price_category != 2 ? "selected" : ""}>Price 1 (retail)</option><option value="2" ${S.price_category == 2 ? "selected" : ""}>Price 2 (wholesale)</option></select></div>`;
  h += `<div><label>Project ${tip("Tag a project and this document's revenue or cost shows on it.")}</label><input data-k="project" list="dl-proj" value="${esc(S.project)}"></div>`;
  if (T === "PI") h += `<div><label>Supplier's invoice no</label><input data-k="reference" value="${esc(S.reference)}"></div>`;
  h += `<div class="span2"><label>Note</label><input data-k="note" value="${esc(S.note)}"></div></div>`;

  if (isInv || isAdj) {
    const showPrice = T !== "AO";
    h += `<div class="scroll"><table class="lines"><thead><tr><th>Item</th><th>Description</th><th class="n">Qty</th>${showPrice ? `<th class="n">${T === "SI" ? "Price" : "Unit cost"}</th>` : ""}${isInv ? '<th class="n">Disc %</th>' : ""}<th class="n">Total</th><th class="n">On hand</th><th></th></tr></thead><tbody>`;
    S.lines.forEach((l, i) => {
      const it = ITEM[l.item];
      const tot = isInv ? lineNet(l) : T === "AO" ? r2((it ? num(it.avg) : 0) * num(l.qty)) : r2(num(l.qty) * num(l.price));
      const warn = [];
      if (it && it.stocked && T === "SI" && num(l.price) > 0 && num(l.price) < num(it.avg)) warn.push("below cost");
      if (it && it.stocked && (T === "SI" || T === "AO") && num(l.qty) > num(it.onhand)) warn.push("not enough stock");
      h += `<tr><td style="min-width:110px"><input data-l="${i}" data-f="item" list="dl-item" value="${esc(l.item)}" autocomplete="off"></td>
        <td style="min-width:200px"><input data-l="${i}" data-f="description" value="${esc(l.description || (it ? it.name : ""))}" placeholder="${it ? "" : "type an item code or name"}"></td>
        <td style="width:90px"><input data-l="${i}" data-f="qty" type="number" step="any" value="${esc(l.qty)}"></td>
        ${showPrice ? `<td style="width:110px"><input data-l="${i}" data-f="price" type="number" step="0.01" value="${esc(l.price)}"></td>` : ""}
        ${isInv ? `<td style="width:80px"><input data-l="${i}" data-f="discount_pct" type="number" step="any" value="${esc(l.discount_pct || 0)}"></td>` : ""}
        <td class="n">${fmt(tot)}</td><td class="n">${it && it.stocked ? (+it.onhand).toLocaleString("en-US") : "–"}${warn.length ? `<div class="warn">${warn.join(", ")}</div>` : ""}</td>
        <td><button type="button" data-del="${i}" aria-label="Remove line">×</button></td></tr>`;
    });
    h += `</tbody></table></div><button type="button" data-add style="margin-top:8px">+ Add line</button>`;
    if (isInv) {
      const sub = S.lines.reduce((t, l) => t + lineNet(l), 0);
      h += `<div class="foot"><div class="muted" style="max-width:520px">${T === "SI" ? "Each line goes to the sales account of its item type, so profit by business line needs no extra work. Stock items also move their cost out of stock at average cost." : "Stock items go into stock at this cost and update the average cost. Services and project work go to 6210001 Subcontractors."}</div>
        <div class="totals"><div><span>Sub total</span><span>${fmt(sub)}</span></div><div><span>Discount (USD)</span><span><input data-k="header_discount" type="number" step="0.01" value="${esc(S.header_discount)}" style="width:110px;text-align:right"></span></div><div class="net"><span>Net</span><span>${fmt(sub - num(S.header_discount))}</span></div></div></div>`;
    }
  }
  if (T === "JV") {
    const dr = S.lines.reduce((t, l) => t + num(l.debit), 0), cr = S.lines.reduce((t, l) => t + num(l.credit), 0);
    h += `<div class="scroll"><table class="lines"><thead><tr><th>Acc #</th><th>Name</th><th>Note</th><th class="n">Debit</th><th class="n">Credit</th><th></th></tr></thead><tbody>`;
    S.lines.forEach((l, i) => {
      h += `<tr><td style="width:140px"><input data-l="${i}" data-f="account" list="dl-acc" value="${esc(l.account)}" autocomplete="off"></td><td>${esc((ACC[l.account] || {}).name || "")}</td>
        <td><input data-l="${i}" data-f="memo" value="${esc(l.memo)}"></td><td style="width:120px"><input data-l="${i}" data-f="debit" type="number" step="0.01" value="${esc(num(l.debit) || "")}"></td>
        <td style="width:120px"><input data-l="${i}" data-f="credit" type="number" step="0.01" value="${esc(num(l.credit) || "")}"></td><td><button type="button" data-del="${i}" aria-label="Remove line">×</button></td></tr>`;
    });
    h += `<tr class="tot"><td colspan="3">${Math.abs(dr - cr) < 0.005 ? "Balanced" : `<span class="warn">Difference ${fmt(dr - cr)}</span>`}</td><td class="n">${fmt(dr)}</td><td class="n">${fmt(cr)}</td><td></td></tr></tbody></table></div><button type="button" data-add style="margin-top:8px">+ Add line</button>`;
  }
  if (isV) {
    const opens = DATA.opens.filter(o => o.account === S.account);
    const allocTot = S.allocs.reduce((t, a) => t + num(a.amount), 0);
    h += `<h3>Invoices this ${T === "RV" ? "receipt" : "payment"} settles ${tip("Type how much of each invoice this pays, or press Settle oldest first. Whatever is not allocated stays on the account as an advance.")}</h3>`;
    if (opens.length) {
      h += `<div class="scroll"><table><thead><tr><th>Invoice</th><th>Date</th><th>Due</th><th class="n">Total</th><th class="n">Open</th><th class="n">Pay now</th></tr></thead><tbody>${opens.map(o => {
        const a = S.allocs.find(x => x.invoice === o.id);
        return `<tr><td>${esc(o.number)}</td><td>${esc(o.date)}</td><td>${esc(o.due)}</td><td class="n">${fmt(num(o.total))}</td><td class="n">${fmt(num(o.open))}</td><td style="width:130px"><input data-al="${o.id}" type="number" step="0.01" value="${a ? esc(a.amount) : ""}"></td></tr>`;
      }).join("")}</tbody></table></div>
      <div style="display:flex;gap:8px;align-items:center;margin-top:8px;flex-wrap:wrap"><button type="button" data-auto>Settle oldest first</button><span class="muted">Allocated ${fmt(allocTot)} of ${fmt(num(S.amount))}${allocTot < num(S.amount) - 0.004 ? ` · ${fmt(num(S.amount) - allocTot)} stays on account as an advance` : ""}</span>${allocTot > num(S.amount) + 0.004 ? '<span class="warn">More allocated than the amount</span>' : ""}</div>`;
    } else h += `<p class="muted">${S.account ? "No open invoices on this account." : "Choose the account first."}</p>`;
  }
  $("editor").innerHTML = h;
}

function readField(t) {
  if (t.dataset.k) {
    const k = t.dataset.k;
    S[k] = t.value.trim();
    if (k === "account") {
      S.allocs = [];
      const a = ACC[S.account];
      if (a && isInv) { const d = new Date(S.date + "T00:00"); d.setDate(d.getDate() + (a.payment_days || 0)); S.due_date = d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); }
    }
    if (k === "purpose") S.offset_account = {internal: "6050003", production: "3310001", finished: "3310001", opening: "1210001", write_off: "6550001"}[S.purpose] || S.offset_account;
    if (k === "price_category") S.lines.forEach(l => { const it = ITEM[l.item]; if (it) l.price = S.price_category == 2 ? it.p2 : it.p1; });
    return true;
  }
  if (t.dataset.l !== undefined) {
    const l = S.lines[+t.dataset.l], f = t.dataset.f;
    l[f] = t.value.trim();
    if (f === "item") {
      let it = ITEM[l.item];
      if (!it) { const q = l.item.toLowerCase(); it = DATA.items.find(i => i.name.toLowerCase() === q) || DATA.items.find(i => i.name.toLowerCase().includes(q)); if (it && q) l.item = it.code; }
      if (it) {
        l.description = it.name;
        l.price = T === "SI" ? (S.price_category == 2 ? it.p2 : it.p1) : (T === "PI" || T === "AI") ? it.avg : 0;
        if (S.lines[S.lines.length - 1] === l) S.lines.push(blankLine());
      }
    }
    return true;
  }
  if (t.dataset.al) {
    const id = +t.dataset.al, v = num(t.value);
    S.allocs = S.allocs.filter(a => a.invoice !== id);
    if (v) S.allocs.push({invoice: id, amount: String(v)});
    return true;
  }
  return false;
}
const blankLine = () => T === "JV" ? {account: "", debit: "", credit: "", memo: ""} : {item: "", description: "", qty: "1", price: "0", discount_pct: "0"};

document.addEventListener("change", e => {
  const t = e.target;
  if (!t.closest("#editor") || !readField(t)) return;
  const focusSel = t.dataset.l !== undefined && t.dataset.f === "item" ? `[data-l="${t.dataset.l}"][data-f="qty"]` : null;
  draw();
  if (focusSel) document.querySelector(focusSel)?.focus();
  if (!$("pane-je").hidden) preview();
});
document.addEventListener("input", e => {
  const t = e.target;
  if (t.closest("#editor") && t.dataset.k && t.getAttribute("list")) { const n = t.parentElement.querySelector(".accname"); if (n) n.textContent = (ACC[t.value.trim()] || {}).name || ""; }
});
document.addEventListener("click", e => {
  const b = e.target.closest("button");
  if (!b) return;
  if (b.dataset.del !== undefined) { S.lines.splice(+b.dataset.del, 1); draw(); }
  else if (b.hasAttribute("data-add")) { S.lines.push(blankLine()); draw(); }
  else if (b.hasAttribute("data-auto")) {
    let left = num(S.amount); S.allocs = [];
    for (const o of DATA.opens.filter(o => o.account === S.account)) { if (left <= 0) break; const x = Math.min(left, num(o.open)); S.allocs.push({invoice: o.id, amount: String(r2(x))}); left = r2(left - x); }
    draw();
  } else if (b.dataset.tab) {
    document.querySelectorAll(".tabs button").forEach(x => x.classList.toggle("on", x === b));
    $("pane-doc").hidden = b.dataset.tab !== "doc"; $("pane-je").hidden = b.dataset.tab !== "je";
    if (b.dataset.tab === "je") preview();
  } else if (b.dataset.action) { $("action").value = b.dataset.action; $("then").value = b.dataset.then || ""; }
});

async function preview() {
  $("je").innerHTML = '<p class="muted">Working it out…</p>';
  try {
    const r = await fetch(window.PREVIEW_URL, {method: "POST", headers: {"Content-Type": "application/json", "X-CSRFToken": document.querySelector("[name=csrfmiddlewaretoken]").value},
      body: JSON.stringify({...clean(), id: window.DOC_ID})});
    const j = await r.json();
    if (j.error) { $("je").innerHTML = `<div class="msg error">${esc(j.error)}</div>`; return; }
    const dr = j.lines.reduce((t, l) => t + num(l.debit), 0), cr = j.lines.reduce((t, l) => t + num(l.credit), 0);
    $("je").innerHTML = `<div class="scroll"><table><thead><tr><th>Acc #</th><th>Name</th><th>Note</th><th>Business line</th><th class="n">Debit</th><th class="n">Credit</th></tr></thead><tbody>${j.lines.map(l =>
      `<tr><td>${esc(l.code)}</td><td>${esc(l.name)}</td><td>${esc(l.memo)}</td><td>${esc(l.line)}</td><td class="n">${num(l.debit) ? fmt(num(l.debit)) : ""}</td><td class="n">${num(l.credit) ? fmt(num(l.credit)) : ""}</td></tr>`).join("")}
      <tr class="tot"><td colspan="4">${Math.abs(dr - cr) < 0.005 ? "Balanced" : '<span class="warn">Not balanced</span>'}</td><td class="n">${fmt(dr)}</td><td class="n">${fmt(cr)}</td></tr></tbody></table></div>`;
  } catch (err) { $("je").innerHTML = '<div class="msg error">Could not reach the server.</div>'; }
}
function clean() {
  const lines = S.lines.filter(l => T === "JV" ? (l.account || num(l.debit) || num(l.credit)) : l.item);
  return {...S, lines};
}
$("docform").addEventListener("submit", e => {
  document.activeElement && document.activeElement.blur && readField(document.activeElement);
  $("payload").value = JSON.stringify(clean());
});
addEventListener("keydown", e => { if ((e.ctrlKey || e.metaKey) && e.key === "s") { e.preventDefault(); $("action").value = "post"; $("docform").requestSubmit(); } });
window.confirmDelete = f => { const b = f.querySelector("button"); if (b.dataset.armed) return true; b.dataset.armed = 1; b.textContent = "Click again to delete"; b.classList.add("red"); return false; };

if (!S.lines.length && T !== "RV" && T !== "PV") S.lines.push(blankLine());
if (T === "JV" && S.lines.length < 2) S.lines.push(blankLine());
if ((isInv || isAdj) && S.lines.length && S.lines[S.lines.length - 1].item) S.lines.push(blankLine());
draw();
}
