// Group 11 – browser subscriber.
// The page opens one WebSocket to the gateway. Through it, the browser becomes a
// subscriber at the broker and tells the broker which topic patterns it wants.

const $ = (s) => document.querySelector(s);
const state = {
  clientId: loadClientId(),
  ws: null,
  patterns: new Set(),
  fixed: new Set(),
  stocks: [],
  rows: {},          // symbol -> {tr, history:[]}
  received: 0,
  alerts: 0,
  feedRunning: true,
};

function loadClientId() {
  let id = null;
  try { id = localStorage.getItem("g11-client"); } catch (e) {}
  if (!id) {
    id = "u" + Math.random().toString(36).slice(2, 10);
    try { localStorage.setItem("g11-client", id); } catch (e) {}
  }
  return id;
}

async function api(path, options = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
  if (res.status === 204) return null;
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = body.error || { message: res.statusText };
    const details = err.details && Object.keys(err.details).length
      ? " (" + Object.entries(err.details).map(([k, v]) => `${k}: ${v}`).join(", ") + ")" : "";
    throw new Error(err.message + details);
  }
  return body;
}

function toast(text, isError = false) {
  const el = document.createElement("div");
  el.className = "toast" + (isError ? " err" : "");
  el.textContent = text;
  $("#toasts").appendChild(el);
  setTimeout(() => el.remove(), 4000);
}

const fmt = (n) => Number(n).toFixed(2);
const time = (iso) => new Date(iso).toLocaleTimeString();

// ------------------------------------------------------------------ WebSocket
function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws?client_id=${state.clientId}`);
  state.ws = ws;

  ws.onopen = () => {
    // re-subscribe after a reconnect
    state.patterns.forEach((p) => send({ action: "subscribe", pattern: p }));
  };
  ws.onmessage = (ev) => handleFrame(JSON.parse(ev.data));
  ws.onclose = () => {
    setConn(false);
    setTimeout(connect, 2000);
  };
  setInterval(() => send({ action: "ping" }), 25000);
}

function send(frame) {
  if (state.ws && state.ws.readyState === WebSocket.OPEN) state.ws.send(JSON.stringify(frame));
}

function setConn(on, subId) {
  const pill = $("#connPill");
  pill.className = "pill" + (on ? "" : " off");
  pill.textContent = on ? `subscriber ${state.clientId} · sub ${subId}` : "disconnected – retrying…";
}

function handleFrame(f) {
  switch (f.type) {
    case "welcome":
      setConn(true, f.subscription_id);
      f.patterns.forEach((p) => state.fixed.add(p));
      $("#alertTopic").textContent = `alerts.${state.clientId}`;
      renderPatterns(f.patterns);
      break;
    case "subscribed":
    case "unsubscribed":
      renderPatterns(f.patterns);
      break;
    case "message":
      onMessage(f.message);
      break;
    case "error":
      toast(f.detail, true);
      break;
  }
}

function onMessage(m) {
  state.received++;
  $("#msgCount").textContent = `${state.received} messages`;
  logMessage(m);
  if (m.topic.startsWith("stocks.")) updateRow(m);
  else if (m.topic.startsWith("alerts.")) onAlert(m);
  else if (m.topic.startsWith("signals.") && window.onSignal) window.onSignal(m);
  else if (m.topic === "market.status") {
    toast(`Market feed is now ${m.payload.status}`);
    setFeed(m.payload.status === "open");
  }
}

function logMessage(m) {
  const li = document.createElement("li");
  const p = m.payload;
  const what = p.symbol ? `${p.symbol} ${fmt(p.price)}${p.source === "manual" ? " (manual)" : ""}` : JSON.stringify(p);
  li.innerHTML = `<span class="t">${time(m.published_at)}</span><span class="tp">${m.topic}</span><span>#${m.seq} ${what} · from ${m.publisher}</span>`;
  const log = $("#messageLog");
  log.prepend(li);
  while (log.children.length > 80) log.lastChild.remove();
}

