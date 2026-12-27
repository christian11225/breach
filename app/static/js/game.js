/* Breach — game frontend logic */
"use strict";

const G = {
  state: null,
  content: null,
  targets: [],
  currentTab: "targets",
  gridEndAt: 0,
  gridTimer: null,
};

const TAB_NAMES = {
  targets: "🎯 Targets", puzzle: "🧩 Puzzle", skills: "Skills",
  gear: "🎒 Gear", shop: "🛒 Shop", help: "❓ Help",
};

// ---------- helpers -------------------------------------------------------------------------

async function api(path, method = "GET", body = null) {
  const opts = { method, headers: {} };
  if (body !== null) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const resp = await fetch(path, opts);
  if (resp.status === 401) { window.location.href = "/login"; throw new Error("unauthorized"); }
  if (resp.status === 403 && resp.headers.get("X-Setup-Required")) {
    window.location.href = "/setup"; throw new Error("setup");
  }
  let data = {};
  try { data = await resp.json(); } catch (e) {}
  if (!resp.ok) throw new Error(data.detail || ("HTTP " + resp.status));
  return data;
}

function $(id) { return document.getElementById(id); }
function esc(s) {
  return String(s).replace(/[&<>"']/g, c =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function fmt(n) {
  n = Number(n) || 0;
  if (n >= 1e6) return (n / 1e6).toFixed(1) + "M";
  if (n >= 1e4) return (n / 1e3).toFixed(1) + "k";
  return n.toLocaleString("en-US");
}

let toastTimer = null;
function toast(msg, isError = false) {
  const el = $("toast");
  el.textContent = msg;
  el.className = "toast" + (isError ? " error" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 3500);
}

function showModal(html) {
  $("modal-content").innerHTML = html;
  $("modal-backdrop").classList.remove("hidden");
}
function hideModal() { $("modal-backdrop").classList.add("hidden"); }

/* Apply an action response: update state, show reward/loss, re-render. */
function applyResult(data) {
  if (data.ok === false) { toast(data.error || "Action failed.", true); return false; }
  if (data.state) G.state = data.state;
  if (data.reward) showRewardModal(data.reward);
  else if (data.lost) toast("Puzzle failed. No reward this time.", true);
  else if (data.message) toast(data.message);
  render();
  return true;
}

async function runAction(path, body) {
  try {
    const data = await api(path, "POST", body || {});
    applyResult(data);
  } catch (e) { toast(e.message, true); }
}

// ---------- data loading --------------------------------------------------------------------

async function refreshState() {
  const data = await api("/api/state");
  G.state = data.state;
}

async function refreshTargets() {
  const data = await api("/api/targets");
  G.targets = data.targets || [];
  if (data.state) G.state = data.state;
}

async function refreshContent() {
  G.content = await api("/api/content");
}

// ---------- rendering: chrome ---------------------------------------------------------------

function renderResbar() {
  const s = G.state;
  if (!s) return;
  const r = s.resources;
  $("res-credits").textContent = fmt(r.credits);
  $("res-data").textContent = fmt(r.data);
  $("res-crypto").textContent = fmt(r.crypto);
  $("res-level").textContent = r.level;
  $("res-xp").textContent = fmt(r.xp) + " / " + fmt(r.xp_need);
  $("xpbar-fill").style.width = Math.min(100, (r.xp / Math.max(1, r.xp_need)) * 100) + "%";
  $("res-sp").textContent = s.skill_points;
  $("whoami").textContent = s.user.username;
  $("admin-link").classList.toggle("hidden", !s.user.is_admin);
}

function renderLog() {
  const s = G.state;
  if (!s) return;
  const html = (s.log || []).map(entry => {
    const cls = entry.kind === "success" ? "success"
      : entry.kind === "fail" ? "danger"
      : entry.kind === "market" ? "market" : "";
    const time = new Date(entry.t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    return '<div class="' + cls + '"><span class="time">' + time + "</span>" + esc(entry.msg) + "</div>";
  }).join("");
  $("event-log").innerHTML = html || '<div class="dim">No activity yet.</div>';
}

function renderPuzzleTabButton() {
  const s = G.state;
  const active = s && s.active;
  const btn = $("tabbtn-puzzle");
  btn.classList.toggle("hidden", !active);
  const badge = $("puzzle-badge");
  const showBadge = active && active.status === "active";
  badge.classList.toggle("hidden", !showBadge);
  if (!active && G.currentTab === "puzzle") switchTab("targets");
}

function renderOnboarding() {
  const s = G.state;
  if (!s) return;
  const fresh = (s.stats.breaches_won || 0) === 0 && (s.stats.breaches_lost || 0) === 0;
  $("onboarding-panel").classList.toggle("hidden", !fresh);
}

function render() {
  if (!G.state) return;
  renderResbar();
  renderLog();
  renderPuzzleTabButton();
  renderOnboarding();
  if (G.currentTab === "targets") renderTargets();
  if (G.currentTab === "puzzle") renderPuzzle();
  if (G.currentTab === "skills") renderSkills();
  if (G.currentTab === "gear") renderGear();
  if (G.currentTab === "shop") renderShop();
}

// ---------- targets -------------------------------------------------------------------------

function riskTag(risk) {
  if (risk === "low") return '<span class="tag green">manageable</span>';
  if (risk === "medium") return '<span class="tag amber">stretch</span>';
  return '<span class="tag red">likely impossible</span>';
}

function difficultyText(t) {
  const d = t.difficulty || {};
  if (t.type === "code_crack") {
    return d.digits + " digits · " + d.symbols + " possible symbols (0–" + (d.symbols - 1) + ")";
  }
  if (t.type === "grid_breach") {
    return d.size + "×" + d.size + " grid · " + d.scramble + " scramble moves";
  }
  return "";
}

function budgetText(t) {
  const b = t.budget || {};
  if (t.limit === "turns") {
    return "Your budget: " + b.turns + " turns" + (b.hints ? " · " + b.hints + " free hint(s)" : "");
  }
  return "Your budget: " + b.time + " seconds" + (b.hints ? " · " + b.hints + " free hint(s)" : "");
}

function targetCard(t) {
  const level = G.state.resources.level;
  const ahead = t.target_level - level;
  const aheadText = ahead > 0 ? " (+" + ahead + " above you)" : (ahead < 0 ? " (" + (-ahead) + " below you)" : " (your level)");
  const html =
    '<div class="card">' +
      '<div class="row">' +
        '<span class="title">' + esc(t.icon) + " " + esc(t.name) + " · lv " + t.target_level + "</span>" +
        riskTag(t.risk) +
      "</div>" +
      '<div class="desc">' + esc(t.desc) + "</div>" +
      '<div class="small dim">Puzzle: ' + esc(difficultyText(t)) + "</div>" +
      '<div class="small dim">' + esc(budgetText(t)) + "</div>" +
      '<div class="small dim">Target level' + esc(aheadText) + " — higher targets pay better.</div>" +
      '<div class="row mt">' +
        '<button class="btn primary" onclick="startPuzzle(\'' + t.type + "\"," + t.target_level + ')">▶ Start</button>' +
      "</div>" +
    "</div>";
  return html;
}

function renderTargets() {
  if (!G.state) return;
  const container = $("targets-list");
  if (!G.targets.length) { container.innerHTML = '<p class="dim">Loading targets…</p>'; return; }
  // group by puzzle type, preserving content order
  const types = Object.keys(G.content ? G.content.puzzle_types : {});
  const groups = {};
  G.targets.forEach(t => { (groups[t.type] = groups[t.type] || []).push(t); });
  const html = types.map(type => {
    const list = groups[type] || [];
    if (!list.length) return "";
    const cards = list.map(targetCard).join("");
    return '<h3 style="margin:14px 0 8px;color:var(--blue);font-size:0.9rem">' +
      esc(list[0].icon) + " " + esc(list[0].name) + "</h3>" + cards;
  }).join("");
  container.innerHTML = html;
}

async function startPuzzle(type, targetLevel) {
  try {
    const data = await api("/api/puzzle/start", "POST", { type, target_level: targetLevel });
    if (data.ok === false) { toast(data.error || "Cannot start.", true); return; }
    if (data.state) G.state = data.state;
    switchTab("puzzle");
    render();
  } catch (e) { toast(e.message, true); }
}

// ---------- puzzle: shared ------------------------------------------------------------------

function consumableButton(itemId, label) {
  const count = (G.state.consumables || {})[itemId] || 0;
  const disabled = count <= 0 ? " disabled" : "";
  return '<button class="btn small"' + disabled + ' onclick="useConsumable(\'' + itemId + ')">' +
    esc(label) + " (" + count + ")</button>";
}

function hintButton() {
  const a = G.state.active;
  const chips = (G.state.consumables || {}).hint || 0;
  const free = a ? (a.hints_left || 0) : 0;
  const total = free + chips;
  const disabled = total <= 0 ? " disabled" : "";
  return '<button class="btn small"' + disabled + ' onclick="useHint()">💡 Hint (' + total + ")</button>";
}

function puzzleEndPanel(a) {
  const won = a.status === "won";
  let html = '<div class="pg-goal" style="border-color:' + (won ? "var(--green)" : "var(--red)") + '">';
  html += won ? '<span class="green" style="font-size:1.2rem">✓ PUZZLE SOLVED</span>'
               : '<span class="red" style="font-size:1.2rem">✗ PUZZLE FAILED</span>';
  if (!won && a.revealed_code) {
    html += '<div class="mt">The code was: <span class="blue" style="font-size:1.2rem;letter-spacing:6px">' +
      esc(a.revealed_code.join(" ")) + "</span></div>";
  }
  if (!won && a.type === "grid_breach") {
    html += '<div class="mt small dim">The timer ran out (or the grid was left unfinished).</div>';
  }
  html += "</div>";
  html += '<button class="btn primary block mt" onclick="closePuzzle()">Continue</button>';
  return html;
}

async function closePuzzle() {
  try {
    await api("/api/puzzle/abandon", "POST", {});
    await refreshState();
    await refreshTargets();
    switchTab("targets");
    render();
  } catch (e) { toast(e.message, true); }
}

async function abandonPuzzle() {
  showModal(
    "<h2>// ABANDON PUZZLE?</h2>" +
    '<p class="small">You will forfeit this attempt and get <b>no reward</b>.</p>' +
    '<div class="flex mt"><button class="btn danger" onclick="confirmAbandon()">Abandon</button>' +
    '<button class="btn" onclick="hideModal()">Keep playing</button></div>'
  );
}

async function confirmAbandon() {
  hideModal();
  await runAction("/api/puzzle/abandon", {});
  await refreshTargets();
  switchTab("targets");
}

async function useHint() {
  try {
    const data = await api("/api/puzzle/hint", "POST", {});
    if (data.ok === false) { toast(data.error || "No hint available.", true); return; }
    if (data.state) G.state = data.state;
    if (data.message) toast(data.message);
    render();
  } catch (e) { toast(e.message, true); }
}

async function useConsumable(itemId) {
  await runAction("/api/consumable/use", { item_id: itemId });
}

// ---------- puzzle: code crack --------------------------------------------------------------

function ccHistoryRow(h, idx) {
  return "<tr><td data-label=\"#\">" + (idx + 1) + "</td>" +
    '<td data-label="Guess" style="letter-spacing:4px" class="blue">' + esc(h.guess.join(" ")) + "</td>" +
    '<td data-label="Exact"><span class="green">' + h.exact + "</span></td>" +
    '<td data-label="Partial"><span class="amber">' + h.partial + "</span></td></tr>";
}

function renderCodeCrack(a) {
  let html = "";
  if (a.status !== "active") return puzzleEndPanel(a);

  html += '<div class="flex mb" style="justify-content:space-between">' +
    '<span>Turns left: <span class="' + (a.turns_left <= 1 ? "red" : "green") + '" style="font-size:1.1rem">' + a.turns_left + "</span> / " + a.turns_max + "</span>" +
    '<span class="dim small">Target lv ' + a.target_level + "</span></div>";

  // revealed digits from hints
  const revealed = a.revealed || [];
  if (revealed.some(d => d !== null)) {
    const cells = revealed.map((d, i) =>
      '<span class="cc-known">' + (d === null ? "?" : esc(d)) + "</span>").join("");
    html += '<div class="mb"><div class="small dim mb">Known positions (from hints):</div>' +
      '<div class="cc-known-row">' + cells + "</div></div>";
  }

  html += '<label for="cc-input">Your guess — ' + a.digits + " digits, each 0–" + (a.symbols - 1) + "</label>";
  html += '<input id="cc-input" inputmode="numeric" autocomplete="off" placeholder="' +
    "e.g. " + "0".repeat(a.digits) + '" maxlength="' + (a.digits * 2) + '">';
  html += '<button class="btn primary block mt" onclick="submitGuess()">⌕ Submit guess</button>';
  html += '<div class="form-error" id="cc-error"></div>';

  html += '<div class="flex mt" style="gap:6px">' + hintButton() +
    consumableButton("extra_turn", "🔁 Extra Turn") + "</div>";

  if (a.history && a.history.length) {
    const rows = a.history.map(ccHistoryRow).join("");
    html += '<div class="mt"><div class="small dim mb">Previous guesses — <span class="green">exact</span> = right digit right place, <span class="amber">partial</span> = right digit wrong place:</div>' +
      '<div style="overflow-x:auto"><table class="admin"><thead><tr><th>#</th><th>Guess</th><th>Exact</th><th>Partial</th></tr></thead>' +
      "<tbody>" + rows + "</tbody></table></div></div>";
  }
  html += '<button class="btn small danger mt" onclick="abandonPuzzle()">Abandon</button>';
  return html;
}

async function submitGuess() {
  const a = G.state.active;
  if (!a || a.type !== "code_crack") return;
  const raw = $("cc-input").value.replace(/[^0-9]/g, "");
  const digits = raw.split("");
  const err = $("cc-error");
  if (digits.length !== a.digits) {
    err.textContent = "Enter exactly " + a.digits + " digits.";
    return;
  }
  if (digits.some(d => Number(d) > a.symbols - 1)) {
    err.textContent = "Only digits 0–" + (a.symbols - 1) + " are valid in this puzzle.";
    return;
  }
  err.textContent = "";
  try {
    const data = await api("/api/puzzle/guess", "POST", { guess: digits });
    applyResult(data);
  } catch (e) { toast(e.message, true); }
}

// ---------- puzzle: grid breach -------------------------------------------------------------

function renderGridBreach(a) {
  if (a.status !== "active") {
    stopGridTimer();
    return puzzleEndPanel(a);
  }
  let html = "";
  html += '<div class="meter trace"><div class="meter-label"><span>Time left</span>' +
    '<span id="gb-time" class="amber">' + a.time_left.toFixed(1) + "s</span></div>" +
    '<div class="bar"><div id="gb-timebar" style="width:' +
    Math.min(100, (a.time_left / Math.max(1, a.time_max)) * 100) + '%"></div></div></div>';

  html += '<div class="pg-goal">Shut <b>every</b> port (make all cells green).<br>' +
    '<span class="small dim">Clicking flips that cell + its direct neighbours. Moves so far: <span id="gb-moves">' + a.moves + "</span></span></div>";

  const n = a.size;
  const cells = [];
  for (let r = 0; r < n; r++) {
    for (let c = 0; c < n; c++) {
      const open = a.grid[r][c] === 1;
      const isHint = a.hint && a.hint[0] === r && a.hint[1] === c;
      let cls = "pg-cell " + (open ? "open" : "shut");
      if (isHint) cls += " hint";
      cells.push('<button class="' + cls + '" onclick="cellClick(' + r + "," + c + ')" aria-label="row ' + (r + 1) + " column " + (c + 1) + '">' +
        (open ? "●" : "○") + (isHint ? '<span class="pg-hint-dot"></span>' : "") + "</button>");
    }
  }
  html += '<div class="pg-grid" style="grid-template-columns:repeat(' + n + ',1fr)">' + cells.join("") + "</div>";

  html += '<div class="flex" style="gap:6px;justify-content:center">' + hintButton() +
    consumableButton("extra_time", "⏱️ +15s") + "</div>";
  html += '<button class="btn small danger mt" onclick="abandonPuzzle()" style="display:block;margin-left:auto;margin-right:auto">Abandon</button>';

  // anchor the local countdown to the server-provided time_left
  G.gridEndAt = Date.now() + a.time_left * 1000;
  startGridTimer();
  return html;
}

async function cellClick(r, c) {
  try {
    const data = await api("/api/puzzle/click", "POST", { r, c });
    applyResult(data);
  } catch (e) { toast(e.message, true); }
}

function startGridTimer() {
  if (G.gridTimer) return;
  G.gridTimer = setInterval(() => {
    const a = G.state && G.state.active;
    if (!a || a.type !== "grid_breach" || a.status !== "active") { stopGridTimer(); return; }
    const remaining = Math.max(0, (G.gridEndAt - Date.now()) / 1000);
    const timeEl = $("gb-time");
    const barEl = $("gb-timebar");
    if (timeEl) {
      timeEl.textContent = remaining.toFixed(1) + "s";
      timeEl.className = remaining <= 5 ? "red" : "amber";
    }
    if (barEl) barEl.style.width = Math.min(100, (remaining / Math.max(1, a.time_max)) * 100) + "%";
    if (remaining <= 0) {
      stopGridTimer();
      refreshState().then(render).catch(() => {});
    }
  }, 100);
}

function stopGridTimer() {
  if (G.gridTimer) { clearInterval(G.gridTimer); G.gridTimer = null; }
}

// ---------- puzzle dispatcher ---------------------------------------------------------------

function renderPuzzle() {
  const s = G.state;
  const container = $("puzzle-content");
  const a = s && s.active;
  if (!a) {
    stopGridTimer();
    container.innerHTML = '<p class="dim">No active puzzle. Pick a target first.</p>' +
      '<button class="btn primary mt" onclick="switchTab(\'targets\')">→ Browse targets</button>';
    return;
  }
  if (a.type === "code_crack") { stopGridTimer(); container.innerHTML = renderCodeCrack(a); }
  else if (a.type === "grid_breach") { container.innerHTML = renderGridBreach(a); }
  else { container.innerHTML = '<p class="dim">Unknown puzzle type.</p>'; }
}

// ---------- reward modal --------------------------------------------------------------------

function showRewardModal(r) {
  let html = '<h2>// REWARD</h2><div class="big">+' + fmt(r.credits) + " credits</div>";
  html += '<p class="center small">' +
    "+" + fmt(r.data) + ' data · +' + fmt(r.xp) + " xp" +
    (r.crypto ? ' · <span class="amber">+' + r.crypto + " ₿ crypto</span>" : "") + "</p>";
  if (r.levels_gained > 0) {
    html += '<p class="center green mt">▲ LEVEL UP! +' + r.levels_gained + " level(s), +" + r.levels_gained + " skill point(s)</p>";
  }
  if (r.consumable_drop) {
    html += '<p class="center mt">🎁 Consumable drop: <b>' + esc(r.consumable_drop) + "</b></p>";
  }
  if (r.gear_drop) {
    const g = r.gear_drop;
    html += '<div class="drop-reveal rarity-' + esc(g.rarity) + '">' +
      '<div class="drop-icon">' + esc(g.icon) + "</div>" +
      '<div class="drop-rarity">' + esc(g.rarity) + " gear drop!</div>" +
      '<div class="drop-name">' + esc(g.name) + "</div>" +
      '<div class="drop-desc">' + esc(g.desc) + "</div></div>" +
      '<p class="center small dim">Equip it in the 🎒 Gear tab.</p>';
  }
  html += '<button class="btn primary block mt" onclick="hideModal()">Continue</button>';
  showModal(html);
}

// ---------- skills --------------------------------------------------------------------------

function skillRow(id, sk) {
  const s = G.state;
  const rank = (s.skills || {})[id] || 0;
  const maxed = rank >= sk.max_rank;
  const locked = s.resources.level < (sk.unlock_level || 1);
  const noPoints = s.skill_points <= 0;
  let pips = "";
  for (let i = 0; i < sk.max_rank; i++) {
    pips += '<span class="skill-pip' + (i < rank ? " filled" : "") + '"></span>';
  }
  let btn;
  if (locked) btn = '<button class="btn small" disabled>🔒 lv ' + sk.unlock_level + "</button>";
  else if (maxed) btn = '<button class="btn small" disabled>MAX</button>';
  else btn = '<button class="btn small primary"' + (noPoints ? " disabled" : "") +
    ' onclick="upgradeSkill(\'' + id + ')">Upgrade (1 SP)</button>';
  return '<div class="skill-row"><div class="sinfo">' +
    '<div class="sname">' + esc(sk.icon) + " " + esc(sk.name) + ' <span class="dim small">rank ' + rank + "/" + sk.max_rank + "</span></div>" +
    '<div class="sdesc">' + esc(sk.desc) + "</div>" +
    '<div class="skill-pips">' + pips + "</div></div>" + btn + "</div>";
}

function renderSkills() {
  const s = G.state;
  $("skills-sp").textContent = s.skill_points;
  const skills = G.content ? G.content.skills : {};
  $("skills-list").innerHTML = Object.keys(skills).map(id => skillRow(id, skills[id])).join("");
}

async function upgradeSkill(id) {
  await runAction("/api/skill/upgrade", { skill_id: id });
}

// ---------- gear ----------------------------------------------------------------------------

function renderGear() {
  const s = G.state;
  const content = G.content || { consumables: {}, gear: {} };

  // consumables
  const cons = s.consumables || {};
  const consIds = Object.keys(content.consumables || {});
  const consHtml = consIds.map(id => {
    const item = content.consumables[id];
    const count = cons[id] || 0;
    return '<div class="card"><div class="row"><span class="title">' + esc(item.icon) + " " + esc(item.name) +
      '</span><span class="tag ' + (count > 0 ? "green" : "dim") + '">×' + count + "</span></div>" +
      '<div class="desc">' + esc(item.desc) + "</div></div>";
  }).join("");
  $("consumables-list").innerHTML = consHtml +
    '<p class="dim small">Use consumables during a puzzle via the buttons on the puzzle screen.</p>';

  // permanent gear
  const gear = s.gear || [];
  const equipped = s.equipped || [];
  if (!gear.length) {
    $("gear-list").innerHTML = '<p class="dim small">No permanent gear yet. It drops rarely from solved puzzles — keep playing!</p>';
    return;
  }
  $("gear-list").innerHTML = gear.map(g => {
    const isEquipped = equipped.includes(g.uid);
    return '<div class="card rarity-card rarity-' + esc(g.rarity) + (isEquipped ? " inv-item equipped" : "") + '">' +
      '<div class="row"><span class="rname">' + esc(g.icon) + " " + esc(g.name) + "</span>" +
      '<span class="rarity-tag">' + esc(g.rarity) + "</span></div>" +
      '<div class="desc">' + esc(g.desc) + "</div>" +
      '<button class="btn small ' + (isEquipped ? "" : "primary") + '" onclick="toggleGear(\'' + g.uid + ')">' +
      (isEquipped ? "Unequip" : "Equip") + "</button></div>";
  }).join("");
}

async function toggleGear(uid) {
  await runAction("/api/gear/toggle", { uid });
}

// ---------- shop ----------------------------------------------------------------------------

function renderShop() {
  const s = G.state;
  const content = G.content || { consumables: {} };
  const items = content.consumables || {};
  $("shop-list").innerHTML = Object.keys(items).map(id => {
    const item = items[id];
    const afford = s.resources.credits >= item.price;
    const owned = (s.consumables || {})[id] || 0;
    return '<div class="card"><div class="row"><span class="title">' + esc(item.icon) + " " + esc(item.name) + "</span>" +
      '<span class="tag amber">' + fmt(item.price) + " cr</span></div>" +
      '<div class="desc">' + esc(item.desc) + "</div>" +
      '<div class="row"><span class="small dim">Owned: ' + owned + "</span>" +
      '<button class="btn small primary"' + (afford ? "" : " disabled") +
      ' onclick="buyItem(\'' + id + ')">Buy</button></div></div>';
  }).join("");
}

async function buyItem(id) {
  await runAction("/api/shop/buy", { item_id: id });
}

// ---------- tabs & mobile menu --------------------------------------------------------------

function buildMobileMenu() {
  const menu = $("mobile-menu");
  if (!menu) return;
  const tabs = document.querySelectorAll(".tabs button[data-tab]");
  let html = '<div class="mm-header">Navigate</div>';
  tabs.forEach(b => {
    const key = b.dataset.tab;
    if (b.classList.contains("hidden")) return;
    const label = TAB_NAMES[key] || b.textContent.trim();
    html += '<button data-tab="' + key + '" class="' + (G.currentTab === key ? "active" : "") +
      '" onclick="switchTab(\'' + key + '\')">' + esc(label) + "</button>";
  });
  menu.innerHTML = html;
}

function toggleMobileMenu() {
  const menu = $("mobile-menu");
  const backdrop = $("mobile-menu-backdrop");
  const btn = $("hamburger-btn");
  if (!menu) return;
  const willOpen = menu.classList.contains("hidden");
  if (willOpen) buildMobileMenu();
  menu.classList.toggle("hidden", !willOpen);
  if (backdrop) backdrop.classList.toggle("hidden", !willOpen);
  if (btn) btn.setAttribute("aria-expanded", willOpen ? "true" : "false");
}

function closeMobileMenu() {
  const menu = $("mobile-menu");
  const backdrop = $("mobile-menu-backdrop");
  const btn = $("hamburger-btn");
  if (menu) menu.classList.add("hidden");
  if (backdrop) backdrop.classList.add("hidden");
  if (btn) btn.setAttribute("aria-expanded", "false");
}

function switchTab(name) {
  G.currentTab = name;
  document.querySelectorAll(".tabs button").forEach(b =>
    b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".tab-page").forEach(p =>
    p.classList.toggle("hidden", p.id !== "tab-" + name));
  const cur = $("mobile-current");
  if (cur) cur.textContent = TAB_NAMES[name] || name;
  document.querySelectorAll("#mobile-menu button[data-tab]").forEach(b =>
    b.classList.toggle("active", b.dataset.tab === name));
  closeMobileMenu();
  if (name === "targets") refreshTargets().then(render).catch(() => {});
  render();
}

// ---------- boot ----------------------------------------------------------------------------

async function boot() {
  document.querySelectorAll(".tabs button").forEach(b =>
    b.addEventListener("click", () => switchTab(b.dataset.tab)));
  $("logout-btn").addEventListener("click", async (e) => {
    e.preventDefault();
    await api("/api/logout", "POST");
    window.location.href = "/login";
  });
  $("modal-backdrop").addEventListener("click", (e) => {
    if (e.target === $("modal-backdrop")) hideModal();
  });
  // Enter key submits a Code Crack guess
  document.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && G.currentTab === "puzzle" && $("cc-input") &&
        document.activeElement === $("cc-input")) {
      submitGuess();
    }
  });

  await refreshContent();
  await refreshState();
  await refreshTargets();
  render();
  if (G.state.active) switchTab("puzzle");
  // periodic sync: catches grid timeouts and any state changes
  setInterval(() => {
    refreshState().then(() => {
      renderResbar();
      renderPuzzleTabButton();
      if (G.currentTab === "puzzle") renderPuzzle();
    }).catch(() => {});
  }, 5000);
}

boot();
