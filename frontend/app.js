/* PayLink front end — talks to the PayLink Phase 2 REST API (see config.js for the base URL). */
"use strict";

const API = (window.PAYLINK_CONFIG && window.PAYLINK_CONFIG.API_BASE) || "/api/v1";
const $ = (sel, root = document) => root.querySelector(sel);
const app = $("#app");

/* ---------------------------- helpers ---------------------------- */
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const egp = (v) => "EGP " + Number(v ?? 0).toLocaleString("en-EG", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const fmtDate = (v) => (v ? new Date(v.endsWith && !/[zZ]|[+-]\d\d:?\d\d$/.test(v) ? v + "Z" : v).toLocaleString("en-GB", { timeZone: "Africa/Cairo", dateStyle: "medium", timeStyle: "short" }) : "—");
const FINAL = new Set(["COMPLETED", "FAILED", "REJECTED", "REFUNDED"]);
const STATUS_TONE = { COMPLETED: "ok", REFUNDED: "ok", SENT: "ok", FAILED: "bad", REJECTED: "bad", BLOCKED: "bad", UNKNOWN: "warn", FUNDS_HELD: "warn", SENT_TO_BILLER: "warn", PENDING: "warn", INITIATED: "warn" };
const badge = (s) => `<span class="badge ${STATUS_TONE[s] || ""}">${esc(String(s).replaceAll("_", " "))}</span>`;

function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(toast.t);
  toast.t = setTimeout(() => t.classList.remove("show"), 3200);
}

class ApiError extends Error {
  constructor(message, status) { super(message); this.status = status; }
}

async function api(path, { method = "GET", body, admin = false, form, headers: extra = {} } = {}) {
  const headers = { ...extra };
  if (admin) headers["X-Admin-Key"] = session.adminKey || "";
  let payload;
  if (form) payload = form;
  else if (body !== undefined) { headers["Content-Type"] = "application/json"; payload = JSON.stringify(body); }
  let res;
  try {
    res = await fetch(API + path, { method, headers, body: payload });
  } catch {
    throw new ApiError("Cannot reach the PayLink API. Is the back end running?", 0);
  }
  const text = await res.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  if (!res.ok) {
    let detail = data && data.detail !== undefined ? data.detail : res.statusText;
    if (Array.isArray(detail)) detail = detail.map((d) => `${(d.loc || []).slice(1).join(".")}: ${d.msg}`).join("; ");
    throw new ApiError(typeof detail === "string" ? detail : JSON.stringify(detail), res.status);
  }
  return data;
}

/* ---------------------------- session ---------------------------- */
const store = {
  get(k) { try { return sessionStorage.getItem(k) || localStorage.getItem(k); } catch { return null; } },
  set(k, v, persist = true) { try { (persist ? localStorage : sessionStorage).setItem(k, v); } catch { /* storage blocked */ } },
  del(k) { try { localStorage.removeItem(k); sessionStorage.removeItem(k); } catch { /* ignore */ } },
};
const session = {
  account: null,
  adminKey: store.get("paylink.adminKey") || "",
  supportAccountId: null,
};
async function loadAccount() {
  const id = store.get("paylink.accountId");
  if (!id) return null;
  try { session.account = await api(`/accounts/${encodeURIComponent(id)}`); } catch (e) {
    if (e.status === 404) store.del("paylink.accountId");
    session.account = null;
  }
  return session.account;
}
function go(hash) { if (location.hash === hash || (hash === "#/" && !location.hash)) render(); else location.hash = hash; }   // render exactly once
function signOut() { store.del("paylink.accountId"); session.account = null; go("#/"); }

/* ---------------------------- chrome ---------------------------- */
function renderChrome(route) {
  const nav = $("#nav");
  const links = session.account
    ? [["#/", "Wallet"], ["#/pay", "Pay a bill"], ["#/history", "History"], ["#/notifications", "Notifications"]]
    : [];
  links.push(["#/admin", "Admin"]);
  nav.innerHTML = links.map(([h, t]) => `<a href="${h}" class="${route === h || (h !== "#/" && route.startsWith(h)) ? "active" : ""}">${t}</a>`).join("");
  $("#who").innerHTML = session.account
    ? `<span>${esc(session.account.full_name)} · ${badge(session.account.account_type)}</span><button class="secondary small" id="signout">Sign out</button>`
    : "";
  const so = $("#signout");
  if (so) so.onclick = signOut;
}

function modal(html) {
  const d = $("#modal");
  $("#modal-body").innerHTML = html + `<div class="row" style="justify-content:flex-end;margin-top:16px"><button class="secondary" id="modal-close">Close</button></div>`;
  $("#modal-close").onclick = () => d.close();
  if (!d.open) d.showModal();
}

function busy(btn, on, label) {
  if (!btn) return;
  if (on) { btn.dataset.label = btn.innerHTML; btn.disabled = true; btn.innerHTML = `<span class="spinner"></span> ${label || "Working…"}`; }
  else { btn.disabled = false; btn.innerHTML = btn.dataset.label || btn.innerHTML; }
}

/* ---------------------------- router ---------------------------- */
let pollTimer = null;
let navSeq = 0;   // bumps on every navigation so late async results from an old page are dropped
function stopPolling() { clearTimeout(pollTimer); pollTimer = null; }

async function render() {
  stopPolling();
  navSeq++;
  const route = location.hash || "#/";
  renderChrome(route);
  try {
    if (route.startsWith("#/admin")) return await viewAdmin(route);
    if (!session.account) return viewAuth();
    if (route === "#/pay") return await viewPay();
    if (route === "#/history") return await viewHistory();
    if (route === "#/notifications") return await viewNotifications();
    return await viewWallet();
  } catch (e) {
    app.innerHTML = `<div class="alert">${esc(e.message)}</div>`;
  }
}
window.addEventListener("hashchange", render);