// ------------------------------------------------------------------- board
function ensureRow(stock, snapshot) {
  if (state.rows[stock.symbol]) return state.rows[stock.symbol];
  const tr = document.createElement("tr");
  tr.innerHTML = `<td class="sym">${stock.symbol}</td><td>${stock.name}</td><td class="topic">${stock.topic}</td>
    <td class="price">–</td><td class="r chg">–</td><td><canvas class="spark" width="110" height="28"></canvas></td><td class="upd hint">snapshot</td>`;
  if (snapshot) tr.classList.add("snapshot");
  $("#boardBody").appendChild(tr);
  state.rows[stock.symbol] = { tr, history: [], topic: stock.topic };
  $("#boardHint").textContent = "Rows flash green or red when a new message arrives.";
  return state.rows[stock.symbol];
}

function updateRow(m) {
  const q = m.payload;
  const stock = state.stocks.find((s) => s.symbol === q.symbol) || { symbol: q.symbol, name: q.name, topic: m.topic };
  const row = ensureRow(stock);
  row.tr.classList.remove("snapshot", "flash-up", "flash-down");
  void row.tr.offsetWidth; // restart animation
  row.tr.classList.add(q.price >= q.previous ? "flash-up" : "flash-down");
  row.tr.querySelector(".price").innerHTML = fmt(q.price) + (q.source === "manual" ? '<span class="src">manual</span>' : "");
  const chg = row.tr.querySelector(".chg");
  chg.textContent = `${q.change >= 0 ? "+" : ""}${fmt(q.change)} (${q.change_pct >= 0 ? "+" : ""}${fmt(q.change_pct)}%)`;
  chg.className = "r chg " + (q.change >= 0 ? "up" : "down");
  row.tr.querySelector(".upd").textContent = time(q.quoted_at);
  row.history.push(q.price);
  if (row.history.length > 40) row.history.shift();
  drawSpark(row);
}

function drawSpark(row) {
  const c = row.tr.querySelector("canvas");
  const ctx = c.getContext("2d");
  const h = row.history;
  ctx.clearRect(0, 0, c.width, c.height);
  if (h.length < 2) return;
  const min = Math.min(...h), max = Math.max(...h), span = max - min || 1;
  ctx.beginPath();
  h.forEach((v, i) => {
    const x = (i / (h.length - 1)) * (c.width - 2) + 1;
    const y = c.height - 2 - ((v - min) / span) * (c.height - 4);
    i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
  });
  ctx.strokeStyle = h[h.length - 1] >= h[0] ? "#0f9d58" : "#d93025";
  ctx.lineWidth = 1.6;
  ctx.stroke();
}

function pruneRows() {
  // remove rows whose topic is no longer covered by any active pattern
  Object.entries(state.rows).forEach(([sym, row]) => {
    const covered = [...state.patterns].some((p) => topicMatches(p, row.topic));
    if (!covered) { row.tr.remove(); delete state.rows[sym]; }
  });
}

function topicMatches(pattern, topic) {
  const p = pattern.split("."), t = topic.split(".");
  for (let i = 0; i < p.length; i++) {
    if (p[i] === "#") return true;
    if (i >= t.length) return false;
    if (p[i] !== "*" && p[i] !== t[i]) return false;
  }
  return p.length === t.length;
}

// ------------------------------------------------------------ subscriptions
async function subscribe(pattern) {
  pattern = pattern.trim();
  if (!pattern) return;
  try {
    const res = await api(`/api/broker/match?pattern=${encodeURIComponent(pattern)}`);
    state.patterns.add(pattern);
    send({ action: "subscribe", pattern });
    // show a snapshot row for every matching stock until its first live message
    const fresh = await api("/api/stocks");
    fresh.filter((s) => res.topics.includes(s.topic)).forEach((s) => {
      const row = ensureRow(s, true);
      if (row.tr.classList.contains("snapshot")) row.tr.querySelector(".price").textContent = fmt(s.price);
    });
  } catch (e) {
    toast(e.message, true);
  }
}

function unsubscribe(pattern) {
  state.patterns.delete(pattern);
  send({ action: "unsubscribe", pattern });
  pruneRows();
}

