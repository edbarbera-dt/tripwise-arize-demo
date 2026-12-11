// Travelwise page: a split-flap board of specialist agents above a conversation.

const AGENTS = [
  { id: "weather_agent", name: "Weather", flap: "WEATHER", task: "Forecast per day", source: "Open-Meteo" },
  { id: "transport_agent", name: "Transport", flap: "TRANSPORT", task: "Getting there and around", source: "Web search" },
  { id: "travel_advisor", name: "Advisor", flap: "ADVISOR", task: "Things to do for your interests", source: "City guide RAG, web search" },
  { id: "bookings_agent", name: "Bookings", flap: "BOOKINGS", task: "Flights and hotels with prices", source: "SerpAPI, web search fallback" },
];
const NAME_W = 9, TIME_W = 5, STATUS_W = 8;
const STATUS_TONE = { STANDBY: "dim", RUNNING: "white", DONE: "green", "NOT USED": "dim", ERROR: "red" };

const EXAMPLES = [
  "4 days in Barcelona in May, love food and outdoors, mid budget",
  "3 days in Lisbon next week, into food and wellness, mid budget",
  "4 days in Tokyo starting Monday, culture and food, luxury budget",
  "Travelling to London with two kids aged 6 and 9 for 3 days, need mostly indoor activities",
];

const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");
const $ = (sel) => document.querySelector(sel);
const STORE = "travelwise:v1";

// ---------- Split-flap cells ----------
const FLAP_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789";

function setFlaps(el, text, { width = Number(el.dataset.width) || text.length, tone = "amber", animate = true } = {}) {
  const chars = text.toUpperCase().padEnd(width, " ").slice(0, width).split("");
  while (el.children.length < width) {
    const cell = document.createElement("span");
    cell.className = "cell";
    cell.setAttribute("aria-hidden", "true");
    cell.append(document.createElement("span"));
    el.append(cell);
  }
  el.className = `flaps tone-${tone}`;
  el.setAttribute("aria-label", text.trim() || "blank");
  el.setAttribute("role", "img");
  [...el.children].forEach((cell, i) => {
    const face = cell.firstChild;
    const target = chars[i] === " " ? " " : chars[i];
    if ((cell._target ?? face.textContent) === target) return;
    cell._target = target;
    clearTimeout(cell._t);
    if (!animate || reduceMotion.matches || !face.textContent) {
      face.textContent = target;
      return;
    }
    // Step through the drum in order for the last few flaps before the target,
    // staggered left to right.
    const at = FLAP_CHARS.indexOf(target);
    const steps = at < 0 ? [] : [3, 2, 1].map((k) => FLAP_CHARS[(at - k + FLAP_CHARS.length) % FLAP_CHARS.length]);
    const tick = () => {
      cell.classList.remove("flip");
      void cell.offsetWidth;
      cell.classList.add("flip");
      if (steps.length) {
        face.textContent = steps.shift();
        cell._t = setTimeout(tick, 70);
      } else {
        face.textContent = target;
      }
    };
    cell._t = setTimeout(tick, i * 28);
  });
}

// ---------- Fault injection ----------
const FAULT_KEY = "travelwise.faults";
const OLD_FAULT_KEY = "travel-planner.faults"; // before the Travelwise rename; read once, then dropped
const FAULT_LABELS = {
  tool_errors: ["Tool errors", "APIs and the city guide fail (503, timeout, 429)."],
  bad_data: ["Bad tool data", "Wrong-city weather and guide entries, fake prices."],
  hallucination: ["Hallucinating planner", "Planner invents details or skips specialists."],
  latency: ["Latency", "Model and API calls slowed by seconds."],
  llm_errors: ["LLM errors", "One model call fails (429, timeout, 500)."],
};
let faults = null; // { enabled: [...], rate } once /api/meta has loaded

function loadFaults(defaults) {
  try {
    const saved = JSON.parse(localStorage.getItem(FAULT_KEY) ?? localStorage.getItem(OLD_FAULT_KEY));
    localStorage.removeItem(OLD_FAULT_KEY);
    if (saved && Array.isArray(saved.enabled)) return saved;
  } catch {}
  return defaults;
}

function saveFaults() {
  localStorage.setItem(FAULT_KEY, JSON.stringify(faults));
  renderFaultState();
}