/* ---------------------------- auth ---------------------------- */
function viewAuth() {
  app.innerHTML = `
  <div class="auth stack">
    <div><h1>Pay bills in seconds</h1><p class="sub">Electricity, water and mobile top-ups from one wallet.</p></div>
    <div class="card">
      <div class="tabs" role="tablist"><a href="#" data-tab="in" class="active">Sign in</a><a href="#" data-tab="up">Create account</a></div>
      <div id="auth-error"></div>
      <form id="signin">
        <div class="field"><label for="si-phone">Phone number</label><input id="si-phone" required placeholder="+201001234567" autocomplete="tel"></div>
        <button style="width:100%">Sign in</button>
        <p class="hint">Demo build: sign-in is by phone number only (the Phase 2 API has no passwords yet).</p>
      </form>
      <form id="signup" hidden>
        <div class="field"><label for="su-name">Full name</label><input id="su-name" required minlength="2" autocomplete="name"></div>
        <div class="field"><label for="su-phone">Phone number</label><input id="su-phone" required minlength="7" placeholder="+201001234567" autocomplete="tel"></div>
        <div class="field"><label for="su-email">Email (optional)</label><input id="su-email" type="email" autocomplete="email"></div>
        <div class="field"><label for="su-type">Account type</label>
          <select id="su-type"><option value="CUSTOMER">Customer</option><option value="AGENT">Agent (pays on behalf of customers)</option></select></div>
        <button style="width:100%">Create account</button>
      </form>
    </div>
  </div>`;
  const err = (m) => { $("#auth-error").innerHTML = m ? `<div class="alert">${esc(m)}</div>` : ""; };
  app.querySelectorAll("[data-tab]").forEach((a) => a.onclick = (ev) => {
    ev.preventDefault();
    app.querySelectorAll("[data-tab]").forEach((x) => x.classList.toggle("active", x === a));
    $("#signin").hidden = a.dataset.tab !== "in";
    $("#signup").hidden = a.dataset.tab !== "up";
    err("");
  });
  const finish = async (acc) => { store.set("paylink.accountId", acc.id); session.account = acc; go("#/"); };
  $("#signin").onsubmit = async (ev) => {
    ev.preventDefault(); err("");
    const btn = ev.submitter;
    busy(btn, true, "Signing in…");
    try { await finish(await api(`/accounts/lookup/by-phone?phone_number=${encodeURIComponent($("#si-phone").value.trim())}`)); }
    catch (e) { err(e.message); busy(btn, false); }
  };
  $("#signup").onsubmit = async (ev) => {
    ev.preventDefault(); err("");
    const btn = ev.submitter;
    busy(btn, true, "Creating…");
    try {
      const email = $("#su-email").value.trim();
      await finish(await api("/accounts", { method: "POST", body: { account_type: $("#su-type").value, full_name: $("#su-name").value.trim(), phone_number: $("#su-phone").value.trim(), email: email || null } }));
      toast("Account created — add money to get started");
    } catch (e) { err(e.message); busy(btn, false); }
  };
}

/* ---------------------------- wallet ---------------------------- */
async function viewWallet() {
  const id = session.account.id;
  const [wallet, tx, ledger] = await Promise.all([
    api(`/wallets/${id}`), api(`/accounts/${id}/transactions?page=1&page_size=5`), api(`/wallets/${id}/ledger?limit=8`),
  ]);
  const a = session.account;
  app.innerHTML = `
  <h1>Hello, ${esc(a.full_name.split(" ")[0])}</h1>
  <p class="sub">${esc(a.phone_number)} · ${badge(a.verification_level)} ${a.status !== "ACTIVE" ? badge(a.status) : ""}</p>
  ${a.status === "BLOCKED" ? `<div class="alert">This account is blocked. Contact support.</div>` : ""}
  <div class="grid cols2">
    <div class="card stack">
      <div><div class="label">Available balance</div><div class="balance">${egp(wallet.available_balance)}</div></div>
      <div class="row between"><span class="label">On hold (pending payments)</span><strong>${egp(wallet.held_balance)}</strong></div>
      <a class="btn" href="#/pay">Pay a bill</a>
    </div>
    <form class="card" id="topup">
      <h2>Add money</h2>
      <div class="field"><label for="tu-amount">Amount (EGP)</label><input id="tu-amount" type="number" min="1" step="0.01" required placeholder="500.00"></div>
      <div class="field"><label for="tu-method">Method</label>
        <select id="tu-method"><option value="SIMULATED_CARD">Card (simulated)</option><option value="AGENT_CASH">Agent cash</option></select></div>
      <button style="width:100%">Add to wallet</button>
    </form>
  </div>
  <div class="grid cols2" style="margin-top:16px">
    <div class="card"><div class="row between"><h2>Recent payments</h2><a href="#/history">All</a></div>
      ${tx.items.length ? tableOf(["Date", "Biller", "Total", "Status"], tx.items.map((p) => [fmtDate(p.created_at), esc(p.biller_code), egp(p.total), badge(p.status)])) : `<div class="empty">No payments yet</div>`}</div>
    <div class="card"><h2>Wallet activity</h2>
      ${ledger.length ? tableOf(["Date", "Type", "Amount"], ledger.map((l) => [fmtDate(l.created_at), esc(l.type.replaceAll("_", " ")), `<span style="color:var(--${Number(l.available_delta) >= 0 ? "ok" : "bad"})">${Number(l.available_delta) >= 0 ? "+" : ""}${egp(l.available_delta)}</span>`])) : `<div class="empty">No activity yet</div>`}</div>
  </div>`;
  $("#topup").onsubmit = async (ev) => {
    ev.preventDefault();
    const btn = ev.submitter; busy(btn, true, "Adding…");
    try {
      await api(`/wallets/${id}/topups`, { method: "POST", body: { amount: $("#tu-amount").value, method: $("#tu-method").value } });
      toast("Wallet topped up"); render();
    } catch (e) { toast(e.message); busy(btn, false); }
  };
}

