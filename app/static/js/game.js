/* Breach — game frontend logic */
"use strict";

const G = {
  state: null,
  content: null,
  targets: [],
  researchItems: [],
  crateInfo: null,
  dailyLeaders: [],
  currentTab: "targets",
  puzzleFilter: "",
  researchFilter: "all",
  puzzleEndAt: 0,
  puzzleTimer: null,
  signalPlayedId: 0,
  signalPlaying: false,
  ccSelection: [],
  packetMode: "move",
  gokastPlaying: false,
  slotsReels: null,
  slotsSpinning: [false, false, false],
  slotSpinStrips: [],
  slotsStatus: "Choose a stake to spin.",
  slotsResult: null,
  pendingResult: null,
};

const TAB_NAMES = {
  targets: "🎯 Targets", puzzle: "🧩 Puzzle", skills: "📈 Skills",
  research: "🔬 Research", gear: "🎒 Gear", shop: "🛒 Shop", slots: "🎰 Slots",
  operations: "📡 Ops", help: "❓ Help",
};

const PUZZLE_COLORS = {
  code_crack: "#55aaff",
  grid_breach: "#33ff66",
  signal_sequence: "#ff6bcb",
  circuit_route: "#ffcc55",
  logic_lock: "#b18cff",
  packet_path: "#ff8a50",
};
const FERNANDA_PUZZLE_COLORS = {
  code_crack: "#305d86",
  grid_breach: "#2f6f57",
  signal_sequence: "#8a3f60",
  circuit_route: "#8a4b24",
  logic_lock: "#5d469c",
  packet_path: "#2f6068",
};

const SLOT_FALLBACK_SYMBOLS = {
  cherry: { icon: "🍒", name: "Cherry", outcome: "consolation" },
  lemon: { icon: "🍋", name: "Lemon", outcome: null },
  bell: { icon: "🔔", name: "Bell", outcome: null },
  battery: { icon: "🔋", name: "Battery", outcome: "break_even" },
  seven: { icon: "7️⃣", name: "Lucky Seven", outcome: "jackpot" },
  consumable: { icon: "🎁", name: "Consumable Cache", outcome: "consumable" },
  gear_rare: { icon: "🔧", name: "Rare Gear", outcome: "gear_rare" },
  gear_epic: { icon: "🧬", name: "Epic Gear", outcome: "gear_epic" },
  gear_legendary: { icon: "👑", name: "Legendary Gear", outcome: "gear_legendary" },
};
const SLOT_OUTCOME_LABELS = {
  consolation: "Small credit prize", break_even: "Stake back", jackpot: "Stake-specific jackpot",
  consumable: "Random single-use consumable",
  gear_rare: "Rare permanent gear", gear_epic: "Epic permanent gear", gear_legendary: "Legendary permanent gear",
};

// ---------- helpers -------------------------------------------------------------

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
function sleep(ms) { return new Promise(resolve => setTimeout(resolve, ms)); }
function dataAttrs(data) {
  return Object.keys(data || {}).map(key =>
    " data-" + key + "=\"" + esc(data[key]) + "\"").join("");
}
function actionButton(action, label, data, cls, disabled) {
  return '<button class="btn ' + (cls || "small") + '" data-action="' + esc(action) + '"' +
    dataAttrs(data) + (disabled ? " disabled" : "") + ">" + label + "</button>";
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
function hideModal() {
  $("modal-backdrop").classList.add("hidden");
  // Slots spins can settle an older puzzle in the same request.  Show that
  // reward/loss after the player closes the Slots result, not underneath it.
  if (G.pendingResult) {
    const pending = G.pendingResult;
    G.pendingResult = null;
    setTimeout(() => applyResult(pending), 0);
  }
}

function applyResult(data) {
  if (!data) return false;
  if (data.state) G.state = data.state;
  const failed = data.ok === false || !!data.error;
  const hasReward = !!(data.reward || data.daily || data.mastery_unlocked);
  if (hasReward) showRewardModal(data);
  else if (data.result) showCrateModal(data.result);
  if (data.lost) {
    const lost = data.loss && data.loss.credits_lost ? " Lost " + data.loss.credits_lost + " credits." : "";
    toast("Puzzle failed." + lost, true);
  } else if (failed) toast(data.error || "Action failed.", true);
  else if (!hasReward && !data.result && data.message) toast(data.message);
  if (data.mainframe_stage) toast("Mainframe stage " + data.mainframe_stage + " started.");
  render();
  return !failed;
}

async function runAction(path, body) {
  try {
    const data = await api(path, "POST", body || {});
    applyResult(data);
    return data;
  } catch (e) { toast(e.message, true); return null; }
}

// ---------- data loading ----------------------------------------------------------

async function refreshState() {
  const data = await api("/api/state");
  G.state = data.state;
  return data;
}
async function refreshTargets() {
  const data = await api("/api/targets");
  G.targets = data.targets || [];
  if (data.state) G.state = data.state;
}
async function refreshContent() { G.content = await api("/api/content"); }
async function refreshResearch() {
  const data = await api("/api/research");
  G.researchItems = data.items || [];
  if (data.state) G.state = data.state;
}
async function refreshCrates() {
  const data = await api("/api/crates");
  G.crateInfo = data;
  if (data.state) G.state = data.state;
}
async function refreshDailyLeaderboard() {
  const data = await api("/api/daily/leaderboard");
  G.dailyLeaders = data.leaders || [];
}

// ---------- chrome ------------------------------------------------------------------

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
  $("active-title").textContent = s.active_title ? "· " + s.active_title : "";
  $("admin-link").classList.toggle("hidden", !s.user.is_admin);
  $("reroll-cost").textContent = s.reroll_cost;
  document.querySelectorAll(".reroll-cost").forEach(el => { el.textContent = s.reroll_cost; });
  if ($("scan-cost")) $("scan-cost").textContent = s.scan_cost;
  if ($("respec-cost")) $("respec-cost").textContent = s.respec_cost;
}