function renderFaultState() {
  const on = faults.enabled.length > 0 && faults.rate > 0;
  $("#faults").classList.toggle("is-on", on);
  $("#fault-badge").hidden = !on;
  $("#fault-badge").textContent = on ? `Faults ${Math.round(faults.rate * 100)}%` : "";
  $("#fault-rate-out").textContent = `${Math.round(faults.rate * 100)}%`;
}

function renderFaults(types) {
  $("#fault-list").replaceChildren(...types.map((type) => {
    const [name, desc] = FAULT_LABELS[type] || [type, ""];
    const label = document.createElement("label");
    label.className = "fault";
    const input = Object.assign(document.createElement("input"), {
      type: "checkbox", role: "switch", checked: faults.enabled.includes(type),
    });
    input.addEventListener("change", () => {
      faults.enabled = types.filter((t) => t === type ? input.checked : faults.enabled.includes(t));
      saveFaults();
    });
    label.append(input,
      Object.assign(document.createElement("span"), { className: "fault-name", textContent: name }),
      Object.assign(document.createElement("span"), { className: "fault-desc", textContent: desc }));
    return label;
  }));
  const rate = $("#fault-rate");
  rate.value = faults.rate;
  rate.addEventListener("input", () => { faults.rate = Number(rate.value); saveFaults(); });
  $("#faults").hidden = false;
  renderFaultState();
}

// ---------- State ----------
let state = load() || fresh();
let running = false;
let turnTimer = null;

function fresh() {
  return { threadId: crypto.randomUUID(), messages: [], board: null };
}
function load() {
  try { return JSON.parse(sessionStorage.getItem(STORE)); } catch { return null; }
}
function save() {
  sessionStorage.setItem(STORE, JSON.stringify(state));
}

// Per-turn specialist tracking: calls can overlap, and one specialist can be called twice.
function newTurn() {
  return Object.fromEntries(AGENTS.map((a) => [a.id, { status: "STANDBY", starts: [], total: 0, calls: 0, request: "" }]));
}