function renderPatterns(patterns) {
  const ul = $("#activePatterns");
  ul.innerHTML = "";
  patterns.forEach((p) => {
    const li = document.createElement("li");
    li.textContent = p;
    if (state.fixed.has(p)) {
      li.innerHTML += '<span class="fixed">automatic</span>';
    } else {
      const x = document.createElement("button");
      x.className = "x"; x.textContent = "×"; x.title = "Unsubscribe";
      x.onclick = () => unsubscribe(p);
      li.appendChild(x);
    }
    ul.appendChild(li);
  });
  document.querySelectorAll(".chip").forEach((c) => c.classList.toggle("on", patterns.includes(c.dataset.pattern)));
}

function buildToggles(topics) {
  const sectors = $("#sectorToggles");
  [{ label: "All stocks", pattern: "stocks.#" }, ...topics.sectors.map((s) => ({ label: s, pattern: `stocks.${s}.*` }))]
    .forEach(({ label, pattern }) => sectors.appendChild(chip(label, pattern)));
  const symbols = $("#symbolToggles");
  state.stocks.forEach((s) => symbols.appendChild(chip(s.symbol, `stocks.*.${s.symbol}`)));
}

function chip(label, pattern) {
  const b = document.createElement("button");
  b.className = "chip"; b.textContent = label; b.dataset.pattern = pattern; b.title = pattern;
  b.onclick = () => (state.patterns.has(pattern) ? unsubscribe(pattern) : subscribe(pattern));
  return b;
}

// ------------------------------------------------------------------- alerts
function onAlert(m) {
  state.alerts++;
  const badge = $("#alertBadge");
  badge.textContent = state.alerts; badge.classList.remove("hidden");
  toast("🔔 " + m.payload.text);
  const li = document.createElement("li");
  li.innerHTML = `<span class="t">${time(m.published_at)}</span><span>${m.payload.text} · topic ${m.topic}</span>`;
  $("#alertLog").prepend(li);
  loadRules();
}

async function loadRules() {
  const rules = await api(`/api/alerts?client_id=${state.clientId}`);
  const ul = $("#ruleList");
  ul.innerHTML = rules.length ? "" : '<li class="hint">No rules yet.</li>';
  rules.forEach((r) => {
    const li = document.createElement("li");
    li.textContent = `${r.symbol} ${r.direction} ${fmt(r.threshold)}${r.triggered ? "  ✓ triggered" : ""}`;
    const x = document.createElement("button");
    x.className = "x"; x.textContent = "×";
    x.onclick = async () => { await api(`/api/alerts/${r.id}`, { method: "DELETE" }); loadRules(); };
    li.appendChild(x);
    ul.appendChild(li);
  });
}

$("#alertForm").onsubmit = async (e) => {
  e.preventDefault();
  const err = $("#alertError");
  err.classList.add("hidden");
  try {
    await api("/api/alerts", {
      method: "POST",
      body: JSON.stringify({
        client_id: state.clientId,
        symbol: $("#alertSymbol").value,
        direction: $("#alertDirection").value,
        threshold: parseFloat($("#alertThreshold").value),
      }),
    });
    toast("Alert added");
    loadRules();
  } catch (ex) {
    err.textContent = ex.message; err.classList.remove("hidden");
  }
};

$("#alertSymbol").onchange = () => prefill("#alertSymbol", "#alertThreshold", 1.005);

// ---------------------------------------------------------------- publisher
$("#publishForm").onsubmit = async (e) => {
  e.preventDefault();
  const out = $("#publishResult");
  try {
    const m = await api("/api/publish", {
      method: "POST",
      body: JSON.stringify({ symbol: $("#pubSymbol").value, price: parseFloat($("#pubPrice").value) }),
    });
    out.className = "result";
    out.textContent = `Published message #${m.seq} to ${m.topic}\n` + JSON.stringify(m.payload, null, 2);
  } catch (ex) {
    out.className = "result err";
    out.textContent = "Not published: " + ex.message;
  }
};
$("#pubSymbol").onchange = () => prefill("#pubSymbol", "#pubPrice", 1.0);

