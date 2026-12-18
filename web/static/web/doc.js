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
const isInv = T === "SI" || T === "PI", isV = T === "RV" || T === "PV", isAdj = T === "AI" || T === "AO", isJ = T === "JV" || T === "OB", isLC = T === "LC";
const tip = t => `<span class="tip" tabindex="0" data-tip="${esc(t)}">i</span>`;

/* datalists */
document.body.insertAdjacentHTML("beforeend",
  `<datalist id="dl-acc">${DATA.accounts.map(a => `<option value="${esc(a.code)}">${esc(a.name)}</option>`).join("")}</datalist>` +
  `<datalist id="dl-item">${DATA.items.map(i => `<option value="${esc(i.code)}">${esc(i.name)}</option>`).join("")}</datalist>` +
  `<datalist id="dl-proj">${DATA.projects.map(p => `<option value="${esc(p.code)}">${esc(p.name)}</option>`).join("")}</datalist>`);
/* suggestions per field: shown in the account list first */
const groupList = groups => `<datalist id="dl-${groups.join("-")}">${DATA.accounts.filter(a => groups.includes(a.group)).map(a => `<option value="${esc(a.code)}">${esc(a.name)}</option>`).join("")}</datalist>`;
const LISTS = {SI: ["customer", "cash", "bank"], PI: ["supplier", "cash", "bank"], RV: ["customer", "other"], PV: ["supplier", "expense", "employee", "other"], LC: ["supplier", "cash", "bank", "other"]};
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
  if (isLC) {
    h += accField("account", "Paid to", "The freight, shipping or delivery company (as a supplier, so you pay it later with a Payment), or a cash box or bank if you paid on the spot.", "dl-" + LISTS.LC.join("-"));
    h += `<div><label>Amount (USD)</label><input type="number" step="0.01" data-k="amount" value="${esc(S.amount)}"></div>`;
    h += `<div class="span2"><label>Share it ${tip("By volume: sea freight, uses each item's package size. By weight: air freight, uses package weight. By quantity: same amount per piece. By purchase value: in proportion to what each line cost. Manual: type a percentage per line.")}</label>
      <select data-k="split_method">${DATA.splits.map(([k, n]) => `<option value="${k}" ${S.split_method === k ? "selected" : ""}>${esc(n)}</option>`).join("")}</select></div>`;
    h += `<div><label>Their invoice no</label><input data-k="reference" value="${esc(S.reference)}"></div>`;
  }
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
  if (isLC) h += drawLC();
  if (isJ) {
    if (T === "OB") h += `<p class="muted">One line per account with its balance on the start day. Customers and cash on the debit side, suppliers, staff and loans on the credit side. You don't need to balance it: the difference goes to 1210001 Opening balances (capital).</p>`;
    const dr = S.lines.reduce((t, l) => t + num(l.debit), 0), cr = S.lines.reduce((t, l) => t + num(l.credit), 0);
    h += `<div class="scroll"><table class="lines"><thead><tr><th>Acc #</th><th>Name</th><th>Note</th><th class="n">Debit</th><th class="n">Credit</th><th></th></tr></thead><tbody>`;
    S.lines.forEach((l, i) => {
      h += `<tr><td style="width:140px"><input data-l="${i}" data-f="account" list="dl-acc" value="${esc(l.account)}" autocomplete="off"></td><td>${esc((ACC[l.account] || {}).name || "")}</td>
        <td><input data-l="${i}" data-f="memo" value="${esc(l.memo)}"></td><td style="width:120px"><input data-l="${i}" data-f="debit" type="number" step="0.01" value="${esc(num(l.debit) || "")}"></td>
        <td style="width:120px"><input data-l="${i}" data-f="credit" type="number" step="0.01" value="${esc(num(l.credit) || "")}"></td><td><button type="button" data-del="${i}" aria-label="Remove line">×</button></td></tr>`;
    });
    h += `<tr class="tot"><td colspan="3">${Math.abs(dr - cr) < 0.005 ? "Balanced" : T === "OB" ? `Difference ${fmt(Math.abs(dr - cr))} goes to 1210001 Opening balances as a ${dr > cr ? "credit" : "debit"}` : `<span class="warn">Difference ${fmt(dr - cr)}</span>`}</td><td class="n">${fmt(dr)}</td><td class="n">${fmt(cr)}</td><td></td></tr></tbody></table></div><button type="button" data-add style="margin-top:8px">+ Add line</button>`;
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

/* landed cost: same split as documents/posting.py landed_shares */
function lcShares() {
  const lines = [];
  DATA.pis.filter(p => S.landed_invoices.includes(p.id)).sort((a, b) => a.date < b.date ? -1 : a.date > b.date ? 1 : a.id - b.id)
    .forEach(p => p.lines.forEach(l => lines.push({...l, pi: p.number})));
  const m = S.split_method, missing = new Set();
  lines.forEach(l => {
    if (m === "manual") l.basis = num((S.shares.find(x => x.line === l.id) || {}).percent);
    else if (m === "volume") { l.basis = num(l.qty) * num(l.vol); if (!num(l.vol)) missing.add(l.name); }
    else if (m === "weight") { l.basis = num(l.qty) * num(l.kg); if (!num(l.kg)) missing.add(l.name); }
    else if (m === "quantity") l.basis = num(l.qty);
    else l.basis = num(l.net);
  });
  const tot = lines.reduce((t, l) => t + l.basis, 0), amt = num(S.amount);
  let left = amt;
  lines.forEach((l, i) => { l.share = tot > 0 ? (i === lines.length - 1 ? r2(left) : r2(amt * l.basis / tot)) : 0; left = r2(left - l.share); });
  return {lines, tot, missing: [...missing]};
}
function drawLC() {
  const chosen = DATA.pis.filter(p => S.landed_invoices.includes(p.id)), rest = DATA.pis.filter(p => !S.landed_invoices.includes(p.id));
  let h = `<h3>Purchase invoices this cost was paid for ${tip("Tick every invoice that came in the same shipment. The cost is shared over all their lines.")}</h3>`;
  if (!DATA.pis.length) return h + '<p class="muted">No posted purchase invoices yet. Post the purchase invoice first, then add its landed cost.</p>';
  h += `<div class="scroll" style="max-height:260px;overflow:auto"><table><thead><tr><th></th><th>Invoice</th><th>Date</th><th>Supplier</th><th>Their no</th><th class="n">Total</th><th>Other costs on it</th></tr></thead><tbody>${[...chosen, ...rest].map(p =>
    `<tr><td><input type="checkbox" data-pi="${p.id}" ${S.landed_invoices.includes(p.id) ? "checked" : ""} aria-label="Use ${esc(p.number)}"></td><td>${esc(p.number)}</td><td>${esc(p.date)}</td><td>${esc(p.supplier)}</td><td>${esc(p.ref)}</td><td class="n">${fmt(num(p.total))}</td><td>${esc(p.other_costs.join(", "))}</td></tr>`).join("")}</tbody></table></div>`;
  if (!chosen.length) return h;
  const {lines, tot, missing} = lcShares(), m = S.split_method, amt = num(S.amount);
  const unitBasis = {volume: "m³ per piece", weight: "kg per piece", quantity: "", value: "", manual: ""}[m];
  h += `<h3>How the ${fmt(amt)} is shared</h3>`;
  if (missing.length) h += `<div class="msg error">Package ${m === "volume" ? "size" : "weight"} is missing on: ${esc(missing.join(", "))}. Add it on the item (Items in the admin), or share another way.</div>`;
  if (m === "volume" || m === "weight") h += `<p class="muted">Total ${m === "volume" ? (+tot.toFixed(4)) + " m³" : (+tot.toFixed(3)) + " kg"}${tot > 0 ? ` · ${fmt(amt / tot)} USD per ${m === "volume" ? "m³" : "kg"}` : ""}</p>`;
  h += `<div class="scroll"><table class="lines"><thead><tr><th>Invoice</th><th>Item</th><th class="n">Qty</th>${unitBasis ? `<th class="n">${unitBasis}</th>` : ""}${m === "manual" ? '<th class="n">%</th>' : ""}<th class="n">Unit cost</th><th class="n">Share</th><th class="n">Share per piece</th><th class="n">New unit cost</th></tr></thead><tbody>`;
  lines.forEach(l => {
    const q = num(l.qty) || 1, unit = num(l.net) / q;
    h += `<tr><td>${esc(l.pi)}</td><td>${esc(l.item)} ${esc(l.name)}${l.stocked ? "" : ' <span class="muted">(not stocked: goes to its expense)</span>'}</td><td class="n">${+num(l.qty).toFixed(3)}</td>
      ${unitBasis ? `<td class="n">${m === "volume" ? (+num(l.vol).toFixed(5)) : (+num(l.kg).toFixed(3))}</td>` : ""}
      ${m === "manual" ? `<td style="width:90px"><input data-sh="${l.id}" type="number" step="any" value="${esc((S.shares.find(x => x.line === l.id) || {}).percent || "")}"></td>` : ""}
      <td class="n">${unit.toFixed(4)}</td><td class="n">${fmt(l.share)}</td><td class="n">${(l.share / q).toFixed(4)}</td><td class="n"><b>${((num(l.net) + l.share) / q).toFixed(4)}</b></td></tr>`;
  });
  h += `<tr class="tot"><td colspan="${3 + (unitBasis ? 1 : 0) + (m === "manual" ? 1 : 0) + 1}">${m === "manual" ? (Math.abs(tot - 100) < 0.0005 ? "Percentages add up to 100%" : `<span class="warn">Percentages add up to ${+tot.toFixed(3)}%, they must make 100%</span>`) : "Total"}</td><td class="n">${fmt(lines.reduce((t, l) => t + l.share, 0))}</td><td></td><td></td></tr></tbody></table></div>`;
  h += `<p class="muted">On posting, each share is added to the item's stock value on the purchase date, so its average cost goes up and later sales carry the full cost. Pay the freight company later with a normal Payment.</p>`;
  return h;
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
  if (t.dataset.pi) {
    const id = +t.dataset.pi;
    S.landed_invoices = S.landed_invoices.filter(x => x !== id);
    if (t.checked) S.landed_invoices.push(id);
    return true;
  }
  if (t.dataset.sh) {
    const id = +t.dataset.sh, v = num(t.value);
    S.shares = S.shares.filter(x => x.line !== id);
    if (v) S.shares.push({line: id, percent: String(v)});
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
const blankLine = () => isJ ? {account: "", debit: "", credit: "", memo: ""} : {item: "", description: "", qty: "1", price: "0", discount_pct: "0"};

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
  const lines = S.lines.filter(l => isJ ? (l.account || num(l.debit) || num(l.credit)) : l.item);
  return {...S, lines};
}
$("docform").addEventListener("submit", e => {
  document.activeElement && document.activeElement.blur && readField(document.activeElement);
  $("payload").value = JSON.stringify(clean());
});
addEventListener("keydown", e => { if ((e.ctrlKey || e.metaKey) && e.key === "s") { e.preventDefault(); $("action").value = "post"; $("docform").requestSubmit(); } });
window.confirmDelete = f => { const b = f.querySelector("button"); if (b.dataset.armed) return true; b.dataset.armed = 1; b.textContent = "Click again to delete"; b.classList.add("red"); return false; };

if (!S.lines.length && !isV && !isLC) S.lines.push(blankLine());
if (isJ && S.lines.length < 2) S.lines.push(blankLine());
if ((isInv || isAdj) && S.lines.length && S.lines[S.lines.length - 1].item) S.lines.push(blankLine());
draw();
}