// ---------- Board ----------
const rows = {};
function buildBoard() {
  const body = $("#board-rows");
  for (const a of AGENTS) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><span class="flaps" data-role="name"></span><span class="calls" data-role="calls"></span></td>
      <td class="task"><span class="task-main" data-role="task"></span><small>${a.source}</small></td>
      <td class="col-time"><span class="flaps" data-role="time"></span></td>
      <td><span class="flaps" data-role="status"></span></td>`;
    body.append(tr);
    rows[a.id] = {
      tr,
      name: tr.querySelector('[data-role="name"]'),
      calls: tr.querySelector('[data-role="calls"]'),
      time: tr.querySelector('[data-role="time"]'),
      status: tr.querySelector('[data-role="status"]'),
      task: tr.querySelector('[data-role="task"]'),
    };
    setFlaps(rows[a.id].name, a.flap, { width: NAME_W, animate: false });
  }
}

function fmtSeconds(ms) {
  if (ms == null) return "-";
  const s = ms / 1000;
  return s >= 100 ? `${Math.round(s)}S` : `${s.toFixed(1)}S`;
}

function elapsed(slot, now = performance.now()) {
  return slot.total + slot.starts.reduce((sum, t) => sum + (now - t), 0);
}

function renderBoard(turn, { animate = true } = {}) {
  for (const a of AGENTS) {
    const slot = turn ? turn[a.id] : { status: "STANDBY", calls: 0 };
    const row = rows[a.id];
    const showTime = turn && (slot.status === "RUNNING" || slot.status === "DONE" || slot.status === "ERROR") && slot.calls;
    setFlaps(row.time, showTime ? fmtSeconds(slot.ms ?? elapsed(slot)).padStart(TIME_W) : "", {
      width: TIME_W, tone: showTime ? "amber" : "dim", animate: false,
    });
    setFlaps(row.status, slot.status, { width: STATUS_W, tone: STATUS_TONE[slot.status], animate });
    row.calls.textContent = slot.calls > 1 ? `×${slot.calls}` : "";
    // The brief the supervisor actually sent, when there is one; otherwise the standing task.
    const task = (turn && slot.request) || a.task;
    if (row.task.textContent !== task) { row.task.textContent = task; row.task.title = task; }
    row.task.classList.toggle("is-brief", Boolean(turn && slot.request));
    row.tr.classList.toggle("is-running", slot.status === "RUNNING");
  }
}

function setOverall(text, tone, animate = true) {
  setFlaps($("#overall"), text, { width: 8, tone, animate });
}

function tickClock() {
  const d = new Date();
  const hhmm = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  setFlaps($("#clock"), hhmm, { width: 5, animate: true });
}

function renderTurnNo(animate = true) {
  const n = state.messages.filter((m) => m.role === "user").length;
  setFlaps($("#turn"), String(n).padStart(2, "0"), { width: 2, animate });
}

const live = (text) => { $("#board-live").textContent = text; };

// ---------- Thread ----------
// On narrow screens the side column is hidden; its content closes the thread instead.
function footEl() {
  const foot = document.createElement("footer");
  foot.className = "thread-foot";
  foot.id = "thread-foot";
  foot.innerHTML = `
    <section><h2 class="side-h">City guides</h2><p></p><p class="side-note">Other cities fall back to web search.</p></section>
    <section><h2 class="side-h">Interests</h2><p></p></section>
    <section><h2 class="side-h">Thread</h2><p><span class="mono"></span> · Traced in Arize AX as this session.</p></section>`;
  const [cities, interests] = foot.querySelectorAll("section > p:first-of-type");
  cities.textContent = meta.cities.join(", ");
  interests.textContent = meta.categories.join(", ");
  foot.querySelector(".mono").textContent = shortId(state.threadId);
  return foot;
}
let meta = { cities: [], categories: [] };

function addToThread(...els) {
  const foot = $("#thread-foot");
  els.forEach((el) => $("#thread").insertBefore(el, foot));
}

function renderThread() {
  const thread = $("#thread");
  thread.replaceChildren(footEl());
  if (!state.messages.length) {
    const empty = $("#empty-tpl").content.cloneNode(true);
    const list = empty.querySelector(".examples");
    EXAMPLES.forEach((text) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "example";
      b.setAttribute("role", "listitem");
      const city = text.match(/Barcelona|Lisbon|Tokyo|London|Paris|New York/)?.[0] ?? "";
      const code = { Barcelona: "BCN", Lisbon: "LIS", Tokyo: "TYO", London: "LON", Paris: "PAR", "New York": "NYC" }[city] || "";
      const flaps = document.createElement("span");
      flaps.className = "flaps";
      b.append(flaps, document.createTextNode(text));
      setFlaps(flaps, code, { width: 3, animate: false });
      flaps.removeAttribute("role");
      flaps.removeAttribute("aria-label");
      b.addEventListener("click", () => submit(text));
      list.append(b);
    });
    addToThread(empty);
    return;
  }
  addToThread(...state.messages.map(messageEl));
}

function messageEl(m) {
  if (m.role === "user") {
    const div = document.createElement("div");
    div.className = "msg-user";
    div.textContent = m.text;
    return div;
  }
  if (m.role === "error") {
    const div = document.createElement("div");
    div.className = "msg-error";
    div.setAttribute("role", "alert");
    const strong = document.createElement("strong");
    strong.textContent = "The planner stopped before finishing this turn.";
    const p = document.createElement("span");
    p.textContent = `${m.text} Send the message again, or start a new trip.`;
    div.append(strong, p);
    return div;
  }
  const art = document.createElement("article");
  art.className = "msg-plan";
  const md = document.createElement("div");
  md.className = "md";
  md.innerHTML = m.html; // rendered server-side with raw HTML disabled
  linkify(md);
  md.querySelectorAll("a[href]").forEach((a) => { a.target = "_blank"; a.rel = "noopener noreferrer"; });
  art.append(md, proofEl(m.agents || []));
  return art;
}

// Bare URLs in the plan become links (markdown-it runs without linkify on the server).
function linkify(root) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode: (n) => (n.parentElement.closest("a, code") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT),
  });
  const nodes = [];
  while (walker.nextNode()) if (/https?:\/\//.test(walker.currentNode.data)) nodes.push(walker.currentNode);
  for (const node of nodes) {
    const frag = document.createDocumentFragment();
    node.data.split(/(https?:\/\/[^\s)<>]+[^\s)<>.,;:!?'"])/).forEach((part, i) => {
      if (i % 2) frag.append(Object.assign(document.createElement("a"), { href: part, textContent: part }));
      else if (part) frag.append(part);
    });
    node.replaceWith(frag);
  }
}

function proofEl(agents) {
  const div = document.createElement("div");
  div.className = "proof";
  div.setAttribute("aria-label", "Specialists used for this plan");
  if (!agents.length) {
    const t = document.createElement("span");
    t.className = "tag tag--none";
    t.textContent = "Answered by the planner, no specialist called";
    div.append(t);
    return div;
  }
  agents.forEach(({ id, ms, calls }) => {
    const a = AGENTS.find((x) => x.id === id);
    const t = document.createElement("span");
    t.className = "tag";
    t.textContent = a ? a.name : id;
    const b = document.createElement("b");
    b.textContent = `${(ms / 1000).toFixed(1)}s${calls > 1 ? ` ×${calls}` : ""}`;
    t.append(b);
    div.append(t);
  });
  return div;
}

function pendingEl() {
  const div = document.createElement("div");
  div.className = "msg-pending";
  div.id = "pending";
  div.innerHTML = `<span class="dots" aria-hidden="true"><i></i><i></i><i></i></span><span>Planning. The board shows which specialists are working.</span>`;
  return div;
}

function scrollDown() {
  const t = $("#thread");
  t.scrollTo({ top: t.scrollHeight, behavior: reduceMotion.matches ? "auto" : "smooth" });
}

// ---------- Turn ----------
async function submit(text) {
  text = text.trim();
  if (!text || running) return;
  running = true;
  const input = $("#prompt");
  input.value = "";
  autosize();
  $("#send").disabled = true;
  $("#send").textContent = "Planning…";

  if (!state.messages.length) $("#thread .empty")?.remove();
  state.messages.push({ role: "user", text });
  save();
  const userEl = messageEl(state.messages.at(-1));
  addToThread(userEl, pendingEl());
  scrollDown();
  renderTurnNo();

  const turn = newTurn();
  turn.userEl = userEl;
  renderBoard(turn);
  setOverall("PLANNING", "white");
  live("Planning started.");
  turnTimer = setInterval(() => renderBoard(turn, { animate: true }), 100);

  let finished = false;
  try {
    const res = await fetch("/api/plan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      // faults: null until /api/meta loads, so the server falls back to its .env default.
      body: JSON.stringify({ message: text, thread_id: state.threadId, ...(faults && { faults }) }),
    });
    if (!res.ok || !res.body) throw new Error(`The server answered ${res.status}.`);
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      let nl;
      while ((nl = buf.indexOf("\n")) >= 0) {
        const line = buf.slice(0, nl).trim();
        buf = buf.slice(nl + 1);
        if (line) finished = handle(JSON.parse(line), turn) || finished;
      }
    }
    if (!finished) throw new Error("The connection closed before a plan arrived.");
  } catch (err) {
    fail(turn, err.message || String(err));
  } finally {
    clearInterval(turnTimer);
    running = false;
    $("#send").disabled = false;
    $("#send").textContent = "Plan";
    input.focus();
  }
}

function handle(ev, turn) {
  const slot = turn[ev.agent];
  const name = AGENTS.find((a) => a.id === ev.agent)?.name ?? ev.agent;
  if (ev.type === "call" && slot) {
    slot.starts.push(performance.now());
    slot.calls += 1;
    slot.status = "RUNNING";
    if (ev.request) slot.request = ev.request.replace(/\s+/g, " ").trim();
    live(`${name} is running.`);
  } else if (ev.type === "done" && slot) {
    const start = slot.starts.shift();
    if (start != null) slot.total += performance.now() - start;
    if (!slot.starts.length) slot.status = "DONE";
    live(`${name} replied.`);
  } else if (ev.type === "answer") {
    finish(turn, ev.html);
    return true;
  } else if (ev.type === "error") {
    fail(turn, ev.message);
    return true;
  }
  return false;
}

function settle(turn, endStatus) {
  for (const a of AGENTS) {
    const slot = turn[a.id];
    if (slot.status === "RUNNING") slot.status = endStatus;
    if (slot.status === "STANDBY") slot.status = "NOT USED";
    slot.ms = elapsed(slot);
    slot.starts = [];
  }
  clearInterval(turnTimer);
  renderBoard(turn);
  state.board = AGENTS.map((a) => ({ id: a.id, status: turn[a.id].status, ms: turn[a.id].ms, calls: turn[a.id].calls, request: turn[a.id].request }));
}

function finish(turn, html) {
  settle(turn, "DONE");
  setOverall("READY", "green");
  const agents = AGENTS.filter((a) => turn[a.id].calls).map((a) => ({ id: a.id, ms: turn[a.id].ms, calls: turn[a.id].calls }));
  state.messages.push({ role: "assistant", html, agents });
  save();
  $("#pending")?.remove();
  addToThread(messageEl(state.messages.at(-1)));
  live(`Plan ready. ${agents.length} specialist${agents.length === 1 ? "" : "s"} used.`);
  // Land on the request so it and the plan title share the view.
  turn.userEl?.scrollIntoView({ block: "start", behavior: reduceMotion.matches ? "auto" : "smooth" });
}

function fail(turn, message) {
  settle(turn, "ERROR");
  setOverall("ERROR", "red");
  state.messages.push({ role: "error", text: message });
  save();
  $("#pending")?.remove();
  addToThread(messageEl(state.messages.at(-1)));
  live("The planner hit an error.");
  scrollDown();
}

function restoreBoard() {
  if (!state.board) { renderBoard(null, { animate: false }); setOverall("STANDBY", "dim", false); return; }
  const turn = newTurn();
  state.board.forEach((b) => Object.assign(turn[b.id], b));
  renderBoard(turn, { animate: false });
  const last = state.messages.at(-1);
  setOverall(last?.role === "error" ? "ERROR" : "READY", last?.role === "error" ? "red" : "green", false);
}

function newTrip() {
  if (running) return;
  state = fresh();
  save();
  renderThread();
  renderTurnNo();
  renderBoard(null);
  setOverall("STANDBY", "dim");
  $("#thread-id").textContent = shortId(state.threadId);
  $("#prompt").focus();
}

const shortId = (id) => `${id.slice(0, 8)} · ${id.slice(-4)}`;

// ---------- Composer ----------
function autosize() {
  const t = $("#prompt");
  t.style.height = "auto";
  t.style.height = `${Math.min(t.scrollHeight, 180)}px`;
}

// ---------- Boot ----------
async function boot() {
  buildBoard();
  restoreBoard();
  renderTurnNo(false);
  tickClock();
  setInterval(tickClock, 15000);
  $("#thread-id").textContent = shortId(state.threadId);

  const narrow = matchMedia("(max-width: 860px)");
  const placeholder = () => {
    $("#prompt").placeholder = narrow.matches ? "Where, when, interests, budget" : "e.g. 4 days in Barcelona in May, love food and outdoors, mid budget";
  };
  placeholder();
  narrow.addEventListener("change", placeholder);

  $("#composer").addEventListener("submit", (e) => { e.preventDefault(); submit($("#prompt").value); });
  $("#prompt").addEventListener("input", autosize);
  $("#prompt").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); submit($("#prompt").value); }
  });
  document.querySelectorAll('[data-action="new-trip"]').forEach((b) => b.addEventListener("click", newTrip));

  try {
    meta = await (await fetch("/api/meta")).json();
    $("#cities").replaceChildren(...meta.cities.map((c) => Object.assign(document.createElement("li"), { textContent: c })));
    $("#interests").replaceChildren(...meta.categories.map((c) => Object.assign(document.createElement("li"), { textContent: c })));
    if (meta.faults) {
      faults = loadFaults(meta.faults.default);
      faults.enabled = faults.enabled.filter((t) => meta.faults.types.includes(t));
      renderFaults(meta.faults.types);
    }
  } catch {
    $("#cities").replaceChildren(Object.assign(document.createElement("li"), { textContent: "Could not load the guide list." }));
    meta = { cities: ["Could not load the guide list."], categories: [] };
  }
  renderThread();
  if (!state.messages.length) $("#prompt").focus();
}

boot();