async function prefill(selectSel, inputSel, factor) {
  const stocks = await api("/api/stocks");
  const s = stocks.find((x) => x.symbol === $(selectSel).value);
  if (s) $(inputSel).value = (s.price * factor).toFixed(2);
}

function setFeed(running) {
  state.feedRunning = running;
  $("#feedToggle").textContent = running ? "Pause feed" : "Resume feed";
  const pill = $("#feedPill");
  pill.textContent = running ? "market feed: live" : "market feed: paused";
  pill.className = "pill" + (running ? "" : " warn");
}

async function refreshFeed() {
  const f = await api("/api/feed");
  setFeed(f.running);
  $("#feedInfo").innerHTML = `<dt>Status</dt><dd>${f.running ? "publishing" : "paused"}</dd><dt>Interval</dt><dd>${f.interval}s</dd><dt>Ticks</dt><dd>${f.ticks}</dd>`;
}

$("#feedToggle").onclick = async () => {
  await api("/api/feed", { method: "POST", body: JSON.stringify({ running: !state.feedRunning }) });
  refreshFeed();
};
$("#feedApply").onclick = async () => {
  try {
    await api("/api/feed", { method: "POST", body: JSON.stringify({ interval: parseFloat($("#feedInterval").value) }) });
    toast("Interval updated");
  } catch (ex) { toast(ex.message, true); }
  refreshFeed();
};

// ------------------------------------------------------------------ monitor
async function refreshMonitor() {
  const s = await api("/api/broker/stats");
  $("#cPublished").textContent = s.published;
  $("#cDelivered").textContent = s.delivered;
  $("#cDropped").textContent = s.dropped;
  $("#cUnrouted").textContent = s.unrouted;
  $("#subsBody").innerHTML = s.subscriptions.map((x) =>
    `<tr><td>${x.name}${x.name === "browser-" + state.clientId ? " <b>(you)</b>" : ""}</td><td><span class="kind ${x.kind}">${x.kind}</span></td>
     <td class="mono">${x.patterns.join("<br>")}</td><td class="r">${x.delivered}</td><td class="r">${x.dropped}</td><td class="r">${x.queued}</td></tr>`).join("");
  $("#topicsBody").innerHTML = s.topics.map((t) => `<tr><td class="mono">${t.topic}</td><td class="r">${t.messages}</td></tr>`).join("");
  $("#recentBody").innerHTML = s.recent.slice(0, 15).map((m) =>
    `<tr><td>#${m.seq}</td><td class="mono">${m.topic}</td><td>${m.publisher}</td><td class="r">${m.receivers}</td>
     <td class="mono">${m.payload.symbol ? m.payload.symbol + " " + fmt(m.payload.price) : (m.payload.text || m.payload.status || "")}</td></tr>`).join("");
}

// --------------------------------------------------------------------- tabs
document.querySelectorAll(".tab").forEach((t) => (t.onclick = () => {
  document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x === t));
  document.querySelectorAll(".panel").forEach((p) => p.classList.toggle("active", p.id === "tab-" + t.dataset.tab));
  if (t.dataset.tab === "alerts") { state.alerts = 0; $("#alertBadge").classList.add("hidden"); }
}));

$("#patternForm").onsubmit = (e) => {
  e.preventDefault();
  subscribe($("#patternInput").value);
  $("#patternInput").value = "";
};

// --------------------------------------------------------------------- init
(async function init() {
  state.stocks = await api("/api/stocks");
  const topics = await api("/api/topics");
  buildToggles(topics);
  const options = state.stocks.map((s) => `<option value="${s.symbol}">${s.symbol} – ${s.name}</option>`).join("");
  $("#alertSymbol").innerHTML = options;
  $("#pubSymbol").innerHTML = options;
  prefill("#alertSymbol", "#alertThreshold", 1.005);
  prefill("#pubSymbol", "#pubPrice", 1.0);
  connect();
  loadRules();
  refreshFeed();
  refreshMonitor();
  setInterval(refreshMonitor, 2000);
  setInterval(refreshFeed, 5000);
})();