function renderLog() {
  const s = G.state;
  if (!s) return;
  $("event-log").innerHTML = (s.log || []).map(entry => {
    const cls = entry.kind === "success" ? "success" : entry.kind === "fail" ? "danger"
      : entry.kind === "market" ? "market" : entry.kind === "research" ? "research"
      : entry.kind === "achievement" ? "achievement" : "";
    const time = new Date(entry.t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    return '<div class="' + cls + '"><span class="time">' + time + "</span>" + esc(entry.msg) + "</div>";
  }).join("") || '<div class="dim">No activity yet.</div>';
}

function renderPuzzleTabButton() {
  const active = G.state && G.state.active;
  $("tabbtn-puzzle").classList.toggle("hidden", !active);
  $("puzzle-badge").classList.toggle("hidden", !(active && active.status === "active"));
  if (!active && G.currentTab === "puzzle") switchTab("targets");
}

function renderOnboarding() {
  const s = G.state;
  if (!s) return;
  const fresh = (s.stats.breaches_won || 0) === 0 && (s.stats.breaches_lost || 0) === 0;
  $("onboarding-panel").classList.toggle("hidden", !fresh);
}

function applyTheme() {
  const selected = G.state && G.state.theme ? G.state.theme : "hacker";
  if (window.BreachTheme) window.BreachTheme.store(selected);
  else {
    document.documentElement.dataset.theme = selected;
    document.body.classList.remove("theme-hacker", "theme-fernanda", "theme-amber", "theme-blue", "theme-violet");
    if (selected !== "hacker") document.body.classList.add("theme-" + selected.replace("theme_", ""));
  }
  renderThemePicker();
}

function renderThemePicker() {
  const select = $("theme-select");
  if (!select || !G.state) return;
  const fallback = [
    { id: "hacker", name: "Hacker", core: true },
    { id: "fernanda", name: "Fernanda", core: true },
    { id: "theme_amber", name: "Amber", core: false },
    { id: "theme_blue", name: "Blue", core: false },
    { id: "theme_violet", name: "Violet", core: false },
  ];
  const themes = G.content && Array.isArray(G.content.themes) ? G.content.themes : fallback;
  const owned = G.state.cosmetics || [];
  const selected = G.state.theme || "hacker";
  select.innerHTML = themes.map(theme => {
    const locked = !theme.core && !owned.includes(theme.id);
    return '<option value="' + esc(theme.id) + '" data-theme-option="' + esc(theme.id) + '"' +
      (locked ? " disabled" : "") + ">" + (locked ? "🔒 " : "") + esc(theme.name) +
      (locked ? " (locked)" : "") + "</option>";
  }).join("");
  select.value = selected;
  select.title = "Hacker and Fernanda are always available. Cosmetic themes unlock through crates.";
}

function render() {
  if (!G.state) return;
  renderResbar();
  renderLog();
  renderPuzzleTabButton();
  renderOnboarding();
  applyTheme();
  if (G.currentTab === "targets") renderTargets();
  if (G.currentTab === "puzzle") renderPuzzle();
  if (G.currentTab === "skills") renderSkills();
  if (G.currentTab === "research") renderResearch();
  if (G.currentTab === "gear") renderGear();
  if (G.currentTab === "shop") renderShop();
  if (G.currentTab === "slots") renderSlots();
  if (G.currentTab === "operations") renderOperations();
}

// ---------- targets ------------------------------------------------------------------

function riskTag(risk) {
  if (risk === "low") return '<span class="tag green">manageable</span>';
  if (risk === "medium") return '<span class="tag amber">stretch</span>';
  return '<span class="tag red">likely impossible</span>';
}

function difficultyText(t) {
  const d = t.difficulty || {};
  if (t.type === "code_crack") return d.digits + " digits · symbols 0–" + (d.symbols - 1) +
    " · timer ×" + Number(d.time_mult || 1).toFixed(2);
  if (t.type === "grid_breach") return d.size + "×" + d.size + " grid · " + d.scramble + " scrambles";
  if (t.type === "signal_sequence") return d.length + " signals · " + d.speed_ms + " ms each";
  if (t.type === "circuit_route") return d.size + "×" + d.size + " tiles · " +
    (d.blocked === undefined ? "—" : d.blocked) + " blocked · rotation pressure " + d.scramble;
  if (t.type === "logic_lock") return d.gates + " gates · " + d.inputs + " inputs · " + d.options + " gate options";
  if (t.type === "packet_path") return d.size + "×" + d.size + " nodes · " + d.honeypots + " honeypots";
  return "";
}

function budgetText(t) {
  const b = t.budget || {};
  let text = "";
  if (t.limit === "turns") text = b.turns + " turns";
  else if (t.limit === "time") text = b.time + " seconds";
  else if (t.limit === "lives") text = b.lives + " lives · " + b.replays + " replays";
  if (t.type === "packet_path") text += " · " + b.scans + " scans";
  if (b.hints) text += " · " + b.hints + " hint allowance (reward penalty applies)";
  return "Your budget: " + text;
}

function modifierHtml(t) {
  const mod = t.modifier;
  if (!mod) return "";
  let html = '<div class="modifier-box"><span class="amber">' + esc(mod.icon) + " " + esc(mod.name) + "</span>" +
    '<div class="small dim">' + esc(mod.desc) + "</div>";
  if (mod.reward_mult) html += '<div class="small green">Reward ×' + mod.reward_mult + "</div>";
  if (!mod.scanned) {
    html += actionButton("scan", "🔎 Scan modifier (" + G.state.scan_cost + " data)",
      { key: t.key }, "small", G.state.resources.data < G.state.scan_cost);
  }
  return html + "</div>";
}

function targetCard(t) {
  const level = G.state.resources.level;
  const ahead = t.target_level - level;
  const aheadText = ahead > 0 ? " (+" + ahead + ")" : ahead < 0 ? " (" + (-ahead) + ")" : " (your level)";
  let html = '<div class="card' + (t.locked ? " locked" : "") + '" data-puzzle="' + esc(t.type) + '">' +
    '<div class="row"><span class="title">' + esc(t.icon) + " " + esc(t.name) + " · lv " + t.target_level + "</span>" +
    (t.locked ? '<span class="tag amber">locked</span>' : riskTag(t.risk)) + "</div>" +
    '<div class="desc">' + esc(t.desc) + "</div>" +
    '<div class="small dim">Puzzle: ' + esc(difficultyText(t)) + "</div>" +
    '<div class="small dim">' + esc(budgetText(t)) + "</div>" +
    '<div class="small dim">Target level' + esc(aheadText) + "</div>";
  if (t.locked && t.research) {
    html += '<div class="small amber mt">Research: ' + esc(t.research.name) + " · level " + t.research.level +
      " · " + fmt(t.research.data) + " data</div>" +
      actionButton("go-research", "🔬 Open Research", {}, "small mt");
  } else {
    html += modifierHtml(t);
    html += '<div class="row mt">' + actionButton("start", "▶ Start", {
      type: t.type, level: t.target_level, modifier: t.modifier_id || "",
    }, "primary", t.locked) + "</div>";
  }
  return html + "</div>";
}

function jumpToTarget(type) {
  const heading = $("target-group-" + type);
  if (!heading) { toast("No targets found for this puzzle.", true); return; }
  heading.scrollIntoView({ behavior: "smooth", block: "start" });
}

function renderTargets() {
  if (!G.state) return;
  const container = $("targets-list");
  const nav = $("target-jump-nav");
  if (!G.targets.length) {
    container.innerHTML = '<p class="dim">Loading targets…</p>';
    if (nav) { nav.classList.add("hidden"); nav.innerHTML = ""; }
    return;
  }
  const types = Object.keys(G.content ? G.content.puzzle_types : {});
  const groups = {};
  G.targets.forEach(t => { (groups[t.type] = groups[t.type] || []).push(t); });
  const available = types.filter(type => (groups[type] || []).length);
  if (nav) {
    nav.innerHTML = '<div class="small dim target-jump-label">Jump to a puzzle:</div>' +
      '<div class="target-jump-buttons">' + available.map(type => {
        const first = groups[type][0];
        return actionButton("jump-target", esc(first.icon) + " " + esc(first.name),
          { type: type }, "small target-jump-btn");
      }).join("") + "</div>";
    nav.classList.toggle("hidden", available.length < 2);
  }
  container.innerHTML = available.map(type => {
    const list = groups[type];
    return '<h3 class="target-group" data-puzzle="' + esc(type) + '" id="target-group-' + esc(type) + '">' +
      esc(list[0].icon) + " " + esc(list[0].name) + "</h3>" +
      list.map(targetCard).join("");
  }).join("");
}

function applyStartResponse(data) {
  // Start requests can also settle a previous puzzle. Use the common result
  // path so its reward, error and Mainframe notifications are not lost.
  const accepted = data.ok !== false || !!(data.reward || data.daily || data.mainframe_stage || data.mainframe_complete);
  if (accepted) {
    G.ccSelection = [];
    G.signalPlayedId = 0;
    G.signalPlaying = false;
  }
  applyResult(data);
  return accepted;
}

async function startPuzzle(type, targetLevel, modifierId) {
  try {
    const data = await api("/api/puzzle/start", "POST", {
      type, target_level: targetLevel, modifier_id: modifierId || "",
    });
    if (!applyStartResponse(data)) return;
    switchTab("puzzle");
    render();
  } catch (e) { toast(e.message, true); }
}

async function rerollBoard() {
  try {
    const data = await api("/api/targets/reroll", "POST", {});
    if (data.targets) G.targets = data.targets;
    applyResult(data);
  } catch (e) { toast(e.message, true); }
}

async function scanTarget(key) {
  try {
    const data = await api("/api/targets/scan", "POST", { key });
    if (data.target) {
      G.targets = G.targets.map(t => t.key === key ? data.target : t);
    }
    applyResult(data);
  } catch (e) { toast(e.message, true); }
}

// ---------- shared puzzle UI ---------------------------------------------------------

function consumableButton(itemId, label, extraDisabled, hideEmpty = false) {
  const count = (G.state.consumables || {})[itemId] || 0;
  if (hideEmpty && count <= 0) return "";
  return actionButton("consumable", esc(label) + " (" + count + ")", { item: itemId }, "small",
    count <= 0 || extraDisabled);
}

function hintButton(extraDisabled) {
  const active = G.state.active;
  if (active && active.no_hints) return actionButton("", "🚫 Hints disabled", {}, "small", true);
  const chips = (G.state.consumables || {}).hint || 0;
  const free = active ? (active.hints_left || 0) : 0;
  const total = free + chips;
  return actionButton("hint", "💡 Hint (" + total + ")", {}, "small", total <= 0 || extraDisabled);
}

function puzzleHeader(a) {
  let html = '<div class="small dim mb">Target level ' + a.target_level;
  if (a.modifier) html += " · Modifier: <span class=\"amber\">" + esc(a.modifier) + "</span>";
  if (a.no_hints) html += " · <span class=\"red\">Hints disabled</span>";
  if (a.reward_mult && a.reward_mult !== 1) html += " · Reward ×" + a.reward_mult;
  if (a.hints_used) html += " · <span class=\"amber\">Hints: " + a.hints_used + " · credits/XP ×" +
    Math.round((a.hint_reward_mult === undefined ? 1 : a.hint_reward_mult) * 100) + "%</span>";
  if (a.mainframe) html += " · <span class=\"red\">Mainframe stage " + a.mainframe.stage + "/2</span>";
  if (a.daily) html += " · <span class=\"blue\">Daily Challenge</span>";
  return html + "</div>";
}

function puzzleEndPanel(a) {
  const won = a.status === "won";
  let html = '<div class="pg-goal" style="border-color:' + (won ? "var(--green)" : "var(--red)") + '">';
  html += won ? '<span class="green" style="font-size:1.2rem">✓ PUZZLE SOLVED</span>'
              : '<span class="red" style="font-size:1.2rem">✗ PUZZLE FAILED</span>';
  if (!won && a.revealed_code) {
    html += '<div class="mt">The code was: <span class="blue" style="letter-spacing:6px">' +
      esc(a.revealed_code.join(" ")) + "</span></div>";
  }
  html += "</div>";
  html += actionButton("close-puzzle", "Continue", {}, "primary block mt");
  return html;
}

async function closePuzzle() {
  try {
    await api("/api/puzzle/abandon", "POST", {});
    G.ccSelection = [];
    await refreshState();
    await refreshTargets();
    switchTab("targets");
    render();
  } catch (e) { toast(e.message, true); }
}

function abandonPuzzle() {
  showModal("<h2>// ABANDON PUZZLE?</h2><p class=\"small\">You forfeit this attempt and get no reward.</p>" +
    '<div class="flex mt">' + actionButton("confirm-abandon", "Abandon", {}, "danger") +
    actionButton("close-modal", "Keep playing", {}, "") + "</div>");
}

async function confirmAbandon() {
  hideModal();
  const data = await runAction("/api/puzzle/abandon", {});
  if (data && data.ok !== false) G.ccSelection = [];
  await refreshTargets();
  switchTab("targets");
}

async function useHint() {
  try {
    const data = await api("/api/puzzle/hint", "POST", {});
    if (data.message && data.hint_reward_mult !== undefined) {
      data.message += " Credit/XP reward is now " + Math.round(data.hint_reward_mult * 100) + "%.";
    }
    applyResult(data);
  } catch (e) { toast(e.message, true); }
}
async function useConsumable(itemId) { await runAction("/api/consumable/use", { item_id: itemId }); }

// ---------- Code Crack ---------------------------------------------------------------

function codeCrackEndPanel(a) {
  const won = a.status === "won";
  const code = (a.revealed_code || []).join(" ");
  return '<div class="center mt"><p class="' + (won ? "green" : "red") +
    '" style="font-size:1.1rem;font-weight:bold">' + (won ? "🔓 VAULT CRACKED" : "🔒 VAULT LOCKED DOWN") +
    '</p><p class="small">The code was: <span class="blue" style="font-family:var(--mono)">' + esc(code) +
    "</span></p>" + actionButton("close-puzzle", "Continue", {}, "primary mt") + "</div>";
}

function puzzleTimerHtml(a) {
  return '<div class="meter trace"><div class="meter-label"><span>Time left</span><span id="puzzle-time" class="amber">' +
    a.time_left.toFixed(1) + 's</span></div><div class="bar"><div id="puzzle-timebar" style="width:' +
    Math.min(100, (a.time_left / Math.max(1, a.time_max)) * 100) + '%"></div></div></div>';
}

function renderCodeCrack(a) {
  if (a.status !== "active") return puzzleHeader(a) + codeCrackEndPanel(a);
  const symbols = a.symbols_list || Array.from({ length: a.symbols }, (_, i) => String(i));
  const history = (a.history || []).map((h, index) =>
    '<div class="small cc-history-row" style="font-family:var(--mono)"><span class="dim">#' + (index + 1) +
    '</span> <span class="blue">' + esc(h.guess.join(" ")) +
    '</span> → <span class="green">' + h.exact + ' exact</span> · <span class="amber">' + h.partial +
    " partial</span></div>").join("");
  let html = puzzleHeader(a) + puzzleTimerHtml(a) +
    '<div class="small dim mb">' + a.digits + " digits · " + a.symbols + " symbols · unlimited guesses until time expires</div>" +
    '<div class="hack-log cc-history" data-cc-history data-session="' + esc(a.started_at || 0) + '">' +
    (history || '<div class="dim">No guesses yet.</div>') + "</div>";

  const revealed = a.revealed || [];
  if (revealed.some(d => d !== null)) {
    html += '<div class="mt"><div class="small dim mb">Known positions (from hints):</div><div class="cc-known-row">' +
      revealed.map(d => '<span class="cc-known">' + (d === null ? "?" : esc(d)) + "</span>").join("") +
      "</div></div>";
  }

  html += '<div class="mt"><div class="small dim mb">Enter ' + a.digits + " digits (symbols: " +
    esc(symbols.join(" ")) + ')</div><div class="flex" id="cc-display"></div>' +
    '<div class="flex mt" id="cc-symbols">' +
    symbols.map(sym => actionButton("cc-pick", esc(sym), { symbol: sym }, "small", false)).join("") +
    actionButton("cc-clear", "Clear", {}, "small danger") +
    actionButton("guess", "Guess ▸", {}, "small primary") + "</div>" +
    '<div class="small dim mt">Guesses: ' + (a.history || []).length + "</div></div>";
  html += '<div class="flex mt" style="gap:6px">' + hintButton(false) +
    consumableButton("extra_time", "⏱️ +15s", false) +
    consumableButton("time_plus", "⏳ +45s", false, true) +
    consumableButton("overclock", "🧨 Overclock", false) + "</div>";
  html += '<div class="center mt">' + actionButton("abandon", "Abandon", {}, "small danger") + "</div>";
  G.puzzleEndAt = Date.now() + a.time_left * 1000;
  return html;
}

function renderCcDisplay() {
  const display = $("cc-display");
  if (!display) return;
  const active = G.state && G.state.active;
  const digits = active && active.type === "code_crack" ? active.digits : 4;
  const selected = G.ccSelection.map(sym =>
    '<span class="tag blue" style="font-size:1rem;padding:4px 10px">' + esc(sym) + "</span>").join("");
  display.innerHTML = selected || '<span class="dim small">' +
    esc(Array(digits).fill("_").join(" ")) + "</span>";
}

function ccPick(sym) {
  const active = G.state && G.state.active;
  if (!active || active.type !== "code_crack" || active.status !== "active") return;
  if (G.ccSelection.length < active.digits) {
    G.ccSelection.push(String(sym));
    renderCcDisplay();
  }
}

function ccClear() {
  G.ccSelection = [];
  renderCcDisplay();
}

async function submitGuess() {
  const active = G.state && G.state.active;
  if (!active || active.type !== "code_crack" || active.status !== "active") return;
  const digits = G.ccSelection.slice();
  if (digits.length !== active.digits) {
    toast("Enter exactly " + active.digits + " digits.", true);
    return;
  }
  if (digits.some(d => Number(d) > active.symbols - 1)) {
    toast("Only digits 0–" + (active.symbols - 1) + " are valid.", true);
    return;
  }
  try {
    const data = await api("/api/puzzle/guess", "POST", { guess: digits });
    // Clear only after an accepted guess. Renders and failed actions preserve the selection.
    if (data.ok === true) G.ccSelection = [];
    applyResult(data);
  } catch (e) { toast(e.message, true); }
}

// ---------- Grid Breach ---------------------------------------------------------------

function renderGridBreach(a) {
  if (a.status !== "active") return puzzleEndPanel(a);
  let html = puzzleHeader(a) + puzzleTimerHtml(a) +
    '<div class="pg-goal">Shut <b>every</b> port (all cells must be shut).<br><span class="small dim">Clicking flips that cell + neighbours. Moves: ' +
    a.moves + "</span></div>";
  const n = a.size;
  const cells = [];
  for (let r = 0; r < n; r++) {
    for (let c = 0; c < n; c++) {
      const open = a.grid[r][c] === 1;
      const isHint = a.hint && a.hint[0] === r && a.hint[1] === c;
      let cls = "pg-cell " + (open ? "open" : "shut") + (isHint ? " hint" : "");
      cells.push('<button class="' + cls + '" data-action="cell" data-r="' + r + '" data-c="' + c + '">' +
        (open ? "●" : "○") + (isHint ? '<span class="pg-hint-dot"></span>' : "") + "</button>");
    }
  }
  html += '<div class="pg-grid" style="grid-template-columns:repeat(' + n + ',1fr)">' + cells.join("") + "</div>" +
    '<div class="flex" style="gap:6px;justify-content:center">' + hintButton(false) +
    consumableButton("extra_time", "⏱️ +15s", false) +
    consumableButton("time_plus", "⏳ +45s", false, true) +
    consumableButton("overclock", "🧨 Overclock", false) + "</div>" +
    '<div class="center mt">' + actionButton("abandon", "Abandon", {}, "small danger") + "</div>";
  G.puzzleEndAt = Date.now() + a.time_left * 1000;
  return html;
}

async function cellClick(r, c) { await runAction("/api/puzzle/click", { r, c }); }

function startPuzzleTimer() {
  if (G.puzzleTimer) return;
  G.puzzleTimer = setInterval(() => {
    const a = G.state && G.state.active;
    if (!a || !["code_crack", "grid_breach"].includes(a.type) || a.status !== "active") {
      stopPuzzleTimer();
      return;
    }
    const remaining = Math.max(0, (G.puzzleEndAt - Date.now()) / 1000);
    const timeEl = $("puzzle-time");
    const barEl = $("puzzle-timebar");
    if (timeEl) {
      timeEl.textContent = remaining.toFixed(1) + "s";
      timeEl.className = remaining <= 5 ? "red" : "amber";
    }
    if (barEl) barEl.style.width = Math.min(100, (remaining / Math.max(1, a.time_max)) * 100) + "%";
    if (remaining <= 0) {
      stopPuzzleTimer();
      refreshState().then(data => applyResult(data)).catch(() => {});
    }
  }, 100);
}
function stopPuzzleTimer() {
  if (G.puzzleTimer) { clearInterval(G.puzzleTimer); G.puzzleTimer = null; }
}

// ---------- Signal Sequence -----------------------------------------------------------

function renderSignalSequence(a) {
  if (a.status !== "active") return puzzleEndPanel(a);
  const disabled = G.signalPlaying;
  let html = puzzleHeader(a) +
    '<div class="flex mb" style="justify-content:space-between"><span>Lives: <span class="red">' + a.lives_left +
    "</span> / " + a.lives_max + "</span><span>Signal: <span class=\"green\">" + a.position + " / " +
    a.sequence.length + "</span></span></div>" +
    '<div id="signal-display" class="signal-display">Watch the sequence…</div>' +
    '<div class="signal-grid">';
  for (let i = 0; i < a.colors; i++) {
    html += '<button class="signal-btn signal-color-' + i + (a.hint === i ? " hint" : "") +
      '" data-action="signal" data-value="' + i + '"' + (disabled ? " disabled" : "") + ">" + (i + 1) + "</button>";
  }
  html += "</div>";
  if (a.hint !== null && a.hint !== undefined) {
    html += '<p class="center amber small">Hint: next signal is color ' + (a.hint + 1) + ".</p>";
  }
  html += '<div class="flex mt" style="justify-content:center;gap:6px">' +
    actionButton("replay", "🔂 Replay (" + a.replays_left + ")", {}, "small", disabled || a.replays_left <= 0) +
    hintButton(disabled) + consumableButton("replay", "🔂 Replay Chip", disabled) +
    consumableButton("extra_life", "❤️ Extra Life", disabled) +
    consumableButton("life_plus", "💚 +2 Lives", disabled, true) +
    consumableButton("slow_motion", "🐢 +300ms", disabled) +
    consumableButton("slow_plus", "🐌 +600ms", disabled, true) +
    consumableButton("overclock", "🧨 Overclock", disabled) +
    "</div>" + '<div class="center mt">' + actionButton("abandon", "Abandon", {}, "small danger") + "</div>";
  return html;
}

function maybePlaySignal(a) {
  if (!a || a.type !== "signal_sequence" || a.status !== "active") return;
  if (G.signalPlaying || G.signalPlayedId === a.playback_id) return;
  G.signalPlayedId = a.playback_id;
  playSignalSequence(a);
}

async function playSignalSequence(a) {
  const playbackId = a.playback_id;
  G.signalPlaying = true;
  renderPuzzle();
  for (let i = 0; i < a.sequence.length; i++) {
    const current = G.state && G.state.active;
    if (!current || current.playback_id !== playbackId || current.status !== "active") {
      G.signalPlaying = false;
      return;
    }
    await sleep(Math.max(120, a.speed_ms * 0.55));
    const display = $("signal-display");
    if (display) {
      display.className = "signal-display active signal-color-" + a.sequence[i];
      display.textContent = "● SIGNAL " + (i + 1);
    }
    await sleep(Math.max(100, a.speed_ms * 0.45));
    const clear = $("signal-display");
    if (clear) { clear.className = "signal-display"; clear.textContent = "…"; }
  }
  G.signalPlaying = false;
  if (G.currentTab === "puzzle") renderPuzzle();
}

async function signalInput(value) {
  if (G.signalPlaying) { toast("Watch the playback first.", true); return; }
  await runAction("/api/puzzle/signal", { value });
}

// ---------- Circuit Route -------------------------------------------------------------

const CIRCUIT_SYMBOLS = ["·", "╵", "╶", "└", "╷", "│", "┌", "├", "╴", "┘", "─", "┴", "┐", "┤", "┬", "┼"];

function circuitDirections(mask) {
  const names = { 1: "N", 2: "E", 4: "S", 8: "W" };
  return [1, 2, 4, 8].filter(bit => mask & bit).map(bit => names[bit]).join("") || "none";
}

function renderCircuitRoute(a) {
  if (a.status !== "active") return puzzleEndPanel(a);
  const powered = new Set((a.powered || []).map(cell => cell.join(",")));
  const links = a.links || [];
  const fixedEndpoints = new Set((a.fixed_endpoints || [[0, 0], [a.size - 1, a.size - 1]]).map(cell => cell.join(",")));
  const blockedCells = new Set((a.blocked || []).map(cell => cell.join(",")));
  let html = puzzleHeader(a) + '<div class="mb">Moves left: <span class="green" style="font-size:1.1rem">' +
    a.turns_left + "</span> / " + a.turns_max + "</div>" +
    '<div class="pg-goal">Connect <span class="green">SOURCE</span> (top-left) to <span class="amber">SINK</span> (bottom-right) with one continuous route.<br>' +
    '<span class="small dim">Click an ordinary tile to rotate it clockwise. <b>SOURCE and SINK are fixed endpoints</b>: never rotate them, and a neighbouring tile only needs to point toward the endpoint. Between two ordinary tiles, both must point at each other. Straight ─ and │ tiles rotate too. <b>Dashed × cells are blocked</b> and cannot be used. Routes are long; alternate routes count, but blocked cells never do.</span></div>' +
    '<div class="small dim">Generated route length: <b>' + (a.route_length || 0) + "</b> cells · Blocked cells: <b>" + blockedCells.size + "</b></div>";
  const n = a.size;
  const cells = [];
  for (let r = 0; r < n; r++) {
    for (let c = 0; c < n; c++) {
      const isHint = a.hint && a.hint[0] === r && a.hint[1] === c;
      const key = r + "," + c;
      const isPowered = powered.has(key);
      const isSource = r === 0 && c === 0;
      const isSink = r === n - 1 && c === n - 1;
      const isFixed = fixedEndpoints.has(key) || isSource || isSink;
      const isBlocked = blockedCells.has(key);
      const linkMask = (links[r] && links[r][c]) || 0;
      let cls = "circuit-cell" + (isHint ? " hint" : "") + (isPowered ? " powered" : "") +
        (linkMask ? " linked" : "") + (isFixed ? " fixed" : "") + (isBlocked ? " blocked" : "");
      if (isSource) cls += " source";
      if (isSink) cls += " sink";
      const title = isBlocked ? "Row " + (r + 1) + ", column " + (c + 1) + " · BLOCKED; cannot rotate or connect" :
        isFixed ?
          (isSource ? "SOURCE" : "SINK") + " · fixed endpoint; usable links: " + circuitDirections(linkMask) :
          "Row " + (r + 1) + ", column " + (c + 1) + " · open: " + circuitDirections(a.grid[r][c]) +
            " · usable reciprocal links: " + circuitDirections(linkMask);
      const content = isBlocked ? '<span class="circuit-blocked-mark">×</span>' : isFixed ?
        '<span class="circuit-endpoint-mark">' + (isSource ? "●" : "■") + "</span>" +
          '<span class="circuit-endpoint-label">' + (isSource ? "SOURCE" : "SINK") + "</span>" :
        CIRCUIT_SYMBOLS[a.grid[r][c]];
      cells.push('<button class="' + cls + '" data-action="rotate" data-r="' + r + '" data-c="' + c +
        '" data-powered="' + isPowered + '" data-links="' + linkMask + '" data-fixed="' + isFixed +
        '" data-blocked="' + isBlocked + '" aria-disabled="' + (isFixed || isBlocked) +
        '" aria-label="' + esc(title) + '" title="' + esc(title) + '"' + (isBlocked ? " disabled" : "") + ">" +
        content + "</button>");
    }
  }
  const routeStatus = a.connected ? '<span class="green">✓ ROUTE CONNECTED — SINK reached</span>' :
    '<span class="amber">Route not complete yet</span>';
  html += '<div class="circuit-grid" style="grid-template-columns:repeat(' + n + ',1fr)">' + cells.join("") + "</div>" +
    '<div class="circuit-status small">' + routeStatus + " · " + powered.size + " powered cells · " +
    (a.link_count || 0) + " usable links</div>" +
    '<div class="circuit-legend small dim"><span class="circuit-legend-powered">■</span> powered from SOURCE ' +
    '<span class="circuit-legend-linked">■</span> linked, not yet powered ' +
    '<span class="circuit-legend-sink">■</span> fixed SINK ' +
    '<span class="circuit-legend-blocked">×</span> blocked</div>' +
    '<div class="flex mt" style="justify-content:center;gap:6px">' + hintButton(false) +
    consumableButton("undo", "↩️ Undo", false) + consumableButton("extra_turn", "🔁 +2 Moves", false) +
    consumableButton("turn_plus", "🔋 +4 Moves", false, true) +
    consumableButton("overclock", "🧨 Overclock", false) + "</div>" +
    '<div class="center mt">' + actionButton("abandon", "Abandon", {}, "small danger") + "</div>";
  return html;
}

async function rotateTile(r, c) {
  const a = G.state && G.state.active;
  if (a && a.type === "circuit_route" && ((r === 0 && c === 0) || (r === a.size - 1 && c === a.size - 1))) {
    toast("SOURCE and SINK are fixed endpoints. Rotate an ordinary tile instead.");
    return;
  }
  if (a && a.type === "circuit_route" && (a.blocked || []).some(cell => cell[0] === r && cell[1] === c)) {
    toast("Blocked cells cannot be rotated or used in a route.", true);
    return;
  }
  await runAction("/api/puzzle/rotate", { r, c });
}

// ---------- Logic Lock -----------------------------------------------------------------

function renderLogicLock(a) {
  if (a.status !== "active") return puzzleEndPanel(a);
  let html = puzzleHeader(a) + '<div class="mb">Attempts left: <span class="green" style="font-size:1.1rem">' +
    a.turns_left + "</span> / " + a.turns_max + "</div>" +
    '<p class="small dim">Choose one gate per slot. The chain starts with input 1; each gate combines the current value with the next input. Submit to test all rows.</p>';
  html += '<div class="logic-slots">';
  for (let i = 0; i < a.gates_count; i++) {
    html += '<label>Gate ' + (i + 1) + '<select data-logic-slot="' + i + '">';
    a.options.forEach(option => {
      html += '<option value="' + esc(option) + '"' + (a.current_gates && a.current_gates[i] === option ? " selected" : "") + ">" +
        esc(option) + "</option>";
    });
    html += "</select></label>";
  }
  html += "</div>" + actionButton("logic-submit", "▶ Test configuration", {}, "primary block mt") +
    '<div class="flex mt" style="gap:6px">' + hintButton(false) + consumableButton("extra_turn", "🔁 +2 Attempts", false) +
    consumableButton("turn_plus", "🔋 +4 Attempts", false, true) +
    consumableButton("overclock", "🧨 Overclock", false) + "</div>";
  if (a.hint) html += '<p class="amber small">Hint: gate ' + (a.hint.slot + 1) + " should be <b>" + esc(a.hint.gate) + "</b>.</p>";
  html += '<div class="mt"><h3 class="small blue">Required truth table</h3><div style="overflow-x:auto"><table class="admin"><thead><tr><th>Inputs</th><th>Output</th></tr></thead><tbody>' +
    a.table.map(row => "<tr><td data-label=\"Inputs\">" + esc(row.inputs.join(", ")) + "</td><td data-label=\"Output\" class=\"amber\">" +
      row.output + "</td></tr>").join("") + "</tbody></table></div></div>";
  if (a.history && a.history.length) {
    html += '<div class="mt"><h3 class="small blue">Previous tests</h3>' + a.history.slice(-5).reverse().map((h, idx) =>
      '<div class="card small"><b>' + h.matches + " / " + h.total + " rows correct</b> · " + esc(h.gates.join(" → ")) + "</div>").join("") + "</div>";
  }
  html += '<div class="center mt">' + actionButton("abandon", "Abandon", {}, "small danger") + "</div>";
  return html;
}

async function submitLogic() {
  const selects = Array.from(document.querySelectorAll("[data-logic-slot]"));
  selects.sort((a, b) => Number(a.dataset.logicSlot) - Number(b.dataset.logicSlot));
  const gates = selects.map(select => select.value);
  await runAction("/api/puzzle/logic", { gates });
}

// ---------- Packet Path -----------------------------------------------------------------

function packetCellText(a, r, c) {
  const key = r + "," + c;
  if (a.position[0] === r && a.position[1] === c) return "P";
  if (a.goal[0] === r && a.goal[1] === c) return "★";
  if (a.revealed && a.revealed[key] === "honeypot") return "🍯";
  if (a.revealed && a.revealed[key] === "safe") return "✓";
  if (a.clues && a.clues[key] !== undefined) return String(a.clues[key]);
  return "?";
}

function renderPacketPath(a) {
  if (a.status !== "active") return puzzleEndPanel(a);
  let html = puzzleHeader(a) + '<div class="flex mb" style="justify-content:space-between"><span>Moves: <span class="green">' +
    a.turns_left + "</span> / " + a.turns_max + "</span><span>Scans: <span class=\"blue\">" + a.scans_left +
    "</span> / " + a.scans_max + "</span><span>Shield: <span class=\"amber\">" + a.shield + "</span></span></div>" +
    '<p class="small dim">Move orthogonally from P to ★. Scan nodes to reveal danger and adjacent honeypot counts. A honeypot ends the run unless you have a shield.</p>' +
    '<div class="flex mb" style="justify-content:center">' +
    actionButton("packet-mode", "🚶 Move", { mode: "move" }, G.packetMode === "move" ? "primary" : "") +
    actionButton("packet-mode", "🔎 Scan", { mode: "scan" }, G.packetMode === "scan" ? "primary" : "") + "</div>";
  const n = a.size;
  const cells = [];
  for (let r = 0; r < n; r++) {
    for (let c = 0; c < n; c++) {
      const key = r + "," + c;
      let cls = "packet-cell";
      if (a.position[0] === r && a.position[1] === c) cls += " current";
      if (a.goal[0] === r && a.goal[1] === c) cls += " goal";
      if (a.revealed && a.revealed[key] === "honeypot") cls += " danger";
      if (a.revealed && a.revealed[key] === "safe") cls += " safe";
      if (a.hint && a.hint[0] === r && a.hint[1] === c) cls += " hint";
      cells.push('<button class="' + cls + '" data-action="packet" data-r="' + r + '" data-c="' + c + '">' +
        packetCellText(a, r, c) + "</button>");
    }
  }
  html += '<div class="packet-grid" style="grid-template-columns:repeat(' + n + ',1fr)">' + cells.join("") + "</div>" +
    '<div class="flex mt" style="justify-content:center;gap:6px">' + hintButton(false) +
    consumableButton("deep_scan", "🔎 +2 Scans", false) + consumableButton("decoy", "🛡️ Shield", false) +
    consumableButton("scan_plus", "🛰️ +4 Scans", false, true) +
    consumableButton("extra_turn", "🔁 +2 Moves", false) +
    consumableButton("turn_plus", "🔋 +4 Moves", false, true) +
    consumableButton("overclock", "🧨 Overclock", false) + "</div>" +
    '<div class="center mt">' + actionButton("abandon", "Abandon", {}, "small danger") + "</div>";
  return html;
}

async function packetAction(r, c) {
  await runAction("/api/puzzle/packet", { r, c, mode: G.packetMode });
}

// ---------- puzzle dispatcher -----------------------------------------------------------

function renderPuzzle() {
  const s = G.state;
  const container = $("puzzle-content");
  const a = s && s.active;
  const oldHistory = container.querySelector("[data-cc-history]");
  const historyState = oldHistory ? {
    session: oldHistory.dataset.session,
    scrollTop: oldHistory.scrollTop,
    atBottom: oldHistory.scrollHeight - oldHistory.scrollTop - oldHistory.clientHeight < 4,
  } : null;
  const pageScroll = window.scrollY;
  stopPuzzleTimer();
  if (!a) {
    G.ccSelection = [];
    container.innerHTML = '<p class="dim">No active puzzle. Pick a target first.</p>' +
      actionButton("go-targets", "→ Browse targets", {}, "primary mt");
    return;
  }
  if (a.type === "code_crack") {
    container.innerHTML = renderCodeCrack(a);
    renderCcDisplay();
    const newHistory = container.querySelector("[data-cc-history]");
    const sameSession = !!(historyState && historyState.session && historyState.session !== "0" &&
      historyState.session === String(a.started_at || 0));
    if (newHistory) {
      if (sameSession && !historyState.atBottom) newHistory.scrollTop = historyState.scrollTop;
      else newHistory.scrollTop = newHistory.scrollHeight;
    }
    if (sameSession) window.scrollTo(0, pageScroll);
  }
  else if (a.type === "grid_breach") container.innerHTML = renderGridBreach(a);
  else if (a.type === "signal_sequence") {
    container.innerHTML = renderSignalSequence(a);
    maybePlaySignal(a);
  } else if (a.type === "circuit_route") container.innerHTML = renderCircuitRoute(a);
  else if (a.type === "logic_lock") container.innerHTML = renderLogicLock(a);
  else if (a.type === "packet_path") container.innerHTML = renderPacketPath(a);
  else container.innerHTML = '<p class="dim">Unknown puzzle type.</p>';
  if (["code_crack", "grid_breach"].includes(a.type) && a.status === "active") startPuzzleTimer();
}

// ---------- skills ----------------------------------------------------------------------

function puzzleColor(ptype) {
  const fernanda = document.documentElement.dataset.theme === "fernanda";
  const palette = fernanda ? FERNANDA_PUZZLE_COLORS : PUZZLE_COLORS;
  return palette[ptype] || (fernanda ? "#68647e" : "#6a8a6a");
}

function puzzleDot(ptype) {
  const def = G.content && G.content.puzzle_types ? G.content.puzzle_types[ptype] : null;
  if (!def) return "";
  const name = def.name || ptype;
  return '<span class="puzzle-dot" data-puzzle="' + esc(ptype) + '" style="--puzzle-color:' +
    esc(puzzleColor(ptype)) + '" role="img" aria-label="' + esc(name) +
    '" title="' + esc(name) + '"></span>';
}

function puzzleApplicability(puzzles, label) {
  const available = G.content && G.content.puzzle_types ? Object.keys(G.content.puzzle_types) : [];
  const types = available.filter(ptype => (puzzles || []).includes(ptype));
  if (!types.length) return "";
  return '<div class="puzzle-applicability" data-puzzles="' + esc(types.join(" ")) + '">' +
    '<span class="small dim">' + esc(label || "Works on") + ':</span><span class="puzzle-dots">' +
    types.map(puzzleDot).join("") + "</span></div>";
}

function puzzleMatchesFilter(puzzles) {
  return !G.puzzleFilter || (puzzles || []).includes(G.puzzleFilter);
}

function renderPuzzleLegend(id) {
  const container = $(id);
  if (!container) return;
  const types = G.content && G.content.puzzle_types ? Object.keys(G.content.puzzle_types) : [];
  if (G.puzzleFilter && !types.includes(G.puzzleFilter)) G.puzzleFilter = "";
  const selected = G.puzzleFilter;
  const selectedDef = selected ? G.content.puzzle_types[selected] : null;
  container.innerHTML = '<div class="puzzle-legend-header"><div class="small dim puzzle-legend-title">Puzzle colors — click to filter:</div>' +
    actionButton("clear-puzzle-filter", "↺ Show all", {}, "small puzzle-filter-clear" + (selected ? "" : " hidden"), false) +
    '</div><div class="puzzle-legend-items">' + types.map(ptype => {
      const def = G.content.puzzle_types[ptype];
      const active = selected === ptype;
      return '<button type="button" class="puzzle-legend-item' + (active ? " selected" : "") +
        '" data-action="filter-puzzle" data-puzzle="' + esc(ptype) + '" aria-pressed="' + active +
        '" aria-label="Toggle filter for ' + esc(def.name) + '" title="Toggle filter for ' + esc(def.name) +
        '" style="--puzzle-color:' + esc(puzzleColor(ptype)) + '">' +
        puzzleDot(ptype) + "<span>" + esc(def.icon) + " " + esc(def.name) + "</span></button>";
    }).join("") + "</div>" +
    (selected ? '<div class="small dim puzzle-filter-status">Showing only <b>' + esc(selectedDef.name) +
      "</b>. Click the color again or <b>Show all</b> to reset.</div>" : "");
}

function isPuzzleUnlocked(ptype) {
  const def = G.content.puzzle_types[ptype];
  return !def.research || (G.state.research || []).includes(def.research);
}

function skillRow(id, skill) {
  const s = G.state;
  const rank = (s.skills || {})[id] || 0;
  const maxed = rank >= skill.max_rank;
  const locked = s.resources.level < (skill.unlock_level || 1);
  const labels = { scavenger: "Drops on", specialist: "Chosen puzzle", efficient: "Consumables on" };
  let pips = "";
  for (let i = 0; i < skill.max_rank; i++) pips += '<span class="skill-pip' + (i < rank ? " filled" : "") + '"></span>';
  let button;
  if (locked) button = actionButton("", "🔒 lv " + skill.unlock_level, {}, "small", true);
  else if (maxed) button = actionButton("", "MAX", {}, "small", true);
  else button = actionButton("skill", "Upgrade (1 SP)", { id }, "small primary", s.skill_points <= 0);
  return '<div class="skill-row" data-skill-id="' + esc(id) + '"><div class="sinfo"><div class="sname">' +
    esc(skill.icon) + " " + esc(skill.name) + ' <span class="dim small">rank ' + rank + "/" + skill.max_rank +
    '</span></div><div class="sdesc">' + esc(skill.desc) + "</div>" +
    puzzleApplicability(skill.puzzles, labels[id] || "Works on") +
    '<div class="skill-pips">' + pips + "</div></div>" + button + "</div>";
}

function renderSkills() {
  const s = G.state;
  renderPuzzleLegend("skills-puzzle-legend");
  $("skills-sp").textContent = s.skill_points;
  const skills = G.content ? G.content.skills : {};
  const skillIds = Object.keys(skills).filter(id => puzzleMatchesFilter(skills[id].puzzles));
  $("skills-list").innerHTML = skillIds.length ? skillIds.map(id => skillRow(id, skills[id])).join("") :
    '<p class="dim center mt">No skills match this filter.</p>';
  const rank = (s.skills || {}).specialist || 0;
  if (!rank) {
    $("specialization-content").innerHTML = '<p class="dim">Unlock the Specialist skill to choose one puzzle type for a focused budget boost.</p>';
    return;
  }
  const currentDef = s.specialization ? G.content.puzzle_types[s.specialization] : null;
  const current = currentDef ? puzzleDot(s.specialization) + " " + esc(currentDef.name) : esc(s.specialization || "none");
  const choices = Object.keys(G.content.puzzle_types).filter(ptype =>
    isPuzzleUnlocked(ptype) && puzzleMatchesFilter([ptype]));
  let html = '<p>Specialist rank ' + rank + ". Current: <b>" + current + "</b></p>";
  if (!choices.length) {
    html += '<p class="dim">No unlocked puzzle matches this filter.</p>';
  } else {
    html += '<div class="flex mt">';
    choices.forEach(ptype => {
      const def = G.content.puzzle_types[ptype];
      html += actionButton("specialize", puzzleDot(ptype) + " " + esc(def.icon) + " " + esc(def.name), { type: ptype },
        s.specialization === ptype ? "primary" : "small", false);
    });
    html += "</div>";
  }
  $("specialization-content").innerHTML = html;
}

async function upgradeSkill(id) { await runAction("/api/skill/upgrade", { skill_id: id }); }

// ---------- research ---------------------------------------------------------------------

function renderResearch() {
  const container = $("research-list");
  if (!G.researchItems.length) { container.innerHTML = '<p class="dim">Loading research…</p>'; return; }
  const items = G.researchItems;
  const kindLabels = { puzzle: "Puzzle", modifier: "Target modifier", blueprint: "Blueprint", upgrade: "Repeatable" };
  const groups = [
    { id: "upgrade", kinds: ["upgrade"], title: "// REPEATABLE UPGRADES",
      desc: "Every rank is permanent. The next rank costs more data and requires a higher player level; current and next effects are shown on each card." },
    { id: "unlock", kinds: ["puzzle", "modifier"], title: "// PUZZLE & TARGET UNLOCKS",
      desc: "One-time unlocks add new puzzle types or optional high-risk target modifiers. Existing normal targets remain available." },
    { id: "blueprint", kinds: ["blueprint"], title: "// CONSUMABLE BLUEPRINTS",
      desc: "One-time unlocks allow an item in the Shop, crafting and random drops. Every blueprint item remains single-use." },
  ];
  const matches = item => G.researchFilter === "all" ||
    (G.researchFilter === "unlock" ? (item.kind === "puzzle" || item.kind === "modifier") : item.kind === G.researchFilter);
  const oneTime = items.filter(item => !item.repeatable);
  const upgrades = items.filter(item => item.repeatable);
  const unlocked = oneTime.filter(item => item.researched).length;
  const ranks = upgrades.reduce((total, item) => total + item.rank, 0);
  const maxRanks = upgrades.reduce((total, item) => total + item.max_rank, 0);
  if ($("research-summary")) {
    $("research-summary").innerHTML = '<b>' + unlocked + "/" + oneTime.length + "</b> one-time unlocks · <b>" +
      ranks + "/" + maxRanks + "</b> upgrade ranks · <b>" + fmt(G.state.resources.data) + "</b> data available";
  }
  document.querySelectorAll('[data-action="research-filter"]').forEach(button => {
    const selected = button.dataset.filter === G.researchFilter;
    button.classList.toggle("active", selected);
    button.setAttribute("aria-pressed", selected);
  });
  let html = "";
  groups.forEach(group => {
    if (G.researchFilter !== "all" && G.researchFilter !== group.id) return;
    const groupItems = items.filter(item => group.kinds.includes(item.kind) && matches(item));
    if (!groupItems.length) return;
    html += '<section class="research-group" data-research-group="' + group.id + '"><h3>' + group.title + "</h3>" +
      '<p class="small dim">' + group.desc + "</p>" + groupItems.map(item => {
        const maxed = item.maxed;
        const button = maxed ? actionButton("", item.repeatable ? "✓ Max rank" : "✓ Researched", {}, "small", true) :
          actionButton("research", item.repeatable ? "Upgrade" : "Research", { id: item.id }, "small primary",
            !item.level_ok || !item.affordable);
        const rankText = item.repeatable ? "Rank " + item.rank + "/" + item.max_rank :
          (item.researched ? "Unlocked" : "One-time unlock");
        let pips = "";
        if (item.repeatable) {
          pips = '<div class="skill-pips research-pips" aria-label="Rank ' + item.rank + " of " + item.max_rank + '">';
          for (let index = 0; index < item.max_rank; index++) {
            pips += '<span class="skill-pip' + (index < item.rank ? " filled" : "") + '"></span>';
          }
          pips += "</div>";
        }
        const requirements = maxed ? '<span class="green">Maximum reached</span>' :
          '<span class="' + (item.level_ok ? "dim" : "red") + '">Level ' + item.level + "</span>" +
          '<span class="' + (item.affordable ? "amber" : "red") + '">' + fmt(item.data) + " data</span>";
        return '<div class="card research-card" data-research-id="' + esc(item.id) + '">' +
          '<div class="row"><span class="title">' + esc(item.name) + '</span><span class="tag ' +
          (maxed ? "green" : (item.repeatable ? "blue" : "dim")) + '">' + esc(kindLabels[item.kind] || item.kind) + "</span></div>" +
          '<div class="small dim research-rank-line">' + rankText + "</div>" +
          '<div class="desc">' + esc(item.desc) + "</div>" +
          '<div class="research-effect"><b>' + (item.repeatable ? "Current effect" : "What it does") + ":</b> " +
          esc(item.current_effect || item.effect) + "</div>" +
          (item.next_effect ? '<div class="research-next"><b>Next rank:</b> ' + esc(item.next_effect) + "</div>" : "") +
          pips + '<div class="row research-buy-row"><div class="research-requirements">' + requirements + "</div>" +
          button + "</div></div>";
      }).join("") + "</section>";
  });
  container.innerHTML = html || '<p class="dim center mt">No research matches this filter.</p>';
}

async function researchItem(id) {
  const data = await runAction("/api/research", { item_id: id });
  if (data && data.ok) { await refreshResearch(); render(); }
}

// ---------- gear, titles and cosmetics -----------------------------------------------------

function renderGear() {
  const s = G.state;
  const cons = s.consumables || {};
  const consumables = G.content ? G.content.consumables : {};
  $("consumables-list").innerHTML = Object.keys(consumables).map(id => {
    const item = consumables[id];
    const count = cons[id] || 0;
    return '<div class="card"><div class="row"><span class="title">' + esc(item.icon) + " " + esc(item.name) +
      '</span><span class="tag ' + (count > 0 ? "green" : "dim") + '">×' + count + "</span></div>" +
      '<div class="desc">' + esc(item.desc) + "</div></div>";
  }).join("") + '<p class="dim small">Use consumables from the puzzle screen.</p>';

  const gear = s.gear || [];
  const equipped = s.equipped || [];
  $("gear-list").innerHTML = gear.length ? gear.map(g => {
    const isEquipped = equipped.includes(g.uid);
    return '<div class="card rarity-card rarity-' + esc(g.rarity) + (isEquipped ? " inv-item equipped" : "") + '">' +
      '<div class="row"><span class="rname">' + esc(g.icon) + " " + esc(g.name) + "</span>" +
      '<span class="rarity-tag">' + esc(g.rarity) + "</span></div>" +
      '<div class="desc">' + esc(g.desc) + "</div>" +
      actionButton("gear", isEquipped ? "Unequip" : "Equip", { uid: g.uid }, isEquipped ? "small" : "small primary") + "</div>";
  }).join("") : '<p class="dim small">No permanent gear yet. Solve puzzles, open crypto crates or try Slots.</p>';

  let titles = actionButton("title", "No title", { title: "" }, "small", !s.active_title);
  (s.titles || []).forEach(title => {
    titles += actionButton("title", esc(title), { title }, "small", s.active_title === title);
  });
  $("titles-list").innerHTML = "<p>Select an unlocked title:</p><div class=\"flex\">" + titles + "</div>";
  const cosmetics = G.content ? G.content.cosmetics : [];
  $("cosmetics-list").innerHTML = "<p>Cosmetics:</p>" + cosmetics.map(cosmetic => {
    const owned = (s.cosmetics || []).includes(cosmetic.id);
    return '<div class="skill-row"><div><div class="sname">' + esc(cosmetic.name) + '</div><div class="sdesc">' +
      esc(cosmetic.desc) + "</div></div>" + (owned ? '<span class="tag green">owned</span>' : '<span class="tag dim">locked</span>') + "</div>";
  }).join("") + '<p class="dim small mt">Hacker and Fernanda are always available in the Interface selector at the top. Unlock cosmetic crate themes there too once owned.</p>';
}

async function toggleGear(uid) { await runAction("/api/gear/toggle", { uid }); }

// ---------- shop and crates ----------------------------------------------------------------

function oddsText(crate) {
  return Object.keys(crate.odds).map(key => key.replace("gear_", "") + " " + crate.odds[key] + "%").join(" · ");
}

function slotOddsText(bet) {
  const labels = { nothing: "no prize", consolation: "small credits", break_even: "bet back",
    jackpot: "jackpot", consumable: "consumable", gear_rare: "rare gear", gear_epic: "epic gear", gear_legendary: "legendary gear" };
  return Object.keys(bet.odds).map(key => (labels[key] || key) + " " + bet.odds[key] + "%").join(" · ");
}

function renderShop() {
  const s = G.state;
  renderPuzzleLegend("shop-puzzle-legend");
  const puzzleTypes = G.content && G.content.puzzle_types ? Object.keys(G.content.puzzle_types) : [];
  const items = G.content ? G.content.consumables : {};
  const itemIds = Object.keys(items).filter(id => puzzleMatchesFilter(items[id].puzzles));
  $("shop-list").innerHTML = itemIds.length ? itemIds.map(id => {
    const item = items[id];
    const unlocked = !item.blueprint || (s.research || []).includes(item.blueprint);
    const owned = (s.consumables || {})[id] || 0;
    const craft = (s.craft_costs || {})[id] || item.craft;
    const buyDisabled = !unlocked || s.resources.credits < item.price;
    const craftDisabled = !unlocked || s.resources.credits < craft.credits || s.resources.data < craft.data;
    return '<div class="card" data-shop-item="' + esc(id) + '"><div class="row"><span class="title">' +
      esc(item.icon) + " " + esc(item.name) + "</span>" +
      '<span class="tag amber">' + fmt(item.price) + " cr</span></div>" +
      '<div class="desc">' + esc(item.desc) + "</div>" +
      puzzleApplicability(item.puzzles, "Works on") +
      (!unlocked ? '<div class="small red">Blueprint required in Research.</div>' : "") +
      '<div class="small dim">Owned: ' + owned + " · Craft: " + fmt(craft.credits) + " cr + " + fmt(craft.data) + " data</div>" +
      '<div class="row mt">' + actionButton("buy", "Buy", { item: id }, "small primary", buyDisabled) +
      actionButton("craft", "Craft", { item: id }, "small", craftDisabled) + "</div></div>";
  }).join("") : '<p class="dim center mt">No items match this filter.</p>';

  const crates = G.content ? G.content.crates : {};
  const pity = s.crate_pity || {};
  const weekly = G.crateInfo && G.crateInfo.weekly_cosmetic;
  let html = G.puzzleFilter ? '<p class="small dim puzzle-crate-note">Crates have random rewards and are not filtered.</p>' : "";
  Object.keys(crates).forEach(id => {
    const crate = crates[id];
    html += '<div class="card" data-crate-id="' + esc(id) + '"><div class="row"><span class="title">' +
      esc(crate.icon) + " " + esc(crate.name) + "</span>" +
      '<span class="tag amber">' + crate.price + " ₿</span></div>" +
      '<div class="desc">' + esc(crate.desc) + "</div>" +
      puzzleApplicability(puzzleTypes, "Possible rewards") +
      '<div class="small dim">Odds: ' + esc(oddsText(crate)) + "</div>" +
      '<div class="small dim">Pity: ' + (pity[id] || 0) + " / " + crate.pity + " opens</div>" +
      '<div class="row mt">' + actionButton("crate", "Open crate", { id }, "small primary", s.resources.crypto < crate.price) + "</div></div>";
  });
  if (weekly) html += '<p class="small amber">Weekly featured cosmetic: <b>' + esc(weekly.name) + "</b> — " + esc(weekly.desc) + "</p>";
  $("crates-list").innerHTML = html;
}

async function buyItem(id) { await runAction("/api/shop/buy", { item_id: id }); }
async function craftItem(id) { await runAction("/api/shop/craft", { item_id: id }); }
async function openCrate(id) { await runAction("/api/crates/open", { crate_id: id }); }

// ---------- slots ---------------------------------------------------------------------

function slotSymbols() {
  return (G.content && G.content.slot_symbols) || SLOT_FALLBACK_SYMBOLS;
}
function slotSymbolIds() {
  const configured = G.content && G.content.slot_reel_symbols;
  return Array.isArray(configured) && configured.length ? configured : Object.keys(slotSymbols());
}
function slotSymbol(id) {
  return slotSymbols()[id] || { icon: "?", name: String(id), outcome: null };
}
function slotCellHtml(id) {
  const symbol = slotSymbol(id);
  return '<div class="slot-symbol" data-symbol="' + esc(id) + '" role="img" aria-label="' +
    esc(symbol.name) + '" title="' + esc(symbol.name) + '">' + esc(symbol.icon) + "</div>";
}
function randomSlotReel() {
  const ids = slotSymbolIds();
  return Array.from({ length: 3 }, () => ids[Math.floor(Math.random() * ids.length)]);
}
function makeSlotSpinStrip() {
  const ids = slotSymbolIds();
  const half = Array.from({ length: 6 }, () => ids[Math.floor(Math.random() * ids.length)]);
  return half.concat(half); // duplicated half makes the CSS translate loop seamless
}
function slotPaylineIcons(result, className) {
  const payline = Array.isArray(result.payline) ? result.payline :
    (Array.isArray(result.reels) ? result.reels.map(reel => reel[1]) : []);
  return '<div class="' + esc(className || "slots-modal-payline") + '">' + payline.map(id =>
    '<span class="slots-payline-symbol" data-symbol="' + esc(id) + '" title="' +
    esc(slotSymbol(id).name) + '">' + esc(slotSymbol(id).icon) + "</span>").join("") + "</div>";
}
function updateSlotsStatus() {
  const el = $("slots-status");
  if (!el) return;
  const result = G.slotsResult;
  if (result && !G.gokastPlaying) {
    el.className = "slots-status " + (result.win ? "win" : "lose");
    el.innerHTML = slotPaylineIcons(result, "slots-status-icons") +
      '<div class="' + (result.win ? "green" : "red") + '">' + (result.win ?
        "Three of a kind on the center payline — you won!" :
        "No three of a kind on the center payline. A pair does not pay.") + "</div>";
  } else {
    el.className = "slots-status";
    el.textContent = G.slotsStatus;
  }
}
function renderSlotMachine() {
  const target = $("slots-reels");
  if (!target) return;
  if (!Array.isArray(G.slotsReels) || G.slotsReels.length !== 3) {
    G.slotsReels = [["cherry", "lemon", "bell"], ["lemon", "bell", "cherry"], ["bell", "cherry", "lemon"]];
  }
  target.innerHTML = G.slotsReels.map((reel, index) => {
    const spinning = !!G.slotsSpinning[index];
    const cells = spinning ? (G.slotSpinStrips[index] || reel) : reel;
    return '<div class="slot-reel' + (spinning ? " spinning" : "") + '" data-slot-reel="' + index +
      '" data-spinning="' + spinning + '"><div class="slot-reel-window"><div class="slot-reel-strip' +
      (spinning ? " spinning" : "") + '">' + cells.map(slotCellHtml).join("") + "</div></div></div>";
  }).join("");
  updateSlotsStatus();
}
function renderSlots() {
  const s = G.state;
  renderSlotMachine();
  const bets = G.content ? (G.content.gokast_bets || []) : [];
  const tracking = s.gokast || { plays: 0, jackpots: 0, wagered: 0 };
  const buttons = bets.map(bet => {
    const shortName = bet.name.replace(/ Slots$/, "");
    const label = '<span class="slots-bet-name">▶ ' + esc(shortName) + '</span>' +
      '<span class="slots-bet-price">' + fmt(bet.price) + " cr</span>";
    return '<div class="slots-bet-choice" data-slot-bet-id="' + esc(bet.id) + '">' +
      actionButton("slots", label, { id: bet.id }, "primary slots-bet",
        s.resources.credits < bet.price || G.gokastPlaying) + "</div>";
  }).join("");
  const details = bets.map(bet => {
    const odd = key => esc(String(bet.odds[key] === undefined ? 0 : bet.odds[key])) + "%";
    const gearKeys = Object.keys(bet.odds).filter(key => key.startsWith("gear_"));
    const gearTotal = gearKeys.reduce((total, key) => total + Number(bet.odds[key]), 0);
    const gearText = gearKeys.length ? gearKeys.map(key =>
      key.replace("gear_", "") + " " + odd(key)).join(" · ") : "—";
    const consumableText = bet.odds.consumable === undefined ? "—" : odd("consumable");
    const jackpotText = fmt(bet.jackpot_credits) + " cr" +
      (bet.jackpot_data || bet.jackpot_crypto ? " + " + fmt(bet.jackpot_data) + " data + " +
        esc(String(bet.jackpot_crypto)) + " crypto" : " · credits only");
    return '<div class="slots-bet-detail" data-slot-detail-id="' + esc(bet.id) + '">' +
      '<div class="slots-bet-detail-title"><span>' + esc(bet.icon) + " " + esc(bet.name) + "</span><span>" +
      fmt(bet.price) + " cr</span></div>" +
      '<div class="slots-bet-detail-rows">' +
      "<span>Small prize</span><b>" + fmt(bet.consolation_credits) + " cr · " + odd("consolation") + "</b>" +
      "<span>Stake back</span><b>" + odd("break_even") + "</b>" +
      "<span>Jackpot</span><b>" + odd("jackpot") + " · " + jackpotText + "</b>" +
      "<span>Consumable</span><b>" + consumableText + "</b>" +
      "<span>Permanent gear</span><b>" + (gearKeys.length ? esc(String(Math.round(gearTotal * 100) / 100)) + "% · " + gearText : "—") + "</b>" +
      "<span>No prize</span><b>" + odd("nothing") + "</b>" +
      "</div></div>";
  }).join("");
  let html = '<div class="slots-bet-grid" role="group" aria-label="Choose a stake">' + buttons + "</div>" +
    '<div class="slots-compare-heading">// STAKE DIFFERENCES</div>' +
    '<div class="slots-bet-details">' + details + "</div>" +
    '<p class="small dim slots-tracking">Spins: ' + (tracking.plays || 0) + " · Jackpots: " +
    (tracking.jackpots || 0) + " · Total wagered: " + fmt(tracking.wagered || 0) + " cr</p>";
  if (G.puzzleFilter) html += '<p class="small dim">Slots have random rewards and are not affected by puzzle filters.</p>';
  $("slots-list").innerHTML = html;

  const symbols = slotSymbols();
  $("slots-paytable").innerHTML = Object.keys(symbols).filter(id => symbols[id].outcome).map(id => {
    const symbol = symbols[id];
    const icons = Array.from({ length: 3 }, () => '<span class="slots-paytable-symbol">' +
      esc(symbol.icon) + "</span>").join("");
    return '<div class="slots-paytable-row"><span class="slots-paytable-icons">' + icons + "</span>" +
      '<span><b>' + esc(symbol.name) + "</b><br><span class=\"small dim\">" +
      esc(SLOT_OUTCOME_LABELS[symbol.outcome] || symbol.outcome) + "</span></span></div>";
  }).join("") + '<p class="small dim mt">🍋 Lemon and 🔔 Bell have no prize. Only the center row is evaluated.</p>';
}

async function playSlots(id) {
  if (G.gokastPlaying) return;
  G.pendingResult = null;
  const previousReels = Array.isArray(G.slotsReels) && G.slotsReels.length === 3 ?
    G.slotsReels.map(reel => Array.isArray(reel) ? reel.slice() : reel) : null;
  G.gokastPlaying = true;
  G.slotsResult = null;
  G.slotsReels = [randomSlotReel(), randomSlotReel(), randomSlotReel()];
  G.slotsSpinning = [true, true, true];
  G.slotSpinStrips = [makeSlotSpinStrip(), makeSlotSpinStrip(), makeSlotSpinStrip()];
  G.slotsStatus = "Reels spinning…";
  renderSlots();
  const started = Date.now();
  let completed = null;
  let responseData = null;
  try {
    const data = await api("/api/gokast/play", "POST", { bet_id: id });
    if (!data || data.ok === false || !data.gokast) {
      throw new Error((data && data.error) || "Slots action failed.");
    }
    const result = data.gokast;
    const valid = result && Array.isArray(result.reels) && result.reels.length === 3 &&
      result.reels.every(reel => Array.isArray(reel) && reel.length === 3) &&
      Array.isArray(result.payline) && result.payline.length === 3;
    if (!valid) throw new Error("Slots returned an invalid reel result.");
    responseData = data;
    if (data.state) G.state = data.state;
    const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const minimumSpin = reduced ? 100 : 900;
    await sleep(Math.max(0, minimumSpin - (Date.now() - started)));
    for (let index = 0; index < 3; index++) {
      if (index > 0) await sleep(reduced ? 60 : 500);
      G.slotsReels[index] = result.reels[index].slice();
      G.slotsSpinning[index] = false;
      G.slotsStatus = "Reel " + (index + 1) + " stopped.";
      renderSlotMachine();
    }
    completed = result;
    G.slotsResult = result;
    G.slotsStatus = result.win ? "Center payline winner!" : "No win on the center payline.";
  } catch (error) {
    // A rejected request has no server result; never leave client-random reels
    // presented as though they were the outcome.
    G.slotsReels = previousReels ? previousReels.map(reel => Array.isArray(reel) ? reel.slice() : reel) : null;
    G.slotsResult = null;
    G.slotsStatus = error.message || "Slots action failed.";
    toast(G.slotsStatus, true);
  } finally {
    G.gokastPlaying = false;
    G.slotsSpinning = [false, false, false];
    render();
    if (G.currentTab !== "slots") renderSlotMachine();
  }
  if (completed) {
    if (responseData && (responseData.lost || responseData.reward || responseData.daily ||
        responseData.mastery_unlocked || responseData.mainframe_stage || responseData.mainframe_complete)) {
      G.pendingResult = responseData;
    }
    showSlotsModal(completed);
  }
}

// ---------- operations ---------------------------------------------------------------------

function renderOperations() {
  const s = G.state;
  const daily = s.daily;
  const ptype = G.content.puzzle_types[daily.puzzle_type];
  let dailyHtml = "<p>Today: <b>" + esc(ptype ? ptype.icon + " " + ptype.name : daily.puzzle_type) +
    "</b> · target level " + daily.target_level + "</p>" +
    "<p class=\"small dim\">Players at the same level receive the same fixed-seed puzzle. Best score today: <span class=\"green\">" +
    daily.best_score + "</span></p>" +
    actionButton("daily-start", daily.completed ? "✓ Completed today" : "▶ Start daily", {}, "primary", daily.completed);
  $("daily-content").innerHTML = dailyHtml;

  $("daily-leaderboard").innerHTML = G.dailyLeaders.length ?
    '<div style="overflow-x:auto"><table class="admin"><thead><tr><th>#</th><th>Operator</th><th>Level</th><th>Score</th></tr></thead><tbody>' +
    G.dailyLeaders.map((row, idx) => "<tr><td data-label=\"#\">" + (idx + 1) + "</td><td data-label=\"Operator\">" +
      esc(row.username) + "</td><td data-label=\"Level\">" + row.level + "</td><td data-label=\"Score\" class=\"green\">" +
      row.score + "</td></tr>").join("") + "</tbody></table></div>" : '<p class="dim small">No scores yet today.</p>';

  const mainframe = s.mainframe;
  const stageNames = (mainframe.stages || []).map(id => {
    const def = G.content.puzzle_types[id];
    return def ? def.icon + " " + def.name : id;
  }).join(" → ");
  $("mainframe-content").innerHTML = "<p>Tier <b>" + mainframe.tier + "</b> · " + esc(stageNames) + "</p>" +
    '<p class="small dim">Two stages, ×2.5 final rewards, one attempt per UTC day. Wins: ' + mainframe.wins + "</p>" +
    actionButton("mainframe-start", mainframe.attempted_today ? "Attempt used today" : "▶ Start Mainframe", {}, "danger",
      !mainframe.available || mainframe.attempted_today) +
    (!mainframe.available ? '<p class="small dim mt">Unlocks at level 5.</p>' : "");

  const tiers = G.content.mastery_tiers || [];
  $("mastery-list").innerHTML = Object.keys(G.content.puzzle_types).map(id => {
    const def = G.content.puzzle_types[id];
    const solved = (s.stats.puzzles_solved || {})[id] || 0;
    const tierHtml = tiers.map(tier => {
      const unlocked = (s.mastery || []).includes(id + ":" + tier.count);
      return '<span class="tag ' + (unlocked ? "green" : "dim") + '">' + tier.count + (unlocked ? " ✓" : "") + "</span>";
    }).join("");
    return '<div class="skill-row"><div><div class="sname">' + esc(def.icon) + " " + esc(def.name) +
      '</div><div class="sdesc">' + solved + " solved</div></div><div>" + tierHtml + "</div></div>";
  }).join("");
}

async function startDaily() {
  try {
    const data = await api("/api/daily/start", "POST", {});
    if (!applyStartResponse(data)) return;
    switchTab("puzzle");
    render();
  } catch (e) { toast(e.message, true); }
}
async function startMainframe() {
  try {
    const data = await api("/api/mainframe/start", "POST", {});
    if (!applyStartResponse(data)) return;
    switchTab("puzzle");
    render();
  } catch (e) { toast(e.message, true); }
}

// ---------- modals ------------------------------------------------------------------------

function gearRevealHtml(g) {
  if (!g) return "";
  return '<div class="drop-reveal rarity-' + esc(g.rarity) + '"><div class="drop-icon">' + esc(g.icon) + "</div>" +
    '<div class="drop-rarity">' + esc(g.rarity) + (g.duplicate ? " duplicate" : " gear") + "</div>" +
    '<div class="drop-name">' + esc(g.name) + "</div>" +
    '<div class="drop-desc">' + (g.duplicate ? "Converted to +" + g.data + " data." : esc(g.desc)) + "</div></div>";
}

function levelUpHeroHtml(data, gained) {
  const state = data.state || G.state;
  const newLevel = state.resources.level;
  const oldLevel = Math.max(1, newLevel - gained);
  const totalPoints = Number(state.skill_points) || 0;
  const levelWord = gained === 1 ? "level" : "levels";
  const pointWord = gained === 1 ? "point" : "points";
  const totalWord = totalPoints === 1 ? "point" : "points";
  return '<div class="level-up-hero" data-old-level="' + oldLevel + '" data-new-level="' + newLevel +
    '" data-levels-gained="' + gained + '">' +
    '<div class="level-up-kicker">// LEVEL UP!</div><div class="level-up-icon">▲</div>' +
    '<div class="level-up-levels"><span>LEVEL ' + oldLevel + '</span><span class="level-up-arrow">→</span><strong>LEVEL ' +
    newLevel + "</strong></div>" +
    '<div class="level-up-rewards"><span>+' + gained + " " + levelWord + "</span><strong>+" + gained +
    " skill " + pointWord + "</strong></div>" +
    '<div class="level-up-total">Total available: ' + totalPoints + " skill " + totalWord + "</div></div>";
}

function showRewardModal(data) {
  const r = data.reward || {};
  const levelsGained = Number(r.levels_gained) || 0;
  const levelUp = levelsGained > 0;
  let html = levelUp ? levelUpHeroHtml(data, levelsGained) :
    "<h2>// " + (data.mainframe_complete ? "MAINFRAME COMPLETE" : "REWARD") + "</h2>";
  if (r.credits !== undefined) {
    if (levelUp) {
      html += '<div class="level-up-section-title">' + (data.mainframe_complete ? "MAINFRAME COMPLETE · " : "") +
        'PUZZLE REWARD</div><p class="center small">+' + fmt(r.credits) + " credits · +" + fmt(r.data) +
        " data · +" + fmt(r.xp) + " xp" +
        (r.crypto ? ' · <span class="amber">+' + r.crypto + " ₿</span>" : "") +
        (r.bonus_crypto ? ' · <span class="amber">bonus +' + r.bonus_crypto + " ₿</span>" : "") + "</p>";
    } else {
      html += '<div class="big">+' + fmt(r.credits) + " credits</div>" +
        '<p class="center small">+' + fmt(r.data) + " data · +" + fmt(r.xp) + " xp" +
        (r.crypto ? ' · <span class="amber">+' + r.crypto + " ₿</span>" : "") +
        (r.bonus_crypto ? ' · <span class="amber">bonus +' + r.bonus_crypto + " ₿</span>" : "") + "</p>";
    }
    if (r.reward_mult && r.reward_mult !== 1) html += '<p class="center small amber">Reward multiplier ×' + r.reward_mult + "</p>";
    if (r.hints_used) html += '<p class="center small amber">Hints used: ' + r.hints_used + " · credits & XP ×" +
      Math.round(r.hint_reward_mult * 100) + "%</p>";
    if (r.consumable_drop) html += '<p class="center mt">🎁 Consumable: <b>' + esc(r.consumable_drop) + "</b></p>";
    html += gearRevealHtml(r.gear_drop);
  }
  if (data.daily) {
    html += '<div class="pg-goal"><span class="blue">DAILY COMPLETE</span><br>Score: <b>' + data.daily.score +
      "</b><br><span class=\"small\">+" + data.daily.data + " data · +" + data.daily.crypto + " ₿</span></div>";
  }
  (data.mastery_unlocked || []).forEach(item => {
    html += '<p class="center amber">🏆 Mastery: <b>' + esc(item.title) + "</b> (+" + item.data + " data" +
      (item.crypto ? ", +" + item.crypto + " ₿" : "") + ")</p>";
  });
  if (levelUp) html += '<p class="center small dim">Spend your skill points on the <b>Skills</b> tab.</p>';
  html += actionButton("close-modal", "Continue", {}, "primary block mt");
  showModal(html);
}

function showCrateModal(result) {
  let html = "<h2>// CRATE OPENED</h2>";
  if (result.forced_by_pity) html += '<p class="center amber">Pity timer triggered!</p>';
  if (result.kind === "credits") html += '<div class="big">+' + fmt(result.amount) + " credits</div>";
  else if (result.kind === "data") html += '<div class="big">+' + fmt(result.amount) + " data</div>";
  else if (result.kind === "consumable") html += '<div class="big">' + esc(result.icon) + " " + esc(result.name) + "</div>";
  else if (result.kind === "gear") html += gearRevealHtml(result.gear);
  else if (result.kind === "cosmetic") {
    const cosmetic = result.cosmetic;
    html += '<div class="drop-reveal rarity-epic"><div class="drop-icon">✦</div><div class="drop-rarity">cosmetic</div>' +
      '<div class="drop-name">' + esc(cosmetic.name) + "</div><div class=\"drop-desc\">" +
      (cosmetic.duplicate ? "Duplicate converted to +" + cosmetic.data + " data." : esc(cosmetic.desc)) + "</div></div>";
  }
  html += '<p class="center small dim">Next pity count: ' + result.pity + "</p>" +
    actionButton("close-modal", "Continue", {}, "primary block mt");
  showModal(html);
}

function showSlotsModal(result) {
  let html = "<h2>// " + esc(String(result.name || "Slots").toUpperCase()) + "</h2>" +
    '<p class="center small dim">Stake: ' + fmt(result.spent) + " credits · center payline only</p>" +
    slotPaylineIcons(result, "slots-modal-payline");
  if (result.kind === "nothing") {
    html += '<div class="big red">NO PRIZE</div><p class="center small">No three of a kind on the center payline. A pair does not pay; the stake is lost.</p>';
  } else if (result.outcome === "break_even") {
    html += '<div class="big amber">BET BACK</div><p class="center small">Three matching symbols returned ' + fmt(result.amount) + " credits.</p>";
  } else if (result.kind === "jackpot") {
    html += '<div class="big amber">🎰 JACKPOT!</div><p class="center">Three Lucky Sevens!</p>' +
      '<p class="center">+' + fmt(result.amount) + " credits</p>" +
      (result.data || result.crypto ? '<p class="center small">+' + fmt(result.data) + " data · +" +
        result.crypto + " crypto</p>" : '<p class="center small">Bronze jackpots are credits only.</p>');
  } else if (result.kind === "consumable") {
    html += '<div class="big green">🎁 ' + esc(result.item_name || result.name) + "</div>" +
      '<p class="center small">Three Consumable Cache symbols won one random consumable. It is single-use.</p>';
  } else if (result.kind === "credits") {
    html += '<div class="big green">+' + fmt(result.amount) + " credits</div>" +
      '<p class="center small">Three matching symbols on the center payline.</p>';
  } else if (result.kind === "gear") {
    html += '<p class="center green">Three matching symbols won permanent gear!</p>' + gearRevealHtml(result.gear);
  }
  const net = (result.credit_return || 0) - result.spent;
  html += '<p class="center small dim">Credit balance change: ' + (net >= 0 ? "+" : "") + fmt(net) + " cr</p>" +
    actionButton("close-modal", "Continue", {}, "primary block mt");
  showModal(html);
}

// ---------- tabs and mobile menu ------------------------------------------------------------

function buildMobileMenu() {
  const menu = $("mobile-menu");
  if (!menu) return;
  const tabs = document.querySelectorAll(".tabs button[data-tab]");
  let html = '<div class="mm-header">Navigate</div>';
  tabs.forEach(button => {
    if (button.classList.contains("hidden")) return;
    const key = button.dataset.tab;
    html += '<button data-tab="' + key + '" class="' + (G.currentTab === key ? "active" : "") + '">' +
      esc(TAB_NAMES[key] || button.textContent.trim()) + "</button>";
  });
  menu.innerHTML = html;
}
function toggleMobileMenu() {
  const menu = $("mobile-menu");
  const backdrop = $("mobile-menu-backdrop");
  const button = $("hamburger-btn");
  if (!menu) return;
  const willOpen = menu.classList.contains("hidden");
  if (willOpen) buildMobileMenu();
  menu.classList.toggle("hidden", !willOpen);
  if (backdrop) backdrop.classList.toggle("hidden", !willOpen);
  if (button) button.setAttribute("aria-expanded", willOpen ? "true" : "false");
}
function closeMobileMenu() {
  $("mobile-menu").classList.add("hidden");
  $("mobile-menu-backdrop").classList.add("hidden");
  $("hamburger-btn").setAttribute("aria-expanded", "false");
}

function switchTab(name) {
  G.currentTab = name;
  document.querySelectorAll(".tabs button").forEach(button =>
    button.classList.toggle("active", button.dataset.tab === name));
  document.querySelectorAll(".tab-page").forEach(page =>
    page.classList.toggle("hidden", page.id !== "tab-" + name));
  const current = $("mobile-current");
  if (current) current.textContent = TAB_NAMES[name] || name;
  document.querySelectorAll("#mobile-menu button[data-tab]").forEach(button =>
    button.classList.toggle("active", button.dataset.tab === name));
  closeMobileMenu();
  if (name === "targets") refreshTargets().then(render).catch(() => {});
  if (name === "research") refreshResearch().then(render).catch(() => {});
  if (name === "shop") refreshCrates().then(render).catch(() => {});
  if (name === "operations") refreshDailyLeaderboard().then(render).catch(() => {});
  render();
}

// ---------- global events ---------------------------------------------------------------------

async function handleAction(el) {
  const action = el.dataset.action;
  const d = el.dataset;
  if (action === "toggle-menu") return toggleMobileMenu();
  if (action === "filter-puzzle") {
    const next = d.puzzle || "";
    G.puzzleFilter = G.puzzleFilter === next ? "" : next;
    return render();
  }
  if (action === "clear-puzzle-filter") { G.puzzleFilter = ""; return render(); }
  if (action === "research-filter") { G.researchFilter = d.filter || "all"; return renderResearch(); }
  if (action === "jump-target") return jumpToTarget(d.type);
  if (action === "scroll-targets") return $("available-targets").scrollIntoView({ behavior: "smooth", block: "start" });
  if (action === "go-targets") return switchTab("targets");
  if (action === "go-research") return switchTab("research");
  if (action === "close-modal") return hideModal();
  if (action === "start") return startPuzzle(d.type, Number(d.level), d.modifier);
  if (action === "reroll") return rerollBoard();
  if (action === "scan") return scanTarget(d.key);
  if (action === "cc-pick") return ccPick(d.symbol);
  if (action === "cc-clear") return ccClear();
  if (action === "guess") return submitGuess();
  if (action === "cell") return cellClick(Number(d.r), Number(d.c));
  if (action === "signal") return signalInput(Number(d.value));
  if (action === "replay") return runAction("/api/puzzle/replay", {});
  if (action === "rotate") return rotateTile(Number(d.r), Number(d.c));
  if (action === "logic-submit") return submitLogic();
  if (action === "packet-mode") { G.packetMode = d.mode; return renderPuzzle(); }
  if (action === "packet") return packetAction(Number(d.r), Number(d.c));
  if (action === "hint") return useHint();
  if (action === "consumable") return useConsumable(d.item);
  if (action === "abandon") return abandonPuzzle();
  if (action === "confirm-abandon") return confirmAbandon();
  if (action === "close-puzzle") return closePuzzle();
  if (action === "skill") return upgradeSkill(d.id);
  if (action === "specialize") return runAction("/api/skill/specialize", { puzzle_type: d.type });
  if (action === "respec") {
    showModal("<h2>// RESET ALL SKILLS?</h2><p class=\"small\">Refund every skill point for <b>" + G.state.respec_cost +
      " data</b>? Your specialization is also cleared.</p><div class=\"flex mt\">" +
      actionButton("confirm-respec", "Reset skills", {}, "danger") + actionButton("close-modal", "Cancel", {}, "") + "</div>");
    return;
  }
  if (action === "confirm-respec") { hideModal(); return runAction("/api/skill/respec", {}); }
  if (action === "research") return researchItem(d.id);
  if (action === "gear") return toggleGear(d.uid);
  if (action === "buy") return buyItem(d.item);
  if (action === "craft") return craftItem(d.item);
  if (action === "crate") return openCrate(d.id);
  if (action === "slots" || action === "gokast") return playSlots(d.id);
  if (action === "title") return runAction("/api/title", { title: d.title || "" });
  if (action === "daily-start") return startDaily();
  if (action === "mainframe-start") return startMainframe();
}

document.addEventListener("click", event => {
  const tab = event.target.closest("[data-tab]");
  if (tab) { switchTab(tab.dataset.tab); return; }
  const el = event.target.closest("[data-action]");
  if (!el || el.disabled || !el.dataset.action) return;
  handleAction(el).catch(error => toast(error.message, true));
});

function puzzlePollSignature(active) {
  if (!active) return "";
  const comparable = Object.assign({}, active);
  delete comparable.time_left; // the lightweight timer updates this without a full render
  return JSON.stringify(comparable);
}

// ---------- boot --------------------------------------------------------------------------------

async function boot() {
  $("logout-btn").addEventListener("click", async event => {
    event.preventDefault();
    await api("/api/logout", "POST");
    window.location.href = "/login";
  });
  $("modal-backdrop").addEventListener("click", event => {
    if (event.target === $("modal-backdrop")) hideModal();
  });
  document.addEventListener("keydown", event => {
    if (event.key === "Enter" && G.currentTab === "puzzle" && G.state.active &&
        G.state.active.type === "code_crack") submitGuess();
  });

  $("theme-select").addEventListener("change", async event => {
    const previous = G.state && G.state.theme ? G.state.theme : "hacker";
    const next = event.target.value;
    event.target.disabled = true;
    const data = await runAction("/api/theme", { theme: next });
    if (!data || data.ok === false) {
      event.target.value = previous;
      renderThemePicker();
    }
    event.target.disabled = false;
  });

  await refreshContent();
  // A homepage choice made before login is pending in local storage. Save it
  // before the first render and retain any puzzle settlement in that response.
  let initial = window.BreachTheme ? await window.BreachTheme.sync() : null;
  if (initial && initial.state) G.state = initial.state;
  else initial = await refreshState();
  await refreshTargets();
  render();
  if (G.state.active) switchTab("puzzle");
  // A reconnect can settle a puzzle that became valid while the page was away.
  // Show that initial reward/loss just like a result received during play.
  if (initial.ok === false || initial.reward || initial.lost || initial.daily || initial.mastery_unlocked || initial.mainframe_stage) {
    initial.state = G.state; // do not revert newer target/state data from this boot
    applyResult(initial);
  }
  setInterval(() => {
    const previousSignature = puzzlePollSignature(G.state.active);
    const previousTheme = G.state.theme;
    refreshState().then(data => {
      const changed = previousSignature !== puzzlePollSignature(G.state.active);
      if (data.lost || data.reward || data.daily || data.mastery_unlocked || data.mainframe_stage) { applyResult(data); return; }
      if (previousTheme !== G.state.theme) applyTheme();
      renderResbar();
      renderPuzzleTabButton();
      if (changed && G.currentTab === "puzzle" && !G.signalPlaying) renderPuzzle();
    }).catch(() => {});
  }, 5000);
}

boot();