function tableOf(head, rows) {
  return `<div class="table-wrap"><table><thead><tr>${head.map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

/* ---------------------------- pay a bill ---------------------------- */
const pay = { services: [], service: null, inquiry: null, key: null, payment: null };
const FIELD_LABELS = { meter_ref: "Meter reference", water_account: "Water account number", phone_number: "Mobile number", amount: "Amount (EGP)" };

async function viewPay() {
  if (!pay.services.length) {
    const billers = await api("/billers");
    pay.services = billers.flatMap((b) => b.services.map((s) => ({ ...s, biller_name: b.name })));
  }
  pay.service = null; pay.inquiry = null; pay.key = null; pay.payment = null;
  payStepChoose();
}

function payStepChoose() {
  app.innerHTML = `<h1>Pay a bill</h1><p class="sub">Choose what you want to pay.</p>
  ${pay.services.length ? `<div class="biller-pick">${pay.services.map((s, i) => `<button data-i="${i}"><strong>${esc(s.name)}</strong><span class="hint">${esc(s.biller_name)} · ${egp(s.min_amount)} – ${egp(s.max_amount)}</span></button>`).join("")}</div>` : `<div class="empty">No billers are available right now.</div>`}`;
  app.querySelectorAll("[data-i]").forEach((b) => b.onclick = () => { pay.service = pay.services[+b.dataset.i]; payStepDetails(); });
}

function payStepDetails(error = "", values = {}) {
  const s = pay.service;
  const fields = Object.keys(s.required_fields || {});
  const refKey = fields.find((f) => f !== "amount") || "customer_reference";
  const needsAmount = fields.includes("amount");
  const isAgent = session.account.account_type === "AGENT";
  app.innerHTML = `<p><a href="#/pay" id="back">&larr; Change service</a></p>
  <h1>${esc(s.name)}</h1><p class="sub">${esc(s.biller_name)}</p>
  <form class="card" id="inq" style="max-width:480px">
    ${error ? `<div class="alert">${esc(error)}</div>` : ""}
    <div class="field"><label for="ref">${esc(FIELD_LABELS[refKey] || refKey)}</label><input id="ref" required maxlength="128" value="${esc(values.ref || "")}"></div>
    ${needsAmount ? `<div class="field"><label for="amt">${FIELD_LABELS.amount}</label><input id="amt" type="number" required min="${esc(s.min_amount)}" max="${esc(s.max_amount)}" step="0.01" value="${esc(values.amt || "")}"><div class="hint">Between ${egp(s.min_amount)} and ${egp(s.max_amount)}</div></div>` : ""}
    ${isAgent ? `<div class="field"><label for="ben">Customer account ID (optional)</label><input id="ben" value="${esc(values.ben || "")}"><div class="hint">Pay on behalf of a customer; commission applies on completion.</div></div>` : ""}
    <button style="width:100%">Look up bill</button>
  </form>`;
  $("#back").onclick = (e) => { e.preventDefault(); payStepChoose(); };
  $("#inq").onsubmit = async (ev) => {
    ev.preventDefault();
    const vals = { ref: $("#ref").value.trim(), amt: needsAmount ? $("#amt").value : "", ben: isAgent ? $("#ben").value.trim() : "" };
    const btn = ev.submitter; busy(btn, true, "Contacting biller…");
    const seq = navSeq;
    try {
      pay.inquiry = await api("/inquiries", { method: "POST", body: { account_id: session.account.id, service_code: s.code, customer_reference: vals.ref, requested_amount: needsAmount ? vals.amt : null } });
      if (seq !== navSeq) return;
      pay.key = crypto.randomUUID();   // one idempotency key per inquiry => double clicks can never double-charge
      pay.ben = vals.ben || null;
      payStepConfirm();
    } catch (e) { if (seq === navSeq) payStepDetails(e.message, vals); }
  };
}

async function payStepConfirm(error = "") {
  const q = pay.inquiry;
  const wallet = await api(`/wallets/${session.account.id}`);
  const enough = Number(wallet.available_balance) >= Number(q.total_amount);
  app.innerHTML = `<p><a href="#/pay" id="back">&larr; Start over</a></p><h1>Confirm payment</h1><p class="sub">Quote valid until ${fmtDate(q.expires_at)}</p>
  <div class="card stack" style="max-width:480px">
    ${error ? `<div class="alert">${esc(error)}</div>` : ""}
    <dl class="summary">
      <dt>Service</dt><dd>${esc(pay.service.name)} (${esc(q.biller_code)})</dd>
      <dt>Reference</dt><dd class="mono">${esc(q.customer_reference)}</dd>
      <dt>Bill amount</dt><dd>${egp(q.bill_amount)}</dd>
      <dt>Service fee</dt><dd>${egp(q.service_fee)}</dd>
      <dt class="total">Total</dt><dd class="total">${egp(q.total_amount)}</dd>
      <dt>Wallet balance</dt><dd>${egp(wallet.available_balance)}</dd>
    </dl>
    ${enough ? "" : `<div class="alert warn">Your balance is too low. <a href="#/">Add money</a> first.</div>`}
    <button id="confirm" ${enough ? "" : "disabled"}>Pay ${egp(q.total_amount)}</button>
  </div>`;
  $("#back").onclick = (e) => { e.preventDefault(); payStepChoose(); };
  $("#confirm").onclick = async (ev) => {
    busy(ev.currentTarget, true, "Paying…");
    const seq = navSeq;   // remember which page we were on; drop the result if the user navigated away
    try {
      const res = await api("/payments", { method: "POST", body: { payer_account_id: session.account.id, inquiry_id: q.id, idempotency_key: pay.key, beneficiary_account_id: pay.ben } });
      if (seq === navSeq) await payStepResult(res.payment_id, res, seq);
    } catch (e) { if (seq === navSeq) payStepConfirm(e.message); }
  };
}

async function payStepResult(paymentId, first, seq = navSeq) {
  const p = await api(`/payments/${paymentId}`);
  if (seq !== navSeq) return;
  const final = FINAL.has(p.status);
  const tone = p.status === "COMPLETED" ? "ok" : final ? "alert" : "warn";
  const headline = {
    COMPLETED: "Payment complete", FAILED: "Payment failed", REJECTED: "Payment rejected", REFUNDED: "Payment failed — money returned",
    UNKNOWN: "Waiting for the biller to confirm", SENT_TO_BILLER: "Sent to biller…", FUNDS_HELD: "Processing…", INITIATED: "Processing…",
  }[p.status] || p.status;
  app.innerHTML = `<h1>${esc(headline)}</h1><p class="sub">Reference <span class="mono">${esc(p.payment_reference)}</span></p>
  <div class="card stack" style="max-width:520px">
    ${first && first.duplicate_request ? `<div class="alert info">This request was already submitted — showing the original payment.</div>` : ""}
    ${p.status === "UNKNOWN" ? `<div class="alert warn">The biller didn't answer in time. Your money stays on hold and we'll retry automatically — it will <strong>not</strong> be refunded or charged twice.</div>` : ""}
    ${p.last_error && p.status !== "COMPLETED" ? `<div class="alert ${tone === "warn" ? "warn" : ""}">${esc(p.last_error)}</div>` : ""}
    <div class="row between"><div>${badge(p.status)} ${final ? "" : `<span class="spinner"></span>`}</div><strong>${egp(p.total_amount)}</strong></div>
    ${timeline(p.history)}
    <div class="row"><a class="btn" href="#/">Back to wallet</a><button class="secondary" id="again">Pay another</button></div>
  </div>`;
  $("#again").onclick = () => { stopPolling(); viewPay(); };
  if (!final) pollTimer = setTimeout(() => { if (location.hash === "#/pay") payStepResult(paymentId).catch(() => {}); }, 3000);
}

function timeline(history) {
  if (!history || !history.length) return "";
  return `<ul class="timeline">${history.map((h) => `<li><strong>${esc((h.to || "").replaceAll("_", " "))}</strong> <span class="hint">${fmtDate(h.created_at)}</span>${h.reason ? `<div class="hint">${esc(h.reason)}</div>` : ""}</li>`).join("")}</ul>`;
}

/* ---------------------------- history ---------------------------- */
let histPage = 1;
async function viewHistory() {
  const size = 10;
  const d = await api(`/accounts/${session.account.id}/transactions?page=${histPage}&page_size=${size}`);
  const pages = Math.max(1, Math.ceil(d.total / size));
  app.innerHTML = `<h1>Payment history</h1><p class="sub">${d.total} payment${d.total === 1 ? "" : "s"}</p>
  <div class="card">${d.items.length ? tableOf(["Date", "Reference", "Biller", "Amount", "Fee", "Status", ""],
    d.items.map((p) => [fmtDate(p.created_at), `<span class="mono">${esc(p.payment_reference)}</span>`, esc(p.biller_code), egp(p.amount), egp(p.fee), badge(p.status), `<button class="secondary small" data-ref="${esc(p.payment_reference)}">Details</button>`])) : `<div class="empty">No payments yet. <a href="#/pay">Pay your first bill</a></div>`}
  <div class="row between" style="margin-top:12px"><button class="secondary small" id="prev" ${histPage <= 1 ? "disabled" : ""}>Previous</button><span class="hint">Page ${histPage} of ${pages}</span><button class="secondary small" id="next" ${histPage >= pages ? "disabled" : ""}>Next</button></div></div>`;
  $("#prev").onclick = () => { histPage--; render(); };
  $("#next").onclick = () => { histPage++; render(); };
  app.querySelectorAll("[data-ref]").forEach((b) => b.onclick = () => paymentDetails(b.dataset.ref));
}

async function paymentDetails(ref) {
  try {
    const p = await api(`/payments/by-reference/${encodeURIComponent(ref)}`);
    modal(`<h2>Payment ${esc(p.payment_reference)}</h2>
      <div class="row between"><span>${badge(p.status)}</span><strong>${egp(p.total_amount)}</strong></div>
      <dl class="summary" style="margin:12px 0"><dt>Bill</dt><dd>${egp(p.bill_amount)}</dd><dt>Fee</dt><dd>${egp(p.service_fee)}</dd><dt>Retries</dt><dd>${p.retry_count}</dd></dl>
      ${timeline(p.history)}
      ${p.status === "COMPLETED" ? `<form id="refund" style="margin-top:14px"><label for="rf-reason">Request a refund</label><input id="rf-reason" required minlength="3" maxlength="255" placeholder="Reason"><div class="hint">Support reviews refunds; the payment stays marked completed and your wallet is credited if approved.</div><button class="secondary small" style="margin-top:8px">Submit request</button></form>` : ""}`);
    const f = $("#refund");
    if (f) f.onsubmit = async (ev) => {
      ev.preventDefault();
      try {
        await api(`/payments/${p.payment_id}/refund-requests`, { method: "POST", body: { requested_by: session.account.id, reason: $("#rf-reason").value.trim() } });
        $("#modal").close(); toast("Refund request sent to support");
      } catch (e) { toast(e.message); }
    };
  } catch (e) { toast(e.message); }
}

/* ---------------------------- notifications ---------------------------- */
async function viewNotifications() {
  const rows = await api(`/notifications/${session.account.id}`);
  app.innerHTML = `<h1>Notifications</h1><p class="sub">SMS and push messages about your payments.</p>
  <div class="card">${rows.length ? tableOf(["Channel", "Message", "Status", "Attempts"], rows.map((n) => [esc(n.channel), esc(n.message), badge(n.status), n.attempts])) : `<div class="empty">Nothing yet. Notifications appear after a payment is processed.</div>`}</div>`;
}

/* ---------------------------- admin ---------------------------- */
const ADMIN_TABS = [["overview", "Overview"], ["accounts", "Accounts"], ["catalog", "Billers & fees"], ["limits", "Limits"], ["refunds", "Refunds"], ["recon", "Reconciliation"], ["audit", "Audit log"], ["system", "System & tools"]];

async function viewAdmin(route) {
  const tab = route.split("/")[2] || "overview";
  if (!session.adminKey) return adminLogin();
  try { await api("/admin/limits", { admin: true }); } catch (e) {
    if (e.status === 403) { session.adminKey = ""; store.del("paylink.adminKey"); return adminLogin("That key was rejected."); }
    throw e;
  }
  app.innerHTML = `<h1>Admin & support</h1><p class="sub">Operational controls <button class="secondary small" id="admin-out" style="margin-left:8px">Lock</button></p>
    <div class="tabs">${ADMIN_TABS.map(([k, t]) => `<a href="#/admin/${k}" class="${k === tab ? "active" : ""}">${t}</a>`).join("")}</div><div id="admin-body"></div>`;
  $("#admin-out").onclick = () => { session.adminKey = ""; store.del("paylink.adminKey"); render(); };
  const body = $("#admin-body");
  const views = { overview: adminOverview, accounts: adminAccounts, system: adminSystem, catalog: adminCatalog, limits: adminLimits, refunds: adminRefunds, recon: adminRecon, audit: adminAudit };
  await (views[tab] || adminOverview)(body);
}

function adminLogin(error = "") {
  app.innerHTML = `<div class="auth"><form class="card" id="akey"><h1>Admin access</h1><p class="sub">Enter the admin/support API key (<code>ADMIN_API_KEY</code> in your .env).</p>
    ${error ? `<div class="alert">${esc(error)}</div>` : ""}
    <div class="field"><label for="ak">API key</label><input id="ak" type="password" required autocomplete="off"></div>
    <button style="width:100%">Unlock</button></form></div>`;
  $("#akey").onsubmit = (ev) => { ev.preventDefault(); session.adminKey = $("#ak").value.trim(); store.set("paylink.adminKey", session.adminKey, false); render(); };
}

async function adminOverview(el) {
  const d = await api("/admin/reports/daily-totals", { admin: true });
  const billers = Object.entries(d.by_biller);
  el.innerHTML = `<div class="grid cols3">
    ${[["Payments", d.payment_count], ["Completed", d.completed], ["Failed / refunded", d.failed_or_refunded], ["Fees earned", egp(d.fees_earned_egp)], ["Agent commissions", egp(d.commissions_paid_egp)]].map(([l, v]) => `<div class="card"><div class="label">${l}</div><div class="balance" style="font-size:24px">${v}</div></div>`).join("")}</div>
    <div class="card" style="margin-top:16px"><h2>By biller</h2>${billers.length ? tableOf(["Biller", "Payments", "Failed"], billers.map(([c, v]) => [esc(c), v.count, v.failed])) : `<div class="empty">No payments yet</div>`}</div>`;
}

async function adminCatalog(el) {
  const [{ billers, adapter_keys }, rules] = await Promise.all([api("/admin/billers", { admin: true }), api("/admin/fee-rules", { admin: true })]);
  const rows = billers.flatMap((b) => b.services.map((s) => ({ ...s, biller: b.name })));
  const ruleBySvc = Object.fromEntries(rules.map((r) => [r.service_id, r]));
  const feeText = (s) => { const r = ruleBySvc[s.id]; if (!r) return "—"; return r.fee_type === "FIXED" ? `Fixed ${r.fixed_amount}` : r.fee_type === "PERCENTAGE" ? `${r.percentage}% (min ${r.minimum_fee})` : `Tiered ${r.low_tier_fee}/${r.high_tier_fee} @ ${r.threshold}`; };
  const onOff = (v) => `<span class="badge ${v ? "ok" : "bad"}">${v ? "ON" : "OFF"}</span>`;
  el.innerHTML = `
  <div class="stack">
  ${billers.map((b) => `<div class="card"><div class="row between"><div><h2 style="margin:0">${esc(b.name)} ${onOff(b.active)}</h2><span class="hint">${esc(b.code)} · ${esc(b.protocol)} · adapter <span class="mono">${esc(b.adapter_key)}</span></span></div>
      <div class="row"><button class="secondary small" data-rename="${esc(b.id)}" data-name="${esc(b.name)}">Rename</button><button class="secondary small" data-bact="${esc(b.id)}" data-on="${b.active ? 0 : 1}">${b.active ? "Disable" : "Enable"}</button></div></div>
    ${b.services.length ? tableOf(["Service", "Code", "Category", "Fee rule", "Limits", "Active", ""], b.services.map((s) => [esc(s.name), esc(s.code), esc(s.category), esc(feeText(s)), `${esc(s.min_amount)} – ${esc(s.max_amount)}`, onOff(s.active), `<button class="secondary small" data-svc="${esc(s.id)}" data-on="${s.active ? 0 : 1}">${s.active ? "Disable" : "Enable"}</button>`])) : `<div class="empty">No services yet</div>`}
    <details style="margin-top:10px"><summary>Add a service</summary>
      <form data-addsvc="${esc(b.id)}" class="grid cols2" style="margin-top:10px">
        <div class="field"><label>Code</label><input name="code" required placeholder="ELEC_POSTPAID"></div><div class="field"><label>Name</label><input name="name" required minlength="2"></div>
        <div class="field"><label>Category</label><input name="category" required value="UTILITY"></div>
        <div class="field"><label>Required fields (JSON)</label><input name="required_fields" value='{"meter_ref":"string"}'></div>
        <div class="field"><label>Min amount</label><input name="min_amount" type="number" step="0.01" value="5"></div><div class="field"><label>Max amount</label><input name="max_amount" type="number" step="0.01" value="10000"></div>
        <div><button>Create service</button></div></form></details></div>`).join("")}
  </div>
  <div class="grid cols2" style="margin-top:16px">
    <form class="card" id="newbiller"><h2>New biller</h2>
      <div class="field"><label>Code</label><input id="nb-code" required placeholder="WATERCO"></div><div class="field"><label>Name</label><input id="nb-name" required></div>
      <div class="field"><label>Protocol</label><select id="nb-proto"><option>REST</option><option>SOAP</option><option>CALLBACK</option></select></div>
      <div class="field"><label>Adapter</label><select id="nb-adapter">${adapter_keys.map((k) => `<option>${esc(k)}</option>`).join("")}</select></div>
      <button>Create biller</button></form>
    <form class="card" id="fee"><h2>Fee rule</h2>
      <div class="field"><label>Service code</label><select id="fe-svc">${rows.map((s) => `<option>${esc(s.code)}</option>`).join("")}</select></div>
      <div class="field"><label>Type</label><select id="fe-type"><option>FIXED</option><option>PERCENTAGE</option><option>TIERED</option></select></div>
      <div class="grid cols2"><div class="field"><label>Fixed (EGP)</label><input id="fe-fixed" type="number" step="0.01" value="0"></div><div class="field"><label>Percentage (%)</label><input id="fe-pct" type="number" step="0.01" value="0"></div>
      <div class="field"><label>Minimum fee</label><input id="fe-min" type="number" step="0.01" value="0"></div><div class="field"><label>Tier threshold</label><input id="fe-thr" type="number" step="0.01" value="200"></div>
      <div class="field"><label>Low tier fee</label><input id="fe-low" type="number" step="0.01" value="2"></div><div class="field"><label>High tier fee</label><input id="fe-high" type="number" step="0.01" value="4"></div></div>
      <button>Save fee rule</button></form>
    <form class="card" id="promo"><h2>Zero-fee promotion</h2>
      <div class="field"><label>Biller</label><select id="pr-b">${billers.map((b) => `<option value="${esc(b.code)}">${esc(b.name)}</option>`).join("")}</select></div>
      <div class="field"><label>Name</label><input id="pr-n" required></div>
      <div class="field"><label>Starts</label><input id="pr-s" type="datetime-local" required></div>
      <div class="field"><label>Ends</label><input id="pr-e" type="datetime-local" required></div>
      <button>Create promotion</button></form></div>`;
  const run = async (fn, okMsg, refresh = true) => { try { await fn(); toast(okMsg); if (refresh) render(); } catch (e) { toast(e.message); } };
  el.querySelectorAll("[data-svc]").forEach((b) => b.onclick = () => run(() => api(`/admin/services/${b.dataset.svc}`, { method: "PATCH", admin: true, body: { active: b.dataset.on === "1" } }), "Service updated"));
  el.querySelectorAll("[data-bact]").forEach((b) => b.onclick = () => run(() => api(`/admin/billers/${b.dataset.bact}?active=${b.dataset.on === "1"}`, { method: "PATCH", admin: true }), "Biller updated"));
  el.querySelectorAll("[data-rename]").forEach((b) => b.onclick = () => { const n = prompt("New biller name", b.dataset.name); if (n && n.trim()) run(() => api(`/admin/billers/${b.dataset.rename}?name=${encodeURIComponent(n.trim())}`, { method: "PATCH", admin: true }), "Biller renamed"); });
  el.querySelectorAll("[data-addsvc]").forEach((f) => f.onsubmit = (ev) => {
    ev.preventDefault();
    const v = Object.fromEntries(new FormData(f));
    let fields; try { fields = JSON.parse(v.required_fields || "{}"); } catch { return toast("Required fields must be valid JSON"); }
    run(() => api(`/admin/billers/${f.dataset.addsvc}/services`, { method: "POST", admin: true, body: { code: v.code.trim(), name: v.name.trim(), category: v.category.trim(), required_fields: fields, min_amount: v.min_amount, max_amount: v.max_amount } }), "Service created");
  });
  $("#newbiller").onsubmit = (ev) => { ev.preventDefault(); run(() => api("/admin/billers", { method: "POST", admin: true, body: { code: $("#nb-code").value.trim(), name: $("#nb-name").value.trim(), protocol: $("#nb-proto").value, adapter_key: $("#nb-adapter").value } }), "Biller created"); };
  $("#fee").onsubmit = (ev) => { ev.preventDefault(); run(() => api("/admin/fee-rules", { method: "POST", admin: true, body: { service_code: $("#fe-svc").value, fee_type: $("#fe-type").value, fixed_amount: $("#fe-fixed").value, percentage: $("#fe-pct").value, minimum_fee: $("#fe-min").value, threshold: $("#fe-thr").value, low_tier_fee: $("#fe-low").value, high_tier_fee: $("#fe-high").value } }), "Fee rule saved"); };
  $("#promo").onsubmit = (ev) => { ev.preventDefault(); run(() => api("/admin/promotions", { method: "POST", admin: true, body: { biller_code: $("#pr-b").value, name: $("#pr-n").value, starts_at: new Date($("#pr-s").value).toISOString(), ends_at: new Date($("#pr-e").value).toISOString() } }), "Promotion created", false); };
}

async function adminAccounts(el) {
  el.innerHTML = `<form class="card" id="find" style="max-width:560px"><h2>Find an account</h2>
    <div class="field"><label for="fa-q">Phone number or account ID</label><input id="fa-q" required placeholder="+201001234567"></div><button>Search</button></form><div id="acct" style="margin-top:16px"></div>`;
  const show = async (acc) => {
    const [wallet, tx] = await Promise.all([api(`/wallets/${acc.id}`), api(`/accounts/${acc.id}/transactions?page=1&page_size=5`)]);
    $("#acct").innerHTML = `<div class="card stack"><div class="row between"><div><h2 style="margin:0">${esc(acc.full_name)}</h2><span class="hint mono">${esc(acc.id)}</span></div><div>${badge(acc.account_type)} ${badge(acc.verification_level)} ${badge(acc.status)}</div></div>
      <dl class="summary"><dt>Phone</dt><dd>${esc(acc.phone_number)}</dd><dt>Email</dt><dd>${esc(acc.email || "—")}</dd><dt>Available</dt><dd>${egp(wallet.available_balance)}</dd><dt>On hold</dt><dd>${egp(wallet.held_balance)}</dd></dl>
      <div class="field"><label for="ac-reason">Reason (kept in the audit log)</label><input id="ac-reason" placeholder="Optional"></div>
      <div class="row"><button class="secondary" data-act="verify">Upgrade to VERIFIED</button>${acc.status === "BLOCKED" ? `<button data-act="unblock">Unblock</button>` : `<button class="danger" data-act="block">Block</button>`}</div>
      <h3>Recent payments</h3>${tx.items.length ? tableOf(["Date", "Reference", "Total", "Status"], tx.items.map((p) => [fmtDate(p.created_at), `<span class="mono">${esc(p.payment_reference)}</span>`, egp(p.total), badge(p.status)])) : `<div class="empty">None</div>`}</div>`;
    app.querySelectorAll("[data-act]").forEach((b) => b.onclick = async () => {
      const reason = $("#ac-reason").value.trim();
      const q = reason ? `?reason=${encodeURIComponent(reason)}` : "";
      const path = { verify: `/accounts/${acc.id}/verification`, block: `/support/accounts/${acc.id}/block`, unblock: `/support/accounts/${acc.id}/unblock` }[b.dataset.act];
      try { await api(path + q, { method: b.dataset.act === "verify" ? "PATCH" : "POST", admin: true }); toast("Done"); await show(await api(`/accounts/${acc.id}`)); } catch (e) { toast(e.message); }
    });
  };
  $("#find").onsubmit = async (ev) => {
    ev.preventDefault();
    const q = $("#fa-q").value.trim();
    try { await show(await api(q.startsWith("+") || /^\d{7,}$/.test(q) ? `/accounts/lookup/by-phone?phone_number=${encodeURIComponent(q)}` : `/accounts/${encodeURIComponent(q)}`)); }
    catch (e) { $("#acct").innerHTML = `<div class="alert">${esc(e.message)}</div>`; }
  };
}

async function adminSystem(el) {
  const get = async (p) => { try { const r = await fetch(p); return { ok: r.ok, body: await r.json() }; } catch { return { ok: false, body: { status: "unreachable" } }; } };
  const [spec, health, ready] = await Promise.all([get("/openapi.json"), get("/health"), get("/ready")]);
  const root = { ok: spec.ok, body: spec.ok ? { title: spec.body.info.title, version: spec.body.info.version, operations: Object.values(spec.body.paths).reduce((n, v) => n + Object.keys(v).length, 0) } : spec.body };
  el.innerHTML = `<div class="grid cols3">
    ${[["API", root], ["Health", health], ["Database", ready]].map(([n, r]) => `<div class="card"><div class="label">${n}</div><div style="margin-top:6px"><span class="badge ${r.ok ? "ok" : "bad"}">${r.ok ? "OK" : "DOWN"}</span></div><div class="hint mono" style="margin-top:6px">${esc(JSON.stringify(r.body))}</div></div>`).join("")}</div>
  <div class="row" style="margin:16px 0"><a class="btn" href="/docs" target="_blank" rel="noopener">Open Swagger UI</a><a class="btn secondary" style="color:var(--text);border:1px solid var(--line);background:transparent" href="/openapi.json" target="_blank" rel="noopener">openapi.json</a></div>
  <div class="grid cols2">
    <form class="card" id="inq"><h2>Look up an inquiry</h2><div class="field"><label>Inquiry ID</label><input id="iq-id" required></div><button>Fetch</button><pre class="mono" id="iq-out" style="white-space:pre-wrap"></pre></form>
    <form class="card" id="cb"><h2>TopUpNet callback simulator</h2><p class="hint">Delivers the biller's asynchronous result for a pending top-up (<code>POST /billers/topupnet/callback</code>).</p>
      <div class="field"><label>Callback secret (X-Callback-Secret)</label><input id="cb-secret" required value="local-topupnet-callback-secret"></div>
      <div class="field"><label>Payment reference</label><input id="cb-ref" required placeholder="PL-…"></div>
      <div class="field"><label>Callback ID (unique)</label><input id="cb-id" required></div>
      <div class="field"><label>Result</label><select id="cb-st"><option>SUCCESS</option><option>FAILED</option></select></div>
      <div class="field"><label>Reason (optional)</label><input id="cb-why"></div>
      <button>Send callback</button><pre class="mono" id="cb-out" style="white-space:pre-wrap"></pre></form></div>`;
  $("#cb-id").value = "cb-" + crypto.randomUUID().slice(0, 8);
  $("#inq").onsubmit = async (ev) => { ev.preventDefault(); try { $("#iq-out").textContent = JSON.stringify(await api(`/inquiries/${encodeURIComponent($("#iq-id").value.trim())}`), null, 2); } catch (e) { $("#iq-out").textContent = e.message; } };
  $("#cb").onsubmit = async (ev) => {
    ev.preventDefault();
    try { $("#cb-out").textContent = JSON.stringify(await api("/billers/topupnet/callback", { method: "POST", headers: { "X-Callback-Secret": $("#cb-secret").value.trim() }, body: { callback_id: $("#cb-id").value.trim(), payment_ref: $("#cb-ref").value.trim(), status: $("#cb-st").value, reason: $("#cb-why").value.trim() || null } }), null, 2); }
    catch (e) { $("#cb-out").textContent = e.message; }
  };
}

async function adminLimits(el) {
  const rows = await api("/admin/limits", { admin: true });
  el.innerHTML = `<div class="card"><h2>Runtime limits</h2><p class="sub">Changes apply to new payments immediately.</p>${tableOf(["Setting", "Description", "Value", ""],
    rows.map((r) => [`<span class="mono">${esc(r.key)}</span>`, esc(r.description), `<input data-k="${esc(r.key)}" value="${esc(r.value)}" style="width:110px">`, `<button class="secondary small" data-save="${esc(r.key)}">Save</button>`]))}</div>`;
  el.querySelectorAll("[data-save]").forEach((b) => b.onclick = async () => {
    const v = el.querySelector(`input[data-k="${b.dataset.save}"]`).value.trim();
    try { await api(`/admin/limits/${b.dataset.save}`, { method: "PUT", admin: true, body: { value: v } }); toast("Saved"); } catch (e) { toast(e.message); }
  });
}

async function supportActorId() {
  if (session.supportAccountId) return session.supportAccountId;
  const acc = await api(`/accounts/lookup/by-phone?phone_number=${encodeURIComponent("+200000000002")}`);
  return (session.supportAccountId = acc.id);
}

async function adminRefunds(el) {
  const rows = await api("/admin/refunds", { admin: true });
  el.innerHTML = `<div class="card"><h2>Refund requests</h2>${rows.length ? tableOf(["Requested", "Payment", "Amount", "Reason", "Status", ""],
    rows.map((r) => [fmtDate(r.created_at), `<span class="mono">${esc(r.payment_reference)}</span>`, egp(r.amount), esc(r.reason), badge(r.status), r.status === "PENDING" ? `<button class="small" data-ok="${esc(r.id)}">Approve</button> <button class="secondary small" data-no="${esc(r.id)}">Reject</button>` : ""])) : `<div class="empty">No refund requests</div>`}</div>`;
  const decide = async (id, verb, body) => {
    try { const by = await supportActorId(); await api(`/support/refunds/${id}/${verb}`, { method: "POST", admin: true, body: { decided_by: by, ...body } }); toast(`Refund ${verb}d`); render(); } catch (e) { toast(e.message); }
  };
  el.querySelectorAll("[data-ok]").forEach((b) => b.onclick = () => decide(b.dataset.ok, "approve", {}));
  el.querySelectorAll("[data-no]").forEach((b) => b.onclick = () => { const reason = prompt("Reason for rejecting?", "Not eligible"); if (reason) decide(b.dataset.no, "reject", { reason }); });
}

async function adminRecon(el) {
  const [billers, reports] = await Promise.all([api("/billers"), api("/admin/reconciliation/reports", { admin: true })]);
  el.innerHTML = `<form class="card" id="up"><h2>Upload settlement file</h2><p class="sub">CSV with columns <code>payment_reference, amount, status</code> (optional <code>external_reference</code>).</p>
    <div class="grid cols2"><div class="field"><label>Biller</label><select id="up-b">${billers.map((b) => `<option value="${esc(b.code)}">${esc(b.name)}</option>`).join("")}</select></div>
    <div class="field"><label>CSV file</label><input id="up-f" type="file" accept=".csv,text/csv" required></div></div><button>Upload & reconcile</button></form>
  <div class="card" style="margin-top:16px"><div class="row between"><h2>Reports</h2><button class="secondary small" id="refresh">Refresh</button></div>${reports.length ? tableOf(["Report", "Total", "Matched", "Discrepancies", "Status", ""],
    reports.map((r) => [`<span class="mono">${esc(r.id.slice(0, 8))}</span>`, r.total_records, r.matched_records, r.discrepancy_count, badge(r.status), `<button class="secondary small" data-rep="${esc(r.id)}">View</button>`])) : `<div class="empty">No reports yet — upload a file; the worker generates one shortly.</div>`}</div>`;
  $("#refresh").onclick = render;
  $("#up").onsubmit = async (ev) => {
    ev.preventDefault();
    const fd = new FormData(); fd.append("file", $("#up-f").files[0]);
    const btn = ev.submitter; busy(btn, true, "Uploading…");
    try { const r = await api(`/admin/reconciliation/upload?biller_code=${encodeURIComponent($("#up-b").value)}`, { method: "POST", admin: true, form: fd }); toast(`Queued ${r.records} records`); render(); }
    catch (e) { toast(e.message); busy(btn, false); }
  };
  el.querySelectorAll("[data-rep]").forEach((b) => b.onclick = async () => {
    try {
      const r = await api(`/admin/reconciliation/reports/${b.dataset.rep}`, { admin: true });
      modal(`<h2>Report ${esc(r.id.slice(0, 8))}</h2><p class="sub">${r.matched_records}/${r.total_records} matched · ${r.discrepancy_count} discrepancies</p>${r.items.length ? tableOf(["Payment", "Local", "Biller", "Issue"], r.items.map((i) => [`<span class="mono">${esc(i.payment_reference)}</span>`, esc(i.local_status || "—"), esc(i.biller_status), esc(i.discrepancy_type)])) : `<div class="empty">No discrepancies</div>`}`);
    } catch (e) { toast(e.message); }
  });
}

async function adminAudit(el) {
  const rows = await api("/admin/audit-logs?limit=100", { admin: true });
  el.innerHTML = `<div class="card"><h2>Audit log</h2>${rows.length ? tableOf(["When", "Role", "Action", "Entity", "Reason"], rows.map((r) => [fmtDate(r.created_at), esc(r.actor_role || "—"), esc(r.action), esc(r.entity_type), esc(r.reason || "")])) : `<div class="empty">No entries</div>`}</div>`;
}

/* ---------------------------- boot ---------------------------- */
(async () => { await loadAccount(); render(); })();
