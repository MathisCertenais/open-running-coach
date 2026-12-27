"use strict";

/* ------------------------------------------------------------------ *
 *  Coach Running — frontend
 * ------------------------------------------------------------------ */

const state = {
  activities: [],
  selectedId: null,
  loadingActivityId: null,
  listScroll: 0,
  detailFromList: false,
  importFromApp: false,
  fuelFromApp: false,
  moreSubFromApp: false,
  lastMoreSub: null,
  currentView: "activities",
  map: null,
  trackLayer: null,
  legendControl: null,
  heatmapMap: null,
  heatLayer: null,
  heatmapLoaded: false,
  heatmapLoading: false,
  heatmapQueued: false,
  activeTab: "splits",
  currentDetail: null,
  coachingTab: "fitness",
  profile: null,
  accountEmail: "",
  shoes: [],
  shoeEditing: null,
  weights: [],
  coachConfigured: false,
  chatHistory: [],
  plannerWeek: null,
  plannerSessions: [],
  plannerPlan: null,
  plannerLoadStatus: null,
  plannerRaceStatus: null,
  pendingPlanId: null,
  plannerEditing: null,
  shownPlanId: null,
  nutritionLogs: [],
  supplements: [],
  rosterDetailFromList: false,
  rosterLastGrant: null,
  rosterFocusGrant: null,
  rosterSeq: 0,
};

const ACTIVITY_LABELS = {
  running: t("activity.running"),
  trail_running: t("activity.trail"),
  street_running: t("activity.road"),
  track_running: t("activity.track"),
  unknown: t("activity.unknown"),
  cycling: t("activity.cycling"),
  walking: t("activity.walking"),
  hiking: t("activity.hiking"),
  swimming: t("activity.swimming"),
  other: t("activity.other"),
};

const PERIOD_LABELS = {
  weekly: t("period.weekly"),
  monthly: t("period.monthly"),
  yearly: t("period.yearly"),
};
const METRIC_LABELS = {
  distance: t("metric.distance"),
  time: t("metric.time"),
  elevation: t("metric.elevation"),
};

// Deployment mode, stamped on the document by the server (ADR-0010). Server
// mode has no per-user secrets, so the LLM coach and the wger connector are
// not offered at all.
const SERVER_MODE = document.documentElement.dataset.mode === "server";
// Hosted identities allowed to use the local coach carry data-coach="on"
// (ADR-0015). Local mode always offers the coach.
const COACH_ENABLED =
  !SERVER_MODE || document.documentElement.dataset.coach === "on";

// The AI coach leads the Coaching tabs whenever this deployment offers it;
// deployments without the coach keep the load & fitness tab.
if (COACH_ENABLED) state.coachingTab = "coach";

function applyMode() {
  if (!SERVER_MODE) return;
  // The hosted app never talks about local folders or coach.db: swap the
  // storage hints for their server-mode wording (the local dictionary stays
  // the local-mode text).
  const setServerCopy = (selector, html) => {
    const el = $(selector);
    if (el) el.innerHTML = html;
  };
  setServerCopy("#onboarding-lead", t("onboarding.lead_server"));
  setServerCopy(".import-desk-head .view-sub", t("import.sub_server"));
  setServerCopy(".fuel-lead", t("fuel.sub_server"));
  setServerCopy(".fuel-desk-head .view-sub", t("fuel.sub_server"));
  setServerCopy("#drop-running-hint", t("import.running.hint_server"));
  setServerCopy("#drop-nutrition-hint", t("import.nutrition.hint_server"));
  setServerCopy("#drop-workout-hint", t("import.workout.hint_server"));
  if (!COACH_ENABLED) {
    document.querySelectorAll('#coaching-tabs [data-ctab="coach"]').forEach((tab) => {
      tab.remove();
    });
    const homeChat = $("#home-chat-panel");
    if (homeChat) homeChat.classList.add("hidden");
  }
  const wgerPanel = $("#wger-panel");
  if (wgerPanel) wgerPanel.classList.add("hidden");
  const rosterRow = $("#more-roster-row");
  if (rosterRow) rosterRow.classList.remove("hidden");
  if (!COACH_ENABLED && state.coachingTab === "coach") state.coachingTab = "fitness";
}

/* ----------------------------- Helpers ---------------------------- */

function $(sel) { return document.querySelector(sel); }

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

// Server-side detail strings are English unless the endpoint was given ?lang=
// (uploads, report). In French, show the translated fallback rather than raw
// English text (ADR-0011).
function serverError(detail, fallbackKey) {
  if (detail && I18N.lang === "en") return detail;
  return t(fallbackKey);
}

// One locale-aware number format for every figure shown as text: French uses a
// decimal comma, English a point (ADR-0011). Never use it for CSS/SVG geometry
// or API payload values — those keep raw toFixed()/numbers.
function fmtNumber(value, digits = 1) {
  const n = Number(value);
  if (!Number.isFinite(n)) return "—";
  return n.toLocaleString(locale(), {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

function fmtDistance(m) {
  if (m == null) return "—";
  return m >= 1000 ? fmtNumber(m / 1000, 2) + " km" : Math.round(m) + " m";
}

function fmtDuration(s) {
  if (s == null || s <= 0) return "—";
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = Math.round(s % 60);
  if (h > 0) return `${h}h ${String(m).padStart(2, "0")}m`;
  if (m > 0) return `${m}m ${String(sec).padStart(2, "0")}s`;
  return `${sec}s`;
}

// One pace format in both languages: 5:40 /km. Round the total first so
// 299.8 s/km becomes 5:00 /km, never 4:60 /km.
function fmtPaceShort(sPerKm) {
  if (sPerKm == null || sPerKm <= 0) return "—";
  const total = Math.round(sPerKm);
  const m = Math.floor(total / 60);
  const sec = total % 60;
  return `${m}:${String(sec).padStart(2, "0")} /km`;
}

function fmtSpeed(ms) {
  if (ms == null) return "—";
  return fmtNumber(ms * 3.6, 1) + " km/h";
}

function fmtDate(iso) {
  if (!iso) return "";
  // A date-only value is a calendar day, not an instant: parse it locally so
  // a negative timezone never shifts it to the previous day.
  const d = /^\d{4}-\d{2}-\d{2}$/.test(String(iso)) ? parseIsoDay(String(iso)) : new Date(iso);
  if (isNaN(d.getTime())) return "";
  return d.toLocaleDateString(locale(), { weekday: "short", day: "numeric", month: "short", year: "numeric" });
}

function fmtDateTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleDateString(locale(), { weekday: "long", day: "numeric", month: "long", year: "numeric" })
    + " · " + d.toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" });
}

function fmtTime(iso) {
  if (!iso) return "";
  return new Date(iso).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" });
}

function fmtMonth(key) {
  const [y, m] = key.split("-");
  return new Date(parseInt(y, 10), parseInt(m, 10) - 1, 1)
    .toLocaleDateString(locale(), { month: "short", year: "numeric" });
}

function typeLabel(t) { return ACTIVITY_LABELS[t] || t; }

const ZONE_LABELS = {
  "Z1 Recovery": t("zone.z1"),
  "Z2 Endurance": t("zone.z2"),
  "Z3 Tempo": t("zone.z3"),
  "Z4 Threshold": t("zone.z4"),
  "Z5 VO2max": t("zone.z5"),
  "Z6 Sprint": t("zone.z6"),
};
function zoneLabel(name) { return ZONE_LABELS[name] || name; }

function raceLabel(label) {
  if (label === "Half marathon") return t("race.half_marathon");
  if (label === "Marathon") return t("race.marathon");
  return label;
}

const BODY_LABELS = {
  glutes: t("body.glutes"),
  quads: t("body.quads"),
  hamstrings: t("body.hamstrings"),
  calves: t("body.calves"),
  achilles: t("body.achilles"),
  hip: t("body.hip"),
  hip_flexors: t("body.hip_flexors"),
  adductors: t("body.adductors"),
  abductors: t("body.abductors"),
  ankle: t("body.ankle"),
  foot: t("body.foot"),
  core: t("body.core"),
  obliques: t("body.obliques"),
  back: t("body.back"),
  chest: t("body.chest"),
  shoulders: t("body.shoulders"),
  biceps: t("body.biceps"),
  triceps: t("body.triceps"),
  forearms: t("body.forearms"),
  lats: t("body.lats"),
  neck: t("body.neck"),
};
function bodyLabel(value) { return BODY_LABELS[value] || value; }

const LOCATION_LABELS = {
  knee: t("loc.knee"),
  shin: t("loc.shin"),
  calf: t("loc.calf"),
  achilles: t("loc.achilles"),
  foot: t("loc.foot"),
  ankle: t("loc.ankle"),
  hip: t("loc.hip"),
  hamstring: t("loc.hamstring"),
  quad: t("loc.quad"),
  back: t("loc.back"),
  other: t("loc.other"),
};
function locationLabel(value) { return LOCATION_LABELS[value] || value; }

const SIDE_LABELS = {
  left: t("side.left"),
  right: t("side.right"),
  both: t("side.both"),
};
function sideLabel(value) { return SIDE_LABELS[value] || value; }

const SESSION_STATUS_LABELS = {
  planned: t("session.status.planned"),
  completed: t("session.status.completed"),
  skipped: t("session.status.skipped"),
};
function sessionStatusLabel(value) { return SESSION_STATUS_LABELS[value] || value; }

const INJURY_READING_LABELS = {
  "more often than your usual weeks": t("injuries.reading.more"),
  "no different from your usual weeks": t("injuries.reading.same"),
  "not enough history to compare with chance": t("injuries.reading.not_enough"),
  "too few episodes to compare with chance": t("injuries.reading.too_few"),
};
function injuryReading(value) { return INJURY_READING_LABELS[value] || value; }

const INJURY_TREND_LABELS = {
  worse: t("injuries.trend.worse"),
  better: t("injuries.trend.better"),
  same: t("injuries.trend.same"),
};
function injuryTrend(value) { return INJURY_TREND_LABELS[value] || value; }

function verdictLabel(value) {
  if (value === "plausible") return t("injuries.plausible");
  if (value === "coincidence") return t("injuries.coincidence");
  return value;
}

function percentile(values, p) {
  if (!values.length) return 0;
  const sorted = values.slice().sort((a, b) => a - b);
  return sorted[Math.min(sorted.length - 1, Math.floor(p * sorted.length))];
}

/* Speed color scale: green (slow) -> red (fast). */
function speedColor(speed, maxSpeed) {
  if (speed == null || speed <= 0) return "#94a3b8";
  const t = Math.min(1, Math.max(0, speed / maxSpeed));
  const hue = 120 - 120 * t;
  return `hsl(${hue.toFixed(0)}, 80%, 48%)`;
}

/* --------------------------- Navigation --------------------------- */

// Hash routes exist for the five tabs (#/home, #/activities, #/coach, #/plan,
// #/more), the secondary views opened from More (#/more/<view>), and the
// reserved activity detail (#/activity/<id>, which opens Activities until
// selection is wired). switchView pushes one history entry per change so the
// phone back gesture returns to the previous view.
const HASH_BY_VIEW = {
  home: "#/home",
  activities: "#/activities",
  coaching: "#/coach",
  planner: "#/plan",
  more: "#/more",
  import: "#/more/import",
  fuel: "#/more/fuel",
  stats: "#/more/stats",
  records: "#/more/records",
  heatmap: "#/more/heatmap",
  goals: "#/more/goals",
  profile: "#/more/profile",
  roster: "#/more/roster",
};
const VIEW_BY_HASH = {
  "#/home": "home",
  "#/activities": "activities",
  "#/coach": "coaching",
  "#/plan": "planner",
  "#/more": "more",
  "#/more/import": "import",
  "#/more/fuel": "fuel",
  "#/more/stats": "stats",
  "#/more/records": "records",
  "#/more/heatmap": "heatmap",
  "#/more/goals": "goals",
  "#/more/profile": "profile",
  "#/more/roster": "roster",
};
const PRIMARY_TABS = ["home", "activities", "coaching", "planner"];
// Views reached from More: on phones each carries a detail-style header whose
// round back button returns to history, or lands on More for a deep link.
const MORE_SUBVIEWS = ["import", "fuel", "stats", "records", "heatmap", "goals", "profile", "roster"];
const APPBAR_TITLE_KEYS = {
  home: "tab.today",
  activities: "tab.activities",
  coaching: "tab.coaching",
  planner: "tab.plan",
  more: "tab.more",
  import: "nav.import",
  fuel: "nav.fuel",
  stats: "nav.stats",
  records: "nav.records",
  heatmap: "nav.heatmap",
  goals: "nav.goals",
  profile: "nav.profile",
  roster: "nav.roster",
};
const DESKTOP_MQ = window.matchMedia("(min-width: 1024px)");

function switchView(name, opts = {}) {
  // The roster only exists in a hosted deployment (ADR-0010, ADR-0014).
  if (name === "roster" && !SERVER_MODE) return;
  state.currentView = name;
  document.querySelectorAll(".view").forEach((v) => v.classList.add("hidden"));
  document.querySelectorAll(".nav-btn").forEach((b) => {
    const active = b.dataset.view === name;
    b.classList.toggle("active", active);
    if (active) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  const view = document.getElementById("view-" + name);
  if (view) view.classList.remove("hidden");
  if (name === "import") state.importFromApp = !opts.fromRoute;
  if (name === "fuel") state.fuelFromApp = !opts.fromRoute;
  if (MORE_SUBVIEWS.includes(name)) {
    state.moreSubFromApp = !opts.fromRoute;
    if (!opts.fromRoute) state.lastMoreSub = name;
  } else if (name !== "more") {
    state.lastMoreSub = null;
  }
  updateMobileShell(name);
  syncHash(name, opts);

  if (name === "home") showHome();
  if (name === "heatmap") showHeatmap();
  if (name === "records") loadRecords();
  if (name === "stats") loadMonthly();
  if (name === "goals") loadGoals();
  if (name === "coaching") loadCoaching();
  if (name === "profile") loadProfile();
  if (name === "roster") loadRoster();
  if (name === "planner") showPlanner();
  if (name === "fuel") showFuel();
  if (name === "activities") enterActivities(opts);
  if (name === "activities" && state.map) setTimeout(() => state.map.invalidateSize(), 50);
  // Phones: opening a More sub-view hides the row that had focus, so hand the
  // keyboard to the new view's back button instead of letting focus drop to body.
  if (!DESKTOP_MQ.matches && !opts.fromRoute && MORE_SUBVIEWS.includes(name)) {
    const back = document.querySelector(`#view-${name} .m-detail-back`);
    if (back) back.focus({ preventScroll: true });
  }
}

// Keep the mobile app bar and bottom tabs in sync with the visible view.
// Every secondary view highlights "More", which is where it is reached from.
function updateMobileShell(name) {
  // Today, More and Import replace the mobile app bar with their in-view hero
  // (CSS keys on this); Coaching and the activity detail have their own headers.
  document.body.classList.toggle("is-home", name === "home");
  document.body.classList.toggle("is-more", name === "more");
  document.body.classList.toggle("is-coaching", name === "coaching");
  // Import and Fuel keep their dedicated classes; the rest of the More
  // sub-views follow the same in-view detail header grammar.
  for (const sub of MORE_SUBVIEWS) {
    document.body.classList.toggle(`is-${sub}`, name === sub);
  }
  syncActivityBodyClass();
  document.querySelectorAll(".m-tab").forEach((b) => {
    const active = b.dataset.view === name || (b.dataset.view === "more" && !PRIMARY_TABS.includes(name));
    b.classList.toggle("active", active);
    if (active) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  const title = $("#m-appbar-title");
  if (title) title.textContent = t(APPBAR_TITLE_KEYS[name] || "nav.more");
  const add = $("#m-add");
  if (add) add.classList.toggle("hidden", name !== "home");
  document.querySelectorAll("details.nav-more[open]").forEach((details) => {
    details.open = false;
  });
  if (!DESKTOP_MQ.matches) {
    const view = document.getElementById("view-" + name);
    if (view) view.scrollTop = 0;
    window.scrollTo(0, 0);
  }
}

// Push one history entry per tab change so the phone back gesture returns to
// the previous tab; the first route replaces instead of pushing.
function syncHash(name, opts) {
  if (opts.fromRoute) return;
  const hash = HASH_BY_VIEW[name];
  if (!hash || location.hash === hash) return;
  if (opts.replace) history.replaceState(null, "", hash);
  else history.pushState(null, "", hash);
}

function routeFromHash() {
  const raw = location.hash || "";
  if (raw.startsWith("#/activity/")) return "activities";
  if (raw.startsWith("#/more/roster/")) return SERVER_MODE ? "roster" : null;
  const view = VIEW_BY_HASH[raw] || null;
  if (view === "roster" && !SERVER_MODE) return null;
  return view;
}

// "#/more/roster/<grant_id>" opens one athlete; "#/more/roster" is the list.
function rosterGrantIdFromHash(hash = location.hash) {
  const raw = hash || "";
  const prefix = "#/more/roster/";
  if (!raw.startsWith(prefix)) return null;
  const encoded = raw.slice(prefix.length);
  if (!encoded) return null;
  try {
    return decodeURIComponent(encoded);
  } catch (err) {
    return encoded;
  }
}

// "#/activity/<id>" carries the activity id; decode because ids can contain
// characters the URL encodes (they are file hashes in practice, but stay safe).
function activityIdFromHash(hash = location.hash) {
  const raw = hash || "";
  if (!raw.startsWith("#/activity/")) return null;
  const encoded = raw.slice("#/activity/".length);
  if (!encoded) return null;
  try {
    return decodeURIComponent(encoded);
  } catch (err) {
    return encoded;
  }
}

// Activities is a two-pane view on desktop and a list/detail pair on phones
// (ADR-0013): below 1024 px only one of the two panes is visible at a time.
function setActivityDetailMode(on) {
  const view = $("#view-activities");
  if (!view) return;
  view.classList.toggle("is-detail", on);
  syncActivityBodyClass();
}

function syncActivityBodyClass() {
  const view = $("#view-activities");
  const on = state.currentView === "activities" && !!view && view.classList.contains("is-detail");
  document.body.classList.toggle("is-activity-detail", on);
}

function enterActivities(opts = {}) {
  const id = activityIdFromHash();
  if (id) {
    selectActivity(id, { fromRoute: true });
    return;
  }
  setActivityDetailMode(false);
  if (!DESKTOP_MQ.matches && opts.restoreScroll) {
    const view = $("#view-activities");
    if (view) view.scrollTop = state.listScroll || 0;
  }
}

function showActivitiesList(opts = {}) {
  if (DESKTOP_MQ.matches) return;
  const view = $("#view-activities");
  if (!view) return;
  setActivityDetailMode(false);
  state.detailFromList = false;
  if (opts.restoreScroll) view.scrollTop = state.listScroll || 0;
  if (opts.focusId) {
    const row = [...view.querySelectorAll(".activity-item")].find((el) => el.dataset.id === opts.focusId);
    if (row) row.focus({ preventScroll: true });
  }
}

function backToActivitiesList() {
  if (state.detailFromList) {
    history.back();
    return;
  }
  // Deep link: there is no list entry to go back to, so land on #/activities
  // without stacking another history entry on top of the detail.
  history.replaceState(null, "", "#/activities");
  showActivitiesList({ restoreScroll: false });
}

function backFromImport() {
  if (state.importFromApp) {
    history.back();
    return;
  }
  // Deep link: there is no in-app entry to return to, so land on More, the
  // view that lists Import, without stacking another history entry.
  history.replaceState(null, "", HASH_BY_VIEW.more);
  switchView("more", { fromRoute: true });
}

function backFromFuel() {
  if (state.fuelFromApp) {
    history.back();
    return;
  }
  // Deep link: there is no in-app entry to return to, so land on More, the
  // view that lists Fuel, without stacking another history entry.
  history.replaceState(null, "", HASH_BY_VIEW.more);
  switchView("more", { fromRoute: true });
}

// Profile, Stats, Records, Goals and Heatmap open from More like Fuel: the
// round back button uses history when there is an entry to pop and lands on
// More without stacking another entry for a deep link.
function backFromMoreSub() {
  if (state.moreSubFromApp) {
    history.back();
    return;
  }
  state.lastMoreSub = null;
  history.replaceState(null, "", HASH_BY_VIEW.more);
  switchView("more", { fromRoute: true });
}

function routeFromLocation() {
  const activityId = activityIdFromHash();
  if (activityId) {
    if (state.currentView !== "activities") switchView("activities", { fromRoute: true });
    selectActivity(activityId, { fromRoute: true });
    return;
  }
  const view = routeFromHash();
  if (view) {
    if (view !== state.currentView) {
      switchView(view, { fromRoute: true });
      // Back from a More sub-view: return focus to the row that opened it.
      if (view === "more" && state.lastMoreSub && !DESKTOP_MQ.matches) {
        const row = document.querySelector(`#view-more [data-goto="${state.lastMoreSub}"]`);
        state.lastMoreSub = null;
        if (row) {
          row.focus({ preventScroll: true });
          row.scrollIntoView({ block: "nearest" });
        }
      }
    } else if (view === "activities") {
      // Back button or browser back from the detail lands on the list.
      showActivitiesList({ restoreScroll: true, focusId: state.selectedId });
      syncHash(view, { replace: true });
    } else if (view === "roster") {
      // List <-> athlete detail both live under #/more/roster: re-read the
      // hash and render the matching pane, leaving the detail hash intact.
      loadRoster();
    } else {
      syncHash(view, { replace: true });
    }
  } else if (!location.hash && state.currentView !== "home") {
    // Back to the bare URL (the entry before the first tab): Today.
    switchView("home", { fromRoute: true });
  }
}

/* ------------------------ Summary + list -------------------------- */

function renderSummary(summary) {
  $("#sum-activities").textContent = summary.activities;
  $("#sum-distance").textContent = fmtDistance(summary.distance_m);
  $("#sum-time").textContent = fmtDuration(summary.moving_time_s);
  $("#sum-elevation").textContent = Math.round(summary.elevation_gain_m) + " m";
  const mobileLine = $("#m-list-summary");
  if (mobileLine) {
    mobileLine.textContent = [
      tn("activities.count_one", "activities.count_other", summary.activities),
      fmtDistanceShort(summary.distance_m),
      fmtClock(summary.moving_time_s),
      Math.round(summary.elevation_gain_m) + " m " + t("summary.elevation"),
    ].join(" · ");
  }
}

function renderList(activities) {
  const ul = $("#activity-list");
  if (!ul) return;
  ul.innerHTML = "";
  $("#count").textContent = tn("activities.count_one", "activities.count_other", activities.length);
  const empty = $("#activity-empty");
  if (empty) empty.classList.toggle("hidden", activities.length > 0);

  for (const a of activities) {
    const li = document.createElement("li");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "activity-item" + (a.id === state.selectedId ? " active" : "") + (a.excluded ? " is-excluded" : "");
    btn.dataset.id = a.id;
    btn.setAttribute("aria-pressed", a.id === state.selectedId ? "true" : "false");

    const st = a.stats || {};
    const name = a.name || a.filename || typeLabel(a.activity_type);
    const sub = [fmtRelativeDate(a.start_time), fmtClock(st.moving_time_s)].filter(Boolean).join(" · ");
    const notCounted = a.is_running === false
      ? `<span class="activity-item-not-counted">${esc(t("activities.not_counted"))}</span>`
      : "";
    const excluded = a.excluded
      ? `<span class="activity-item-excluded">${esc(t("activity.excluded_badge"))}</span>`
      : "";

    // Same row grammar as Today's recent runs: route thumbnail, name and
    // date/duration, right-aligned distance and pace.
    btn.innerHTML = `
      <span class="t-run-thumb" aria-hidden="true">${routePreviewSvg(a.route_preview)}</span>
      <span class="activity-item-main">
        <span class="activity-item-name">${esc(name)} <span class="badge ${esc(a.activity_type)}">${esc(typeLabel(a.activity_type))}</span></span>
        <span class="activity-item-sub">${esc(sub)}</span>
        ${excluded}
        ${notCounted}
        ${a.has_note && a.note ? `<span class="activity-item-note">📝 ${esc(a.note.length > 60 ? a.note.slice(0, 60) + "…" : a.note)}</span>` : ""}
      </span>
      <span class="activity-item-right">
        <span class="activity-item-dist">${esc(fmtDistanceShort(st.distance_m))}</span>
        <span class="activity-item-pace">${esc(fmtPaceShort(st.avg_pace_s_per_km))}</span>
      </span>`;

    btn.addEventListener("click", () => selectActivity(a.id));
    li.append(btn);
    ul.append(li);
  }
}

/* ----------------------------- Map -------------------------------- */

function initMap() {
  if (state.map) return;
  state.map = L.map("map", { zoomControl: true });
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(state.map);
}

function drawTrack(detail) {
  if (state.trackLayer) {
    state.map.removeLayer(state.trackLayer);
    state.trackLayer = null;
  }
  removeLegend();

  const vp = [];
  for (const p of detail.points || []) {
    const [lat, lon, , , speed] = p;
    if (lat != null && lon != null) vp.push({ lat, lon, speed });
  }
  if (vp.length === 0) return;

  const group = L.featureGroup().addTo(state.map);
  const speeds = vp.map((p) => p.speed).filter((s) => s != null && s > 0);
  const maxSpeed = percentile(speeds, 0.95) || 4;
  const mobile = !DESKTOP_MQ.matches;

  if (mobile) {
    // Phone hero: one accent-coloured trace as in the Stitch detail screen;
    // the speed legend would crowd the 34vh map and needs desktop space.
    const accent = getComputedStyle(document.documentElement)
      .getPropertyValue("--color-accent").trim() || "#fc4c02";
    L.polyline(vp.map((p) => [p.lat, p.lon]), {
      color: accent, weight: 4, opacity: 0.95, lineJoin: "round", lineCap: "round",
    }).addTo(group);
  } else {
    const segments = [];
    let cur = null;
    for (let i = 1; i < vp.length; i++) {
      const a = vp[i - 1], b = vp[i];
      const speed = (a.speed != null && b.speed != null) ? (a.speed + b.speed) / 2 : (a.speed ?? b.speed);
      const bucket = speed == null ? -1 : Math.round(speed / maxSpeed * 40);
      if (!cur || cur.bucket !== bucket) {
        cur = { bucket, coords: [[a.lat, a.lon]], speed };
        segments.push(cur);
      }
      cur.coords.push([b.lat, b.lon]);
    }

    for (const seg of segments) {
      L.polyline(seg.coords, {
        color: seg.bucket === -1 ? "#94a3b8" : speedColor(seg.speed, maxSpeed),
        weight: 4, opacity: 0.85, lineJoin: "round", lineCap: "round",
      }).addTo(group);
    }
  }

  const start = vp[0], end = vp[vp.length - 1];
  if (haversineMeters(start.lat, start.lon, end.lat, end.lon) < 30) {
    // A loop returns to its start: one pill instead of two stacked markers.
    const loopIcon = L.divIcon({
      className: "marker-start marker-end",
      html: `<span>${esc(t("map.start_finish"))}</span>`,
      iconSize: [0, 0],
    });
    L.marker([start.lat, start.lon], { icon: loopIcon }).addTo(group);
  } else {
    const startIcon = L.divIcon({ className: "marker-start", html: `<span>${esc(t("map.start"))}</span>`, iconSize: [0, 0] });
    const endIcon = L.divIcon({ className: "marker-end", html: `<span>${esc(t("map.finish"))}</span>`, iconSize: [0, 0] });
    L.marker([start.lat, start.lon], { icon: startIcon }).addTo(group);
    L.marker([end.lat, end.lon], { icon: endIcon }).addTo(group);
  }

  for (const m of detail.markers || []) {
    if (m.lat == null || m.lon == null) continue;
    L.circleMarker([m.lat, m.lon], {
      radius: 5, color: "#1f2937", weight: 1, fillColor: "#fff", fillOpacity: 1,
    }).bindPopup(m.description || m.name || t("map.marker")).addTo(group);
  }

  state.trackLayer = group;
  state.map.fitBounds(group.getBounds(), { padding: [30, 30] });

  if (!mobile) showLegend(maxSpeed);
}

function showLegend(maxSpeed) {
  const maxKmh = maxSpeed * 3.6;
  state.legendControl = L.control({ position: "bottomright" });
  state.legendControl.onAdd = () => {
    const div = L.DomUtil.create("div", "speed-legend");
    div.innerHTML =
      `<div class="legend-title">${esc(t("map.speed"))}</div>` +
      '<div class="legend-gradient"></div>' +
      '<div class="legend-labels"><span>0 km/h</span><span>' + fmtNumber(maxKmh, 1) + ' km/h</span></div>';
    return div;
  };
  state.legendControl.addTo(state.map);
}

function removeLegend() {
  if (state.legendControl) {
    state.map.removeControl(state.legendControl);
    state.legendControl = null;
  }
}

/* ------------------------- Detail + analyses ---------------------- */

function statHtml(value, label, cls) {
  return `<div class="stat ${cls || ""}"><span class="stat-value">${esc(value)}</span><span class="stat-label">${esc(label)}</span></div>`;
}

// Split "10.2 km" or "5:08 /km" into a figure and its unit so the mobile
// stats card can render the unit smaller, as in the Stitch detail screen.
function splitNumberUnit(text) {
  const value = String(text ?? "—");
  const idx = value.lastIndexOf(" ");
  if (idx <= 0) return [value, ""];
  return [value.slice(0, idx), value.slice(idx + 1)];
}

function renderMobileStats(st) {
  const host = $("#m-stats-grid");
  if (!host) return;
  const [distVal, distUnit] = splitNumberUnit(fmtDistanceShort(st.distance_m));
  const [paceVal, paceUnit] = splitNumberUnit(fmtPaceShort(st.avg_pace_s_per_km));
  const elev = st.elevation_gain_m == null ? null : Math.round(st.elevation_gain_m);
  const items = [
    { label: t("stat.distance"), value: distVal, unit: distUnit },
    { label: t("stat.moving_time"), value: fmtClock(st.moving_time_s), unit: "" },
    { label: t("stat.avg_pace"), value: paceVal, unit: paceUnit, accent: true },
    { label: t("stat.elevation_gain"), value: elev == null ? "—" : String(elev), unit: elev == null ? "" : "m" },
  ];
  host.innerHTML = items.map((it) => `
    <div class="m-stat">
      <span class="m-stat-label">${esc(it.label)}</span>
      <span class="m-stat-value${it.accent ? " is-accent" : ""}">${esc(it.value)}${it.unit ? ` <span class="m-stat-unit">${esc(it.unit)}</span>` : ""}</span>
    </div>`).join("");
}

function setAnalysisTab(tab) {
  state.activeTab = tab;
  document.querySelectorAll("#analysis-tabs .tab-btn").forEach((b) => {
    const active = b.dataset.tab === tab;
    b.classList.toggle("active", active);
    b.setAttribute("aria-selected", active ? "true" : "false");
    b.setAttribute("tabindex", active ? "0" : "-1");
    if (active) revealTab(b);
  });
}

function renderDetail(detail) {
  $("#empty-state").classList.add("hidden");
  $("#detail").classList.remove("hidden");

  $("#d-type").className = "badge " + esc(detail.activity_type);
  $("#d-type").textContent = typeLabel(detail.activity_type);
  const notCounted = $("#d-not-counted");
  if (notCounted) notCounted.classList.toggle("hidden", detail.is_running !== false);
  const displayName = detail.name || detail.filename
    || (detail.has_note && detail.note
      ? detail.note : t("activities.run_of", { date: fmtDate(detail.start_time) }));
  $("#d-title").textContent = displayName;
  $("#d-date").textContent = fmtDateTime(detail.start_time);

  const st = detail.stats;
  const gap = detail.analysis?.gap?.gap_pace_s_per_km;
  const statsHtml = [
    statHtml(fmtDistance(st.distance_m), t("stat.distance")),
    statHtml(fmtDuration(st.moving_time_s), t("stat.moving_time")),
    statHtml(fmtPaceShort(st.avg_pace_s_per_km), t("stat.avg_pace")),
    gap ? statHtml(fmtPaceShort(gap), t("stat.gap_pace"), "gap") : "",
    statHtml(Math.round(st.elevation_gain_m) + " m", t("stat.elevation_gain")),
    statHtml(fmtSpeed(st.max_speed_ms), t("stat.max_speed")),
  ];
  if (st.has_hr) {
    statsHtml.push(statHtml((st.avg_hr ?? "—") + " bpm", t("stat.avg_hr")));
    statsHtml.push(statHtml((st.max_hr ?? "—") + " bpm", t("stat.max_hr")));
  }
  if (detail.load && detail.load.source && detail.load.source !== "none") {
    const source = loadSourceLabel(detail.load.source);
    statsHtml.push(statHtml(detail.load.load != null ? fmtNumber(detail.load.load, 1) : "—", `${t("stat.training_load")} · ${source}`));
  }
  $("#d-stats").innerHTML = statsHtml.join("");
  renderMobileStats(st);

  const mapSummary = $("#map-summary");
  if (mapSummary) {
    mapSummary.textContent = t("activities.map_summary", {
      distance: fmtDistanceShort(st.distance_m),
      duration: fmtClock(st.moving_time_s),
    });
  }

  $("#note-input").value = detail.note || "";
  $("#notes-status").textContent = "";
  $("#notes-status").classList.remove("saved");
  const manageStatus = $("#detail-manage-status");
  if (manageStatus) manageStatus.textContent = "";
  updateExcludeState(Boolean(detail.excluded));
  populateShoeSelect(detail.shoe ? detail.shoe.id : null);

  state.currentDetail = detail;
  setAnalysisTab("splits");
  renderTab();

  initMap();
  drawTrack(detail);
}

function renderTab() {
  const detail = state.currentDetail;
  if (!detail) return;
  const body = $("#analysis-tab-body");
  const tab = state.activeTab;
  if (tab === "splits") body.innerHTML = renderSplits(detail.analysis?.splits || []);
  else if (tab === "feedback") renderFeedbackTab(detail);
  else if (tab === "laps") body.innerHTML = renderLaps(detail.analysis?.laps || []);
  else if (tab === "zones") body.innerHTML = renderZones(detail.analysis?.zones);
  else if (tab === "gap") body.innerHTML = renderGap(detail);
}

function renderSplits(splits) {
  if (!splits.length) return `<p class="empty-note">${esc(t("splits.empty"))}</p>`;
  // The trailing slice of a run rarely covers a full kilometre: keep it out
  // of best/fastest/slowest comparisons and label it with its real distance.
  const partialIndex = splits.length > 1 && (splits[splits.length - 1].distance_m || 0) < 950
    ? splits.length - 1
    : -1;
  const isPartial = (i) => i === partialIndex;
  const counted = splits.filter((s, i) => !isPartial(i) && s.pace_s_per_km != null && s.pace_s_per_km > 0);
  const paces = counted.map((s) => s.pace_s_per_km);
  const hasPaces = paces.length > 0;
  const fastest = hasPaces ? Math.min(...paces) : null;
  const slowest = hasPaces ? Math.max(...paces) : null;
  const span = hasPaces ? slowest - fastest : 0;
  const totalDist = splits.reduce((sum, s) => sum + (s.distance_m || 0), 0);
  const totalTime = splits.reduce((sum, s) => sum + (s.moving_time_s || 0), 0);
  const avgPace = totalDist > 0 ? (totalTime / totalDist) * 1000 : null;
  // A minimum 30 s/km range centred on the average keeps a steady run's bars
  // close in height instead of stretching a 4 s/km gap across the full plot.
  const MIN_SPLIT_RANGE = 30;
  let low = fastest;
  let high = slowest;
  if (hasPaces) {
    const mid = avgPace != null ? avgPace : (fastest + slowest) / 2;
    low = Math.min(fastest, mid - MIN_SPLIT_RANGE / 2);
    high = Math.max(slowest, mid + MIN_SPLIT_RANGE / 2);
    if (high - low < MIN_SPLIT_RANGE) {
      const pad = (MIN_SPLIT_RANGE - (high - low)) / 2;
      low -= pad;
      high += pad;
    }
  }
  // Faster pace = taller bar: the plot reads like the Stitch splits chart.
  const barPct = (pace) => {
    if (!hasPaces || pace == null || pace <= 0) return 25;
    const clamped = Math.min(high, Math.max(low, pace));
    return 25 + 75 * ((high - clamped) / (high - low));
  };
  const isBest = (s, i) => !isPartial(i) && hasPaces && span > 0 && s.pace_s_per_km === fastest;
  const splitLabel = (s, i) => isPartial(i)
    ? fmtNumber((s.distance_m || 0) / 1000, 2)
    : String(s.index);
  const bars = splits.map((s, i) =>
    `<div class="split-bar-col"><div class="split-bar${isBest(s, i) ? " is-best" : ""}" style="height:${barPct(s.pace_s_per_km).toFixed(1)}%"></div></div>`).join("");
  const labels = splits.map((s, i) =>
    `<span class="split-label${isBest(s, i) ? " is-best" : ""}">${esc(splitLabel(s, i))}</span>`).join("");
  const avgLine = hasPaces && avgPace != null
    ? `<div class="splits-avg" style="bottom:${barPct(avgPace).toFixed(1)}%"><span>${esc(t("splits.avg", { pace: fmtPaceShort(avgPace) }))}</span></div>`
    : "";
  const chart = hasPaces ? `
    <div class="splits-head">
      <h3 class="splits-title">${esc(t("splits.chart_title"))}</h3>
      <span class="splits-best">${esc(t("splits.best", { pace: fmtPaceShort(fastest) }))}</span>
    </div>
    <div class="splits-chart" aria-hidden="true">
      <div class="splits-plot">
        <div class="splits-bars">${avgLine}${bars}</div>
      </div>
      <div class="splits-labels">${labels}</div>
    </div>` : "";
  const rows = splits.map((s, i) => `
    <tr${isBest(s, i) ? ' class="is-best"' : ""}>
      <td class="num">${esc(splitLabel(s, i))}${isPartial(i) ? ` <span class="sr-only">(${esc(t("splits.partial_tag"))})</span>` : ""}${isBest(s, i) ? ` <span class="sr-only">(${esc(t("splits.best_tag"))})</span>` : ""}</td>
      <td class="num">${fmtDistance(s.distance_m)}</td>
      <td class="num">${fmtDuration(s.moving_time_s)}</td>
      <td class="num">${fmtPaceShort(s.pace_s_per_km)}</td>
      <td class="num">${Math.round(s.elevation_gain_m)} m</td>
    </tr>`).join("");
  return `
    ${chart}
    <div class="table-wrap" role="region" aria-label="${esc(t("splits.aria"))}" tabindex="0">
      <table class="data" aria-label="${esc(t("splits.aria"))}">
        <thead><tr><th scope="col" class="num">${esc(t("splits.km"))}</th><th scope="col" class="num">${esc(t("common.distance"))}</th><th scope="col" class="num">${esc(t("common.time"))}</th><th scope="col" class="num">${esc(t("common.pace"))}</th><th scope="col" class="num">${esc(t("common.elev_gain"))}</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>`;
}

function renderLaps(laps) {
  if (!laps.length) return `<p class="empty-note">${esc(t("laps.empty"))}</p>`;
  let rows = laps.map((l) => `
    <tr>
      <td class="num">${l.index}</td>
      <td>${fmtTime(l.start_time)}</td>
      <td class="num">${fmtDistance(l.distance_m)}</td>
      <td class="num">${fmtDuration(l.moving_time_s)}</td>
      <td class="num">${fmtPaceShort(l.pace_s_per_km)}</td>
      <td class="num">${Math.round(l.elevation_gain_m)} m</td>
    </tr>`).join("");
  return `
    <div class="table-wrap" role="region" aria-label="${esc(t("laps.aria"))}" tabindex="0">
      <table class="data" aria-label="${esc(t("laps.aria"))}">
        <thead><tr><th scope="col" class="num">#</th><th scope="col">${esc(t("laps.start"))}</th><th scope="col" class="num">${esc(t("common.distance"))}</th><th scope="col" class="num">${esc(t("common.time"))}</th><th scope="col" class="num">${esc(t("common.pace"))}</th><th scope="col" class="num">${esc(t("common.elev_gain"))}</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>`;
}

function renderZones(zones) {
  if (!zones || !zones.zones || !zones.zones.some((z) => z.time_s > 0)) {
    return `<p class="empty-note">${esc(t("zones.empty"))}</p>`;
  }
  return zones.zones.map((z) => `
    <div class="zone-bar-row">
      <div class="zone-bar-label">${esc(zoneLabel(z.name))}</div>
      <div class="zone-bar-track">
        <div class="zone-bar-fill" style="width:${z.percent}%;background:${z.color}"></div>
      </div>
      <div class="zone-bar-val">${fmtDuration(z.time_s)} · ${fmtDistance(z.distance_m)} (${fmtNumber(z.percent, 1)}%)</div>
    </div>`).join("");
}

function renderGap(detail) {
  const g = detail.analysis?.gap;
  if (!g) return `<p class="empty-note">${esc(t("gap.empty"))}</p>`;
  const real = detail.stats.avg_pace_s_per_km;
  const delta = Math.round(real - g.gap_pace_s_per_km);
  const sign = delta >= 0 ? "+" : "−";
  return `
    <p><strong>${esc(t("gap.what_title"))}</strong> ${esc(t("gap.what_body"))}</p>
    <p>${t("gap.example")}</p>
    <div class="table-wrap" role="region" aria-label="${esc(t("tabs.gap"))}" tabindex="0">
      <table class="data gap-table">
        <tbody>
          <tr><td>${esc(t("gap.actual"))}</td><td class="num">${fmtPaceShort(real)}</td></tr>
          <tr><td>${esc(t("gap.flat_equiv"))}</td><td class="num"><b>${fmtPaceShort(g.gap_pace_s_per_km)}</b></td></tr>
          <tr><td>${esc(t("gap.difference"))}</td><td class="num">${sign}${fmtPaceShort(Math.abs(delta))}</td></tr>
          <tr><td>${esc(t("gap.avg_grade"))}</td><td class="num">${fmtNumber(g.avg_grade_pct, 1)} %</td></tr>
        </tbody>
      </table>
    </div>
    <p class="gap-note">${esc(t("gap.note"))}</p>`;
}

/* -------------------------- Selection ----------------------------- */

async function selectActivity(id, opts = {}) {
  const mobile = !DESKTOP_MQ.matches;
  const view = $("#view-activities");
  if (opts.fromRoute && state.selectedId === id && view && view.classList.contains("is-detail")
      && (state.loadingActivityId === id || (state.currentDetail && state.currentDetail.id === id))) {
    return;
  }
  if (mobile && !opts.fromRoute) {
    const wasList = !view.classList.contains("is-detail");
    if (wasList) {
      state.listScroll = view.scrollTop;
      state.detailFromList = true;
    }
    const hash = "#/activity/" + encodeURIComponent(id);
    if (location.hash !== hash) history.pushState(null, "", hash);
  } else if (opts.fromRoute) {
    state.detailFromList = false;
  }
  state.selectedId = id;
  state.loadingActivityId = id;
  document.querySelectorAll(".activity-item").forEach((el) => {
    const active = el.dataset.id === id;
    el.classList.toggle("active", active);
    el.setAttribute("aria-pressed", active ? "true" : "false");
  });
  try {
    const res = await fetch(`/api/activities/${encodeURIComponent(id)}`);
    if (!res.ok) throw new Error("Not found");
    const detail = await res.json();
    if (state.selectedId !== id) return;
    if (mobile) setActivityDetailMode(true);
    renderDetail(detail);
    if (mobile) {
      view.scrollTop = 0;
      setTimeout(() => { if (state.map) state.map.invalidateSize(); }, 60);
      if (!opts.fromRoute) {
        const back = $("#m-detail-back");
        if (back) back.focus({ preventScroll: true });
      }
    }
  } catch (err) {
    console.error(err);
    if (mobile && opts.fromRoute) {
      history.replaceState(null, "", "#/activities");
      showActivitiesList({ restoreScroll: false });
    }
  } finally {
    if (state.loadingActivityId === id) state.loadingActivityId = null;
  }
}

/* --------------------- Exclude / delete a run --------------------- */

function updateExcludeState(excluded) {
  const input = $("#detail-excluded");
  if (input) input.checked = Boolean(excluded);
  const stateLine = $("#detail-exclude-state");
  if (stateLine) {
    stateLine.textContent = excluded ? t("activity.excluded_state") : t("activity.included_state");
  }
  const detailEl = $("#detail");
  if (detailEl) detailEl.classList.toggle("is-excluded", Boolean(excluded));
}

async function setActivityExcluded() {
  const input = $("#detail-excluded");
  const id = state.selectedId;
  if (!input || !id) return;
  const previous = Boolean(state.currentDetail && state.currentDetail.excluded);
  const wanted = input.checked;
  const status = $("#detail-manage-status");
  if (status) status.textContent = "";
  input.disabled = true;
  try {
    const res = await fetch(`/api/activities/${encodeURIComponent(id)}/excluded`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ excluded: wanted }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error("exclude failed");
    const excluded = Boolean(data.excluded);
    if (state.currentDetail) state.currentDetail.excluded = excluded;
    updateExcludeState(excluded);
    await loadActivities(false);
  } catch (err) {
    console.error(err);
    updateExcludeState(previous);
    if (status) status.textContent = t("activity.exclude_error");
  } finally {
    input.disabled = false;
  }
}

async function deleteActivity() {
  const detail = state.currentDetail;
  const id = state.selectedId;
  if (!detail || !id) return;
  const name = detail.name || detail.filename
    || (detail.has_note && detail.note
      ? detail.note : t("activities.run_of", { date: fmtDate(detail.start_time) }));
  const date = fmtDate(detail.start_time);
  if (!confirm(t("activity.delete_confirm", { name, date }))) return;
  const btn = $("#detail-delete");
  const status = $("#detail-manage-status");
  if (btn) { btn.disabled = true; btn.setAttribute("aria-busy", "true"); }
  if (status) status.textContent = t("activity.delete_working");
  try {
    const res = await fetch(`/api/activities/${encodeURIComponent(id)}`, { method: "DELETE" });
    const data = await res.json().catch(() => ({}));
    if (res.ok) {
      state.selectedId = null;
      state.currentDetail = null;
      const detailEl = $("#detail");
      if (detailEl) detailEl.classList.add("hidden");
      const emptyEl = $("#empty-state");
      if (emptyEl) emptyEl.classList.remove("hidden");
      if (location.hash.startsWith("#/activity/")) {
        history.replaceState(null, "", "#/activities");
      }
      if (!DESKTOP_MQ.matches) showActivitiesList({ restoreScroll: false });
      else setActivityDetailMode(false);
      document.querySelectorAll(".activity-item.active").forEach((el) => {
        el.classList.remove("active");
        el.setAttribute("aria-pressed", "false");
      });
      await loadActivities(false);
      return;
    }
    if (res.status === 400) {
      const msg = I18N.lang === "en" && data.detail ? data.detail : t("activity.delete_multi");
      if (status) status.textContent = msg;
      return;
    }
    if (status) status.textContent = t("activity.delete_error");
  } catch (err) {
    console.error(err);
    if (status) status.textContent = t("activity.delete_error");
  } finally {
    if (btn) { btn.disabled = false; btn.removeAttribute("aria-busy"); }
  }
}

/* ----------------------------- Notes ------------------------------ */

async function saveNote() {
  if (!state.selectedId) return;
  const note = $("#note-input").value.trim();
  const status = $("#notes-status");
  try {
    const res = await fetch(`/api/activities/${encodeURIComponent(state.selectedId)}/note`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ note }),
    });
    if (!res.ok) throw new Error("save failed");
    await loadActivities(true);
    // Re-rendering the refreshed detail clears the status line; restore it
    // so the athlete still gets the confirmation.
    const refreshed = $("#notes-status");
    refreshed.textContent = t("notes.saved");
    refreshed.classList.add("saved");
  } catch (err) {
    status.textContent = t("errors.save");
    status.classList.remove("saved");
  }
}

/* ------------------------ RPE (perceived effort) ------------------ */

/* ---------------------------- Heatmap ----------------------------- */

// Read a theme token so canvas-drawn colours (the heat layer) follow the
// light/dark token layer instead of carrying hard-coded hex values.
function themeColor(name, fallback) {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

// Leaflet cannot measure a display:none container and refuses to initialise
// the same element twice: the map is created once and only its layer changes.
function ensureHeatmapMap() {
  if (state.heatmapMap) return state.heatmapMap;
  const container = $("#heatmap-map");
  if (!container || typeof L === "undefined") return null;
  // Leaflet animates pans and zoom through JS, so the CSS reduced-motion rule
  // does not reach it: pass the preference when the map is built.
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  state.heatmapMap = L.map(container, {
    zoomAnimation: !reduceMotion,
    fadeAnimation: !reduceMotion,
  });
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(state.heatmapMap);
  return state.heatmapMap;
}

function setHeatmapVisible(on) {
  const mapEl = $("#heatmap-map");
  const empty = $("#heatmap-empty");
  const legend = $("#heatmap-legend");
  if (mapEl) mapEl.classList.toggle("hidden", !on);
  if (empty) empty.classList.toggle("hidden", on);
  if (legend) legend.classList.toggle("hidden", !on);
}

function renderHeatmap(points) {
  const map = ensureHeatmapMap();
  if (!map) return;
  if (!points.length) {
    if (state.heatLayer) {
      map.removeLayer(state.heatLayer);
      state.heatLayer = null;
    }
    setHeatmapVisible(false);
    const summary = $("#heatmap-summary");
    if (summary) summary.textContent = "";
    return;
  }
  setHeatmapVisible(true);
  if (state.heatLayer) map.removeLayer(state.heatLayer);
  // Cool blue for rarely used paths up to the warm accent for the busiest
  // ones: the same ramp as the legend gradient under the map.
  const gradient = {
    0.2: themeColor("--color-series-blue", "#71adff"),
    0.45: themeColor("--color-series-peach", "#ffb59f"),
    0.75: themeColor("--color-series-salmon", "#ff8b67"),
    1: themeColor("--color-accent", "#fc4c02"),
  };
  state.heatLayer = L.heatLayer(points.map((p) => [p[0], p[1], 0.6]), {
    radius: 22, blur: 14, maxZoom: 17, minOpacity: 0.25, gradient,
  }).addTo(map);
  let minLat = 90, maxLat = -90, minLon = 180, maxLon = -180;
  for (const p of points) {
    if (p[0] < minLat) minLat = p[0];
    if (p[0] > maxLat) maxLat = p[0];
    if (p[1] < minLon) minLon = p[1];
    if (p[1] > maxLon) maxLon = p[1];
  }
  map.invalidateSize();
  map.fitBounds([[minLat, minLon], [maxLat, maxLon]], { padding: [20, 20] });
  const summary = $("#heatmap-summary");
  if (summary) {
    summary.textContent = t("heatmap.summary", { count: points.length.toLocaleString(locale()) });
  }
}

async function loadHeatmap() {
  if (state.heatmapLoading) {
    state.heatmapQueued = true;
    return;
  }
  state.heatmapLoading = true;
  try {
    const res = await fetch("/api/heatmap");
    if (!res.ok) throw new Error(String(res.status));
    const data = await res.json();
    state.heatmapLoaded = true;
    renderHeatmap(data.points || []);
    // The view may just have been revealed; let Leaflet re-measure the card.
    setTimeout(() => { if (state.heatmapMap) state.heatmapMap.invalidateSize(); }, 60);
  } catch (err) {
    state.heatmapLoaded = false;
    console.error(err);
  } finally {
    state.heatmapLoading = false;
    if (state.heatmapQueued) {
      state.heatmapQueued = false;
      loadHeatmap();
    }
  }
}

function showHeatmap() {
  const map = ensureHeatmapMap();
  if (!map) return;
  // The container was display:none until now: Leaflet must re-measure it
  // before anything is fitted, or the newly visible card stays grey.
  const reveal = () => { if (state.heatmapMap) state.heatmapMap.invalidateSize(); };
  requestAnimationFrame(reveal);
  setTimeout(reveal, 80);
  if (!state.heatmapLoaded) loadHeatmap();
}

/* ---------------------------- Records ----------------------------- */

async function loadRecords() {
  const [beRes, mrRes] = await Promise.all([
    fetch("/api/best-efforts"),
    fetch("/api/matched-runs"),
  ]);
  const be = await beRes.json();
  const mr = await mrRes.json();
  renderBestEfforts($("#best-efforts"), be.best_efforts || []);
  renderMatchedRuns(mr.groups || []);
}

// Empty states offer the one action that fills them: importing runs.
function emptyActionHtml() {
  return `<button type="button" class="btn ghost empty-action" data-view="import">${esc(t("today.import_runs"))}</button>`;
}

const ICON_X = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg>';
const ICON_CHEVRON = '<svg class="row-chevron" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="m9 18 6-6-6-6"/></svg>';

// Shared by the Records view: medal, distance, time, pace and date. The row
// is one keyboard-operable target that opens the run.
function renderBestEfforts(container, efforts) {
  if (!container) return;
  const medals = ["🥇", "🥈", "🥉"];
  const cta = container.closest("#view-records") ? emptyActionHtml() : "";
  if (!efforts.length) {
    container.innerHTML = `<div class="view-empty"><p class="empty-note">${esc(t("records.empty_best"))}</p>${cta}</div>`;
    return;
  }
  container.innerHTML = efforts.map((e, i) => `
    <div class="record-row" data-id="${esc(e.activity_id)}" role="button" tabindex="0">
      <span class="record-medal" aria-hidden="true">${medals[i] || "🏅"}</span>
      <span class="record-body">
        <span class="record-dist">${esc(e.label)}</span>
        <span class="record-pace">${fmtPaceShort(e.pace_s_per_km)} · ${fmtDate(e.date)}</span>
      </span>
      <span class="record-time">${fmtDuration(e.time_s)}</span>
      ${ICON_CHEVRON}
    </div>`).join("");
  container.querySelectorAll(".record-row").forEach((r) => {
    const open = () => {
      switchView("activities");
      selectActivity(r.dataset.id);
    };
    r.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); }
    });
    r.addEventListener("click", open);
  });
}

function renderMatchedRuns(groups) {
  const el = $("#matched-runs");
  if (!el) return;
  if (!groups.length) {
    el.innerHTML = `<div class="view-empty"><p class="empty-note">${esc(t("records.empty_matched"))}</p>${emptyActionHtml()}</div>`;
    return;
  }
  el.innerHTML = groups.map((g) => {
    const bestPace = Math.min(...g.map((m) => m.pace_s_per_km));
    // The fastest run of a group used to be a colour-only signal; it now
    // carries a "best" badge next to the pace.
    const cards = g.map((m) => {
      const best = m.pace_s_per_km === bestPace;
      return `
        <div class="match-card${best ? " is-best" : ""}" data-id="${esc(m.id)}" role="button" tabindex="0">
          <span class="match-body">
            <span class="match-note">${esc(m.note || t("records.run_fallback"))}</span>
            <span class="match-date">${fmtDate(m.date)}</span>
          </span>
          ${best ? `<span class="badge best-badge">${esc(t("records.best"))}</span>` : ""}
          <span class="match-pace">${fmtPaceShort(m.pace_s_per_km)}</span>
        </div>`;
    }).join("");
    return `<div class="match-group">
      <div class="match-group-head">
        <span class="match-group-range">${fmtDate(g[0].date)} → ${fmtDate(g[g.length - 1].date)}</span>
        <span class="match-group-meta">${esc(tn("records.runs_one", "records.runs_other", g.length))} · ${fmtDistance(g[0].distance_m)}</span>
      </div>
      ${cards}
    </div>`;
  }).join("");
  el.querySelectorAll(".match-card").forEach((c) => {
    const open = () => {
      switchView("activities");
      selectActivity(c.dataset.id);
    };
    c.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); }
    });
    c.addEventListener("click", open);
  });
}

/* -------------------------- Statistics ---------------------------- */

async function loadMonthly() {
  const res = await fetch("/api/monthly");
  const data = await res.json();
  renderMonthly(data.months || []);
}

function renderMonthly(months) {
  const chart = $("#monthly-chart");
  const table = $("#monthly-table");
  chart.classList.toggle("is-empty", !months.length);
  if (!months.length) {
    chart.removeAttribute("role");
    chart.removeAttribute("aria-label");
    chart.innerHTML = `<div class="view-empty"><p class="empty-note">${esc(t("stats.empty"))}</p>${emptyActionHtml()}</div>`;
    table.innerHTML = "";
    return;
  }
  const maxDist = Math.max(...months.map((m) => m.distance_m));
  // The bar chart is one image for assistive tech; the month cards (phones)
  // and table (desktop) under it are the text alternative with every figure.
  chart.setAttribute("role", "img");
  chart.setAttribute("aria-label", t("stats.chart_aria"));
  chart.innerHTML = months.map((m) => {
    const short = new Date(parseInt(m.month.slice(0, 4), 10), parseInt(m.month.slice(5, 7), 10) - 1, 1)
      .toLocaleDateString(locale(), { month: "short" });
    const pct = maxDist > 0 ? Math.max(0, (m.distance_m / maxDist) * 100) : 0;
    return `
    <div class="month-col">
      <span class="month-value">${fmtNumber(m.distance_m / 1000, 0)} km</span>
      <div class="month-bar-area"><div class="month-bar ${m === months[months.length - 1] ? "" : "prev"}" style="height:${pct}%"></div></div>
      <span class="month-label">${esc(short)}</span>
    </div>`;
  }).join("");

  const recent = months.slice().reverse().map((m) => {
    let deltaHtml = "—";
    if (m.delta_distance_m != null) {
      const up = m.delta_distance_m >= 0;
      deltaHtml = `<span class="${up ? "delta-up" : "delta-down"}">${up ? "▲" : "▼"} ${fmtDistance(Math.abs(m.delta_distance_m))}</span>`;
    }
    return { m, deltaHtml };
  });

  const rows = recent.map(({ m, deltaHtml }) => `<tr>
      <td>${esc(fmtMonth(m.month))}</td>
      <td class="num">${m.activities}</td>
      <td class="num">${fmtDistance(m.distance_m)}</td>
      <td class="num">${deltaHtml}</td>
      <td class="num">${fmtDuration(m.moving_time_s)}</td>
      <td class="num">${fmtPaceShort(m.avg_pace_s_per_km)}</td>
      <td class="num">${fmtNumber(m.elevation_gain_m, 0)} m</td>
    </tr>`).join("");

  // Phones get one card per month so no figure hides behind a sideways scroll.
  const cards = recent.map(({ m, deltaHtml }) => `
    <article class="month-card">
      <header class="month-card-head">
        <h4 class="month-card-title">${esc(fmtMonth(m.month))}</h4>
        <span class="month-card-value">${fmtDistance(m.distance_m)}</span>
      </header>
      <dl class="month-card-grid">
        <div><dt>${esc(t("stats.runs"))}</dt><dd>${m.activities}</dd></div>
        <div><dt>${esc(t("stats.delta"))}</dt><dd>${deltaHtml}</dd></div>
        <div><dt>${esc(t("common.time"))}</dt><dd>${fmtDuration(m.moving_time_s)}</dd></div>
        <div><dt>${esc(t("common.pace"))}</dt><dd>${fmtPaceShort(m.avg_pace_s_per_km)}</dd></div>
        <div><dt>${esc(t("common.elev_gain"))}</dt><dd>${fmtNumber(m.elevation_gain_m, 0)} m</dd></div>
      </dl>
    </article>`).join("");

  table.innerHTML = `
    <div class="table-wrap stats-table-wrap" role="region" aria-label="${esc(t("stats.aria"))}" tabindex="0">
      <table class="data" aria-label="${esc(t("stats.aria"))}">
        <thead><tr><th scope="col">${esc(t("stats.month"))}</th><th scope="col" class="num">${esc(t("stats.runs"))}</th><th scope="col" class="num">${esc(t("common.distance"))}</th><th scope="col" class="num">${esc(t("stats.delta"))}</th><th scope="col" class="num">${esc(t("common.time"))}</th><th scope="col" class="num">${esc(t("common.pace"))}</th><th scope="col" class="num">${esc(t("common.elev_gain"))}</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>
    <div class="month-cards">${cards}</div>`;
}

/* ---------------------------- Goals ------------------------------- */

function goalTargetUnit(metric) {
  return { distance: "km", time: t("goals.unit.time"), elevation: "m" }[metric] || "";
}

function goalToApi(metric, value) {
  if (metric === "distance") return value * 1000;   // km -> m
  if (metric === "time") return value * 60;          // min -> s
  return value;                                       // m
}

function fmtGoalValue(metric, canonical) {
  if (metric === "distance") return fmtDistance(canonical);
  if (metric === "time") return fmtDuration(canonical);
  return Math.round(canonical) + " m";
}

async function loadGoals() {
  const res = await fetch("/api/goals");
  const data = await res.json();
  renderGoals(data.goals || []);
}

function renderGoals(goals) {
  const el = $("#goals-list");
  if (!el) return;
  if (!goals.length) {
    el.innerHTML = `<div class="view-empty">
      <p class="empty-note">${esc(t("goals.empty"))}</p>
      <button type="button" class="btn ghost empty-action goals-empty-add">${esc(t("goals.empty_cta"))}</button>
    </div>`;
    const add = el.querySelector(".goals-empty-add");
    if (add) {
      add.addEventListener("click", () => {
        const form = $("#goal-form");
        const first = $("#goal-period");
        const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        if (form) form.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "center" });
        if (first) first.focus({ preventScroll: true });
      });
    }
    return;
  }
  el.innerHTML = goals.map((g) => {
    const p = g.progress;
    const pct = Math.max(0, Math.min(100, p.percent));
    const title = `${METRIC_LABELS[g.metric]} — ${PERIOD_LABELS[g.period]}`;
    const current = fmtGoalValue(g.metric, p.current);
    const outOf = t("goals.out_of", { target: fmtGoalValue(g.metric, g.target) });
    return `
      <div class="goal-card">
        <div class="goal-card-head">
          <span class="goal-card-title">${esc(title)}</span>
          <span class="badge running goal-pct">${Math.round(pct)}%</span>
          <button type="button" class="btn ghost small goal-delete" data-id="${g.id}" aria-label="${esc(t("goals.delete_aria", { title }))}">${ICON_X}</button>
        </div>
        <div class="goal-progress-track" role="progressbar" aria-label="${esc(title)}" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(pct)}" aria-valuetext="${esc(`${current} ${outOf}`)}">
          <div class="goal-progress-fill" style="width:${pct}%"></div>
        </div>
        <div class="goal-progress-text">
          <span>${esc(current)}</span>
          <span>${esc(outOf)}</span>
        </div>
      </div>`;
  }).join("");
  el.querySelectorAll(".goal-delete").forEach((b) => b.addEventListener("click", async () => {
    await fetch(`/api/goals/${b.dataset.id}`, { method: "DELETE" });
    loadGoals();
  }));
}

function updateGoalLabel() {
  const metric = $("#goal-metric").value;
  $("#goal-target-label").firstChild.textContent = t("goals.target_label", { unit: goalTargetUnit(metric) }) + " ";
}

async function addGoal(e) {
  e.preventDefault();
  const period = $("#goal-period").value;
  const metric = $("#goal-metric").value;
  const raw = parseFloat($("#goal-target").value);
  if (!raw || raw <= 0) return;
  const target = goalToApi(metric, raw);
  await fetch("/api/goals", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ period, metric, target }),
  });
  $("#goal-target").value = "";
  loadGoals();
}

/* --------------------------- Coaching ----------------------------- */

// Load-change bands. They describe the direction of the change, not a risk.
const ACWR_BAND_META = {
  ramping_down: { label: t("acwr.band.ramping_down"), color: "#3b82f6", textColor: "var(--accent-blue)" },
  steady: { label: t("acwr.band.steady"), color: "#10b981", textColor: "var(--success)" },
  ramping_up: { label: t("acwr.band.ramping_up"), color: "#f59e0b", textColor: "var(--warning)" },
  sharp_increase: { label: t("acwr.band.sharp_increase"), color: "#ef4444", textColor: "var(--danger)" },
  after_gap: { label: t("acwr.band.after_gap"), color: "#cbd5e1", textColor: "var(--text-subtle)" },
  no_data: { label: t("acwr.band.no_data"), color: "#cbd5e1", textColor: "var(--text-subtle)" },
};

// Load-status icons: decorative glyphs that repeat the direction the text
// already states, so meaning never rests on colour or shape alone.
const LOAD_STATUS_ICONS = {
  ramping_down: `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M12 5v14"/><path d="m6 13 6 6 6-6"/></svg>`,
  steady: `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M5 12h14"/></svg>`,
  ramping_up: `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M12 19V5"/><path d="m6 11 6-6 6 6"/></svg>`,
  sharp_increase: `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="m5 13 7-7 7 7"/><path d="m5 19 7-7 7 7"/></svg>`,
  after_gap: `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M9 5v14"/><path d="M15 5v14"/></svg>`,
  no_data: `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.6 2.6 0 1 1 4.3 2c-.9.7-1.8 1.2-1.8 2.5"/><path d="M12 17.5h.01"/></svg>`,
};

function loadStatusTitle(code, factor) {
  const hasFactor = factor != null && Number.isFinite(Number(factor));
  const f = hasFactor ? fmtNumber(factor, 1) : "";
  switch (code) {
    case "ramping_down":
      return hasFactor ? t("load_status.ramping_down.title", { factor: f }) : t("acwr.band.ramping_down");
    case "steady":
      return hasFactor ? t("load_status.steady.title", { factor: f }) : t("acwr.band.steady");
    case "ramping_up":
      return hasFactor ? t("load_status.ramping_up.title", { factor: f }) : t("acwr.band.ramping_up");
    case "sharp_increase":
      return hasFactor ? t("load_status.sharp_increase.title", { factor: f }) : t("acwr.band.sharp_increase");
    case "after_gap":
      return t("load_status.after_gap.title");
    default:
      return t("load_status.no_data.title");
  }
}

// `raceContext` swaps the general advice for what to do before an upcoming race.
function loadStatusAction(code, raceContext) {
  switch (code) {
    case "ramping_down":
      return t("load_status.ramping_down.action");
    case "steady":
      return t("load_status.steady.action");
    case "ramping_up":
      return raceContext
        ? t("load_status.ramping_up.race_action")
        : t("load_status.ramping_up.action");
    case "sharp_increase":
      return raceContext
        ? t("load_status.sharp_increase.race_action")
        : t("load_status.sharp_increase.action");
    case "after_gap":
      return t("load_status.after_gap.action");
    default:
      return t("load_status.no_data.action");
  }
}

// Plain-language load status: icon + strong phrase + muted action. Empty
// string when the API did not send a status, so the caller can hide the line.
function loadStatusLineHtml(status, raceContext) {
  if (!status || !status.code) return "";
  const code = Object.prototype.hasOwnProperty.call(LOAD_STATUS_ICONS, status.code)
    ? status.code
    : "no_data";
  const title = loadStatusTitle(code, status.factor);
  const action = loadStatusAction(code, raceContext);
  return `<p class="load-status ls-${code}">
    <span class="ls-icon" aria-hidden="true">${LOAD_STATUS_ICONS[code]}</span>
    <span class="ls-text"><strong class="ls-title">${esc(title)}</strong> <span class="ls-action">${esc(action)}</span></span>
  </p>`;
}

function raceCountdownLabel(days) {
  if (days == null || !Number.isFinite(Number(days))) return "";
  const n = Math.max(0, Math.round(Number(days)));
  if (n === 0) return t("race_status.today");
  return tn("race_status.countdown_one", "race_status.countdown_other", n);
}

function raceFormLine(race) {
  const band = race && race.tsb_band;
  if (!band) return "";
  const hasTsb = race.tsb != null && Number.isFinite(Number(race.tsb));
  const tsb = hasTsb ? fmtSignedOne(Number(race.tsb)) : "";
  if (band === "fresh") {
    return hasTsb ? t("race_status.form_fresh", { tsb }) : t("race_status.form_fresh_novalue");
  }
  if (band === "neutral") {
    return hasTsb ? t("race_status.form_neutral", { tsb }) : t("race_status.form_neutral_novalue");
  }
  if (band === "tired") {
    return hasTsb ? t("race_status.form_tired", { tsb }) : t("race_status.form_tired_novalue");
  }
  return "";
}

// Pre-race block tied to a real race plan: eyebrow, distance · countdown,
// the load status with race advice, and the form (TSB) band.
function raceBlockHtml(race, status, idPrefix, headingTag) {
  if (!race) return "";
  const headingId = `${idPrefix}-title`;
  const tag = headingTag === "h3" ? "h3" : "h2";
  const distance = raceDistanceLabel(race.distance_m);
  const countdown = raceCountdownLabel(race.days);
  const title = [distance, countdown].filter(Boolean).join(" · ");
  const form = raceFormLine(race);
  const statusLine = loadStatusLineHtml(status, true);
  return `<section class="race-block" aria-labelledby="${esc(headingId)}">
    <p class="race-block-eyebrow">${esc(t("race_status.eyebrow"))}</p>
    <${tag} id="${esc(headingId)}" class="race-block-title">${esc(title)}</${tag}>
    ${statusLine}
    ${form ? `<p class="race-block-form">${esc(form)}</p>` : ""}
  </section>`;
}

function renderRaceBlockInto(selector, race, status, idPrefix, headingTag) {
  const host = $(selector);
  if (!host) return;
  const html = race ? raceBlockHtml(race, status, idPrefix, headingTag) : "";
  host.innerHTML = html;
  host.classList.toggle("hidden", !html);
}

const FORM_BAND_LABELS = {
  fresh: t("fitness.form.fresh"),
  neutral: t("fitness.form.neutral"),
  fatigued: t("fitness.form.fatigued"),
  calibrating: t("fitness.form.calibrating"),
};

const WORKOUT_TYPE_META = {
  recovery: { label: t("workout.recovery"), icon: "🧘" },
  easy: { label: t("workout.easy"), icon: "🟢" },
  long_run: { label: t("workout.long_run"), icon: "🛣️" },
  tempo: { label: t("workout.tempo"), icon: "🟡" },
  intervals: { label: t("workout.intervals"), icon: "🔴" },
  race: { label: t("workout.race"), icon: "🏁" },
};

const WEEK_TYPE_LABELS = {
  build: t("plans.week_type.build"),
  deload: t("plans.week_type.deload"),
  taper: t("plans.week_type.taper"),
};

// Support sessions generated by a plan carry a stable template key; the
// titles are translated from it, while a title typed by the runner stays
// exactly as typed. Older saved rows may only carry the English default title.
const PLAN_DEFAULT_NAME = "Training plan";
const SUPPORT_TEMPLATE_LABELS = {
  rest_day: t("plan.template.rest_day"),
  strength_lower_core: t("plan.template.strength_lower_core"),
  mobility_hips_ankles: t("plan.template.mobility_hips_ankles"),
  strength_posterior_calves: t("plan.template.strength_posterior_calves"),
  mobility_calves_feet: t("plan.template.mobility_calves_feet"),
};
const SUPPORT_TEMPLATE_DEFAULT_TITLES = {
  rest_day: "Rest day",
  strength_lower_core: "Strength: lower body + core",
  mobility_hips_ankles: "Mobility: hips + ankles",
  strength_posterior_calves: "Strength: posterior chain + calves",
  mobility_calves_feet: "Mobility: calves + feet",
};
const SUPPORT_TITLE_TO_KEY = Object.fromEntries(
  Object.entries(SUPPORT_TEMPLATE_DEFAULT_TITLES).map(([key, title]) => [title, key]),
);
const WORKOUT_DESCRIPTIONS = {
  recovery: t("workout.desc.recovery"),
  easy: t("workout.desc.easy"),
  long_run: t("workout.desc.long_run"),
  tempo: t("workout.desc.tempo"),
  intervals: t("workout.desc.intervals"),
  race: t("workout.desc.race"),
};

// ISO 8601 week number (weeks start on Monday; week 1 contains 4 January).
function isoWeekNumber(date) {
  const d = new Date(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()));
  const day = d.getUTCDay() || 7;
  d.setUTCDate(d.getUTCDate() + 4 - day);
  const yearStart = new Date(Date.UTC(d.getUTCFullYear(), 0, 1));
  return Math.ceil(((d - yearStart) / 86400000 + 1) / 7);
}

function isoWeekNumberFromIso(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || "");
  const d = m ? new Date(+m[1], +m[2] - 1, +m[3]) : new Date(iso);
  return isNaN(d.getTime()) ? null : isoWeekNumber(d);
}

async function renderCoachingEyebrow() {
  const el = $("#coaching-eyebrow");
  if (!el) return;
  const weekText = t("coaching.eyebrow_week", { week: isoWeekNumber(new Date()) });
  el.textContent = weekText;
  el.removeAttribute("title");
  try {
    const data = await fetch("/api/coaching/plans").then((r) => r.json());
    const plan = (data.plans || [])[0];
    const name = plan ? planDisplayName(plan).trim() : "";
    if (name) {
      el.textContent = `${weekText} · ${name}`;
      el.title = el.textContent;
    }
  } catch (err) {
    /* keep the week-only eyebrow when the plans cannot be read */
  }
}

// Bring a tab fully into view when it becomes active, without scrolling the
// page vertically when it is already visible in its own strip.
function revealTab(tab) {
  if (!tab) return;
  const scroller = tab.closest(".tabs");
  if (scroller) {
    const tabRect = tab.getBoundingClientRect();
    const scrollerRect = scroller.getBoundingClientRect();
    if (tabRect.left >= scrollerRect.left && tabRect.right <= scrollerRect.right) return;
  }
  tab.scrollIntoView({ inline: "center", block: "nearest" });
}

function keepCoachingTabVisible(btn) {
  revealTab(btn);
}

async function loadCoaching() {
  renderCoachingEyebrow();
  renderCoachingTab();
}

function renderCoachingTab() {
  // Keep the tab buttons in sync when the tab is set programmatically
  // (e.g. from the Today "Details" link).
  if (!COACH_ENABLED && state.coachingTab === "coach") state.coachingTab = "fitness";
  let activeBtn = null;
  document.querySelectorAll("#coaching-tabs .tab-btn").forEach((b) => {
    const active = b.dataset.ctab === state.coachingTab;
    b.classList.toggle("active", active);
    b.setAttribute("aria-selected", active ? "true" : "false");
    b.setAttribute("tabindex", active ? "0" : "-1");
    if (active) activeBtn = b;
  });
  keepCoachingTabVisible(activeBtn);
  const body = $("#coaching-body");
  const tab = state.coachingTab;
  if (tab === "fitness") { body.innerHTML = `<p class="empty-note">${esc(t("common.loading"))}</p>`; loadFitness(); }
  else if (tab === "acwr") { body.innerHTML = `<p class="empty-note">${esc(t("common.loading"))}</p>`; loadAcwr(); }
  else if (tab === "intensity") { body.innerHTML = `<p class="empty-note">${esc(t("common.loading"))}</p>`; loadIntensity(); }
  else if (tab === "vo2max") { body.innerHTML = `<p class="empty-note">${esc(t("common.loading"))}</p>`; loadVo2max(); }
  else if (tab === "plans") renderPlans();
  else if (tab === "pacing") renderPacing();
  else if (tab === "coach") renderCoach();
}

/* --- SVG helpers --- */

function fmtAxis(v, fmt) {
  if (fmt === "int") return String(Math.round(v));
  if (fmt === "pct") return Math.round(v) + "%";
  return fmtNumber(v, 1);
}

function svgLineChart(el, datasets, opts = {}) {
  const width = Math.max(320, el.clientWidth || 800);
  const height = opts.height || 240;
  const padL = opts.padL || 44;
  const padR = 14, padT = 8, padB = 22;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;
  const n = Math.max(0, ...datasets.map((d) => d.points.length));
  if (n < 1) { el.innerHTML = `<p class="empty-note">${esc(t("chart.not_enough"))}</p>`; return; }

  let lo = Infinity, hi = -Infinity;
  for (const d of datasets) for (const p of d.points) {
    if (p.y == null) continue;
    if (p.y < lo) lo = p.y;
    if (p.y > hi) hi = p.y;
  }
  if (lo === Infinity) { lo = 0; hi = 1; }
  if (opts.includeZero !== false) lo = Math.min(0, lo);
  const pad = (hi - lo) * 0.08 || 1;
  const yMin = opts.yMin ?? lo - pad;
  const yMax = opts.yMax ?? hi + pad;

  const yFor = (y) => padT + plotH - ((y - yMin) / (yMax - yMin)) * plotH;
  const xFor = (i) => padL + (n <= 1 ? 0 : (i / (n - 1)) * plotW);

  const ariaLabel = opts.ariaLabel
    || datasets.map((d) => d.name).filter(Boolean).join(", ")
    || t("chart.aria_fallback");
  el.setAttribute("role", "img");
  el.setAttribute("aria-label", ariaLabel);

  let svg = `<svg viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" role="img" aria-hidden="true"><title>${esc(ariaLabel)}</title>`;
  const gridLines = opts.gridLines ?? 4;
  for (let g = 0; g <= gridLines; g++) {
    const yv = yMin + (yMax - yMin) * (g / gridLines);
    const y = yFor(yv);
    svg += `<line x1="${padL}" y1="${y}" x2="${width - padR}" y2="${y}" class="chart-grid"/>`;
    svg += `<text x="${padL - 6}" y="${y + 3}" text-anchor="end" class="axis-label">${fmtAxis(yv, opts.yFormat)}</text>`;
  }
  if (yMin < 0 && yMax > 0) {
    svg += `<line x1="${padL}" y1="${yFor(0)}" x2="${width - padR}" y2="${yFor(0)}" class="chart-zero"/>`;
  }
  // Horizontal band (e.g. fresh/neutral/fatigued zones)
  if (opts.bands) {
    for (const b of opts.bands) {
      const y1 = yFor(Math.max(yMin, b.from));
      const y2 = yFor(Math.min(yMax, b.to));
      svg += `<rect x="${padL}" y="${Math.min(y1, y2)}" width="${plotW}" height="${Math.abs(y2 - y1)}" fill="${b.color}" opacity="0.07"/>`;
    }
  }
  if (opts.xLabels) {
    const maxLabels = Math.max(2, Math.floor(plotW / 64));
    const step = Math.max(1, Math.ceil(n / maxLabels));
    for (let i = 0; i < n; i += step) {
      svg += `<text x="${xFor(i)}" y="${height - 6}" text-anchor="middle" class="axis-label">${esc(opts.xLabels[i] || "")}</text>`;
    }
  }
  for (const d of datasets) {
    const pts = d.points;
    let path = "";
    for (let i = 0; i < pts.length; i++) {
      if (pts[i].y == null) continue;
      path += (path ? " L" : "M") + xFor(i).toFixed(1) + " " + yFor(pts[i].y).toFixed(1);
    }
    if (!path) continue;
    const stroke = d.color || "#1e90ff";
    if (d.area) {
      const zeroY = yFor(0);
      svg += `<path d="${path} L${xFor(pts.length - 1).toFixed(1)} ${zeroY.toFixed(1)} L${xFor(0).toFixed(1)} ${zeroY.toFixed(1)} Z" fill="${stroke}" opacity="0.10"/>`;
    }
    svg += `<path d="${path}" fill="none" stroke="${stroke}" stroke-width="${d.width || 2}" ${d.dashed ? 'stroke-dasharray="5,4"' : ""} stroke-linejoin="round"/>`;
    if (d.dots && pts.length <= 120) {
      for (let i = 0; i < pts.length; i++) {
        if (pts[i].y == null) continue;
        svg += `<circle cx="${xFor(i).toFixed(1)}" cy="${yFor(pts[i].y).toFixed(1)}" r="2.5" fill="${stroke}"/>`;
      }
    }
  }
  svg += "</svg>";
  el.innerHTML = svg;
}

function loadSourceLabel(source) {
  if (source === "mixed") return t("fitness.source.mixed");
  if (source === "rpe") return t("fitness.source.rpe");
  if (source === "hr") return t("fitness.source.hr");
  return t("fitness.source.pace");
}

function renderLoadBars(el, days) {
  const width = Math.max(320, el.clientWidth || 800);
  const height = 120;
  const padL = 44, padR = 14, padT = 8, padB = 20;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;
  const n = days.length;
  if (n < 1) { el.innerHTML = `<p class="empty-note">${esc(t("chart.no_activity"))}</p>`; return; }
  const maxLoad = Math.max(1, ...days.map((d) => d.load));
  const bw = plotW / n;
  el.setAttribute("role", "img");
  el.setAttribute("aria-label", t("fitness.load_title"));
  let svg = `<svg viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" role="img" aria-hidden="true"><title>${esc(t("fitness.load_title"))}</title>`;
  days.forEach((d, i) => {
    const h = (d.load / maxLoad) * plotH;
    const x = padL + i * bw;
    const y = padT + plotH - h;
    const source = d.source || (d.has_rpe ? "rpe" : "pace");
    const sourceLabel = loadSourceLabel(source);
    const color = source === "rpe" ? "var(--color-warning)"
      : source === "mixed" ? "var(--color-indigo)"
      : source === "hr" ? "var(--color-success)" : "var(--color-series-blue)";
    svg += `<rect x="${x + 1}" y="${y}" width="${Math.max(1, bw - 2)}" height="${Math.max(0, h)}" fill="${color}" opacity="0.75"><title>${d.date} — ${fmtNumber(d.load, 1)} (${esc(sourceLabel)})</title></rect>`;
  });
  const maxLabels = Math.max(2, Math.floor(plotW / 64));
  const step = Math.max(1, Math.ceil(n / maxLabels));
  for (let i = 0; i < n; i += step) {
    svg += `<text x="${padL + i * bw + bw / 2}" y="${height - 6}" text-anchor="middle" class="axis-label">${esc(shortDate(days[i].date))}</text>`;
  }
  svg += `<text x="${padL - 6}" y="${padT + 8}" text-anchor="end" class="axis-label">${Math.round(maxLoad)}</text>`;
  svg += `<text x="${padL - 6}" y="${padT + plotH}" text-anchor="end" class="axis-label">0</text>`;
  svg += "</svg>";
  el.innerHTML = svg;
}

function shortDate(iso) {
  if (!iso) return "";
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  const d = m ? new Date(+m[1], +m[2] - 1, +m[3]) : new Date(iso);
  return d.toLocaleDateString(locale(), { day: "numeric", month: "short" });
}

/* --- Fitness (load + CTL/ATL/TSB) --- */

async function loadFitness() {
  const [load, fitness] = await Promise.all([
    fetch("/api/coaching/load").then((r) => r.json()),
    fetch("/api/coaching/fitness").then((r) => r.json()),
  ]);
  renderFitness(load, fitness);
}

// One point per ISO week: the last day the API returned for that week, so the
// line ends on the current week's value and every label comes from real dates.
function weeklyFitnessSeries(days, maxWeeks = 6) {
  const groups = [];
  for (const d of days) {
    const week = isoWeekNumberFromIso(d.date);
    if (week == null) continue;
    const last = groups[groups.length - 1];
    if (!last || last.week !== week) groups.push({ week, points: [d] });
    else last.points.push(d);
  }
  return groups.slice(-maxWeeks).map((g) => ({
    ...g.points[g.points.length - 1],
    week: g.week,
  }));
}

function renderWeeklyFitnessChart(el, weekly) {
  if (!el) return;
  if (!weekly.length) {
    el.innerHTML = `<p class="empty-note">${esc(t("chart.not_enough"))}</p>`;
    return;
  }
  // Match the live container width like svgLineChart so label text stays the
  // same size on a phone and on the 1100 px desktop column.
  const width = Math.max(320, Math.round(el.clientWidth || 320)), height = 150;
  const padL = 6, padR = 10, padT = 14, padB = 26;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;
  let lo = Infinity, hi = -Infinity;
  for (const w of weekly) {
    for (const v of [w.ctl, w.atl]) {
      if (v == null) continue;
      if (v < lo) lo = v;
      if (v > hi) hi = v;
    }
  }
  if (lo === Infinity) { lo = 0; hi = 1; }
  lo = Math.min(0, lo);
  const span = hi - lo || 1;
  const yMin = lo - span * 0.08;
  const yMax = hi + span * 0.12;
  const xFor = (i) => padL + (weekly.length <= 1 ? 0 : (i / (weekly.length - 1)) * plotW);
  const yFor = (v) => padT + plotH - ((v - yMin) / (yMax - yMin)) * plotH;
  const aria = t("fitness.chart_aria", { weeks: weekly.length });
  el.setAttribute("role", "img");
  el.setAttribute("aria-label", aria);

  let svg = `<svg viewBox="0 0 ${width} ${height}" class="c-fitness-svg" aria-hidden="true" focusable="false">`;
  for (let g = 1; g <= 3; g++) {
    const y = padT + (plotH * g) / 3;
    svg += `<line x1="${padL}" y1="${y.toFixed(1)}" x2="${width - padR}" y2="${y.toFixed(1)}" class="chart-grid"/>`;
  }
  const lineFor = (key) =>
    weekly.map((w, i) => `${i ? "L" : "M"}${xFor(i).toFixed(1)} ${yFor(w[key]).toFixed(1)}`).join(" ");
  const fitPath = lineFor("ctl");
  const fatPath = lineFor("atl");
  const baseY = (padT + plotH).toFixed(1);
  const last = weekly.length - 1;
  svg += `<path d="${fitPath} L${xFor(last).toFixed(1)} ${baseY} L${xFor(0).toFixed(1)} ${baseY} Z" fill="var(--color-series-blue)" opacity="0.10"/>`;
  svg += `<path d="${fitPath}" fill="none" stroke="var(--color-series-blue)" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>`;
  svg += `<path d="${fatPath}" fill="none" stroke="var(--color-accent)" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>`;
  svg += `<circle cx="${xFor(last).toFixed(1)}" cy="${yFor(weekly[last].ctl).toFixed(1)}" r="4.5" fill="var(--color-series-blue)"/>`;
  svg += `<circle cx="${xFor(last).toFixed(1)}" cy="${yFor(weekly[last].atl).toFixed(1)}" r="4.5" fill="var(--color-accent)"/>`;
  weekly.forEach((w, i) => {
    const anchor = i === 0 && last > 0 ? "start" : i === last && last > 0 ? "end" : "middle";
    const cls = i === last ? "axis-label is-current" : "axis-label";
    svg += `<text x="${xFor(i).toFixed(1)}" y="${height - 6}" text-anchor="${anchor}" class="${cls}">${esc(t("coaching.week_short", { week: w.week }))}</text>`;
  });
  svg += "</svg>";
  el.innerHTML = svg;
}

function weeklyFitnessAlt(weekly) {
  if (!weekly.length) return "";
  const items = weekly.map((w) => {
    const week = t("coaching.week_short", { week: w.week });
    return `<li>${esc(week)} · ${esc(t("fitness.legend_fitness"))} ${fmtNumber(w.ctl, 1)} · ${esc(t("fitness.legend_fatigue"))} ${fmtNumber(w.atl, 1)}</li>`;
  }).join("");
  return `<ul class="sr-only">${items}</ul>`;
}

function loadSeriesAlt(days) {
  const items = days
    .filter((d) => (d.load || 0) > 0)
    .map((d) => {
      const source = d.source || (d.has_rpe ? "rpe" : "pace");
      return `<li>${esc(shortDate(d.date))} : ${fmtNumber(d.load, 1)} (${esc(loadSourceLabel(source))})</li>`;
    })
    .join("");
  return items ? `<ul class="sr-only">${items}</ul>` : "";
}

function renderFitness(load, fitness) {
  const body = $("#coaching-body");
  const days = fitness.days || [];
  const loadDays = load.days || days;
  const cur = fitness.current;
  const weekly = weeklyFitnessSeries(days);
  const usesHr = loadDays.some((d) => d.source === "hr");
  const formKey = cur ? (cur.calibrating ? "calibrating" : cur.form) : "neutral";
  const formLabel = FORM_BAND_LABELS[formKey] || FORM_BAND_LABELS.neutral;
  const html = [];

  html.push(`
    <section class="c-card" aria-labelledby="fit-chart-title">
      <header class="c-card-head">
        <h2 id="fit-chart-title" class="c-card-title">${esc(t("fitness.chart_fitness"))}</h2>
        ${cur ? `<div class="c-legend">
          <span class="c-legend-item"><span class="c-dot dot-blue" aria-hidden="true"></span>${esc(t("fitness.legend_fitness"))} <b class="num">${fmtNumber(cur.ctl, 1)}</b></span>
          <span class="c-legend-item"><span class="c-dot dot-accent" aria-hidden="true"></span>${esc(t("fitness.legend_fatigue"))} <b class="num">${fmtNumber(cur.atl, 1)}</b></span>
        </div>` : ""}
      </header>
      <div class="c-chart c-fitness-chart" id="fitness-chart"></div>
      ${weeklyFitnessAlt(weekly)}
      ${cur ? `<footer class="c-card-foot">
        <span class="c-foot-label">${esc(t("fitness.current_form"))}</span>
        <span class="c-foot-value form-${esc(formKey)}">${esc(fmtSignedOne(cur.tsb))} · ${esc(formLabel)}</span>
      </footer>` : ""}
    </section>`);

  if (cur) {
    html.push(`
    <div class="c-metrics">
      <div class="c-metric"><span class="c-metric-value">${fmtNumber(cur.ctl, 1)}</span><span class="c-metric-label">${esc(t("metric.ctl"))}</span></div>
      <div class="c-metric"><span class="c-metric-value">${fmtNumber(cur.atl, 1)}</span><span class="c-metric-label">${esc(t("metric.atl"))}</span></div>
      <div class="c-metric"><span class="c-metric-value form-${esc(cur.form)}">${esc(fmtSignedOne(cur.tsb))}${cur.tsb_pct != null && !cur.calibrating ? `<small>${cur.tsb_pct > 0 ? "+" : ""}${fmtNumber(cur.tsb_pct, 1)}%</small>` : ""}</span><span class="c-metric-label">${esc(cur.calibrating ? t("metric.tsb_calibrating") : t("metric.tsb"))}</span></div>
    </div>`);
  }

  html.push(`
    <section class="c-card" aria-labelledby="load-title">
      <h2 id="load-title" class="c-card-title">${esc(t("fitness.load_title"))}</h2>
      <div class="c-chart" id="load-bars"></div>
      ${loadSeriesAlt(loadDays)}
      <p class="c-legend-row">
        <span class="c-legend-item"><span class="c-dot dot-blue" aria-hidden="true"></span>${esc(t("fitness.legend_pace"))}</span>
        <span class="c-legend-item"><span class="c-dot dot-success" aria-hidden="true"></span>${esc(t("fitness.legend_hr"))}</span>
        <span class="c-legend-item"><span class="c-dot dot-warning" aria-hidden="true"></span>${esc(t("fitness.legend_rpe"))}</span>
      </p>
      ${
        (load.divergence || []).length
          ? `<h3 class="c-subtitle">${esc(t("fitness.divergence_title"))}</h3>
             <ul class="divergence-list">${load.divergence
               .map(
                 (d) =>
                   `<li><span class="muted">${fmtDate(d.date)}</span> · ${esc(d.name)} —
                    ${t("fitness.divergence_reads", {
                      rpe: d.rpe,
                      ratio: fmtNumber(d.ratio, 2),
                      direction: d.direction === "harder" ? t("fitness.direction.harder") : t("fitness.direction.easier"),
                    })} ${esc(t("fitness.divergence_cause"))}</li>`,
               )
               .join("")}</ul>`
          : ""
      }
    </section>`);

  html.push(`
    <section class="c-card" aria-labelledby="form-chart-title">
      <h2 id="form-chart-title" class="c-card-title">${esc(t("fitness.chart_form"))}</h2>
      <div class="c-chart" id="form-chart"></div>
      <p class="c-legend-row">
        <span class="c-legend-item"><span class="c-dot dot-success" aria-hidden="true"></span>${esc(t("fitness.legend_form"))}</span>
      </p>
    </section>`);

  html.push(`
    <details class="explain c-explain">
      <summary>${esc(t("common.how_computed"))}</summary>
      <p>${esc(t("fitness.sub"))}</p>
      <p>${esc(t("fitness.explain_1"))}</p>
      <p>${t("fitness.explain_2")}</p>
      <p>${t("fitness.explain_3")}</p>
      <p>${t("fitness.explain_4")}</p>
      ${usesHr ? `<p>${esc(t("fitness.explain_hr"))}</p>` : ""}
    </details>`);

  body.innerHTML = html.join("");
  renderWeeklyFitnessChart(document.getElementById("fitness-chart"), weekly);
  if (days.length) {
    renderLoadBars(document.getElementById("load-bars"), loadDays);
    svgLineChart(document.getElementById("form-chart"), [
      { name: "TSB", color: "var(--color-success)", points: days.map((d) => ({ y: d.tsb })) },
    ], {
      height: 200, includeZero: true, yFormat: "int",
      xLabels: days.map((d) => shortDate(d.date)),
      bands: [{ from: 5, to: 1000, color: "var(--color-success)" }, { from: -1000, to: -5, color: "var(--color-danger)" }],
    });
  }
}

/* --- Load change (acute:chronic ratio) --- */

async function loadAcwr() {
  const res = await fetch("/api/coaching/acwr");
  renderAcwr(await res.json());
}

function renderAcwr(data) {
  const body = $("#coaching-body");
  const days = data.days || [];
  const cur = data.current;
  const band = cur ? ACWR_BAND_META[cur.band] || ACWR_BAND_META.no_data : ACWR_BAND_META.no_data;

  const html = [];
  html.push(`
    <section class="c-card" aria-labelledby="acwr-title">
      <h2 id="acwr-title" class="c-card-title">${esc(t("coaching.tab.acwr"))}</h2>
      <p class="c-card-sub">${esc(t("acwr.sub"))}</p>
      ${loadStatusLineHtml(data.status, false)}
      ${cur ? `
      <div class="acwr-gauge">
        <div class="acwr-value" style="color:${band.textColor}">${cur.acwr != null ? fmtNumber(cur.acwr, 2) : "—"}</div>
        <div class="acwr-band-label" style="color:${band.textColor}">${esc(band.label)}</div>
        <div class="acwr-scale" aria-hidden="true">
          <div class="acwr-seg seg-down" style="flex:0.8" title="${esc(t("acwr.seg.ramping_down"))}"></div>
          <div class="acwr-seg seg-steady" style="flex:0.5" title="${esc(t("acwr.seg.steady"))}"></div>
          <div class="acwr-seg seg-up" style="flex:0.2" title="${esc(t("acwr.seg.ramping_up"))}"></div>
          <div class="acwr-seg seg-sharp" style="flex:0.7" title="${esc(t("acwr.seg.sharp_increase"))}"></div>
          <div class="acwr-marker" style="left:${acwrMarkerLeft(cur.acwr)}%"></div>
        </div>
        <div class="acwr-scale-labels"><span>${esc(t("acwr.scale.ramping_down"))}</span><span>${esc(t("acwr.scale.steady"))}</span><span>${esc(t("acwr.scale.ramping_up"))}</span><span>${esc(t("acwr.scale.sharp_increase"))}</span></div>
      </div>
      <p class="c-card-note">${t("acwr.acute_chronic", { acute: fmtNumber(cur.acute, 1), chronic: fmtNumber(cur.chronic, 1) })}</p>` : ""}
      <h3 class="c-subtitle">${esc(t("acwr.chart_title"))}</h3>
      <div class="c-chart" id="acwr-chart"></div>
      <details class="explain"><summary>${esc(t("common.how_computed"))}</summary>
        <p>${t("acwr.explain_1")}</p>
        <p>${t("acwr.explain_2")}</p>
        <p>${t("acwr.explain_3")}</p>
        <p>${esc(t("acwr.explain_4"))}</p>
        <p>${t("acwr.explain_5")}</p>
        <p>${t("acwr.explain_6")}</p>
      </details>
    </section>`);
  body.innerHTML = html.join("");

  if (days.length) {
    const pts = days.map((d) => ({ y: d.acwr }));
    svgLineChart(document.getElementById("acwr-chart"), [
      { color: "var(--color-indigo)", points: pts, width: 2 },
    ], {
      height: 240, includeZero: false, yFormat: "num", yMin: 0,
      xLabels: days.map((d) => shortDate(d.date)),
      bands: [
        { from: 0.8, to: 1.3, color: "var(--color-success)" },
        { from: 1.3, to: 1.5, color: "var(--color-warning)" },
        { from: 1.5, to: 100, color: "var(--color-danger)" },
      ],
    });
  }
}

function acwrMarkerLeft(acwr) {
  if (acwr == null) return 0;
  // scale 0 -> 2.2 maps to 0 -> 100
  return Math.max(0, Math.min(100, (acwr / 2.2) * 100));
}

/* --- Intensity distribution (80/20) --- */

async function loadIntensity() {
  const res = await fetch("/api/coaching/intensity");
  renderIntensity(await res.json());
}

function intensityRow(label, group, color) {
  const pct = group.time_pct;
  const width = Math.max(0, Math.min(100, pct));
  return `
    <div class="c-dist-row">
      <div class="c-dist-head">
        <span class="c-dist-label"><span class="c-dot dot-${color}" aria-hidden="true"></span>${esc(label)}</span>
        <span class="c-dist-pct">${esc(fmtNumber(pct, 1))}%</span>
      </div>
      <div class="c-dist-track" aria-hidden="true"><div class="c-dist-fill bg-${color}" style="width:${width}%"></div></div>
    </div>`;
}

function renderIntensity(data) {
  const body = $("#coaching-body");
  const rolling = data.rolling;
  const g = rolling.groups;
  const km = fmtNumber(rolling.total_distance_m / 1000, 1);
  const segments = [
    { pct: g.easy.time_pct, color: "blue" },
    { pct: g.moderate.time_pct, color: "peach" },
    { pct: g.hard.time_pct, color: "accent" },
  ].filter((s) => s.pct > 0)
    .map((s) => `<div class="c-stack-seg bg-${s.color}" style="flex:${s.pct} 1 0"></div>`)
    .join("");
  const html = `
    <section class="c-card" aria-labelledby="intensity-title">
      <header class="c-card-head">
        <div class="c-card-headtext">
          <h2 id="intensity-title" class="c-card-title">${esc(t("intensity.title"))}</h2>
          <p class="c-card-sub">${esc(t("intensity.window", { days: rolling.window_days, km }))}</p>
        </div>
        <span class="c-chip">${esc(t("intensity.target_chip"))}</span>
      </header>
      <div class="c-stack" aria-hidden="true">${segments}</div>
      <div class="c-dist">
        ${intensityRow(t("intensity.easy"), g.easy, "blue")}
        ${intensityRow(t("intensity.moderate"), g.moderate, "peach")}
        ${intensityRow(t("intensity.hard"), g.hard, "accent")}
      </div>
      <p class="c-card-note">${t("intensity.total", {
        time: fmtDuration(rolling.total_time_s),
        distance: fmtDistance(rolling.total_distance_m),
      })}</p>
      <details class="explain"><summary>${esc(t("common.how_computed"))}</summary>
        <p>${esc(t("intensity.sub", { days: rolling.window_days }))}</p>
        <p>${t("intensity.explain_1")}</p>
        <p>${esc(t("intensity.explain_2"))}</p>
        <p>${t("intensity.explain_3")}</p>
      </details>
    </section>`;
  body.innerHTML = html;
}

/* --- VO2max & race prediction --- */

async function loadVo2max() {
  const res = await fetch("/api/coaching/vo2max");
  renderVo2max(await res.json());
}

function renderVo2max(data) {
  const body = $("#coaching-body");
  const seed = data.seed;
  const preds = data.predictions || [];
  let predRows = preds.map((p) => {
    const actual = p.actual_time_s != null
      ? `${fmtDuration(p.actual_time_s)} <span class="muted">(${fmtDate(p.actual_date)})</span>`
      : `<span class="muted">${esc(t("vo2.no_race"))}</span>`;
    const extrapolated = p.reliable === false
      ? ` <span class="muted" title="${esc(t("vo2.extrapolated_title", { factor: fmtNumber(p.extrapolation, 1) }))}">~</span>`
      : "";
    return `<tr>
      <td>${esc(raceLabel(p.label))}</td>
      <td class="num"><span class="cell-main">${extrapolated}${fmtDuration(p.predicted_time_s)}</span><span class="cell-stack"><span class="cell-stack-label">${esc(t("vo2.your_best"))}</span> ${actual}</span></td>
      <td class="num">${fmtPaceShort(p.predicted_pace_s_per_km)}</td>
      <td class="num table-stack-col">${actual}</td>
    </tr>`;
  }).join("");

  const html = `
    <section class="c-card" aria-labelledby="vo2-title">
      <h2 id="vo2-title" class="c-card-title">${esc(t("vo2.title"))}</h2>
      <p class="c-card-sub">${t("vo2.sub")}</p>
      <div class="vo2max-head">
        <div class="metric-card"><span class="metric-value">${data.effective_vo2max != null ? fmtNumber(data.effective_vo2max, 1) : "—"}</span><span class="metric-label">${esc(t("vo2.effective_label"))}</span></div>
        ${seed ? `<div class="metric-card"><span class="metric-value">${fmtDuration(seed.time_s)}</span><span class="metric-label">${esc(t("vo2.best_effort", { label: raceLabel(seed.label), date: fmtDate(seed.date) }))}</span></div>` : ""}
      </div>
      <div class="table-wrap" role="region" aria-label="${esc(t("vo2.table_aria"))}" tabindex="0">
        <table class="data" aria-label="${esc(t("vo2.table_aria"))}">
          <thead><tr><th scope="col">${esc(t("common.distance"))}</th><th scope="col" class="num">${esc(t("vo2.predicted"))}</th><th scope="col" class="num">${esc(t("vo2.predicted_pace"))}</th><th scope="col" class="num table-stack-col">${esc(t("vo2.your_best"))}</th></tr></thead>
          <tbody>${predRows}</tbody>
        </table>
      </div>
      <h3 class="c-subtitle">${esc(t("vo2.critical_speed"))}</h3>
      ${renderCriticalSpeed(data.critical_speed)}

      <h3 class="c-subtitle">${esc(t("vo2.durability"))}</h3>
      ${renderDurability(data.durability)}

      <details class="explain"><summary>${esc(t("common.how_computed"))}</summary>
        <p>${t("vo2.explain_1")}</p>
        <p>${t("vo2.explain_2")}</p>
        <p>${t("vo2.explain_3")}</p>
        <p>${esc(t("vo2.explain_4"))}</p>
        <p>${t("vo2.explain_5")}</p>
        <p>${t("vo2.explain_6")}</p>
      </details>
    </section>`;
  body.innerHTML = html;
}

function renderCriticalSpeed(cs) {
  if (!cs) {
    return `<p class="empty-note">${esc(t("vo2.cs_empty"))}</p>`;
  }
  const warnings = (cs.warnings || [])
    .map((w) => `<li>${esc(w)}</li>`)
    .join("");
  return `
    <div class="vo2max-head">
      <div class="metric-card"><span class="metric-value">${fmtPaceShort(cs.pace_s_per_km)}</span><span class="metric-label">${esc(t("vo2.cs_pace"))}</span></div>
      <div class="metric-card"><span class="metric-value">${fmtNumber(cs.d_prime_m, 0)} m</span><span class="metric-label">${esc(t("vo2.cs_dprime"))}</span></div>
      <div class="metric-card"><span class="metric-value">${cs.r2 != null ? fmtNumber(cs.r2, 3) : "—"}</span><span class="metric-label">${esc(t("vo2.cs_fit", { points: cs.points }))}</span></div>
    </div>
    ${warnings ? `<ul class="divergence-list">${warnings}</ul>` : ""}`;
}

function renderDurability(d) {
  if (!d || !(d.runs || []).length) {
    return `<p class="empty-note">${esc(t("vo2.fade_empty"))}</p>`;
  }
  const rows = d.runs
    .map(
      (r) => `<tr>
        <td>${fmtDate(r.date)}<span class="cell-stack"><span class="cell-stack-label">${esc(t("common.distance"))}</span> ${fmtNumber(r.distance_m / 1000, 1)} km</span></td>
        <td class="num table-stack-col">${fmtNumber(r.distance_m / 1000, 1)} km</td>
        <td class="num">${fmtPaceShort(r.first_half_pace_s_per_km)}</td>
        <td class="num">${fmtPaceShort(r.second_half_pace_s_per_km)}</td>
        <td class="num ${r.fade_pct > 3 ? "delta-down" : r.fade_pct < -1 ? "delta-up" : ""}">${r.fade_pct > 0 ? "+" : ""}${fmtNumber(r.fade_pct, 1)}%</td>
      </tr>`,
    )
    .join("");
  const trend =
    d.trend_pct != null
      ? `<p class="muted">${esc(t("vo2.fade_trend", {
        recent: d.runs_compared[0],
        recent_avg: fmtNumber(d.recent_avg_fade_pct, 1),
        previous_avg: fmtNumber(d.previous_avg_fade_pct, 1),
        previous: d.runs_compared[1],
        trend: `${d.trend_pct > 0 ? "+" : ""}${fmtNumber(d.trend_pct, 1)}`,
      }))}</p>`
      : "";
  return `${trend}
    <div class="table-wrap" role="region" aria-label="${esc(t("vo2.fade_aria"))}" tabindex="0">
      <table class="data" aria-label="${esc(t("vo2.fade_aria"))}">
        <thead><tr><th scope="col">${esc(t("common.date"))}</th><th scope="col" class="num table-stack-col">${esc(t("common.distance"))}</th><th scope="col" class="num">${esc(t("vo2.first_half"))}</th><th scope="col" class="num">${esc(t("vo2.second_half"))}</th><th scope="col" class="num">${esc(t("vo2.fade"))}</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>`;
}

/* --- Race-day pacing --- */

function haversineMeters(lat1, lon1, lat2, lon2) {
  const toRad = (deg) => (deg * Math.PI) / 180;
  const dLat = toRad(lat2 - lat1);
  const dLon = toRad(lon2 - lon1);
  const a = Math.sin(dLat / 2) ** 2
    + Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2;
  return 2 * 6371000 * Math.asin(Math.sqrt(a));
}

// Sum the GPX course length in the browser so the chosen file can select the
// matching distance before the plan is built. Track segments are independent.
function gpxDistanceMeters(text) {
  if (!text) return null;
  const doc = new DOMParser().parseFromString(text, "application/xml");
  if (!doc || doc.getElementsByTagName("parsererror").length) return null;
  let total = 0;
  let previous = null;
  let count = 0;
  for (const el of doc.getElementsByTagName("*")) {
    const tag = String(el.localName || el.tagName || "").toLowerCase();
    if (tag === "trkseg") { previous = null; continue; }
    if (tag !== "trkpt" && tag !== "rtept") continue;
    const lat = parseFloat(el.getAttribute("lat"));
    const lon = parseFloat(el.getAttribute("lon"));
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) continue;
    if (previous) total += haversineMeters(previous[0], previous[1], lat, lon);
    previous = [lat, lon];
    count += 1;
  }
  return count >= 2 && total > 0 ? total : null;
}

async function renderPacing() {
  const body = $("#coaching-body");
  body.innerHTML = `
    <section class="c-card" aria-labelledby="pacing-title">
      <h2 id="pacing-title" class="c-card-title">${esc(t("pacing.title"))}</h2>
      <p class="c-card-sub">${t("pacing.sub")}</p>
      <form id="pacing-form" class="goal-form">
        <label for="pacing-file"><span>${esc(t("pacing.course"))}</span>
          <input type="file" id="pacing-file" accept=".gpx,application/gpx+xml" required />
        </label>
        <label for="pacing-distance"><span>${esc(t("pacing.target_distance"))}</span>
          <select id="pacing-distance"></select>
        </label>
        <label for="pacing-minutes"><span>${esc(t("pacing.target_time"))}</span>
          <input type="number" id="pacing-minutes" min="5" max="1440" step="1" />
        </label>
        <button class="btn" type="submit">${esc(t("pacing.build"))}</button>
      </form>
      <p class="c-card-note" id="pacing-warning" role="status" hidden></p>
      <p class="c-card-note" id="pacing-hint"></p>
      <div id="pacing-result"></div>
      <details class="explain"><summary>${esc(t("common.how_computed"))}</summary>
        <p>${t("pacing.explain_1")}</p>
        <p>${esc(t("pacing.explain_2"))}</p>
      </details>
    </section>`;

  const select = $("#pacing-distance");
  const minutes = $("#pacing-minutes");
  const hint = $("#pacing-hint");
  const warning = $("#pacing-warning");
  const fileInput = $("#pacing-file");
  let preds = [];
  let courseMeters = null;
  let timeEdited = false;
  const selectedPred = () =>
    preds.find((p) => String(p.distance_m) === String(select.value)) || null;
  const applySelectedTime = () => {
    const pred = selectedPred();
    if (pred) minutes.value = Math.round((pred.predicted_time_s || 0) / 60);
  };
  const updateWarning = () => {
    if (!warning) return;
    const pred = selectedPred();
    if (courseMeters == null || !pred) {
      warning.hidden = true;
      warning.textContent = "";
      return;
    }
    const differs = Math.abs(pred.distance_m - courseMeters) / pred.distance_m > 0.05;
    if (differs) {
      const kmRounded = Math.round((courseMeters / 1000) * 10) / 10;
      warning.textContent = t("pacing.course_mismatch", {
        km: fmtNumber(courseMeters / 1000, Number.isInteger(kmRounded) ? 0 : 1),
        label: raceLabel(pred.label),
      });
      warning.hidden = false;
    } else {
      warning.hidden = true;
      warning.textContent = "";
    }
  };
  try {
    const data = await fetch("/api/coaching/vo2max").then((r) => r.json());
    preds = (data.predictions || []).filter((p) => p.predicted_time_s);
    select.innerHTML = preds
      .map((p) => `<option value="${p.distance_m}" data-time="${Math.round(p.predicted_time_s / 60)}">${esc(raceLabel(p.label))} — ${fmtDuration(p.predicted_time_s)}</option>`)
      .join("");
    if (preds.length) {
      const half = preds.find((p) => /half|21/i.test(p.label)) || preds[preds.length - 1];
      select.value = String(half.distance_m);
      applySelectedTime();
      hint.textContent = t("pacing.hint_default");
    } else {
      hint.textContent = t("pacing.hint_no_prediction");
    }
  } catch (err) {
    hint.textContent = t("pacing.hint_load_error");
  }
  select.addEventListener("change", () => {
    timeEdited = false;
    applySelectedTime();
    updateWarning();
  });
  minutes.addEventListener("input", () => { timeEdited = true; });
  fileInput.addEventListener("change", async () => {
    courseMeters = null;
    const file = fileInput.files[0];
    if (!file) { updateWarning(); return; }
    try {
      courseMeters = gpxDistanceMeters(await file.text());
    } catch (err) {
      courseMeters = null;
    }
    if (courseMeters != null && preds.length) {
      const near = preds.find((p) => Math.abs(p.distance_m - courseMeters) / p.distance_m <= 0.05);
      if (near && !timeEdited) {
        select.value = String(near.distance_m);
        applySelectedTime();
      }
    }
    updateWarning();
  });

  $("#pacing-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const file = $("#pacing-file").files[0];
    const result = $("#pacing-result");
    if (!file) return;
    const seconds = Math.round(Number(minutes.value) * 60);
    if (!seconds || seconds < 300) {
      result.innerHTML = `<p class="empty-note">${esc(t("pacing.min_time"))}</p>`;
      return;
    }
    result.innerHTML = `<p class="empty-note">${esc(t("pacing.building"))}</p>`;
    const res = await fetch(`/api/coaching/pacing?target_time_s=${seconds}`, {
      method: "POST",
      headers: { "Content-Type": "application/gpx+xml" },
      body: await file.text(),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      result.innerHTML = `<p class="empty-note">${esc(serverError(data.detail, "pacing.read_error"))}</p>`;
      return;
    }
    renderPacingPlan(result, data);
  });
}

function renderPacingPlan(host, plan) {
  const rows = (plan.splits || [])
    .map(
      (s) => `<tr>
        <td class="num">${fmtNumber(s.km, 0)}${s.partial ? ` <span class="muted">(${fmtNumber(s.distance_m / 1000, 2)} km)</span>` : ""}</td>
        <td class="num">${s.elevation_gain_m > 0 ? "+" : ""}${fmtNumber(s.elevation_gain_m, 0)} m</td>
        <td class="num">${s.grade_pct > 0 ? "+" : ""}${fmtNumber(s.grade_pct, 1)}%</td>
        <td class="num">${fmtPaceShort(s.pace_s_per_km)}</td>
        <td class="num">${fmtDuration(s.cumulative_time_s)}</td>
      </tr>`,
    )
    .join("");
  host.innerHTML = `
    <div class="vo2max-head">
      <div class="metric-card"><span class="metric-value">${fmtNumber(plan.distance_m / 1000, 1)} km</span><span class="metric-label">${esc(t("pacing.card_course", { climb: fmtNumber(plan.elevation_gain_m, 0) }))}</span></div>
      <div class="metric-card"><span class="metric-value">${fmtDuration(plan.target_time_s)}</span><span class="metric-label">${esc(t("pacing.card_target"))}</span></div>
      <div class="metric-card"><span class="metric-value">${fmtPaceShort(plan.average_pace_s_per_km)}</span><span class="metric-label">${esc(t("pacing.card_avg_pace"))}</span></div>
      <div class="metric-card"><span class="metric-value">${fmtPaceShort(plan.flat_equivalent_pace_s_per_km)}</span><span class="metric-label">${esc(t("pacing.card_flat_effort"))}</span></div>
    </div>
    <div class="table-wrap" role="region" aria-label="${esc(t("pacing.table_aria"))}" tabindex="0">
      <table class="data" aria-label="${esc(t("pacing.table_aria"))}">
        <thead><tr><th scope="col" class="num">${esc(t("splits.km"))}</th><th scope="col" class="num">${esc(t("pacing.climb"))}</th><th scope="col" class="num">${esc(t("pacing.grade"))}</th><th scope="col" class="num">${esc(t("common.pace"))}</th><th scope="col" class="num">${esc(t("pacing.elapsed"))}</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>
    <p class="c-card-note">${esc(t("pacing.constraint", { model: plan.model }))}</p>`;
}

/* --- Plans --- */

function renderPlans() {
  const body = $("#coaching-body");
  body.innerHTML = `
    <div class="coaching-grid">
      <section class="c-card" aria-labelledby="plan-new-title">
        <h2 id="plan-new-title" class="c-card-title">${esc(t("plans.new_title"))}</h2>
        <p class="c-card-sub">${esc(t("plans.sub"))}</p>
        <form id="plan-form" class="goal-form">
          <label><span>${esc(t("plans.name"))}</span>
            <input type="text" id="plan-name" placeholder="${esc(t("plans.placeholder_name"))}" />
          </label>
          <label><span>${esc(t("plans.goal_type"))}</span>
            <select id="plan-mode">
              <option value="race">${esc(t("plans.mode.race"))}</option>
              <option value="km">${esc(t("plans.mode.km"))}</option>
              <option value="time">${esc(t("plans.mode.time"))}</option>
            </select>
          </label>
          <div id="plan-race-fields">
            <label><span>${esc(t("plans.race_distance"))}</span>
              <select id="plan-distance">
                <option value="5000">5 km</option>
                <option value="10000">10 km</option>
                <option value="21097">${esc(t("race.half_marathon"))}</option>
                <option value="42195">${esc(t("race.marathon"))}</option>
              </select>
            </label>
            <label><span>${esc(t("plans.race_date"))}</span>
              <input type="date" id="plan-date" />
            </label>
          </div>
          <div id="plan-volume-fields" class="hidden">
            <label id="plan-volume-label"><span>${esc(t("plans.volume_km"))}</span>
              <input type="number" id="plan-volume" step="1" min="5" placeholder="${esc(t("common.placeholder.example_40"))}" />
            </label>
          </div>
          <label><span>${esc(t("plans.sessions_per_week"))}</span>
            <select id="plan-sessions">
              <option value="3">3</option>
              <option value="4" selected>4</option>
              <option value="5">5</option>
              <option value="6">6</option>
            </select>
          </label>
          <button type="submit" class="btn">${esc(t("plans.generate"))}</button>
        </form>
        <p class="form-error" id="plan-error" role="alert" hidden></p>
      </section>
      <section class="c-card" aria-labelledby="plans-saved-title">
        <h2 id="plans-saved-title" class="c-card-title">${esc(t("plans.saved"))}</h2>
        <div id="plans-list"></div>
      </section>
    </div>
    <div id="plan-result"></div>`;
  loadPlansList();
  updatePlanMode();
  const planDate = $("#plan-date");
  if (planDate) planDate.min = isoDateLocal(new Date());
  $("#plan-form").addEventListener("submit", submitPlan);
  $("#plan-mode").addEventListener("change", updatePlanMode);
}

function updatePlanMode() {
  const mode = $("#plan-mode").value;
  $("#plan-race-fields").classList.toggle("hidden", mode !== "race");
  $("#plan-volume-fields").classList.toggle("hidden", mode === "race");
  const volLabel = $("#plan-volume-label");
  if (mode === "km") { volLabel.innerHTML = `<span>${esc(t("plans.volume_km"))}</span> <input type="number" id="plan-volume" step="1" min="5" placeholder="${esc(t("common.placeholder.example_40"))}" />`; }
  else if (mode === "time") { volLabel.innerHTML = `<span>${esc(t("plans.volume_min"))}</span> <input type="number" id="plan-volume" step="15" min="30" placeholder="${esc(t("plans.placeholder_volume_min"))}" />`; }
}

async function submitPlan(e) {
  e.preventDefault();
  const name = $("#plan-name").value.trim();
  const mode = $("#plan-mode").value;
  const sessions = parseInt($("#plan-sessions").value, 10);
  const payload = { name, sessions_per_week: sessions };
  if (mode === "race") {
    payload.goal_distance_m = parseInt($("#plan-distance").value, 10);
    const d = $("#plan-date").value;
    if (!d) { alert(t("plans.err_date")); return; }
    payload.goal_date = d;
  } else if (mode === "km") {
    const km = parseFloat($("#plan-volume").value);
    if (!km || km <= 0) { alert(t("plans.err_volume")); return; }
    payload.weekly_target_m = km * 1000;
  } else {
    const min = parseFloat($("#plan-volume").value);
    if (!min || min <= 0) { alert(t("plans.err_volume")); return; }
    payload.weekly_target_s = min * 60;
  }
  const errorEl = $("#plan-error");
  if (errorEl) { errorEl.hidden = true; errorEl.textContent = ""; }
  const res = await fetch(`/api/coaching/plans?lang=${encodeURIComponent(I18N.lang)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    if (errorEl) {
      errorEl.textContent = data.detail || t("plans.err_failed");
      errorEl.hidden = false;
    }
    return;
  }
  const plan = await res.json();
  renderPlanDetail(plan);
  loadPlansList();
}

// Translate a plan's stored facts, falling back to the legacy English
// sentence only to recover the facts a plan saved before #24 did not store.
function raceDistanceFromLabel(label) {
  const text = String(label || "").trim();
  if (/^(half marathon|semi[-\s]?marathon)$/i.test(text)) return 21097;
  if (/^marathon$/i.test(text)) return 42195;
  const km = /^(\d+(?:[.,]\d+)?)\s*km$/i.exec(text);
  if (km) return Number(km[1].replace(",", ".")) * 1000;
  return null;
}

function raceDistanceLabel(m) {
  if (m == null) return "";
  const d = Number(m);
  if (!Number.isFinite(d)) return "";
  if (Math.abs(d - 21097) < 1) return t("race.half_marathon");
  if (Math.abs(d - 42195) < 1) return t("race.marathon");
  const km = Math.round((d / 1000) * 10) / 10;
  const digits = Number.isInteger(km) ? 0 : 1;
  return `${fmtNumber(km, digits)} km`;
}

function planFacts(plan) {
  const p = plan || {};
  const desc = String(p.goal_description || "").trim();
  let kind = p.kind === "race" || p.kind === "weekly" ? p.kind : (/^race:/i.test(desc) ? "race" : "weekly");
  let goalDistance = p.goal_distance_m != null ? Number(p.goal_distance_m) : null;
  if (!Number.isFinite(goalDistance)) goalDistance = null;
  let goalDate = p.goal_date || null;
  let weeklyTarget = p.weekly_target_s != null ? Number(p.weekly_target_s) : null;
  if (!Number.isFinite(weeklyTarget)) weeklyTarget = null;
  if (kind === "race") {
    const m = /^Race:\s*(.+?)(?:\s+on\s+(\d{4}-\d{2}-\d{2}))?$/i.exec(desc);
    if (m) {
      if (goalDistance == null) goalDistance = raceDistanceFromLabel(m[1].trim());
      if (!goalDate && m[2]) goalDate = m[2];
    }
  } else if (weeklyTarget == null) {
    const m = /Weekly volume target(?:\s+of\s+(\d+(?:\.\d+)?)\s*min(?:\s+per\s+week)?)?/i.exec(desc);
    if (m && m[1]) weeklyTarget = Number(m[1]) * 60;
  }
  return {
    kind,
    goal_distance_m: goalDistance,
    goal_date: goalDate,
    weekly_target_s: weeklyTarget,
  };
}

function planDisplayName(plan) {
  const raw = String((plan && plan.name) || "").trim();
  if (!raw || raw === PLAN_DEFAULT_NAME) return t("plans.default_name");
  return raw;
}

function planGoalText(plan) {
  const facts = planFacts(plan);
  if (facts.kind === "race") {
    const distance = raceDistanceLabel(facts.goal_distance_m);
    if (distance && facts.goal_date) {
      return t("plans.goal.race", { distance, date: fmtDate(facts.goal_date) });
    }
    if (distance) return t("plans.goal.race_no_date", { distance });
    const fallback = String((plan && plan.goal_description) || "").trim();
    return fallback || t("plans.goal.weekly");
  }
  if (facts.weekly_target_s != null && facts.weekly_target_s > 0) {
    return t("plans.goal.weekly_time", { minutes: fmtNumber(facts.weekly_target_s / 60, 0) });
  }
  return t("plans.goal.weekly");
}

function supportTemplateKey(item) {
  if (!item) return "";
  const key = String(item.template_key || "");
  if (key && Object.prototype.hasOwnProperty.call(SUPPORT_TEMPLATE_LABELS, key)) return key;
  const title = String(item.title || "").trim();
  if (title && Object.prototype.hasOwnProperty.call(SUPPORT_TITLE_TO_KEY, title)) {
    return SUPPORT_TITLE_TO_KEY[title];
  }
  return "";
}

function sessionDisplayTitle(session) {
  const key = supportTemplateKey(session);
  if (key) return SUPPORT_TEMPLATE_LABELS[key];
  return String((session && session.title) || "");
}

function workoutDescription(type) {
  return WORKOUT_DESCRIPTIONS[type] || "";
}

function renderPlanNote(note) {
  if (!note) return "";
  if (typeof note === "string") {
    return `<p class="c-card-note">${esc(note)}</p>`;
  }
  if (note.code === "starts_on") {
    return `<p class="c-card-note">${esc(t("plans.note.starts_on", { date: fmtDate(note.date) }))}</p>`;
  }
  if (note.code === "volume_not_reached") {
    return `<p class="c-card-note">${esc(t("plans.note.volume_not_reached", {
      peak: fmtNumber(note.peak, 0),
      usual: fmtNumber(note.usual, 0),
    }))}</p>`;
  }
  if (note.code === "no_history") {
    return `<p class="c-card-note">${esc(t("plans.note.no_history"))}</p>`;
  }
  return "";
}

function renderPlanDetail(plan) {
  const el = $("#plan-result");
  state.shownPlanId = plan && plan.id != null ? String(plan.id) : null;
  const weeks = plan.weeks_plan || [];
  const weeksCount = plan.weeks || weeks.length || 1;
  const peakWeekly = plan.peak_weekly_min != null
    ? plan.peak_weekly_min
    : weeks.reduce((max, w) => Math.max(max, Number(w.volume_min) || 0), 0);
  const weekCards = weeks.map((w) => {
    const sessions = w.sessions.map((s) => {
      const meta = WORKOUT_TYPE_META[s.type] || { label: s.type, icon: "•" };
      const parts = [];
      if (s.duration_min != null) parts.push(`${fmtNumber(s.duration_min, 0)} min`);
      if (s.distance_km != null) parts.push(`${fmtNumber(s.distance_km, 1)} km`);
      if (s.zones) parts.push(s.zones);
      const desc = workoutDescription(s.type);
      return `<div class="plan-session">
        <span class="plan-session-type">${meta.icon} ${esc(meta.label)}</span>
        <span class="plan-session-meta">${esc(parts.join(" · "))}</span>
        ${desc ? `<span class="plan-session-desc">${esc(desc)}</span>` : ""}
      </div>`;
    }).join("");
    const weekType = WEEK_TYPE_LABELS[w.type] || WEEK_TYPE_LABELS.build;
    return `<div class="plan-week ${w.type}">
      <div class="plan-week-head"><b>${esc(t("plans.week", { week: w.week }))}</b> <span class="badge ${w.type}">${esc(weekType)}</span> <span class="muted">${esc(t("plans.min_per_week", { minutes: fmtNumber(w.volume_min, 0) }))}</span></div>
      ${sessions}
    </div>`;
  }).join("");

  el.innerHTML = `
    <section class="c-card" aria-labelledby="plan-detail-title">
      <h2 id="plan-detail-title" class="c-card-title">${esc(planDisplayName(plan))}</h2>
      <p class="c-card-sub">${esc(t("plans.meta", {
        goal: planGoalText(plan),
        weeks: weeksCount,
        peak: fmtNumber(peakWeekly, 0),
        peak_h: fmtNumber(peakWeekly / 60, 1),
      }))}</p>
      ${
        plan.projection
          ? `<p class="c-card-sub">${t("plans.projection", {
            start: fmtNumber(plan.projection.start_ctl, 1),
            end: fmtNumber(plan.projection.final_ctl, 1),
            peak: fmtNumber(plan.projection.peak_ctl, 1),
          })}</p>`
          : ""
      }
      ${(plan.notes || []).map(renderPlanNote).join("")}
      <p class="c-card-sub">${t("plans.support_note")}</p>
      <div class="plan-weeks">${weekCards}</div>
    </section>`;
}

async function loadPlansList() {
  const res = await fetch("/api/coaching/plans");
  const data = await res.json();
  const el = $("#plans-list");
  const plans = data.plans || [];
  if (!plans.length) {
    el.innerHTML = `<p class="empty-note">${esc(t("plans.empty"))}</p>`;
    state.pendingPlanId = null;
    return;
  }
  el.innerHTML = plans.map((p) => `
    <div class="plan-row" data-id="${p.id}">
      <div class="plan-row-info">
        <b>${esc(planDisplayName(p))}</b>
        <span class="muted">${esc(planGoalText(p))} · ${esc(t("plans.weeks", { count: p.weeks }))}</span>
      </div>
      <button class="btn ghost small plan-open">${esc(t("common.open"))}</button>
      <button class="btn ghost small plan-delete" aria-label="${esc(t("plans.delete_aria", { name: planDisplayName(p) }))}">✕</button>
    </div>`).join("");
  el.querySelectorAll(".plan-open").forEach((b) => b.addEventListener("click", async () => {
    const r = await fetch(`/api/coaching/plans/${b.closest(".plan-row").dataset.id}`);
    const plan = await r.json();
    const detail = plan.data || plan;
    renderPlanDetail({
      ...detail,
      id: plan.id,
      name: detail.name || plan.name,
      goal_description: detail.goal_description || plan.goal_description,
      weeks: detail.weeks || plan.weeks,
    });
  }));
  el.querySelectorAll(".plan-delete").forEach((b) => b.addEventListener("click", async () => {
    const row = b.closest(".plan-row");
    const id = row.dataset.id;
    const plan = plans.find((p) => String(p.id) === String(id));
    const name = planDisplayName(plan || { name: "" });
    if (!confirm(t("plans.confirm_delete", { name }))) return;
    await fetch(`/api/coaching/plans/${id}`, { method: "DELETE" });
    if (state.shownPlanId != null && String(state.shownPlanId) === String(id)) {
      const result = $("#plan-result");
      if (result) result.innerHTML = "";
      state.shownPlanId = null;
    }
    if (state.plannerPlan && String(state.plannerPlan.id) === String(id)) state.plannerPlan = null;
    loadPlansList();
  }));
  const pending = state.pendingPlanId;
  state.pendingPlanId = null;
  if (pending != null) {
    const row = [...el.querySelectorAll(".plan-row")]
      .find((r) => r.dataset.id === String(pending));
    const open = row && row.querySelector(".plan-open");
    if (open) open.click();
  }
}

/* --- Coach (insight cards + optional LLM chat) --- */

// Canonical English prompts, frozen against bench/fixtures (test_bench_fixtures
// checks they match the UI). The displayed text is translated per language.
const COACH_SUGGESTIONS = [
  "What should I do this week?",
  "Why did my load change?",
  "How is my 80/20 balance?",
  "Am I ready for a 10k?",
  "Review my last 4 weeks.",
];

const COACH_SUGGESTIONS_I18N = [
  t("coach.suggestion_1"),
  t("coach.suggestion_2"),
  t("coach.suggestion_3"),
  t("coach.suggestion_4"),
  t("coach.suggestion_5"),
];

/* --------------------------- Coach chat --------------------------- */

function renderChatPanel(hostId, prefix) {
  const host = document.getElementById(hostId);
  if (!host) return;
  if (!COACH_ENABLED) return;
  host.innerHTML = `
    <div class="coach-status" id="${prefix}-status">${esc(t("coach.status_checking"))}</div>
    <div class="coach-model-row">
      <label class="coach-model-label" for="${prefix}-model">${esc(t("coach.model"))}</label>
      <select id="${prefix}-model" class="coach-model"></select>
      <button class="btn ghost small hidden" type="button" id="${prefix}-model-edit">${esc(t("common.edit"))}</button>
      <button class="btn ghost small hidden" type="button" id="${prefix}-model-delete">${esc(t("common.delete"))}</button>
      <button class="btn ghost small hidden" type="button" id="${prefix}-model-restore"
        title="${esc(t("coach.restore_title"))}">${esc(t("coach.restore"))}</button>
    </div>
    <div id="${prefix}-model-form" class="model-form-host hidden"></div>
    <div class="coach-messages" id="${prefix}-messages" role="log" aria-live="polite" aria-relevant="additions"></div>
    <div class="coach-suggestions" id="${prefix}-suggestions"></div>
    <form id="${prefix}-form" class="coach-input-row">
      <label class="sr-only" for="${prefix}-input">${esc(t("coach.message_label"))}</label>
      <textarea id="${prefix}-input" rows="2" placeholder="${esc(t("coach.input_placeholder"))}"></textarea>
      <div class="coach-actions">
        <button class="btn" type="submit" id="${prefix}-send">${esc(t("coach.send"))}</button>
        <button class="btn ghost" type="button" id="${prefix}-review">${esc(t("coach.weekly_review"))}</button>
        <button class="btn ghost" type="button" id="${prefix}-clear">${esc(t("coach.clear"))}</button>
      </div>
    </form>`;
  renderChatHistory(prefix);
  renderChatSuggestions(prefix);
  const form = document.getElementById(prefix + "-form");
  const editBtn = document.getElementById(prefix + "-model-edit");
  if (editBtn) editBtn.addEventListener("click", () => openModelEditor(prefix));
  const deleteBtn = document.getElementById(prefix + "-model-delete");
  if (deleteBtn) deleteBtn.addEventListener("click", () => deleteSelectedModel(prefix));
  const restoreBtn = document.getElementById(prefix + "-model-restore");
  if (restoreBtn) restoreBtn.addEventListener("click", () => restoreHiddenModels(prefix));
  if (form) form.addEventListener("submit", (e) => {
    e.preventDefault();
    const input = document.getElementById(prefix + "-input");
    sendChatFrom(prefix, input ? input.value : "");
  });
  const review = document.getElementById(prefix + "-review");
  if (review) review.addEventListener("click", () => chatReviewFrom(prefix));
  const clear = document.getElementById(prefix + "-clear");
  if (clear) clear.addEventListener("click", () => {
    state.chatHistory = [];
    renderChatHistory(prefix);
  });
  loadChatStatus(prefix);
}

function renderChatSuggestions(prefix) {
  const el = document.getElementById(prefix + "-suggestions");
  if (!el) return;
  el.innerHTML = COACH_SUGGESTIONS_I18N.map((s) =>
    `<button type="button" class="coach-chip">${esc(s)}</button>`).join("");
  el.querySelectorAll(".coach-chip").forEach((b) =>
    b.addEventListener("click", () => sendChatFrom(prefix, b.textContent)));
}

function renderChatHistory(prefix) {
  const wrap = document.getElementById(prefix + "-messages");
  if (!wrap) return;
  wrap.innerHTML = "";
  for (const m of state.chatHistory) addChatBubble(prefix, m.role, m.content);
}

function addChatBubble(prefix, role, text) {
  const wrap = document.getElementById(prefix + "-messages");
  if (!wrap) return null;
  const el = document.createElement("div");
  el.className = "coach-msg " + role;
  el.innerHTML = renderCoachText(text);
  wrap.appendChild(el);
  wrap.scrollTop = wrap.scrollHeight;
  return el;
}

function addChatThinking(prefix) {
  return addChatBubble(prefix, "assistant thinking", t("coach.thinking"));
}

// Deterministic guard (ADR-0015): the server refuses to call the model over
// active pain or a sharp load increase and returns stable reason codes.
function coachBlockedText(reasons) {
  const lines = [t("coach.blocked_title")];
  const byCode = {
    active_pain: () => t("coach.blocked_active_pain"),
    sharp_increase: () => t("coach.blocked_sharp_increase"),
  };
  let known = false;
  (reasons || []).forEach((code) => {
    const render = byCode[code];
    if (render) {
      known = true;
      lines.push(`- ${render()}`);
    }
  });
  if (!known) lines.push(`- ${t("coach.blocked_generic")}`);
  return lines.join("\n");
}

function renderCoachText(text) {
  const safe = esc(text || "");
  const lines = safe.split(/\r?\n/);
  let html = "";
  let inList = false;
  const bold = (s) => s.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  for (const raw of lines) {
    const line = raw.trimEnd();
    const item = /^\s*[-*•]\s+(.*)$/.exec(line);
    if (item) {
      if (!inList) { html += "<ul>"; inList = true; }
      html += `<li>${bold(item[1])}</li>`;
    } else {
      if (inList) { html += "</ul>"; inList = false; }
      if (line.trim() === "") html += "<br>";
      else html += `<p>${bold(line)}</p>`;
    }
  }
  if (inList) html += "</ul>";
  return html || "<p></p>";
}

const NEW_MODEL_VALUE = "__new__";

async function loadChatStatus(prefix, preferredId = null) {
  const el = document.getElementById(prefix + "-status");
  if (!el) return;
  try {
    const status = await fetch("/api/coaching/chat/status").then((r) => r.json());
    state.coachConfigured = !!status.configured;
    state.chatStatus = state.chatStatus || {};
    state.chatStatus[prefix] = status;
    const select = document.getElementById(prefix + "-model");
    const chatModels = (status.models || []).filter((m) => (m.roles || []).includes("chat"));
    if (select) {
      // Hosted mode offers one admin model: no registry, no "new model" entry.
      select.innerHTML =
        chatModels
          .map((m) => {
            const missing = m.configured ? "" : ` ${t("coach.missing_key")}`;
            return `<option value="${esc(m.id)}"${m.configured ? "" : " disabled"}>${esc(m.name)}${missing}</option>`;
          })
          .join("") +
        (COACH_ENABLED && !SERVER_MODE
          ? `<option value="${NEW_MODEL_VALUE}">${esc(t("coach.new_model"))}</option>`
          : "");
      const stored = preferredId || localStorage.getItem("coachModel");
      const preferred =
        chatModels.find((m) => m.id === stored && m.configured) ||
        chatModels.find((m) => m.id === status.default && m.configured) ||
        chatModels.find((m) => m.configured);
      if (preferred) select.value = preferred.id;
      select.onchange = () => {
        if (select.value === NEW_MODEL_VALUE) {
          renderModelForm(prefix);
          return;
        }
        hideNewModelForm(prefix);
        localStorage.setItem("coachModel", select.value);
        updateChatStatusLine(prefix, status);
        updateModelButtons(prefix);
      };
    }
    updateChatStatusLine(prefix, status);
    updateModelButtons(prefix);
    const disabled = !status.configured;
    [`#${prefix}-input`, `#${prefix}-send`, `#${prefix}-review`].forEach((sel) => {
      const node = document.querySelector(sel);
      if (node) node.disabled = disabled;
    });
  } catch (err) {
    console.error(err);
    el.textContent = t("coach.err_status");
  }
}

// Every model can be edited and deleted. A shipped one (models.json) is not
// rewritten: editing writes a local override and deleting hides it locally, so
// the versioned file stays clean and updates keep arriving.
function selectedChatModel(prefix) {
  const status = (state.chatStatus || {})[prefix];
  const select = document.getElementById(prefix + "-model");
  if (!status || !select || !select.value) return null;
  return (status.models || []).find((m) => m.id === select.value) || null;
}

function updateModelButtons(prefix) {
  // The hosted model registry is closed (ADR-0015): nothing to edit or delete.
  if (SERVER_MODE) {
    ["edit", "delete", "restore"].forEach((kind) => {
      const btn = document.getElementById(`${prefix}-model-${kind}`);
      if (btn) btn.classList.add("hidden");
    });
    return;
  }
  const model = selectedChatModel(prefix);
  ["edit", "delete"].forEach((kind) => {
    const btn = document.getElementById(`${prefix}-model-${kind}`);
    if (btn) btn.classList.toggle("hidden", !model);
  });
  const status = (state.chatStatus || {})[prefix];
  const restore = document.getElementById(`${prefix}-model-restore`);
  if (restore) restore.classList.toggle("hidden", !(status && (status.hidden || []).length));
}

function openModelEditor(prefix) {
  const model = selectedChatModel(prefix);
  if (!model) return;
  renderModelForm(prefix, model);
}

async function restoreHiddenModels(prefix) {
  try {
    const res = await fetch("/api/coaching/models/restore", { method: "POST" });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      showModelError(prefix, serverError(data.detail, "coach.err_restore"));
      return;
    }
  } catch (err) {
    console.error(err);
    showModelError(prefix, t("coach.err_restore_network"));
    return;
  }
  await loadChatStatus(prefix);
}

async function deleteSelectedModel(prefix) {
  const model = selectedChatModel(prefix);
  if (!model) return;
  const shipped = model.source !== "local";
  const message = shipped
    ? t("coach.confirm_delete_shipped", { name: model.name })
    : t("coach.confirm_delete_local", { name: model.name });
  if (!confirm(message)) return;
  try {
    const res = await fetch(`/api/coaching/models/${encodeURIComponent(model.id)}`, {
      method: "DELETE",
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      showModelError(prefix, serverError(data.detail, "coach.err_delete"));
      return;
    }
  } catch (err) {
    console.error(err);
    showModelError(prefix, t("coach.err_delete_network"));
    return;
  }
  hideNewModelForm(prefix);
  await loadChatStatus(prefix);
}

function showModelError(prefix, message) {
  const el = document.getElementById(prefix + "-status");
  if (!el) return;
  el.textContent = message;
  el.classList.add("warn");
}

function hideNewModelForm(prefix) {
  const host = document.getElementById(prefix + "-model-form");
  if (!host) return;
  host.classList.add("hidden");
  host.innerHTML = "";
}

// One form for both modes: without `model` it registers a new endpoint, with one
// it edits that entry. The id stays fixed when editing, so the browser selection
// and the stored key keep pointing at the same model.
function renderModelForm(prefix, model = null) {
  const host = document.getElementById(prefix + "-model-form");
  if (!host) return;
  // Every model is editable (shipped ones get a local override), so the
  // presence of `model` — not a server flag — decides the mode.
  const isEdit = !!model;
  const value = (text) => esc(text || "");
  const headersJson = model && model.headers && Object.keys(model.headers).length
    ? JSON.stringify(model.headers)
    : "";
  host.classList.remove("hidden");
  host.innerHTML = `
    <form class="model-form" id="${prefix}-mf">
      <h4>${esc(isEdit ? t("coach.form_edit_title") : t("coach.form_add_title"))}</h4>
      <p class="panel-sub">${isEdit
        ? esc(t("coach.form_edit_sub"))
        : t("coach.form_add_sub")}</p>
      <label for="${prefix}-m-name"><span>${esc(t("coach.form_name"))}</span>
        <input type="text" id="${prefix}-m-name" required placeholder="${esc(t("coach.placeholder_name"))}" value="${value(model && model.name)}" />
      </label>
      <label for="${prefix}-m-model"><span>${esc(t("coach.form_model"))}</span>
        <input type="text" id="${prefix}-m-model" required placeholder="${esc(t("coach.placeholder_model"))}" value="${value(model && model.model)}" />
      </label>
      <label for="${prefix}-m-base"><span>${esc(t("coach.form_base"))}</span>
        <input type="url" id="${prefix}-m-base" required placeholder="https://api.example.com/v1" value="${value(model && model.apiBase)}" />
      </label>
      <label for="${prefix}-m-key"><span>${esc(t("coach.form_key"))} <span class="muted">(${esc(isEdit
        ? t("coach.form_key_edit_hint")
        : t("coach.form_key_add_hint"))})</span></span>
        <input type="password" id="${prefix}-m-key" autocomplete="off" placeholder="sk-…" />
      </label>
      <details class="model-advanced">
        <summary>${esc(t("coach.form_advanced"))}</summary>
        <label for="${prefix}-m-path"><span>${esc(t("coach.form_path"))}</span>
          <input type="text" id="${prefix}-m-path" placeholder="/chat/completions" value="${value(model && model.chatPath)}" />
        </label>
        <label for="${prefix}-m-headers"><span>${esc(t("coach.form_headers"))}</span>
          <input type="text" id="${prefix}-m-headers" placeholder='{"x-opencode-session": "{session}"}'
            value="${value(headersJson)}" />
        </label>
        <p class="panel-sub">${t("coach.form_headers_note")}</p>
      </details>
      <div class="model-form-actions">
        <button class="btn" type="submit">${esc(isEdit ? t("coach.save_changes") : t("coach.add_model"))}</button>
        <button class="btn ghost" type="button" id="${prefix}-m-cancel">${esc(t("common.cancel"))}</button>
        <span class="fb-status" id="${prefix}-m-status" role="status" aria-live="polite"></span>
      </div>
    </form>`;

  const form = document.getElementById(`${prefix}-mf`);
  const statusEl = document.getElementById(`${prefix}-m-status`);

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    statusEl.textContent = isEdit ? t("coach.saving") : t("coach.adding");
    const payload = {
      name: document.getElementById(`${prefix}-m-name`).value.trim(),
      model: document.getElementById(`${prefix}-m-model`).value.trim(),
      apiBase: document.getElementById(`${prefix}-m-base`).value.trim(),
      apiKey: document.getElementById(`${prefix}-m-key`).value,
      chatPath: document.getElementById(`${prefix}-m-path`).value.trim(),
      headers: document.getElementById(`${prefix}-m-headers`).value.trim(),
    };
    const res = await fetch(
      isEdit ? `/api/coaching/models/${encodeURIComponent(model.id)}` : "/api/coaching/models",
      {
        method: isEdit ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      },
    );
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      statusEl.textContent = isEdit
        ? serverError(data.detail, "coach.err_save_model")
        : serverError(data.detail, "coach.err_add_model");
      return;
    }
    document.getElementById(`${prefix}-m-key`).value = "";
    hideNewModelForm(prefix);
    await loadChatStatus(prefix, data.id);
  });

  document.getElementById(`${prefix}-m-cancel`).addEventListener("click", () => {
    hideNewModelForm(prefix);
    const select = document.getElementById(prefix + "-model");
    if (select && select.value === NEW_MODEL_VALUE) select.selectedIndex = 0;
  });
}

function updateChatStatusLine(prefix, status) {
  const el = document.getElementById(prefix + "-status");
  const select = document.getElementById(prefix + "-model");
  if (!el) return;
  const chosen = select ? select.value : "";
  const model = (status.models || []).find((m) => m.id === chosen);
  if (status.configured) {
    el.innerHTML = `<span class="coach-ok">${esc(t("coach.online"))}</span>${model ? ` · ${esc(model.name)}` : ""}`;
    el.classList.remove("warn");
  } else {
    el.innerHTML = `<span class="coach-off">${t("coach.not_configured")}</span>`;
    el.classList.add("warn");
  }
}

async function sendChatFrom(prefix, text) {
  text = (text || "").trim();
  if (!text) return;
  if (!state.coachConfigured) {
    addChatBubble(prefix, "assistant", "⚠️ " + t("coach.not_configured_yet"));
    return;
  }
  const history = state.chatHistory.slice();
  state.chatHistory.push({ role: "user", content: text });
  addChatBubble(prefix, "user", text);
  const input = document.getElementById(prefix + "-input");
  if (input) input.value = "";
  const thinking = addChatThinking(prefix);
  const model = document.getElementById(prefix + "-model")?.value || null;
  try {
    const res = await fetch("/api/coaching/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: text, history, model }),
    });
    const data = await res.json().catch(() => ({}));
    if (thinking) thinking.remove();
    if (!res.ok) {
      addChatBubble(prefix, "assistant", "⚠️ " + serverError(data.detail, "coach.unavailable"));
      return;
    }
    if (data.blocked) {
      addChatBubble(prefix, "assistant", coachBlockedText(data.blocked));
      return;
    }
    addChatBubble(prefix, "assistant", data.reply);
    state.chatHistory.push({ role: "assistant", content: data.reply });
  } catch (err) {
    if (thinking) thinking.remove();
    addChatBubble(prefix, "assistant", "⚠️ " + t("coach.network_error"));
  }
}

async function chatReviewFrom(prefix) {
  if (!state.coachConfigured) {
    addChatBubble(prefix, "assistant", "⚠️ " + t("coach.not_configured_yet"));
    return;
  }
  const prompt = t("coach.review_prompt");
  addChatBubble(prefix, "user", prompt);
  const thinking = addChatThinking(prefix);
  const model = document.getElementById(prefix + "-model")?.value || null;
  try {
    const res = await fetch("/api/coaching/review", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model }),
    });
    const data = await res.json().catch(() => ({}));
    if (thinking) thinking.remove();
    if (!res.ok) {
      addChatBubble(prefix, "assistant", "⚠️ " + serverError(data.detail, "coach.unavailable"));
      return;
    }
    if (data.blocked) {
      addChatBubble(prefix, "assistant", coachBlockedText(data.blocked));
      return;
    }
    addChatBubble(prefix, "assistant", data.review);
    state.chatHistory.push({ role: "user", content: prompt });
    state.chatHistory.push({ role: "assistant", content: data.review });
  } catch (err) {
    if (thinking) thinking.remove();
    addChatBubble(prefix, "assistant", "⚠️ " + t("coach.network_error"));
  }
}

function renderCoach() {
  const body = $("#coaching-body");
  const insights = `
      <section class="c-card coach-insights-panel" aria-labelledby="coach-insights-title">
        <h2 id="coach-insights-title" class="c-card-title">${esc(t("coach.insights_title"))}</h2>
        <p class="c-card-sub">${esc(t("coach.insights_sub"))}</p>
        <div id="coach-insights"><p class="empty-note">${esc(t("common.loading"))}</p></div>
      </section>`;
  const chat = `
      <section class="c-card coach-chat-panel" aria-labelledby="coach-ask-title">
        <h2 id="coach-ask-title" class="c-card-title">${esc(t("coach.ask_title"))}</h2>
        <div id="coach-chat"></div>
      </section>`;
  // When the coach is available it comes first, above the deterministic cards.
  body.innerHTML = `<div class="coach-grid">${
    COACH_ENABLED ? chat + insights : insights
  }</div>`;
  renderChatPanel("coach-chat", "coach");
  loadCoachInsights();
}

async function loadCoachInsights() {
  const el = $("#coach-insights");
  if (!el) return;
  try {
    const data = await fetch("/api/coaching/insights").then((r) => r.json());
    const insights = data.insights || [];
    if (!insights.length) {
      el.innerHTML = `<p class="empty-note">${esc(t("coach.insights_empty"))}</p>`;
      return;
    }
    el.innerHTML = insights.map((i) => `
      <div class="insight-card level-${esc(i.level)}">
        <div class="insight-title">${esc(i.title)}</div>
        <div class="insight-text">${esc(i.text)}</div>
      </div>`).join("");
  } catch (err) {
    console.error(err);
    el.innerHTML = `<p class="empty-note">${esc(t("coach.insights_error"))}</p>`;
  }
}

/* ----------------------------- Today ------------------------------ */

function goTo(view, ctab) {
  if (ctab) state.coachingTab = ctab;
  switchView(view);
}

// Compact Stitch formats for the Today cards. The rest of the app keeps the
// long format (fmtDuration); distance and pace have one format everywhere.
function fmtClock(s) {
  if (s == null || s <= 0) return "—";
  const total = Math.round(s);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const sec = total % 60;
  if (h > 0) return `${h}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}`;
  return `${m}:${String(sec).padStart(2, "0")}`;
}

function fmtDistanceShort(m) {
  if (m == null) return "—";
  if (m < 1000) return `${Math.round(m)} m`;
  return `${fmtNumber(m / 1000, 1)} km`;
}

// Form (TSB) is signed and shown with a typographic minus, e.g. "−7.1".
function fmtSignedOne(value) {
  const rounded = Math.round(value * 10) / 10;
  const sign = rounded > 0 ? "+" : rounded < 0 ? "−" : "";
  return sign + fmtNumber(Math.abs(rounded), 1);
}

function parseIsoDay(dateStr) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(dateStr || "");
  return m ? new Date(+m[1], +m[2] - 1, +m[3]) : new Date(dateStr);
}

function dayDiffFromToday(date) {
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const day = new Date(date.getFullYear(), date.getMonth(), date.getDate());
  return Math.round((day - today) / 86400000);
}

function fmtRelativeDay(dateStr) {
  if (!dateStr) return "";
  const d = parseIsoDay(dateStr);
  if (isNaN(d.getTime())) return "";
  const diff = dayDiffFromToday(d);
  if (diff === 0) return t("today.rel_today");
  if (diff === 1) return t("today.rel_tomorrow");
  return d.toLocaleDateString(locale(), { weekday: "short", day: "numeric", month: "short" });
}

function fmtRelativeDate(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return "";
  const diff = dayDiffFromToday(d);
  if (diff === 0) return t("today.rel_today");
  if (diff === -1) return t("today.rel_yesterday");
  return d.toLocaleDateString(locale(), { weekday: "short", day: "numeric", month: "short" });
}

// Draw an arc on a ring whose circle radius is `radius` in the SVG's units.
// An empty arc is hidden: a round linecap still paints a dot at zero length.
function setRingArc(arcEl, radius, fraction) {
  if (!arcEl) return;
  const circumference = 2 * Math.PI * radius;
  const f = Math.max(0, Math.min(1, fraction));
  arcEl.style.strokeDasharray = circumference.toFixed(2);
  arcEl.style.strokeDashoffset = (circumference * (1 - f)).toFixed(2);
  arcEl.style.opacity = f > 0 ? "1" : "0";
}

async function showHome() {
  const dateEl = $("#today-date");
  if (dateEl) {
    dateEl.textContent = new Date().toLocaleDateString(locale(), {
      weekday: "short", day: "numeric", month: "short",
    });
  }
  renderChatPanel("home-chat", "home");
  renderTodayRuns();
  await Promise.all([loadTodayStatus(), loadTodayNextSession()]);
}

async function loadTodayStatus() {
  const [fit, acwr, inten] = await Promise.all([
    fetch("/api/coaching/fitness").then((r) => r.json()).catch(() => null),
    fetch("/api/coaching/acwr").then((r) => r.json()).catch(() => null),
    fetch("/api/coaching/intensity").then((r) => r.json()).catch(() => null),
  ]);
  renderTodayStatus(fit, acwr, inten);
}

function setTodayRing(prefix, radius, valueText, fraction, ariaLabel) {
  const valueEl = $(`#today-value-${prefix}`);
  if (valueEl) valueEl.textContent = valueText;
  const ringEl = $(`#today-ring-${prefix}`);
  if (ringEl) ringEl.setAttribute("aria-label", ariaLabel);
  setRingArc($(`#today-arc-${prefix}`), radius, fraction);
}

function renderTodayStatus(fit, acwr, inten) {
  const cur = fit && fit.current;
  // While the averages are still dominated by the cold start the numbers are
  // not meaningful (GLOSSARY: Calibrating): show an em dash and an empty arc.
  const ready = !!(cur && !cur.calibrating);

  const ctl = ready && cur.ctl != null ? cur.ctl : null;
  const atl = ready && cur.atl != null ? cur.atl : null;
  const tsb = ready && cur.tsb != null ? cur.tsb : null;

  const ctlText = ctl != null ? String(Math.round(ctl)) : "—";
  const atlText = atl != null ? String(Math.round(atl)) : "—";
  const tsbText = tsb != null ? fmtSignedOne(tsb) : "—";

  setTodayRing(
    "ctl", 33, ctlText, ctl != null ? ctl / 100 : 0,
    ctl != null ? t("today.ring.ctl_aria", { value: ctlText }) : t("today.ring.ctl_nodata"),
  );
  setTodayRing(
    "atl", 33, atlText, atl != null ? atl / 100 : 0,
    atl != null ? t("today.ring.atl_aria", { value: atlText }) : t("today.ring.atl_nodata"),
  );
  setTodayRing(
    "tsb", 33, tsbText, tsb != null ? (Math.max(-30, Math.min(30, tsb)) + 30) / 60 : 0,
    tsb != null ? t("today.ring.tsb_aria", { value: tsbText }) : t("today.ring.tsb_nodata"),
  );

  // Plain-language load status under the rings (owner decision): hidden when
  // the API does not send one.
  const loadStatusHost = $("#today-load-status");
  if (loadStatusHost) {
    const statusHtml = loadStatusLineHtml(acwr && acwr.status, false);
    loadStatusHost.innerHTML = statusHtml;
    loadStatusHost.classList.toggle("hidden", !statusHtml);
  }

  // Pre-race block: shown only when a race plan is within the API window.
  renderRaceBlockInto(
    "#today-race-banner",
    acwr && acwr.race_status ? acwr.race_status : null,
    acwr && acwr.status ? acwr.status : null,
    "today-race",
    "h2",
  );

  // Load-change chip: the band label is text, the dot only repeats its colour.
  const chip = $("#today-acwr-chip");
  const a = acwr && acwr.current;
  if (chip) {
    if (a && a.acwr != null) {
      const meta = ACWR_BAND_META[a.band] || ACWR_BAND_META.no_data;
      const text = $("#today-acwr-text");
      if (text) text.textContent = `${fmtNumber(a.acwr, 2)} · ${meta.label}`;
      const dot = $("#today-acwr-dot");
      if (dot) dot.className = "t-chip-dot band-" + (a.band || "no_data");
      chip.classList.remove("hidden");
    } else {
      chip.classList.add("hidden");
    }
  }

  // Easy share from the rolling window the API actually returns (28 days).
  const rolling = inten && inten.rolling;
  const days = rolling && rolling.window_days ? rolling.window_days : null;
  const easy = rolling && rolling.groups ? rolling.groups.easy : null;
  const hasEasy = !!(easy && rolling.total_time_s > 0);
  const pctText = hasEasy ? fmtNumber(easy.time_pct, 1) : null;

  const easyValue = $("#today-easy-value");
  if (easyValue) easyValue.textContent = hasEasy ? t("today.easy_value", { pct: pctText }) : "—";
  const easySub = $("#today-easy-sub");
  if (easySub) {
    easySub.textContent = days != null
      ? (hasEasy ? t("today.easy_sub", { days }) : t("today.easy_nodata", { days }))
      : "";
  }
  const easyRing = $("#today-ring-easy");
  if (easyRing) {
    easyRing.classList.toggle("is-empty", !hasEasy);
    easyRing.setAttribute(
      "aria-label",
      hasEasy && days != null
        ? t("today.easy_aria", { pct: pctText, days })
        : t("today.easy_aria_nodata"),
    );
  }
  setRingArc($("#today-arc-easy"), 19, hasEasy ? easy.time_pct / 100 : 0);
}

// Next upcoming entry in the planner: a planned run from the current plan or
// a support session. Skipped and already-completed sessions are not upcoming.
function nextUpcomingSession(sessions, runs) {
  const today = todayLocal();
  const candidates = [];

  for (const run of runs) {
    if (!run.date || run.date < today) continue;
    const meta = WORKOUT_TYPE_META[run.type] || { label: run.type || "", icon: "•" };
    const parts = [];
    if (run.duration_min) parts.push(t("today.minutes", { n: fmtNumber(run.duration_min, 0) }));
    if (run.distance_km) parts.push(t("today.about_km", { km: fmtNumber(run.distance_km, 1) }));
    if (run.zones) parts.push(run.zones);
    candidates.push({
      date: run.date,
      time: "",
      title: meta.label,
      meta: parts.join(" · "),
    });
  }

  for (const s of sessions) {
    if (!s.date || s.date < today) continue;
    // Skipped and completed sessions are not upcoming; a rest day is a
    // placeholder, not a session to open in the planner.
    if (s.status === "skipped" || s.status === "completed") continue;
    if (s.kind === "rest") continue;
    const parts = [];
    if (s.duration_min) parts.push(t("today.minutes", { n: fmtNumber(s.duration_min, 0) }));
    if (s.rpe) parts.push(t("today.rpe", { rpe: s.rpe }));
    candidates.push({
      date: s.date,
      time: s.time || "",
      title: sessionDisplayTitle(s) || SESSION_LABELS[s.kind] || s.kind,
      meta: parts.join(" · "),
    });
  }

  if (!candidates.length) return null;
  candidates.sort((a, b) => {
    if (a.date !== b.date) return a.date.localeCompare(b.date);
    return (a.time || "00:00").localeCompare(b.time || "00:00");
  });
  const next = candidates[0];
  next.when = fmtRelativeDay(next.date) + (next.time ? ` · ${next.time}` : "");
  return next;
}

async function loadTodayNextSession() {
  const body = $("#today-next-body");
  const when = $("#today-next-when");
  if (!body) return;
  const [sessions, planned] = await Promise.all([
    fetch("/api/sessions").then((r) => r.json()).catch(() => ({ sessions: [] })),
    fetch("/api/coaching/planned-runs").then((r) => r.json()).catch(() => ({ runs: [] })),
  ]);
  const next = nextUpcomingSession(sessions.sessions || [], planned.runs || []);
  if (!next) {
    if (when) when.textContent = "";
    body.innerHTML = `
      <p class="t-empty-text">${esc(t("today.next_empty"))}</p>
      <button type="button" class="t-btn-primary" data-goto="planner">${esc(t("today.open_planner"))}</button>`;
    return;
  }
  if (when) when.textContent = next.when;
  body.innerHTML = `
    <h2 class="t-next-title">${esc(next.title)}</h2>
    ${next.meta ? `<p class="t-next-meta">${esc(next.meta)}</p>` : ""}
    <button type="button" class="t-btn-primary" id="today-view-session">${esc(t("today.view_session"))}</button>`;
  const btn = $("#today-view-session");
  if (btn) {
    btn.addEventListener("click", () => {
      // Open the planner on the week that contains this session.
      state.plannerWeek = isoDateLocal(weekStartDate(next.date));
      switchView("planner");
    });
  }
}

const ROUTE_FALLBACK_SVG = `<svg class="t-run-fallback" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="6" cy="19" r="3"/><path d="M9 19h8.5a3.5 3.5 0 0 0 0-7h-11a3.5 3.5 0 0 1 0-7H15"/><circle cx="18" cy="5" r="3"/></svg>`;

// Draw route_preview as an inline SVG polyline fitted to the 56 px thumbnail,
// with a dot on the start. Equirectangular projection is plenty at this size.
function routePreviewSvg(points) {
  const usable = Array.isArray(points)
    ? points.filter((p) => Array.isArray(p) && Number.isFinite(p[0]) && Number.isFinite(p[1]))
    : [];
  if (usable.length < 2) return ROUTE_FALLBACK_SVG;
  const midLat = usable.reduce((sum, p) => sum + p[0], 0) / usable.length;
  const cosLat = Math.cos((midLat * Math.PI) / 180) || 1;
  const xs = usable.map((p) => p[1] * cosLat);
  const ys = usable.map((p) => p[0]);
  const xMin = Math.min(...xs), xMax = Math.max(...xs);
  const yMin = Math.min(...ys), yMax = Math.max(...ys);
  const pad = 8;
  const span = 56 - pad * 2;
  const dx = xMax - xMin;
  const dy = yMax - yMin;
  const scale = Math.min(span / (dx || 1e-12), span / (dy || 1e-12));
  const offX = pad + (span - dx * scale) / 2;
  const offY = pad + (span - dy * scale) / 2;
  const coords = xs.map((x, i) => {
    const px = offX + (x - xMin) * scale;
    const py = offY + (yMax - ys[i]) * scale;
    return `${px.toFixed(1)},${py.toFixed(1)}`;
  });
  const [startX, startY] = coords[0].split(",");
  return `<svg class="t-run-route" viewBox="0 0 56 56" aria-hidden="true" focusable="false"><polyline points="${coords.join(" ")}"/><circle cx="${startX}" cy="${startY}" r="2.5"/></svg>`;
}

function renderTodayRuns() {
  const host = $("#today-runs");
  if (!host) return;
  const activities = (state.activities || []).slice(0, 3);
  if (!activities.length) {
    host.innerHTML = `
      <div class="t-card t-empty">
        <p class="t-empty-text">${esc(t("today.no_runs"))}</p>
        <button type="button" class="t-btn-primary" data-goto="import">${esc(t("today.import_runs"))}</button>
      </div>`;
    return;
  }
  host.innerHTML = activities.map((a) => {
    const st = a.stats || {};
    const name = a.name || a.filename || typeLabel(a.activity_type);
    const sub = [fmtRelativeDate(a.start_time), fmtClock(st.moving_time_s)].filter(Boolean).join(" · ");
    return `<a class="t-run" href="#/activity/${esc(a.id)}" data-id="${esc(a.id)}">
      <span class="t-run-thumb" aria-hidden="true">${routePreviewSvg(a.route_preview)}</span>
      <div class="t-run-main">
        <h3 class="t-run-name">${esc(name)}</h3>
        <span class="t-run-sub">${esc(sub)}</span>
      </div>
      <span class="t-run-right">
        <span class="t-run-dist">${esc(fmtDistanceShort(st.distance_m))}</span>
        <span class="t-run-pace">${esc(fmtPaceShort(st.avg_pace_s_per_km))}</span>
      </span>
    </a>`;
  }).join("");
  host.querySelectorAll(".t-run").forEach((row) => {
    row.addEventListener("click", (event) => {
      event.preventDefault();
      // Same selection path as the Activities sidebar and the planner rows.
      switchView("activities");
      selectActivity(row.dataset.id);
    });
  });
}

/* --------------------- Athlete onboarding ------------------------- */

const ONBOARDING_BACKGROUND = [".topbar", ".m-appbar", "#main", ".m-tabbar"];

// The app shell behind the first-run dialog is inert and hidden from
// assistive tech while the dialog is open (WCAG modal semantics).
function setOnboardingBackground(inert) {
  for (const selector of ONBOARDING_BACKGROUND) {
    const el = $(selector);
    if (!el) continue;
    if (inert) {
      el.setAttribute("inert", "");
      el.setAttribute("aria-hidden", "true");
    } else {
      el.removeAttribute("inert");
      el.removeAttribute("aria-hidden");
    }
  }
}

function onboardingFocusables() {
  const dialog = $("#onboarding");
  if (!dialog) return [];
  return [...dialog.querySelectorAll(
    'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
  )].filter((el) => el.offsetParent !== null || el === document.activeElement);
}

// Keep Tab and Shift+Tab inside the dialog while it is open.
function trapOnboardingFocus(event) {
  if (event.key !== "Tab") return;
  const dialog = $("#onboarding");
  if (!dialog || dialog.classList.contains("hidden")) return;
  const items = onboardingFocusables();
  if (!items.length) return;
  const first = items[0];
  const last = items[items.length - 1];
  const active = document.activeElement;
  if (!dialog.contains(active)) {
    event.preventDefault();
    first.focus();
    return;
  }
  if (event.shiftKey && active === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && active === last) {
    event.preventDefault();
    first.focus();
  }
}

function showOnboarding() {
  const dialog = $("#onboarding");
  if (!dialog) return;
  dialog.classList.remove("hidden");
  document.body.classList.add("onboarding-open");
  setOnboardingBackground(true);
  document.addEventListener("keydown", trapOnboardingFocus);
  setTimeout(() => { const el = $("#onboard-name"); if (el) el.focus({ preventScroll: true }); }, 60);
}

function hideOnboarding() {
  const dialog = $("#onboarding");
  if (dialog) dialog.classList.add("hidden");
  document.body.classList.remove("onboarding-open");
  document.removeEventListener("keydown", trapOnboardingFocus);
  setOnboardingBackground(false);
}

async function submitOnboarding(e) {
  e.preventDefault();
  const name = $("#onboard-name").value.trim();
  const birth = $("#onboard-birth").value;
  const height = $("#onboard-height").value;
  const err = $("#onboarding-error");
  if (!name) { err.textContent = t("onboarding.err_name"); err.classList.remove("hidden"); return; }
  try {
    const res = await fetch("/api/profile", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, height_cm: height, birth_date: birth }),
    });
    if (!res.ok) throw new Error("save failed");
    state.profile = { name, height_cm: String(height), birth_date: birth };
    hideOnboarding();
    await loadShoes();
    await loadActivities();
    // The next useful step after creating the profile is importing runs.
    switchView("import");
  } catch (ex) {
    err.textContent = t("onboarding.err_save");
    err.classList.remove("hidden");
  }
}

async function boot() {
  try {
    const profile = await fetch("/api/profile").then((r) => r.json());
    state.profile = profile || {};
    if (!profile.name || !String(profile.name).trim()) {
      showOnboarding();
      return;
    }
    await loadShoes();
    await loadActivities();
    if (!applyDeepLink()) {
      const startView = routeFromHash();
      switchView(startView || "home", { replace: true, fromRoute: !!startView });
    }
    applySharedResult();
  } catch (err) {
    // Offline with only the cached shell: show the shell instead of asking an
    // existing athlete to create a profile again.
    if (navigator.onLine === false) {
      const startView = routeFromHash();
      switchView(startView || "home", { replace: true, fromRoute: !!startView });
      applySharedResult();
      return;
    }
    console.error(err);
    showOnboarding();
  }
}

// Android share target: the service worker redirects to
// /?shared_ok=N&shared_failed=M#/more/import after forwarding the files.
// Strip the counts so a reload does not replay them, open Import and report
// the outcome in the running card's live status.
function applySharedResult() {
  const params = new URLSearchParams(location.search);
  if (!params.has("shared_ok") && !params.has("shared_failed")) return;
  const ok = Math.max(0, parseInt(params.get("shared_ok") || "0", 10) || 0);
  const failed = Math.max(0, parseInt(params.get("shared_failed") || "0", 10) || 0);
  params.delete("shared_ok");
  params.delete("shared_failed");
  const qs = params.toString();
  history.replaceState(null, "", location.pathname + (qs ? "?" + qs : "") + location.hash);
  if (state.currentView !== "import") switchView("import", { fromRoute: true });
  const status = $("#status-running");
  if (!status) return;
  clearDropStatus(status);
  let kind = "wait";
  let message = t("share.result_empty");
  if (failed === 0 && ok > 0) {
    kind = "ok";
    message = tn("share.result_ok_one", "share.result_ok_other", ok);
  } else if (ok === 0 && failed > 0) {
    kind = "err";
    message = tn("share.result_failed_one", "share.result_failed_other", failed);
  } else if (ok > 0 && failed > 0) {
    kind = "err";
    const imported = tn("share.part_ok_one", "share.part_ok_other", ok);
    const rejected = tn("share.part_failed_one", "share.part_failed_other", failed);
    message = `${imported}, ${rejected}`;
  }
  addDropStatus(status, kind, message);
}

function applyDeepLink() {
  const urlView = new URLSearchParams(window.location.search).get("view");
  const views = ["home", "activities", "heatmap", "records", "stats", "goals", "coaching", "profile", "planner", "fuel", "import", "more"];
  if (urlView && views.includes(urlView)) {
    switchView(urlView, { replace: true });
    return true;
  }
  return false;
}

/* --------------------------- Profile ------------------------------ */

function todayLocal() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function shortDay(dateStr) {
  if (!dateStr) return "";
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(dateStr);
  const d = m ? new Date(+m[1], +m[2] - 1, +m[3]) : new Date(dateStr);
  return d.toLocaleDateString(locale(), { day: "numeric", month: "short" });
}

function fmtDay(dateStr) {
  if (!dateStr) return "";
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(dateStr);
  const d = m ? new Date(+m[1], +m[2] - 1, +m[3]) : new Date(dateStr);
  return d.toLocaleDateString(locale(), { weekday: "short", day: "numeric", month: "short", year: "numeric" });
}

function computeAge(iso) {
  if (!iso) return null;
  const d = new Date(iso);
  if (isNaN(d.getTime())) return null;
  const now = new Date();
  let age = now.getFullYear() - d.getFullYear();
  const m = now.getMonth() - d.getMonth();
  if (m < 0 || (m === 0 && now.getDate() < d.getDate())) age--;
  return age >= 0 && age < 130 ? age : null;
}

async function loadInjuries() {
  const data = await fetch("/api/injuries")
    .then((r) => (r.ok ? r.json() : {}))
    .catch(() => ({}));
  renderInjuries(data);
}

async function setInjuryVerdict(button) {
  const { verdict, loc, side, date } = button.dataset;
  const next = button.classList.contains("active") ? "" : verdict;
  await fetch("/api/injuries/verdict", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ location: loc, side, first_date: date, verdict: next }),
  });
  await loadInjuries();
}

async function loadProfile() {
  // Independent requests: one failing endpoint must not blank the whole page.
  const get = (url) => fetch(url).then((r) => (r.ok ? r.json() : {})).catch(() => ({}));
  const [profile, weights, shoes, defaultShoe, injuriesData] = await Promise.all([
    get("/api/profile"),
    get("/api/weights"),
    get("/api/shoes"),
    get("/api/shoes/default"),
    get("/api/injuries"),
  ]);
  state.profile = profile || {};
  $("#profile-name").value = profile.name || "";
  $("#profile-height").value = profile.height_cm || "";
  $("#profile-birth").value = profile.birth_date || "";
  if (!$("#weight-date").value) $("#weight-date").value = todayLocal();
  state.weights = weights.weights || [];
  renderWeights(state.weights, weights.current_weight_kg);
  state.shoes = shoes.shoes || [];
  renderShoes();
  renderDefaultShoe(defaultShoe);
  renderInjuries(injuriesData);
  renderProfileDerived();
  populateShoeSelect(state.currentDetail && state.currentDetail.shoe ? state.currentDetail.shoe.id : null);
  await Promise.all([loadAccount(), loadSharing()]);
}

function renderProfileDerived() {
  const el = $("#profile-derived");
  if (!el) return;
  const p = state.profile || {};
  const parts = [];
  const age = computeAge(p.birth_date);
  if (age != null) parts.push(`<span class="derived-item"><b>${age}</b> ${esc(t("profile.years"))}</span>`);
  const w = state.weights.length ? state.weights[0].weight_kg : null;
  if (w != null) parts.push(`<span class="derived-item"><b>${fmtNumber(w, 1)}</b> kg</span>`);
  const h = parseFloat(p.height_cm);
  if (w != null && h > 0) {
    const bmi = w / Math.pow(h / 100, 2);
    parts.push(`<span class="derived-item"><b>${fmtNumber(bmi, 1)}</b> ${esc(t("profile.bmi"))}</span>`);
  }
  el.innerHTML = parts.length ? parts.join("") : `<span class="muted">${esc(t("profile.derived_empty"))}</span>`;
}

async function submitProfile(e) {
  e.preventDefault();
  const name = $("#profile-name").value.trim();
  const height = $("#profile-height").value;
  const birth = $("#profile-birth").value;
  const res = await fetch("/api/profile", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, height_cm: height, birth_date: birth }),
  });
  if (!res.ok) return;
  await loadProfile();
}

/* ------------------------ Your data (hosted) --------------------- */

// Only a hosted deployment has an account: local mode never renders this panel
// because the mode attribute stamped on the document says "local" (ADR-0010).
async function loadAccount() {
  if (!SERVER_MODE) return;
  const panel = $("#account-panel");
  if (!panel) return;
  panel.classList.remove("hidden");
  const status = $("#account-status");
  status.textContent = "";
  try {
    const res = await fetch("/api/account");
    if (!res.ok) throw new Error(String(res.status));
    const account = await res.json();
    state.accountEmail = account.email || "";
  } catch (err) {
    state.accountEmail = "";
    status.textContent = t("account.err_read");
  }
  $("#account-email").textContent = state.accountEmail || t("account.unknown_address");
  $("#account-confirm").value = "";
  syncAccountDelete();
}

// The delete button stays disabled until the typed address matches, so a
// keyboard user cannot trigger deletion with a stray Enter.
function syncAccountDelete() {
  const email = (state.accountEmail || "").trim().toLowerCase();
  const typed = ($("#account-confirm").value || "").trim().toLowerCase();
  $("#account-delete").disabled = !email || typed !== email;
}

async function deleteAccount(e) {
  e.preventDefault();
  const typed = $("#account-confirm").value.trim();
  const email = state.accountEmail || "";
  if (!email || typed.toLowerCase() !== email.trim().toLowerCase()) return;
  if (!window.confirm(t("account.confirm_delete", { email }))) return;
  const status = $("#account-status");
  status.textContent = t("account.deleting");
  try {
    const res = await fetch("/api/account/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ confirm: typed }),
    });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      status.textContent = typeof data.detail === "string"
        ? serverError(data.detail, "account.err_delete")
        : t("account.err_delete");
      return;
    }
    state.accountEmail = "";
    $("#account-email").textContent = t("account.deleted");
    $("#account-confirm").value = "";
    syncAccountDelete();
    status.textContent = t("account.deleted_status");
    await reloadData();
    // The deleted workspace had no grants left: refresh the sharing card so
    // the former coach address disappears without a manual reload.
    await loadSharing();
  } catch (err) {
    status.textContent = t("account.err_network");
  }
}

/* ----------------------- Coach sharing (hosted) ------------------ */

// The server's 400 details for POST /api/sharing/grants are fixed English
// sentences (app/sharing.py). Map each to the active language; an unmapped
// detail falls back to serverError (English text in EN, generic copy in FR).
function sharingErrorMessage(detail) {
  if (detail === "Consent is required to share with a coach") return t("sharing.err_consent");
  if (detail === "Enter the coach's email address") return t("sharing.err_email_required");
  if (detail === "Enter a valid email address, like name@example.com") return t("sharing.err_email_invalid");
  if (detail === "You cannot share with your own address") return t("sharing.err_self");
  if (detail === "This coach already has an active grant; revoke it first") return t("sharing.err_duplicate");
  return serverError(detail, "sharing.err_create");
}

function fmtStamp(iso) {
  if (!iso) return "";
  return `${fmtDate(iso)} · ${fmtTime(iso)}`;
}

// The consent sentence names the coach as soon as an address is typed.
function syncSharingConsentText() {
  const text = $("#sharing-consent-text");
  const emailInput = $("#sharing-email");
  if (!text || !emailInput) return;
  const email = emailInput.value.trim();
  text.textContent = t("sharing.consent", { coach: email || t("sharing.consent_this_coach") });
}

function setSharingStatus(message, kind) {
  const status = $("#sharing-status");
  if (!status) return;
  status.textContent = message || "";
  status.classList.toggle("is-ok", kind === "ok");
  status.classList.toggle("is-error", kind === "error");
}

async function loadSharing(opts = {}) {
  if (!SERVER_MODE) return;
  const panel = $("#sharing-panel");
  const list = $("#sharing-list");
  if (!panel || !list) return;
  panel.classList.remove("hidden");
  syncSharingConsentText();
  if (!opts.keepStatus) setSharingStatus("", null);
  if (!list.dataset.loaded) {
    list.innerHTML = `<p class="empty-note">${esc(t("common.loading"))}</p>`;
  }
  let grants;
  try {
    const res = await fetch("/api/sharing/grants");
    if (!res.ok) throw new Error(String(res.status));
    const data = await res.json();
    grants = data.grants || [];
  } catch (err) {
    list.innerHTML = "";
    delete list.dataset.loaded;
    setSharingStatus(t("sharing.err_read"), "error");
    return;
  }
  list.dataset.loaded = "1";
  renderGrants(grants);
}

function renderGrants(grants) {
  const list = $("#sharing-list");
  if (!list) return;
  if (!grants.length) {
    list.innerHTML = `<p class="empty-note">${esc(t("sharing.none"))}</p>`;
    return;
  }
  list.innerHTML = grants.map((g, index) => {
    const active = Boolean(g.active);
    const stateLabel = active ? t("sharing.state_active") : t("sharing.state_revoked");
    const meta = [
      `<span>${esc(t("sharing.shared_since", { date: fmtDate(g.created_at) }))}</span>`,
      `<span>${esc(g.last_access_at ? t("sharing.last_read", { date: fmtStamp(g.last_access_at) }) : t("sharing.never_read"))}</span>`,
    ];
    if (!active && g.revoked_at) {
      meta.push(`<span>${esc(t("sharing.revoked_on", { date: fmtDate(g.revoked_at) }))}</span>`);
    }
    if (g.share_pain) meta.push(`<span class="roster-chip">${esc(t("sharing.pain_shared"))}</span>`);
    const revoke = active
      ? `<button type="button" class="btn ghost danger sharing-revoke" data-grant="${esc(g.id)}" data-coach="${esc(g.coach_email)}" aria-label="${esc(t("sharing.revoke_aria", { coach: g.coach_email }))}">${esc(t("sharing.revoke"))}</button>`
      : "";
    return `<article class="sharing-grant${active ? "" : " is-revoked"}" aria-labelledby="sharing-coach-${index}">
      <div class="sharing-grant-head">
        <strong class="sharing-coach" id="sharing-coach-${index}">${esc(g.coach_email)}</strong>
        <span class="roster-chip">${esc(stateLabel)}</span>
      </div>
      <div class="sharing-grant-meta">${meta.join("")}</div>
      ${revoke}
    </article>`;
  }).join("");
}

async function submitSharing(e) {
  e.preventDefault();
  const emailInput = $("#sharing-email");
  const consent = $("#sharing-consent");
  const painBox = $("#sharing-pain");
  const button = $("#sharing-submit");
  const form = $("#sharing-form");
  if (!emailInput || !consent || !button || !form) return;
  const email = emailInput.value.trim();
  if (!email) {
    setSharingStatus(t("sharing.err_email_required"), "error");
    emailInput.focus();
    return;
  }
  if (!emailInput.checkValidity()) {
    setSharingStatus(t("sharing.err_email_invalid"), "error");
    emailInput.focus();
    return;
  }
  // No request is sent without an explicit, ticked consent (the server
  // enforces the same rule; this gives the person a local message first).
  if (!consent.checked) {
    setSharingStatus(t("sharing.consent_required"), "error");
    consent.focus();
    return;
  }
  button.disabled = true;
  setSharingStatus(t("sharing.submitting"), null);
  let data;
  try {
    const res = await fetch("/api/sharing/grants", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        coach_email: email,
        share_pain: Boolean(painBox && painBox.checked),
        consent: true,
      }),
    });
    const payload = await res.json().catch(() => ({}));
    if (!res.ok) {
      const detail = typeof payload.detail === "string" ? payload.detail : "";
      setSharingStatus(sharingErrorMessage(detail), "error");
      button.disabled = false;
      return;
    }
    data = payload;
  } catch (err) {
    setSharingStatus(t("sharing.err_network"), "error");
    button.disabled = false;
    return;
  }
  button.disabled = false;
  const coach = (data.grant && data.grant.coach_email) || email;
  let message = t("sharing.created", { coach });
  if (data.coach_known === false) message += " " + t("sharing.unknown_address");
  form.reset();
  syncSharingConsentText();
  await loadSharing({ keepStatus: true });
  setSharingStatus(message, "ok");
}

async function revokeGrant(button) {
  const grantId = button.dataset.grant || "";
  const coach = button.dataset.coach || "";
  if (!grantId) return;
  if (!window.confirm(t("sharing.revoke_confirm", { coach }))) return;
  button.disabled = true;
  try {
    const res = await fetch(`/api/sharing/grants/${encodeURIComponent(grantId)}`, { method: "DELETE" });
    if (!res.ok) {
      button.disabled = false;
      setSharingStatus(t("sharing.err_revoke"), "error");
      return;
    }
  } catch (err) {
    button.disabled = false;
    setSharingStatus(t("sharing.err_network"), "error");
    return;
  }
  await loadSharing({ keepStatus: true });
  setSharingStatus(t("sharing.revoked_status"), "ok");
}

/* ---------------------- Coach roster (hosted) -------------------- */

const ROSTER_CHEVRON = `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="m9 18 6-6-6-6"/></svg>`;
const ROSTER_EYE = `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/></svg>`;

// The read-only notice is plain text, not a colour cue (ADR-0014).
function rosterBanner(text) {
  return `<p class="roster-banner">${ROSTER_EYE}<span>${esc(text)}</span></p>`;
}

function setRosterHeading(text) {
  const mobile = $("#roster-title");
  if (mobile) mobile.textContent = text;
  const desk = $("#roster-desk-title");
  if (desk) desk.textContent = text;
}

function focusRosterHeading() {
  const title = DESKTOP_MQ.matches ? $("#roster-desk-title") : $("#roster-title");
  if (title) title.focus({ preventScroll: true });
}

async function loadRoster() {
  if (!SERVER_MODE) return;
  const grantId = rosterGrantIdFromHash();
  if (grantId) await loadRosterDetail(grantId);
  else await loadRosterList();
}

function renderRosterError(message, retry) {
  const body = $("#roster-body");
  if (!body) return;
  body.innerHTML = `<div class="view-empty">
    <p class="empty-note">${esc(message)}</p>
    <button type="button" class="btn ghost roster-retry">${esc(t("roster.retry"))}</button>
  </div>`;
  const button = body.querySelector(".roster-retry");
  if (button) button.addEventListener("click", retry);
}

function rosterMetricsHtml(a) {
  const ctl = a.ctl != null ? fmtNumber(a.ctl, 1) : "—";
  const atl = a.atl != null ? fmtNumber(a.atl, 1) : "—";
  const tsb = a.tsb != null ? fmtSignedOne(a.tsb) : "—";
  return `<span class="c-metrics roster-metrics">
    <span class="c-metric"><span class="c-metric-value">${esc(ctl)}</span><span class="c-metric-label">${esc(t("metric.ctl"))}</span></span>
    <span class="c-metric"><span class="c-metric-value">${esc(atl)}</span><span class="c-metric-label">${esc(t("metric.atl"))}</span></span>
    <span class="c-metric"><span class="c-metric-value">${esc(tsb)}</span><span class="c-metric-label">${esc(t("metric.tsb"))}</span></span>
  </span>`;
}

function rosterAcwrChip(acwr, band) {
  if (acwr == null || band == null) {
    return `<span class="roster-chip">${esc(t("acwr.band.no_data"))}</span>`;
  }
  const meta = ACWR_BAND_META[band];
  const label = meta ? meta.label : band;
  return `<span class="roster-chip"><span class="t-chip-dot band-${esc(band)}" aria-hidden="true"></span>${esc(fmtNumber(acwr, 2))} · ${esc(label)}</span>`;
}

function rosterFlagChip(flag) {
  const label = flag === "sharp_increase"
    ? t("acwr.band.sharp_increase")
    : flag === "recurring_pain"
      ? t("roster.flag.recurring_pain")
      : flag;
  return `<span class="roster-chip is-flag"><span class="roster-flag-mark" aria-hidden="true">!</span>${esc(label)}</span>`;
}

function rosterPainChip(a) {
  if (typeof a.pain_flag !== "boolean") return "";
  if (a.pain_flag) {
    const count = Number(a.pain_reports_14d) || 0;
    const countText = tn("roster.pain_count_one", "roster.pain_count_other", count);
    return `<span class="roster-chip is-pain">${esc(t("roster.pain_reported"))} · ${esc(countText)}</span>`;
  }
  return `<span class="roster-chip">${esc(t("roster.col_pain"))} · ${esc(t("roster.pain_none"))}</span>`;
}

function rosterChipsHtml(a) {
  const chips = [rosterAcwrChip(a.acwr, a.acwr_band)];
  if (a.easy_share_pct != null) {
    chips.push(`<span class="roster-chip">${esc(t("today.easy_value", { pct: Math.round(a.easy_share_pct) }))}</span>`);
  }
  for (const flag of a.flags || []) chips.push(rosterFlagChip(flag));
  chips.push(rosterPainChip(a));
  return chips.filter(Boolean).join("");
}

function rosterWeekLabel(a) {
  const runs = Number(a.runs_7d) || 0;
  const distance = fmtDistanceShort(a.distance_7d_m || 0);
  return runs === 1
    ? t("roster.week_one", { runs, distance })
    : t("roster.week_other", { runs, distance });
}

function renderRosterList(athletes) {
  const body = $("#roster-body");
  if (!body) return;
  body.dataset.loaded = "1";
  if (!athletes.length) {
    body.innerHTML = `${rosterBanner(t("roster.read_only_list"))}
      <div class="roster-empty">
        <p class="roster-empty-title">${esc(t("roster.empty"))}</p>
        <p class="empty-note">${esc(t("roster.empty_how"))}</p>
      </div>`;
    return;
  }
  const cards = athletes.map((a) => {
    const lastRun = a.last_run ? fmtDay(a.last_run) : t("roster.no_runs");
    const sub = `${t("sharing.shared_since", { date: fmtDay(a.shared_since) })} · ${t("roster.col_last_run")} ${lastRun}`;
    return `<li>
      <button type="button" class="roster-athlete" data-grant="${esc(a.grant_id)}">
        <span class="roster-athlete-head">
          <span class="roster-name">${esc(a.name || t("roster.title"))}</span>
          <span class="row-chevron" aria-hidden="true">${ROSTER_CHEVRON}</span>
        </span>
        <span class="roster-athlete-sub">${esc(sub)}</span>
        ${rosterMetricsHtml(a)}
        <span class="roster-chips">${rosterChipsHtml(a)}</span>
        <span class="roster-week">${esc(rosterWeekLabel(a))}</span>
      </button>
    </li>`;
  }).join("");
  body.innerHTML = `${rosterBanner(t("roster.read_only_list"))}<ul class="roster-list">${cards}</ul>`;
  body.querySelectorAll(".roster-athlete").forEach((button) => {
    button.addEventListener("click", () => openRosterAthlete(button.dataset.grant));
  });
}

async function loadRosterList() {
  const body = $("#roster-body");
  const status = $("#roster-status");
  if (!body) return;
  state.rosterDetailFromList = false;
  setRosterHeading(t("roster.title"));
  if (status) status.textContent = "";
  const seq = ++state.rosterSeq;
  body.innerHTML = `<p class="roster-loading">${esc(t("common.loading"))}</p>`;
  let athletes;
  try {
    const res = await fetch("/api/roster");
    if (!res.ok) throw new Error(String(res.status));
    const data = await res.json();
    athletes = data.athletes || [];
  } catch (err) {
    if (seq !== state.rosterSeq) return;
    renderRosterError(t("roster.err_load"), loadRosterList);
    return;
  }
  if (seq !== state.rosterSeq) return;
  renderRosterList(athletes);
  if (state.rosterFocusGrant) {
    const wanted = state.rosterFocusGrant;
    state.rosterFocusGrant = null;
    const card = [...body.querySelectorAll(".roster-athlete")].find((el) => el.dataset.grant === wanted);
    if (card) card.focus({ preventScroll: true });
  }
}

function openRosterAthlete(grantId) {
  if (!grantId) return;
  state.rosterDetailFromList = true;
  state.rosterLastGrant = grantId;
  history.pushState(null, "", "#/more/roster/" + encodeURIComponent(grantId));
  loadRosterDetail(grantId);
}

function openRosterList() {
  history.replaceState(null, "", HASH_BY_VIEW.roster);
  loadRosterList();
}

// Detail back returns to the list; the list back returns to More like the
// other More sub-views (history when there is an entry, More for a deep link).
function backFromRoster() {
  if (rosterGrantIdFromHash()) {
    if (state.rosterDetailFromList) {
      state.rosterFocusGrant = state.rosterLastGrant;
      history.back();
    } else {
      openRosterList();
    }
    return;
  }
  backFromMoreSub();
}

function rosterRunRow(r) {
  const meta = [
    fmtDistanceShort(r.distance_m),
    fmtDuration(r.moving_time_s),
    fmtPaceShort(r.avg_pace_s_per_km),
  ].join(" · ");
  const rpe = r.rpe != null
    ? `<span class="roster-run-rpe">${esc(t("roster.rpe", { value: r.rpe }))}</span>`
    : "";
  return `<li class="roster-run">
    <span class="roster-run-date">${esc(fmtDay(r.date))}</span>
    <span class="roster-run-meta">${esc(meta)}</span>
    ${rpe}
  </li>`;
}

function renderRosterDetail(a, activities) {
  const body = $("#roster-body");
  if (!body) return;
  const name = a.name || t("roster.title");
  setRosterHeading(name);
  const shared = a.shared_since
    ? `<p class="roster-since">${esc(t("sharing.shared_since", { date: fmtDay(a.shared_since) }))}</p>`
    : "";
  const easy = a.easy_share_pct != null
    ? `<div class="roster-fact"><dt>${esc(t("roster.col_easy"))}</dt><dd>${esc(t("today.easy_value", { pct: Math.round(a.easy_share_pct) }))}</dd></div>`
    : "";
  const pain = typeof a.pain_flag === "boolean"
    ? `<div class="roster-fact"><dt>${esc(t("roster.col_pain"))}</dt><dd>${rosterPainChip(a)}</dd></div>`
    : "";
  const flags = (a.flags || []).map(rosterFlagChip).join("");
  const runs = activities.length
    ? `<ul class="roster-runs" aria-label="${esc(t("roster.runs_aria"))}">${activities.map(rosterRunRow).join("")}</ul>`
    : `<p class="empty-note">${esc(t("roster.runs_empty"))}</p>`;
  body.innerHTML = `
    ${rosterBanner(t("roster.read_only", { name }))}
    ${shared}
    <section class="roster-card" aria-labelledby="roster-summary-title">
      <h2 class="roster-card-title" id="roster-summary-title">${esc(t("roster.summary"))}</h2>
      ${rosterMetricsHtml(a)}
      <dl class="roster-facts">
        <div class="roster-fact"><dt>${esc(t("roster.col_acwr"))}</dt><dd>${rosterAcwrChip(a.acwr, a.acwr_band)}</dd></div>
        ${easy}
        <div class="roster-fact"><dt>${esc(t("roster.col_last_run"))}</dt><dd>${esc(a.last_run ? fmtDay(a.last_run) : t("roster.no_runs"))}</dd></div>
        <div class="roster-fact"><dt>${esc(t("roster.last_7_days"))}</dt><dd>${esc(rosterWeekLabel(a))}</dd></div>
        ${pain}
      </dl>
      ${flags ? `<div class="roster-chips roster-flags">${flags}</div>` : ""}
    </section>
    <section class="roster-card" aria-labelledby="roster-runs-title">
      <h2 class="roster-card-title" id="roster-runs-title">${esc(t("roster.runs_title"))}</h2>
      ${runs}
    </section>`;
}

async function loadRosterDetail(grantId) {
  const body = $("#roster-body");
  const status = $("#roster-status");
  if (!body) return;
  const seq = ++state.rosterSeq;
  const focusHeading = state.rosterDetailFromList;
  if (status) status.textContent = "";
  body.innerHTML = `<p class="roster-loading">${esc(t("common.loading"))}</p>`;
  let res;
  let data = null;
  try {
    res = await fetch(`/api/roster/${encodeURIComponent(grantId)}`);
    if (res.ok) data = await res.json();
  } catch (err) {
    if (seq !== state.rosterSeq) return;
    renderRosterError(t("roster.err_detail"), () => loadRosterDetail(grantId));
    return;
  }
  if (seq !== state.rosterSeq) return;
  if (res.status === 404) {
    // Revoked, unknown or someone else's grant: the API answers the same 404
    // for all three, so show one calm "no longer active" state (ADR-0014).
    setRosterHeading(t("roster.title"));
    body.innerHTML = `<div class="roster-gone">
      <p class="empty-note">${esc(t("roster.gone"))}</p>
      <button type="button" class="btn ghost" id="roster-gone-back">${esc(t("roster.back_to_list"))}</button>
    </div>`;
    const back = $("#roster-gone-back");
    if (back) back.addEventListener("click", openRosterList);
    if (focusHeading) focusRosterHeading();
    return;
  }
  if (!data) {
    renderRosterError(t("roster.err_detail"), () => loadRosterDetail(grantId));
    return;
  }
  renderRosterDetail(data.athlete || {}, data.activities || []);
  if (focusHeading) focusRosterHeading();
}

/* ---------------------------- Weight ------------------------------ */

async function loadWeights() {
  const data = await fetch("/api/weights").then((r) => r.json());
  state.weights = data.weights || [];
  renderWeights(state.weights, data.current_weight_kg);
  renderProfileDerived();
}

function renderWeights(weights, currentWeight) {
  const chart = $("#weight-chart");
  const list = $("#weight-list");
  if (!chart || !list) return;
  if (!weights.length) {
    chart.removeAttribute("role");
    chart.removeAttribute("aria-label");
    chart.innerHTML = `<div class="view-empty">
      <p class="empty-note">${esc(t("weight.empty"))}</p>
      <button type="button" class="btn ghost empty-action weight-empty-add">${esc(t("weight.add_cta"))}</button>
    </div>`;
    const add = chart.querySelector(".weight-empty-add");
    if (add) {
      add.addEventListener("click", () => {
        const input = $("#weight-kg");
        const form = $("#weight-form");
        const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        if (form) form.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "center" });
        if (input) input.focus({ preventScroll: true });
      });
    }
    list.innerHTML = "";
    return;
  }
  const asc = weights.slice().sort((a, b) => a.date.localeCompare(b.date));
  svgLineChart(chart, [{ color: themeColor("--color-series-blue", "#71adff"), points: asc.map((w) => ({ y: w.weight_kg })), area: true, dots: true }], {
    height: 160, includeZero: false, yFormat: "num",
    xLabels: asc.map((w) => shortDay(w.date)),
    ariaLabel: t("weight.chart_aria"),
  });
  list.innerHTML = weights.map((w) => `
    <div class="weight-row">
      <span class="weight-date">${esc(fmtDay(w.date))}</span>
      <span class="weight-value">${fmtNumber(w.weight_kg, 1)} kg</span>
      <button type="button" class="btn ghost small weight-delete" data-id="${w.id}" aria-label="${esc(t("weight.delete_aria", { date: fmtDay(w.date) }))}">${ICON_X}</button>
    </div>`).join("");
  list.querySelectorAll(".weight-delete").forEach((b) => b.addEventListener("click", async () => {
    await fetch(`/api/weights/${b.dataset.id}`, { method: "DELETE" });
    await loadWeights();
  }));
}

async function addWeight(e) {
  e.preventDefault();
  const date = $("#weight-date").value || todayLocal();
  const kg = parseFloat($("#weight-kg").value);
  if (!kg || kg <= 0) return;
  await fetch("/api/weights", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ date, weight_kg: kg }),
  });
  $("#weight-kg").value = "";
  await loadWeights();
}

/* ---------------------- Default shoe + injuries ------------------- */

function renderDefaultShoe(data) {
  const select = $("#shoe-default");
  const toggle = $("#shoe-auto");
  if (!select || !toggle) return;
  const options = state.shoes
    .filter((s) => !s.retired)
    .map((s) => `<option value="${s.id}">${esc(s.name)}</option>`)
    .join("");
  select.innerHTML = `<option value="">${esc(t("common.none"))}</option>${options}`;
  select.value = data && data.shoe_id ? String(data.shoe_id) : "";
  toggle.checked = Boolean(data && data.auto_assign);
}

async function saveDefaultShoe() {
  const select = $("#shoe-default");
  const toggle = $("#shoe-auto");
  const status = $("#shoe-default-status");
  if (!select || !toggle) return;
  const shoeId = select.value ? Number(select.value) : null;
  const autoAssign = toggle.checked;
  const res = await fetch("/api/shoes/default", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ shoe_id: shoeId, auto_assign: autoAssign }),
  });
  if (!res.ok) {
    if (status) status.textContent = t("shoes.err_default");
    return;
  }
  const data = await res.json();
  if (status) {
    status.textContent =
      data.assigned > 0
        ? tn("shoes.assigned_one", "shoes.assigned_other", data.assigned)
        : autoAssign
          ? t("shoes.none_unassigned")
          : t("shoes.auto_off");
  }
  if (data.assigned > 0) {
    await reloadData();
    await loadShoes();
  }
}

function renderInjuries(data) {
  const el = $("#injury-body");
  if (!el) return;
  const episodes = (data && data.episodes) || [];
  if (!episodes.length) {
    el.innerHTML =
      `<p class="empty-note">${esc(t("injuries.empty"))}</p>`;
    return;
  }

  const links = (data && data.links) || [];
  const summary = (data && data.summary) || {};
  const byEpisode = new Map();
  links.forEach((link) => {
    const key = `${link.location}|${link.side}|${link.pain_first_date}`;
    if (!byEpisode.has(key)) byEpisode.set(key, []);
    byEpisode.get(key).push(link);
  });

  const lowerCount = summary.episodes_lower_limb || 0;
  const plural = lowerCount === 1 ? "" : "s";
  const pct = (value) => `${Math.round((value || 0) * 100)}%`;
  const reading = injuryReading(summary.reading || "");
  const summaryLine =
    lowerCount === 0
      ? ""
      : summary.base_rate != null
        ? `<p class="muted">${t("injuries.summary", {
          observed: pct(summary.observed_rate),
          count: lowerCount,
          plural,
          base: pct(summary.base_rate),
          reading: esc(reading),
        })}</p>`
        : `<p class="muted">${esc(t("injuries.summary_reading", { reading }))}</p>`;

  const cards = episodes
    .map((ep) => {
      const key = `${ep.location}|${ep.side}|${ep.first_date}`;
      const epLinks = byEpisode.get(key) || [];
      const linkHtml = epLinks
        .map(
          (l) => `
          <li class="injury-link">
            <b>${esc(l.session_title || t("injuries.session_fallback"))}</b> · ${fmtDate(l.session_date)}
            · RPE ${l.session_rpe} — ${esc(l.explanation)}
            <span class="muted">(${esc(t("injuries.hours_before", { hours: l.hours_before }))})</span>
          </li>`,
        )
        .join("");

      const preceding = (ep.preceding || [])
        .slice(0, 6)
        .map(
          (p) => `<li><span class="muted">${fmtDate(p.date)}</span> · ${esc(p.title || p.kind)}${
            p.rpe ? ` · RPE ${p.rpe}` : ""
          }${p.exercises && p.exercises.length ? ` · ${esc(p.exercises.join(", "))}` : ""}</li>`,
        )
        .join("");

      const badge = ep.active
        ? `<span class="badge caution">${esc(t("injuries.active"))}</span>`
        : `<span class="badge unknown">${esc(t("injuries.settled"))}</span>`;

      const verdictButtons = ep.explainable
        ? `<div class="injury-verdict" role="group" aria-label="${esc(t("injuries.verdict_aria"))}">
             <button class="link-btn ${ep.verdict === "plausible" ? "active" : ""}"
               data-verdict="plausible" data-loc="${esc(ep.location)}"
               data-side="${esc(ep.side)}" data-date="${esc(ep.first_date)}">${esc(t("injuries.plausible"))}</button>
             <button class="link-btn ${ep.verdict === "coincidence" ? "active" : ""}"
               data-verdict="coincidence" data-loc="${esc(ep.location)}"
               data-side="${esc(ep.side)}" data-date="${esc(ep.first_date)}">${esc(t("injuries.coincidence"))}</button>
             <span class="muted">${ep.verdict ? esc(t("injuries.you_said", { verdict: verdictLabel(ep.verdict) })) : esc(t("injuries.not_reviewed"))}</span>
           </div>`
        : "";

      return `
        <div class="injury-card ${ep.active ? "active" : ""}">
          <div class="injury-head">
            <b>${esc(locationLabel(ep.location))}${ep.side ? ` · ${esc(sideLabel(ep.side))}` : ""}</b>
            ${badge}
            ${ep.last_severity != null ? `<span class="muted">${esc(t("injuries.severity", { value: ep.last_severity }))}${ep.last_trend ? ` · ${esc(injuryTrend(ep.last_trend))}` : ""}</span>` : ""}
          </div>
          <div class="muted">
            ${fmtDate(ep.first_date)} → ${fmtDate(ep.last_date)} ·
            ${esc(tn("injuries.reports_one", "injuries.reports_other", ep.reports))}${ep.max_severity != null ? ` · ${esc(t("injuries.max", { value: ep.max_severity }))}` : ""}
          </div>
          ${
            preceding
              ? `<details class="injury-timeline"><summary>${esc(t("injuries.week_before"))}</summary><ul>${preceding}</ul></details>`
              : ""
          }
          ${linkHtml ? `<ul class="injury-links">${linkHtml}</ul>` : ep.explainable ? `<p class="muted">${esc(t("injuries.no_link"))}</p>` : ""}
          ${verdictButtons}
        </div>`;
    })
    .join("");

  el.innerHTML = summaryLine + cards;

  el.querySelectorAll("[data-verdict]").forEach((button) => {
    button.addEventListener("click", () => setInjuryVerdict(button));
  });
}

/* ----------------------------- Shoes ------------------------------ */

async function loadShoes() {
  const data = await fetch("/api/shoes").then((r) => r.json());
  state.shoes = data.shoes || [];
  renderShoes();
  // Adding, retiring or deleting a pair changes the default-shoe options: keep
  // the current choice and the auto-assign toggle instead of leaving stale ones.
  const select = $("#shoe-default");
  const toggle = $("#shoe-auto");
  if (select && toggle) {
    renderDefaultShoe({ shoe_id: select.value || null, auto_assign: toggle.checked });
  }
  populateShoeSelect(state.currentDetail && state.currentDetail.shoe ? state.currentDetail.shoe.id : null);
}

function renderShoes() {
  const el = $("#shoes-list");
  if (!el) return;
  if (!state.shoes.length) {
    el.innerHTML = `<div class="view-empty">
      <p class="empty-note">${esc(t("shoes.empty"))}</p>
      <button type="button" class="btn ghost empty-action shoes-empty-add">${esc(t("shoes.add"))}</button>
    </div>`;
    const add = el.querySelector(".shoes-empty-add");
    if (add) {
      add.addEventListener("click", () => {
        const input = $("#shoe-name");
        const form = $("#shoe-form");
        const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        if (form) form.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "center" });
        if (input) input.focus({ preventScroll: true });
      });
    }
    return;
  }
  el.innerHTML = state.shoes.map((s) => {
    const totalKm = s.total_km != null
      ? Number(s.total_km)
      : Number(s.initial_km || 0) + Number(s.distance_m || 0) / 1000;
    const threshold = Number(s.threshold_km) || 0;
    const pct = threshold > 0 ? Math.min(100, (totalKm / threshold) * 100) : 0;
    const over = threshold > 0 && totalKm >= threshold;
    const cls = over ? "over" : (pct > 80 ? "warn" : "");
    const retireLabel = s.retired
      ? t("shoes.restore_aria", { name: s.name })
      : t("shoes.retire_aria", { name: s.name });
    return `
      <div class="shoe-card ${s.retired ? "retired" : ""}" data-id="${s.id}">
        <div class="shoe-card-head">
          <b class="shoe-name">${esc(s.name)}</b>
          ${s.retired ? `<span class="badge unknown">${esc(t("shoes.retired"))}</span>` : ""}
          <span class="shoe-km">${fmtNumber(totalKm, 0)} / ${fmtNumber(threshold, 0)} km</span>
        </div>
        ${s.notes ? `<div class="shoe-notes muted">${esc(s.notes)}</div>` : ""}
        <div class="shoe-bar" role="progressbar" aria-label="${esc(t("shoes.mileage_aria", { name: s.name }))}" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(pct)}" aria-valuetext="${esc(`${fmtNumber(totalKm, 1)} / ${fmtNumber(threshold, 0)} km`)}"><div class="shoe-bar-fill ${cls}" style="width:${pct}%"></div></div>
        <div class="shoe-actions">
          <span class="muted">${esc(tn("shoes.runs_one", "shoes.runs_other", s.activities_count))}</span>
          ${over ? `<span class="badge caution shoe-over">${esc(t("shoes.over_badge"))}</span>` : ""}
          <button type="button" class="btn ghost small shoe-edit" data-id="${s.id}" aria-label="${esc(t("shoes.edit_aria", { name: s.name }))}">${esc(t("common.edit"))}</button>
          <button type="button" class="btn ghost small shoe-retire" data-id="${s.id}" aria-label="${esc(retireLabel)}">${esc(s.retired ? t("shoes.restore") : t("shoes.retire"))}</button>
          <button type="button" class="btn ghost small shoe-delete" data-id="${s.id}" aria-label="${esc(t("shoes.delete_aria", { name: s.name }))}">${ICON_X}</button>
        </div>
      </div>`;
  }).join("");
  el.querySelectorAll(".shoe-edit").forEach((b) => b.addEventListener("click", () => startShoeEdit(b.dataset.id)));
  el.querySelectorAll(".shoe-retire").forEach((b) => b.addEventListener("click", () => toggleShoeRetired(b.dataset.id)));
  el.querySelectorAll(".shoe-delete").forEach((b) => b.addEventListener("click", () => deleteShoe(b.dataset.id)));
}

function resetShoeForm() {
  state.shoeEditing = null;
  const name = $("#shoe-name");
  if (name) name.value = "";
  const threshold = $("#shoe-threshold");
  if (threshold) threshold.value = "600";
  const initial = $("#shoe-initial");
  if (initial) initial.value = "0";
  const notes = $("#shoe-notes");
  if (notes) notes.value = "";
  const submit = $("#shoe-submit");
  if (submit) {
    submit.textContent = t("shoes.add");
    submit.dataset.i18n = "shoes.add";
  }
  const cancel = $("#shoe-cancel");
  if (cancel) cancel.classList.add("hidden");
}

function cancelShoeEdit() {
  resetShoeForm();
  const status = $("#shoe-status");
  if (status) status.textContent = "";
}

function startShoeEdit(id) {
  const shoe = state.shoes.find((s) => String(s.id) === String(id));
  if (!shoe) return;
  state.shoeEditing = String(id);
  const name = $("#shoe-name");
  const threshold = $("#shoe-threshold");
  const initial = $("#shoe-initial");
  const notes = $("#shoe-notes");
  if (name) name.value = shoe.name || "";
  if (threshold) threshold.value = shoe.threshold_km ?? 600;
  if (initial) initial.value = shoe.initial_km ?? 0;
  if (notes) notes.value = shoe.notes || "";
  const submit = $("#shoe-submit");
  if (submit) {
    submit.textContent = t("common.save");
    submit.dataset.i18n = "common.save";
  }
  const cancel = $("#shoe-cancel");
  if (cancel) cancel.classList.remove("hidden");
  const status = $("#shoe-status");
  if (status) status.textContent = "";
  const form = $("#shoe-form");
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (form) form.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "center" });
  if (name) name.focus({ preventScroll: true });
}

async function addShoe(e) {
  e.preventDefault();
  const status = $("#shoe-status");
  if (status) status.textContent = "";
  const name = $("#shoe-name").value.trim();
  const thresholdRaw = $("#shoe-threshold").value;
  const initialRaw = $("#shoe-initial").value;
  const threshold = thresholdRaw === "" ? 600 : Number(thresholdRaw);
  const initial = initialRaw === "" ? 0 : Number(initialRaw);
  const notes = $("#shoe-notes").value.trim();
  if (!name) {
    if (status) status.textContent = t("shoes.err_name");
    $("#shoe-name").focus();
    return;
  }
  if (!Number.isFinite(threshold) || threshold <= 0) {
    if (status) status.textContent = t("shoes.err_threshold");
    $("#shoe-threshold").focus();
    return;
  }
  if (!Number.isFinite(initial) || initial < 0) {
    if (status) status.textContent = t("shoes.err_initial");
    $("#shoe-initial").focus();
    return;
  }
  const editing = state.shoeEditing;
  const payload = { name, notes, threshold_km: threshold, initial_km: initial };
  if (editing) {
    const shoe = state.shoes.find((s) => String(s.id) === String(editing));
    payload.retired = Boolean(shoe && shoe.retired);
  }
  let res;
  try {
    res = await fetch(editing ? `/api/shoes/${encodeURIComponent(editing)}` : "/api/shoes", {
      method: editing ? "PUT" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  } catch (err) {
    if (status) status.textContent = t("shoes.err_save");
    return;
  }
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    const detail = typeof data.detail === "string" ? data.detail : "";
    let message = t("shoes.err_save");
    if (/initial_km/i.test(detail)) message = t("shoes.err_initial");
    else if (/threshold/i.test(detail)) message = t("shoes.err_threshold");
    if (status) status.textContent = message;
    return;
  }
  resetShoeForm();
  await loadShoes();
  if (status) status.textContent = t("common.saved");
}

async function toggleShoeRetired(id) {
  const shoe = state.shoes.find((s) => String(s.id) === String(id));
  if (!shoe) return;
  await fetch(`/api/shoes/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      name: shoe.name,
      notes: shoe.notes,
      threshold_km: shoe.threshold_km,
      initial_km: shoe.initial_km,
      retired: !shoe.retired,
    }),
  });
  await loadShoes();
}

async function deleteShoe(id) {
  await fetch(`/api/shoes/${id}`, { method: "DELETE" });
  await loadShoes();
  if (state.selectedId) selectActivity(state.selectedId);
}

/* --- Shoe assignment on an activity --- */

function populateShoeSelect(selectedId) {
  const sel = $("#shoe-select");
  if (!sel) return;
  let opts = `<option value="">${esc(t("activities.no_shoe"))}</option>`;
  for (const s of state.shoes) {
    // Hide retired shoes unless it is the one already assigned to this run.
    if (s.retired && String(s.id) !== String(selectedId)) continue;
    opts += `<option value="${s.id}">${esc(s.name)}${s.retired ? " " + esc(t("shoes.retired_suffix")) : ""}</option>`;
  }
  sel.innerHTML = opts;
  sel.value = selectedId != null ? String(selectedId) : "";
}

async function assignShoe() {
  if (!state.selectedId) return;
  const val = $("#shoe-select").value;
  const shoeId = val === "" ? null : parseInt(val, 10);
  const res = await fetch(`/api/activities/${encodeURIComponent(state.selectedId)}/shoe`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ shoe_id: shoeId }),
  });
  if (!res.ok) { console.error("Could not assign shoe"); return; }
  const data = await res.json();
  if (state.currentDetail) state.currentDetail.shoe = data.shoe;
  // Refresh mileage in the profile panel and keep the selector in sync.
  await loadShoes();
}

/* --- Collapsible notes --- */

function toggleNotes() {
  const panel = $("#notes-panel");
  if (!panel) return;
  const collapsed = panel.classList.toggle("collapsed");
  const toggle = $("#notes-toggle");
  toggle.textContent = collapsed ? "▸" : "▾";
  toggle.setAttribute("aria-expanded", collapsed ? "false" : "true");
  toggle.setAttribute("aria-label", collapsed ? t("notes.expand") : t("notes.collapse"));
}

/* ------------------- Feedback (post-run check-in) ----------------- */

const FB_SESSION_TYPES = [["recovery", t("fb.session.recovery")], ["easy", t("fb.session.easy")], ["long", t("fb.session.long")], ["tempo", t("fb.session.tempo")], ["intervals", t("fb.session.intervals")], ["race", t("fb.session.race")], ["other", t("fb.session.other")]];
const FB_SURFACES = [["road", t("fb.surface.road")], ["trail", t("fb.surface.trail")], ["track", t("fb.surface.track")], ["treadmill", t("fb.surface.treadmill")], ["mixed", t("fb.surface.mixed")]];
const FB_CONDITIONS = [["cool", t("fb.conditions.cool")], ["temperate", t("fb.conditions.temperate")], ["warm", t("fb.conditions.warm")], ["hot", t("fb.conditions.hot")], ["humid", t("fb.conditions.humid")]];
const FB_COMPLETION = [["full", t("fb.completed.full")], ["partial", t("fb.completed.partial")], ["aborted", t("fb.completed.aborted")]];
const FB_LOCATIONS = [["knee", t("loc.knee")], ["shin", t("loc.shin")], ["calf", t("loc.calf")], ["achilles", t("loc.achilles")], ["foot", t("loc.foot")], ["ankle", t("loc.ankle")], ["hip", t("loc.hip")], ["hamstring", t("loc.hamstring")], ["quad", t("loc.quad")], ["back", t("loc.back")], ["other", t("loc.other")]];
const FB_SIDES = [["left", t("side.left")], ["right", t("side.right")], ["both", t("side.both")]];
const FB_TIMINGS = [["during", t("fb.timing.during")], ["after", t("fb.timing.after")], ["next_morning", t("fb.timing.next_morning")], ["multiple", t("fb.timing.multiple")]];
const FB_TRENDS = [["better", t("fb.trend.better")], ["same", t("fb.trend.same")], ["worse", t("fb.trend.worse")]];

function chipGroupHtml(id, options, selected, multi = false, label = "") {
  const sel = Array.isArray(selected) ? selected : (selected ? [selected] : []);
  const active = sel.map(String);
  return `<div class="fb-chips" id="${id}" role="group" aria-label="${esc(label || id)}" data-multi="${multi ? "true" : "false"}" data-value="${multi ? "" : (active[0] || "")}">`
    + options.map(([value, text]) => {
      const on = active.includes(String(value));
      return `<button type="button" class="fb-chip${on ? " active" : ""}" data-value="${value}" aria-pressed="${on}">${text}</button>`;
    }).join("")
    + "</div>";
}

function scaleHtml(id, max, selected, lowLabel, highLabel, min = 1, label = "") {
  let btns = "";
  for (let i = min; i <= max; i++) {
    const on = selected === i;
    btns += `<button type="button" class="fb-chip${on ? " active" : ""}" data-value="${i}" aria-pressed="${on}">${i}</button>`;
  }
  return `<div class="fb-scale-wrap">
    <div class="fb-chips fb-scale" id="${id}" role="group" aria-label="${esc(label || id)}" data-value="${selected ?? ""}">${btns}</div>
    <div class="fb-scale-labels"><span>${esc(lowLabel)}</span><span>${esc(highLabel)}</span></div>
  </div>`;
}

function initChipGroups(root) {
  root.querySelectorAll(".fb-chips").forEach((group) => {
    const multi = group.dataset.multi === "true";
    group.querySelectorAll(".fb-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        if (multi) {
          chip.classList.toggle("active");
          chip.setAttribute("aria-pressed", chip.classList.contains("active") ? "true" : "false");
          return;
        }
        const wasActive = chip.classList.contains("active");
        group.querySelectorAll(".fb-chip").forEach((c) => {
          c.classList.remove("active");
          c.setAttribute("aria-pressed", "false");
        });
        if (wasActive) {
          group.dataset.value = "";
        } else {
          chip.classList.add("active");
          chip.setAttribute("aria-pressed", "true");
          group.dataset.value = chip.dataset.value;
        }
      });
    });
  });
}

function chipValue(id) {
  const el = document.getElementById(id);
  if (!el || el.dataset.multi === "true") return "";
  return el.dataset.value || "";
}

function chipValues(id) {
  const el = document.getElementById(id);
  if (!el) return [];
  return [...el.querySelectorAll(".fb-chip.active")].map((c) => c.dataset.value);
}

function intVal(id) {
  const v = chipValue(id);
  return v === "" ? null : parseInt(v, 10);
}

function parseIntOrNull(value) {
  const n = parseInt(value, 10);
  return isNaN(n) ? null : n;
}

function renderFeedbackTab(detail) {
  const body = $("#analysis-tab-body");
  const fb = detail.feedback || {};
  const pain = !!fb.pain;
  body.innerHTML = `
    <div class="fb-form" id="fb-form">
      <div class="fb-field">
        <span class="fb-label">${esc(t("fb.rpe_label"))}</span>
        ${scaleHtml("fb-rpe", 10, detail.rpe, t("fb.rpe_low"), t("fb.rpe_high"), 0, t("fb.rpe_label"))}
        <p class="fb-help">${esc(t("fb.rpe_help"))}</p>
      </div>
      <div class="fb-grid">
        <div class="fb-field"><span class="fb-label">${esc(t("fb.session_intent"))}</span>${chipGroupHtml("fb-session", FB_SESSION_TYPES, fb.session_type, false, t("fb.session_intent"))}</div>
        <div class="fb-field"><span class="fb-label">${esc(t("fb.surface"))}</span>${chipGroupHtml("fb-surface", FB_SURFACES, fb.surface, false, t("fb.surface"))}</div>
        <div class="fb-field"><span class="fb-label">${esc(t("fb.conditions"))}</span>${chipGroupHtml("fb-conditions", FB_CONDITIONS, fb.conditions, false, t("fb.conditions"))}</div>
        <div class="fb-field"><span class="fb-label">${esc(t("fb.completed_q"))}</span>${chipGroupHtml("fb-completed", FB_COMPLETION, fb.completed, false, t("fb.completed_q"))}</div>
        <div class="fb-field"><span class="fb-label">${esc(t("fb.race_label"))}</span>
          <label class="fb-toggle"><input type="checkbox" id="fb-race" ${fb.is_race ? "checked" : ""}> ${esc(t("fb.is_race"))}</label>
        </div>
      </div>
      <div class="fb-grid">
        <div class="fb-field"><span class="fb-label">${esc(t("fb.readiness"))}</span>${scaleHtml("fb-readiness", 5, fb.readiness, t("fb.scale.flat"), t("fb.scale.fresh"), 1, t("fb.readiness"))}</div>
        <div class="fb-field"><span class="fb-label">${esc(t("fb.sleep"))}</span>${scaleHtml("fb-sleep", 5, fb.sleep_quality, t("fb.scale.poor"), t("fb.scale.great"), 1, t("fb.sleep"))}</div>
        <div class="fb-field"><span class="fb-label">${esc(t("fb.stress"))}</span>${scaleHtml("fb-stress", 5, fb.stress, t("fb.scale.low"), t("fb.scale.high"), 1, t("fb.stress"))}</div>
        <div class="fb-field"><span class="fb-label">${esc(t("fb.legs"))}</span>${scaleHtml("fb-legs", 5, fb.legs, t("fb.scale.legs_fresh"), t("fb.scale.heavy"), 1, t("fb.legs"))}</div>
      </div>
      <label class="fb-toggle"><input type="checkbox" id="fb-pain" ${pain ? "checked" : ""}> ${esc(t("fb.pain"))}</label>
      <div id="fb-pain-details" class="${pain ? "" : "hidden"}">
        <div class="fb-field"><span class="fb-label">${esc(t("fb.location"))}</span>${chipGroupHtml("fb-pain-location", FB_LOCATIONS, fb.pain_location, false, t("fb.location"))}</div>
        <div class="fb-field"><span class="fb-label">${esc(t("fb.side"))}</span>${chipGroupHtml("fb-pain-side", FB_SIDES, fb.pain_side, false, t("fb.side"))}</div>
        <div class="fb-field"><span class="fb-label">${esc(t("fb.severity"))}</span>
          <div class="fb-severity">
            <input type="range" id="fb-pain-severity" min="0" max="10" step="1" value="${fb.pain_severity ?? 0}" aria-label="${esc(t("fb.severity"))}">
            <span id="fb-pain-severity-val">${fb.pain_severity ?? 0}</span>
          </div>
        </div>
        <div class="fb-field"><span class="fb-label">${esc(t("fb.timing"))}</span>${chipGroupHtml("fb-pain-timing", FB_TIMINGS, fb.pain_timing, false, t("fb.timing"))}</div>
        <div class="fb-field"><span class="fb-label">${esc(t("fb.trend"))}</span>${chipGroupHtml("fb-pain-trend", FB_TRENDS, fb.pain_trend, false, t("fb.trend"))}</div>
      </div>
      <div class="fb-actions">
        <button class="btn" id="fb-save">${esc(t("fb.save"))}</button>
        <span class="fb-status" id="fb-status" role="status" aria-live="polite"></span>
      </div>
    </div>`;
  initChipGroups(body);
  const painToggle = $("#fb-pain");
  painToggle.addEventListener("change", () => $("#fb-pain-details").classList.toggle("hidden", !painToggle.checked));
  const sev = $("#fb-pain-severity");
  sev.addEventListener("input", () => { $("#fb-pain-severity-val").textContent = sev.value; });
  $("#fb-save").addEventListener("click", () => saveFeedback(detail.id));
}

async function saveFeedback(activityId) {
  if (!activityId) return;
  const status = $("#fb-status");
  const pain = $("#fb-pain").checked;
  const severity = $("#fb-pain-severity").value;
  const payload = {
    session_type: chipValue("fb-session"),
    surface: chipValue("fb-surface"),
    conditions: chipValue("fb-conditions"),
    completed: chipValue("fb-completed"),
    readiness: intVal("fb-readiness"),
    sleep_quality: intVal("fb-sleep"),
    stress: intVal("fb-stress"),
    legs: intVal("fb-legs"),
    pain,
    pain_location: pain ? chipValue("fb-pain-location") : "",
    pain_side: pain ? chipValue("fb-pain-side") : "",
    pain_severity: pain ? parseInt(severity, 10) : null,
    pain_timing: pain ? chipValue("fb-pain-timing") : "",
    pain_trend: pain ? chipValue("fb-pain-trend") : "",
    is_race: $("#fb-race").checked,
    rpe: intVal("fb-rpe"),
  };
  try {
    const res = await fetch(`/api/activities/${encodeURIComponent(activityId)}/feedback`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error("save failed");
    const data = await res.json();
    if (state.currentDetail) {
      state.currentDetail.feedback = data.feedback;
      state.currentDetail.rpe = data.rpe;
    }
    status.textContent = t("common.saved");
    status.classList.add("saved");
  } catch (err) {
    status.textContent = t("errors.save");
    status.classList.remove("saved");
  }
}

/* ----------------------------- Planner ---------------------------- */

const SESSION_ICONS = { strength: "🏋️", mobility: "🧘", cross: "🚴", rest: "😴", physio: "🩺", other: "•" };
const SESSION_LABELS = { strength: t("session.kind.strength"), mobility: t("session.kind.mobility"), cross: t("session.kind.cross"), rest: t("session.kind.rest"), physio: t("session.kind.physio"), other: t("session.kind.other") };
const SESSION_KINDS = [["strength", t("session.kind.strength")], ["mobility", t("session.kind.mobility")], ["cross", t("session.kind.cross")], ["rest", t("session.kind.rest")], ["physio", t("session.kind.physio")], ["other", t("session.kind.other")]];
const SESSION_STATUSES = [["planned", t("session.status.planned")], ["completed", t("session.status.completed")], ["skipped", t("session.status.skipped")]];
const BODY_AREAS = [
  ["glutes", t("body.glutes")], ["quads", t("body.quads")], ["hamstrings", t("body.hamstrings")],
  ["calves", t("body.calves")], ["achilles", t("body.achilles")], ["hip", t("body.hip")],
  ["hip_flexors", t("body.hip_flexors")], ["adductors", t("body.adductors")], ["abductors", t("body.abductors")],
  ["ankle", t("body.ankle")], ["foot", t("body.foot")],
  ["core", t("body.core")], ["obliques", t("body.obliques")], ["back", t("body.back")],
  ["chest", t("body.chest")], ["shoulders", t("body.shoulders")], ["biceps", t("body.biceps")],
  ["triceps", t("body.triceps")], ["forearms", t("body.forearms")], ["lats", t("body.lats")], ["neck", t("body.neck")],
];

function isoDateLocal(d) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function weekStartDate(dateStr) {
  const d = dateStr ? new Date(dateStr + "T00:00:00") : new Date();
  const day = (d.getDay() + 6) % 7; // Monday = 0
  d.setDate(d.getDate() - day);
  d.setHours(0, 0, 0, 0);
  return d;
}

async function showPlanner() {
  if (!state.plannerWeek) state.plannerWeek = isoDateLocal(weekStartDate(null));
  await loadPlannerSessions();
  renderPlanner();
}

function shiftPlannerWeek(days) {
  const d = new Date(state.plannerWeek + "T00:00:00");
  d.setDate(d.getDate() + days);
  state.plannerWeek = isoDateLocal(d);
  showPlanner();
}

async function loadPlannerSessions() {
  try {
    const [sessions, planned, plans, acwr] = await Promise.all([
      fetch("/api/sessions").then((r) => r.json()),
      fetch("/api/coaching/planned-runs").then((r) => r.json()).catch(() => ({})),
      fetch("/api/coaching/plans").then((r) => r.json()).catch(() => ({ plans: [] })),
      fetch("/api/coaching/acwr").then((r) => r.json()).catch(() => null),
    ]);
    state.plannerSessions = sessions.sessions || [];
    state.plannedRuns = planned.runs || [];
    state.plannerLoadStatus = acwr && acwr.status ? acwr.status : null;
    state.plannerRaceStatus = acwr && acwr.race_status ? acwr.race_status : null;
    const latest = (plans.plans || [])[0];
    state.plannerPlan = latest
      ? await fetch(`/api/coaching/plans/${latest.id}`).then((r) => (r.ok ? r.json() : null)).catch(() => null)
      : null;
  } catch (err) {
    console.error(err);
    state.plannerSessions = [];
    state.plannedRuns = [];
    state.plannerPlan = null;
    state.plannerLoadStatus = null;
    state.plannerRaceStatus = null;
  }
}

// The plan week that contains the displayed Monday: match a week by its
// session dates, else fall back to the calendar offset from the plan start.
function planWeekForMonday(plan, mondayIso) {
  const data = (plan && plan.data) || {};
  const weeks = data.weeks_plan || [];
  const weekStart = parseIsoDay(mondayIso);
  const weekEnd = new Date(weekStart);
  weekEnd.setDate(weekStart.getDate() + 6);
  const startIso = isoDateLocal(weekStart);
  const endIso = isoDateLocal(weekEnd);
  for (const w of weeks) {
    if ((w.sessions || []).some((s) => s.date >= startIso && s.date <= endIso)) {
      return w.week;
    }
  }
  const total = Number(data.weeks || plan.weeks || weeks.length) || 1;
  const startDate = data.start_date ? parseIsoDay(data.start_date) : null;
  if (startDate && !isNaN(startDate.getTime())) {
    const diffDays = Math.round((weekStart - startDate) / 86400000);
    return Math.max(1, Math.min(total, Math.floor(diffDays / 7) + 1));
  }
  return 1;
}

function renderPlannerPlanBanner() {
  const host = $("#planner-plan-banner");
  if (!host) return;
  const plan = state.plannerPlan;
  if (!plan) {
    host.innerHTML = `<div class="t-card planner-empty-plan">
      <p class="t-empty-text">${esc(t("plans.none_title"))}</p>
      <button type="button" class="t-btn-primary planner-create-cta">${esc(t("plans.none_cta"))}</button>
    </div>`;
    const cta = host.querySelector(".planner-create-cta");
    if (cta) cta.addEventListener("click", () => {
      state.coachingTab = "plans";
      switchView("coaching");
      const nameInput = $("#plan-name");
      if (nameInput) nameInput.focus({ preventScroll: true });
    });
    return;
  }
  const data = plan.data || {};
  const name = planDisplayName({ name: data.name || plan.name || "" });
  const totalWeeks = Number(data.weeks || plan.weeks || (data.weeks_plan || []).length) || 1;
  const week = planWeekForMonday(plan, state.plannerWeek || isoDateLocal(weekStartDate(null)));
  host.innerHTML = `<p class="t-card planner-plan-line">
    <span class="planner-plan-name">${esc(t("plans.line", { name, week, weeks: totalWeeks }))}</span>
    <button type="button" class="t-link planner-plan-link">${esc(t("plans.view_plan"))}</button>
  </p>`;
  const link = host.querySelector(".planner-plan-link");
  if (link) link.addEventListener("click", () => {
    state.pendingPlanId = plan.id;
    state.coachingTab = "plans";
    switchView("coaching");
  });
}

const DELETE_ICON = `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg>`;

function plannedRunHtml(run) {
  const meta = WORKOUT_TYPE_META[run.type] || { label: run.type, icon: "🏃" };
  const details = [];
  if (run.duration_min) details.push(`${fmtNumber(run.duration_min, 0)} min`);
  if (run.distance_km) details.push(`${fmtNumber(run.distance_km, 1)} km`);
  if (run.zones) details.push(run.zones);
  return `<div class="planner-run planned" title="${esc(t("planner.planned_title", { label: meta.label, week: run.week }))}">
    <span class="planner-run-icon" aria-hidden="true">${meta.icon}</span>
    <span class="planner-run-main">${esc(meta.label)} · ${esc(details.join(" · "))}</span>
  </div>`;
}

function sessionCardHtml(s) {
  const icon = SESSION_ICONS[s.kind] || "•";
  const label = sessionDisplayTitle(s) || SESSION_LABELS[s.kind] || s.kind;
  const meta = [];
  if (s.duration_min) meta.push(`${fmtNumber(s.duration_min, 0)} min`);
  if (s.rpe) meta.push(`RPE ${s.rpe}`);
  const badge = s.status === "completed" ? "completed" : (s.status === "skipped" ? "skipped" : "planned");
  return `<div class="planner-session status-${badge}">
    <div class="planner-session-head"><span class="planner-session-icon" aria-hidden="true">${icon}</span><span class="planner-session-title">${esc(label)}</span></div>
    <div class="planner-session-meta">${meta.length ? `${esc(meta.join(" · "))} ` : ""}<span class="badge ${badge === "completed" ? "running" : "unknown"}">${esc(sessionStatusLabel(badge))}</span></div>
    ${exerciseSummary(s)}
    <div class="planner-session-actions">
      ${s.status !== "completed" ? `<button type="button" class="link-btn" data-session-action="complete" data-id="${s.id}">${esc(t("planner.done"))}</button>` : ""}
      ${s.status !== "skipped" ? `<button type="button" class="link-btn" data-session-action="skip" data-id="${s.id}">${esc(t("planner.skip"))}</button>` : ""}
      <button type="button" class="link-btn" data-session-action="edit" data-id="${s.id}">${esc(t("common.edit"))}</button>
      <button type="button" class="link-btn danger" data-session-action="delete" data-id="${s.id}" aria-label="${esc(t("common.delete"))}" title="${esc(t("common.delete"))}">${DELETE_ICON}</button>
    </div>
  </div>`;
}

// Pre-race block lives above the week navigation, only when a plan exists.
function renderPlannerRaceBlock() {
  const race = state.plannerPlan ? state.plannerRaceStatus : null;
  renderRaceBlockInto(
    "#planner-race-banner",
    race,
    state.plannerLoadStatus,
    "planner-race",
    "h3",
  );
}

function renderPlanner() {
  const grid = $("#planner-grid");
  const label = $("#planner-week-label");
  renderPlannerPlanBanner();
  renderPlannerRaceBlock();
  const start = weekStartDate(state.plannerWeek);
  const end = new Date(start);
  end.setDate(start.getDate() + 6);
  label.textContent = `${fmtDay(isoDateLocal(start))} – ${fmtDay(isoDateLocal(end))}`;

  const activitiesByDate = {};
  for (const a of state.activities) {
    if (!a.start_time) continue;
    const key = isoDateLocal(new Date(a.start_time));
    (activitiesByDate[key] = activitiesByDate[key] || []).push(a);
  }

  const todayIso = isoDateLocal(new Date());
  const days = [];
  for (let i = 0; i < 7; i++) {
    const d = new Date(start);
    d.setDate(start.getDate() + i);
    days.push({ date: d, iso: isoDateLocal(d), isToday: isoDateLocal(d) === todayIso });
  }

  grid.innerHTML = days.map((day) => {
    const runs = activitiesByDate[day.iso] || [];
    const sessions = state.plannerSessions.filter((s) => s.date === day.iso);
    const planned = (state.plannedRuns || []).filter((r) => r.date === day.iso);
    const plannedHtml = planned.map(plannedRunHtml).join("");
    const runsHtml = runs.map((a) => `
      <div class="planner-run" data-id="${esc(a.id)}">
        <span class="planner-run-icon" aria-hidden="true">🏃</span>
        <span class="planner-run-main">${esc(fmtDistance(a.stats.distance_m))} · ${esc(fmtPaceShort(a.stats.avg_pace_s_per_km))}</span>
        <svg class="planner-run-chevron" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="m9 18 6-6-6-6"/></svg>
      </div>`).join("");
    const sessionsHtml = sessions.map(sessionCardHtml).join("");
    const empty = !runs.length && !sessions.length && !planned.length ? `<div class="planner-empty">${esc(t("planner.empty_day"))}</div>` : "";
    return `<div class="planner-day ${day.isToday ? "is-today" : ""}">
      <div class="planner-day-head">
        <span class="planner-day-date">${esc(day.date.toLocaleDateString(locale(), { weekday: "short", day: "numeric", month: "short" }))}</span>
        ${day.isToday ? `<span class="planner-today-chip">${esc(t("planner.today"))}</span>` : ""}
      </div>
      ${runsHtml}${sessionsHtml}${plannedHtml}${empty}
    </div>`;
  }).join("");

  // Planned runs from a plan are informational, not activities: only real
  // runs open the activity detail.
  grid.querySelectorAll(".planner-run:not(.planned)").forEach((el) => {
    el.tabIndex = 0;
    el.setAttribute("role", "button");
    el.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); el.click(); }
    });
    el.addEventListener("click", () => {
      switchView("activities");
      selectActivity(el.dataset.id);
    });
  });
  grid.querySelectorAll("[data-session-action]").forEach((el) => {
    el.addEventListener("click", () => handleSessionAction(el.dataset.sessionAction, parseInt(el.dataset.id, 10)));
  });
}

async function refreshPlanner() {
  await loadPlannerSessions();
  renderPlanner();
  $("#session-form-wrap").classList.add("hidden");
  state.plannerEditing = null;
}

async function handleSessionAction(action, id) {
  const session = state.plannerSessions.find((s) => s.id === id);
  if (!session) return;
  if (action === "edit") { renderSessionForm(session); return; }
  if (action === "delete") {
    if (!confirm(t("planner.confirm_delete"))) return;
    await fetch(`/api/sessions/${id}`, { method: "DELETE" });
    await refreshPlanner();
    return;
  }
  if (action === "complete" || action === "skip") {
    await fetch(`/api/sessions/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        date: session.date,
        time: session.time || "",
        kind: session.kind,
        title: session.title || "",
        duration_min: session.duration_min,
        rpe: session.rpe,
        focus: session.focus || [],
        notes: session.notes || "",
        status: action === "complete" ? "completed" : "skipped",
      }),
    });
    await refreshPlanner();
  }
}

function sessionDefaultDate() {
  const today = todayLocal();
  const monday = state.plannerWeek || isoDateLocal(weekStartDate(null));
  const end = parseIsoDay(monday);
  end.setDate(end.getDate() + 6);
  return today >= monday && today <= isoDateLocal(end) ? today : monday;
}

function renderSessionForm(session) {
  const isNew = !session;
  const defaultDate = sessionDefaultDate();
  const s = session || {
    date: defaultDate,
    kind: "strength",
    title: "",
    duration_min: 45,
    rpe: null,
    focus: [],
    notes: "",
    status: defaultDate >= todayLocal() ? "planned" : "completed",
  };
  state.plannerEditing = session ? session.id : null;
  const wrap = $("#session-form-wrap");
  wrap.classList.remove("hidden");
  const templateKey = session ? supportTemplateKey(session) : "";
  const initialTitle = session
    ? (templateKey ? SUPPORT_TEMPLATE_LABELS[templateKey] : (session.title || ""))
    : "";
  wrap.innerHTML = `
    <h3 id="sf-heading" tabindex="-1">${esc(session ? t("planner.edit_session") : t("planner.log_session"))}</h3>
    <div class="fb-grid">
      <div class="fb-field"><label class="fb-label" for="sf-date">${esc(t("common.date"))}</label><input type="date" id="sf-date" value="${esc(s.date)}"></div>
      <div class="fb-field"><span class="fb-label" aria-hidden="true">${esc(t("planner.kind"))}</span>${chipGroupHtml("sf-kind", SESSION_KINDS, s.kind, false, t("planner.kind"))}</div>
      <div class="fb-field"><span class="fb-label" aria-hidden="true">${esc(t("planner.status"))}</span>${chipGroupHtml("sf-status", SESSION_STATUSES, s.status, false, t("planner.status"))}</div>
      <div class="fb-field"><label class="fb-label" for="sf-title">${esc(t("planner.session_title"))}</label><input type="text" id="sf-title" value="${esc(initialTitle)}" placeholder="${esc(t("planner.placeholder_title"))}"></div>
      <div class="fb-field"><label class="fb-label" for="sf-duration">${esc(t("planner.duration"))}</label><input type="number" id="sf-duration" min="0" step="5" value="${s.duration_min ?? ""}"></div>
      <div class="fb-field"><label class="fb-label" for="sf-rpe">${esc(t("planner.rpe"))}</label><input type="number" id="sf-rpe" min="0" max="10" value="${s.rpe ?? ""}"></div>
    </div>
    <div class="fb-field"><span class="fb-label" aria-hidden="true">${esc(t("planner.focus"))}</span>${chipGroupHtml("sf-focus", BODY_AREAS, s.focus || [], true, t("planner.focus"))}</div>
    <div class="fb-field">
      <label class="fb-label" for="sf-exercises">${esc(t("planner.exercises"))}</label>
      <textarea id="sf-exercises" rows="3" aria-describedby="sf-exercises-help" placeholder="${esc(t("planner.exercises_placeholder"))}">${esc(formatExerciseLines(s.exercises || []))}</textarea>
      <span class="fb-help" id="sf-exercises-help">${t("planner.exercises_help")}</span>
    </div>
    <div class="fb-field"><label class="fb-label" for="sf-notes">${esc(t("common.notes"))}</label><input type="text" id="sf-notes" value="${esc(s.notes || "")}" placeholder="${esc(t("common.placeholder.optional"))}"></div>
    <div class="fb-actions">
      <button type="button" class="btn" id="sf-save">${esc(session ? t("common.save") : t("planner.add_session_submit"))}</button>
      <button type="button" class="btn ghost" id="sf-cancel">${esc(t("common.cancel"))}</button>
      <span class="fb-status" id="sf-status" role="status" aria-live="polite"></span>
    </div>`;
  initChipGroups(wrap);
  if (isNew) {
    // A new session follows the date until the runner picks a status: by
    // default it is planned from today on and done for a past day.
    const dateInput = $("#sf-date");
    const statusGroup = $("#sf-status");
    let statusTouched = false;
    statusGroup.querySelectorAll(".fb-chip").forEach((chip) => {
      chip.addEventListener("click", () => { statusTouched = true; });
    });
    dateInput.addEventListener("change", () => {
      if (statusTouched || !dateInput.value) return;
      const desired = dateInput.value >= todayLocal() ? "planned" : "completed";
      statusGroup.dataset.value = desired;
      statusGroup.querySelectorAll(".fb-chip").forEach((chip) => {
        const on = chip.dataset.value === desired;
        chip.classList.toggle("active", on);
        chip.setAttribute("aria-pressed", on ? "true" : "false");
      });
    });
  }
  // The form opens above the week grid: bring it into view and move focus to
  // its heading so keyboard and screen-reader users start at the form.
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  wrap.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "nearest" });
  const heading = $("#sf-heading");
  if (heading) heading.focus({ preventScroll: true });
  $("#sf-save").addEventListener("click", saveSession);
  $("#sf-cancel").addEventListener("click", () => {
    wrap.classList.add("hidden");
    state.plannerEditing = null;
  });
}

async function saveSession() {
  const editing = state.plannerEditing;
  let title = $("#sf-title").value.trim();
  if (editing != null) {
    const existing = state.plannerSessions.find((s) => String(s.id) === String(editing));
    const key = existing ? supportTemplateKey(existing) : "";
    // Keeping the displayed default title keeps the stored canonical title so
    // the session still translates when the language changes.
    if (existing && key && title === SUPPORT_TEMPLATE_LABELS[key]) {
      title = existing.title || SUPPORT_TEMPLATE_DEFAULT_TITLES[key];
    }
  }
  const payload = {
    date: $("#sf-date").value,
    time: "",
    kind: chipValue("sf-kind"),
    title,
    duration_min: parseIntOrNull($("#sf-duration").value),
    rpe: parseIntOrNull($("#sf-rpe").value),
    focus: chipValues("sf-focus"),
    notes: $("#sf-notes").value.trim(),
    status: chipValue("sf-status") || "completed",
    exercises: parseExerciseLines($("#sf-exercises").value),
  };
  const res = await fetch(editing ? `/api/sessions/${editing}` : "/api/sessions", {
    method: editing ? "PUT" : "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    alert(serverError(err.detail, "planner.err_save"));
    return;
  }
  await refreshPlanner();
}

/* --------------------- Exercises (session form) -------------------- */

function parseExerciseLines(text) {
  return String(text || "")
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line) => {
      const [rawName, rawDetail] = line.split("|").map((part) => (part || "").trim());
      const exercise = { name: rawName };
      if (!rawDetail) return exercise;

      const setsReps = rawDetail.match(/(\d+)\s*[x×]\s*(\d+)/i);
      if (setsReps) {
        exercise.sets = Number(setsReps[1]);
        exercise.reps = Number(setsReps[2]);
      }
      const weight = rawDetail.match(/(\d+(?:[.,]\d+)?)\s*kg/i);
      if (weight) exercise.weight_kg = Number(weight[1].replace(",", "."));
      const duration = rawDetail.match(/(\d+)\s*(min|minutes?|s|sec|seconds?)\b/i);
      if (duration) {
        const unit = duration[2].toLowerCase();
        const value = Number(duration[1]);
        exercise.duration_s = unit.startsWith("m") ? value * 60 : value;
      }
      return exercise;
    })
    .filter((exercise) => exercise.name);
}

function formatExerciseLines(exercises) {
  return (exercises || [])
    .map((exercise) => {
      const parts = [];
      if (exercise.sets && exercise.reps) parts.push(`${exercise.sets}x${exercise.reps}`);
      if (exercise.weight_kg) parts.push(`${exercise.weight_kg} kg`);
      if (exercise.duration_s) parts.push(`${Math.round(exercise.duration_s / 60)} min`);
      return parts.length ? `${exercise.name} | ${parts.join(" ")}` : exercise.name;
    })
    .join("\n");
}

function exerciseSummary(session) {
  const list = session.exercises || [];
  if (!list.length) return "";
  const names = list.slice(0, 3).map((e) => esc(e.name));
  const more = list.length > 3 ? ` +${list.length - 3}` : "";
  const muscles = [...new Set(list.flatMap((e) => e.muscles || []))];
  return `<div class="session-exercises muted">${names.join(", ")}${more}${
    muscles.length ? ` · ${esc(muscles.map(bodyLabel).join(", "))}` : ""
  }</div>`;
}

/* ------------------------- Fuel & recovery ------------------------ */

const SUPP_FREQ_LABELS = {
  daily: t("freq.daily"),
  "5x_week": t("freq.5x_week"),
  "3x_week": t("freq.3x_week"),
  "2x_week": t("freq.2x_week"),
  weekly: t("freq.weekly"),
  as_needed: t("freq.as_needed"),
};

const FUELING_LABELS = {
  before: t("fuel.before"),
  during: t("fuel.during"),
  after: t("fuel.after"),
};

async function showFuel() {
  const dateInput = $("#nut-date");
  if (dateInput && !dateInput.value) dateInput.value = todayLocal();
  await loadFuel();
}

async function loadFuel() {
  const [nutrient, supp] = await Promise.all([
    fetch("/api/nutrition").then((r) => r.json()),
    fetch("/api/supplements").then((r) => r.json()),
  ]);
  state.nutritionLogs = nutrient.logs || [];
  state.supplements = supp.supplements || [];
  renderSupplementCheckboxes();
  populateNutritionForm($("#nut-date").value);
  renderNutritionList();
  renderSupplements();
}

function renderSupplementCheckboxes() {
  const el = $("#nut-supplements");
  if (!el) return;
  const active = state.supplements.filter((s) => s.active);
  if (!active.length) {
    el.innerHTML = `<span class="muted">${esc(t("fuel.no_supplements"))}</span>`;
    return;
  }
  el.innerHTML = active.map((s) =>
    `<label class="fb-check"><input type="checkbox" value="${s.id}"> ${esc(s.name)}</label>`
  ).join("");
}

function populateNutritionForm(date) {
  const log = state.nutritionLogs.find((n) => n.date === date);
  $("#nut-hydration").value = log && log.hydration_l != null ? log.hydration_l : "";
  $("#nut-energy").value = log && log.energy != null ? log.energy : "";
  $("#nut-appetite").value = log && log.appetite != null ? log.appetite : "";
  $("#nut-steps").value = log && log.steps != null ? log.steps : "";
  $("#nut-fueling-notes").value = log ? log.fueling_notes || "" : "";
  $("#nut-notes").value = log ? log.notes || "" : "";
  ["before", "during", "after"].forEach((v) => {
    const chip = document.querySelector(`#nut-fueling .fb-chip[data-value="${v}"]`);
    if (chip) {
      const on = !!(log && log["fueling_" + v]);
      chip.classList.toggle("active", on);
      chip.setAttribute("aria-pressed", on ? "true" : "false");
    }
  });
  document.querySelectorAll("#nut-supplements input[type=checkbox]").forEach((cb) => {
    const id = parseInt(cb.value, 10);
    cb.checked = !!(log && (log.supplements_taken || []).includes(id));
  });
  const status = $("#nut-status");
  if (status) { status.textContent = ""; status.classList.remove("saved"); }
}

async function saveNutrition(e) {
  e.preventDefault();
  const date = $("#nut-date").value;
  if (!date) return;
  const fueling = chipValues("nut-fueling");
  const payload = {
    hydration_l: $("#nut-hydration").value === "" ? null : parseFloat($("#nut-hydration").value),
    energy: parseIntOrNull($("#nut-energy").value),
    appetite: parseIntOrNull($("#nut-appetite").value),
    steps: parseIntOrNull($("#nut-steps").value),
    fueling_before: fueling.includes("before"),
    fueling_during: fueling.includes("during"),
    fueling_after: fueling.includes("after"),
    fueling_notes: $("#nut-fueling-notes").value.trim(),
    supplements_taken: [...document.querySelectorAll("#nut-supplements input[type=checkbox]:checked")]
      .map((cb) => parseInt(cb.value, 10)),
    notes: $("#nut-notes").value.trim(),
  };
  const status = $("#nut-status");
  const res = await fetch(`/api/nutrition/${encodeURIComponent(date)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    status.textContent = t("errors.save");
    status.classList.remove("saved");
    return;
  }
  await loadFuel();
  const fresh = $("#nut-status");
  fresh.textContent = t("common.saved");
  fresh.classList.add("saved");
}

function renderNutritionList() {
  const el = $("#nutrition-list");
  if (!el) return;
  if (!state.nutritionLogs.length) {
    el.innerHTML = `<p class="empty-note">${esc(t("fuel.no_checkin"))}</p>`;
    return;
  }
  el.innerHTML = state.nutritionLogs.slice(0, 14).map((n) => {
    const flags = [];
    if (n.hydration_l != null) flags.push(`${fmtNumber(n.hydration_l, 1)} L`);
    if (n.energy != null) flags.push(t("fuel.flag_energy", { value: n.energy }));
    if (n.appetite != null) flags.push(t("fuel.flag_appetite", { value: n.appetite }));
    if (n.steps != null) flags.push(t("fuel.flag_steps", { value: Number(n.steps).toLocaleString(locale()) }));
    const fueling = ["before", "during", "after"].filter((v) => n["fueling_" + v]);
    if (fueling.length) flags.push(t("fuel.flag_fueling", { value: fueling.map((v) => FUELING_LABELS[v]).join("/") }));
    if ((n.supplements_taken || []).length) flags.push(t("fuel.flag_supp", { count: n.supplements_taken.length }));
    const m = n.macros || {};
    if (m.calories != null) flags.push(`${Math.round(m.calories)} kcal`);
    if (m.protein_g != null) flags.push(`P ${Math.round(m.protein_g)}g`);
    if (m.carbs_g != null) flags.push(`C ${Math.round(m.carbs_g)}g`);
    if (m.fat_g != null) flags.push(`F ${Math.round(m.fat_g)}g`);
    return `<div class="nut-row">
      <div class="nut-row-head">
        <b>${esc(fmtDay(n.date))}</b>
        <button type="button" class="link-btn" data-nut-edit="${esc(n.date)}">${esc(t("common.edit"))}</button>
        <button type="button" class="link-btn danger" data-nut-delete="${n.id}" aria-label="${esc(t("common.delete"))}" title="${esc(t("common.delete"))}">${DELETE_ICON}</button>
      </div>
      <div class="nut-row-meta">${esc(flags.join(" · ")) || "—"}</div>
      ${n.notes ? `<div class="nut-row-notes muted">${esc(n.notes)}</div>` : ""}
    </div>`;
  }).join("");
  el.querySelectorAll("[data-nut-edit]").forEach((b) => b.addEventListener("click", () => {
    $("#nut-date").value = b.dataset.nutEdit;
    populateNutritionForm(b.dataset.nutEdit);
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    $("#nut-date").scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "center" });
  }));
  el.querySelectorAll("[data-nut-delete]").forEach((b) => b.addEventListener("click", async () => {
    if (!confirm(t("fuel.confirm_delete_checkin"))) return;
    await fetch(`/api/nutrition/${b.dataset.nutDelete}`, { method: "DELETE" });
    await loadFuel();
  }));
}

function renderSupplements() {
  const el = $("#supplements-list");
  if (!el) return;
  if (!state.supplements.length) {
    el.innerHTML = `<p class="empty-note">${esc(t("fuel.no_supplements"))}</p>`;
    return;
  }
  el.innerHTML = state.supplements.map((s) => `
    <div class="supp-row">
      <div>
        <b>${esc(s.name)}</b>
        <span class="muted">${esc([s.dose, SUPP_FREQ_LABELS[s.frequency] || s.frequency].filter(Boolean).join(" · "))}</span>
      </div>
      <button type="button" class="link-btn danger" data-supp-delete="${s.id}" aria-label="${esc(t("common.delete"))} ${esc(s.name)}" title="${esc(t("common.delete"))}">${DELETE_ICON}</button>
    </div>`).join("");
  el.querySelectorAll("[data-supp-delete]").forEach((b) => b.addEventListener("click", async () => {
    if (!confirm(t("fuel.confirm_delete_supp"))) return;
    await fetch(`/api/supplements/${b.dataset.suppDelete}`, { method: "DELETE" });
    await loadFuel();
  }));
}

async function addSupplement(e) {
  e.preventDefault();
  const name = $("#supp-name").value.trim();
  if (!name) return;
  await fetch("/api/supplements", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      name,
      dose: $("#supp-dose").value.trim(),
      frequency: $("#supp-frequency").value,
    }),
  });
  $("#supp-name").value = "";
  $("#supp-dose").value = "";
  await loadFuel();
}

/* ------------------------- Global loading ------------------------- */

async function loadActivities(keepSelection) {
  try {
    const res = await fetch("/api/activities");
    const data = await res.json();
    state.activities = data.activities;
    renderSummary(data.summary);
    renderList(data.activities);

    if (keepSelection && state.selectedId) {
      const still = data.activities.find((a) => a.id === state.selectedId);
      const view = $("#view-activities");
      const detailOpen = DESKTOP_MQ.matches || (view && view.classList.contains("is-detail"));
      if (still && detailOpen) await selectActivity(state.selectedId);
    }
    const urlId = new URLSearchParams(window.location.search).get("id");
    if (urlId && data.activities.some((a) => a.id === urlId)) {
      if (!DESKTOP_MQ.matches && !activityIdFromHash()) {
        history.replaceState(null, "", "#/activity/" + encodeURIComponent(urlId));
      }
      await selectActivity(urlId, { fromRoute: true });
    }
  } catch (err) {
    console.error(err);
  }
}

async function reloadData() {
  try {
    await fetch("/api/reload", { method: "POST" });
    await loadActivities(true);
    if (state.currentView === "home") showHome();
    if (state.currentView === "heatmap") { state.heatmapLoaded = false; loadHeatmap(); }
    if (state.currentView === "records") loadRecords();
    if (state.currentView === "stats") loadMonthly();
    if (state.currentView === "coaching") renderCoachingTab();
    if (state.currentView === "planner") showPlanner();
    if (state.currentView === "fuel") showFuel();
  } catch (err) {
    console.error(err);
  }
}

/* --------------------------- Import (drop) ------------------------ */

const UPLOAD = {
  running: { exts: [".kmz", ".gpx", ".gpx.gz", ".tcx", ".tcx.gz", ".fit", ".fit.gz", ".zip"] },
  nutrition: { exts: [".csv", ".json", ".zip"] },
  workout: { exts: [".csv", ".json"] },
};

const DROP_STATUS_STATES = { ok: "success", err: "error", wait: "info" };
const DROP_STATUS_ICONS = {
  ok: '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/></svg>',
  err: '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="10"/><path d="M12 8v4"/><path d="M12 16h.01"/></svg>',
  wait: '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/></svg>',
};

function clearDropStatus(status) {
  status.textContent = "";
  delete status.dataset.state;
}

// Each result is its own Stitch-style banner: the icon and colour repeat the
// state, the text carries the message so colour is never the only signal.
function addDropStatus(status, kind, text) {
  const stateName = DROP_STATUS_STATES[kind] || "info";
  const line = document.createElement("div");
  line.className = `drop-msg ${kind}`;
  line.dataset.state = stateName;
  const icon = document.createElement("span");
  icon.className = "drop-msg-icon";
  icon.setAttribute("aria-hidden", "true");
  icon.innerHTML = DROP_STATUS_ICONS[kind] || DROP_STATUS_ICONS.wait;
  const label = document.createElement("span");
  label.className = "drop-msg-text";
  label.textContent = text;
  line.append(icon, label);
  status.appendChild(line);
  status.dataset.state = stateName;
  return line;
}

async function uploadOne(category, file) {
  const res = await fetch(
    `/api/upload/${category}?filename=${encodeURIComponent(file.name)}&lang=${encodeURIComponent(I18N.lang)}`,
    {
      method: "POST",
      headers: { "Content-Type": "application/octet-stream" },
      body: file,
    },
  );
  let data = {};
  try {
    data = await res.json();
  } catch (err) {
    data = {};
  }
  if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
  return data;
}

async function handleDroppedFiles(category, files) {
  const status = document.querySelector(`#status-${category}`);
  if (!status) return;
  clearDropStatus(status);
  const list = Array.from(files);
  if (!list.length) return;

  const allowed = UPLOAD[category].exts;
  let imported = 0;

  for (const file of list) {
    const lowerName = file.name.toLowerCase();
    const ext = allowed.find((e) => lowerName.endsWith(e))
      || ("." + (file.name.split(".").pop() || "").toLowerCase());
    if (!allowed.includes(ext)) {
      const extLabel = ext === "." ? t("import.no_extension") : ext;
      addDropStatus(
        status,
        "err",
        `${file.name}: ${t("import.not_accepted", { ext: extLabel, allowed: allowed.join(", ") })}`,
      );
      continue;
    }
    const pending = addDropStatus(status, "wait", file.name);
    try {
      const data = await uploadOne(category, file);
      pending.remove();
      addDropStatus(status, "ok", `${file.name} — ${data.summary}`);
      imported += 1;
    } catch (err) {
      pending.remove();
      addDropStatus(status, "err", `${file.name}: ${err.message}`);
    }
  }

  if (imported) await reloadData();
}

function initImport() {
  document.querySelectorAll(".drop-zone").forEach((zone) => {
    const category = zone.dataset.category;
    const target = zone.querySelector(".drop-target");
    const input = zone.querySelector("input[type=file]");
    if (!category || !target || !input) return;

    const openPicker = () => input.click();

    // Every card carries a real button for keyboard and pointer users; the
    // dashed target around it (and on desktop the secondary drop zones) stays
    // clickable without becoming a second focusable control.
    zone.addEventListener("click", (event) => {
      // Clicking the hidden input bubbles back to this handler: ignoring it
      // prevents an infinite click loop.
      if (event.target === input) return;
      if (!event.target.closest(".import-pick-btn, .drop-target")) return;
      openPicker();
    });

    ["dragenter", "dragover"].forEach((type) => {
      zone.addEventListener(type, (event) => {
        event.preventDefault();
        zone.classList.add("is-dragover");
      });
    });
    zone.addEventListener("dragleave", (event) => {
      // Ignore the leave events fired when crossing child elements.
      if (event.relatedTarget && zone.contains(event.relatedTarget)) return;
      zone.classList.remove("is-dragover");
    });
    zone.addEventListener("drop", (event) => {
      event.preventDefault();
      zone.classList.remove("is-dragover");
      const files = event.dataTransfer ? event.dataTransfer.files : [];
      handleDroppedFiles(category, files);
    });

    input.addEventListener("change", () => {
      handleDroppedFiles(category, input.files || []);
      input.value = "";
    });
  });

  // Dropping outside a zone must not make the browser navigate to the file.
  ["dragover", "drop"].forEach((type) => {
    document.addEventListener(type, (event) => {
      if (!event.target.closest || !event.target.closest(".drop-zone")) {
        event.preventDefault();
      }
    });
  });
}

/* --------------------- wger (opt-in REST pull) --------------------- */

// The token lives in .env and is read by the server: the browser only ever
// learns whether one exists (ADR-0008). One pull per button press, no polling.
async function loadWgerStatus() {
  const button = document.getElementById("wger-pull");
  const status = document.getElementById("status-wger");
  const panel = document.getElementById("wger-panel");
  if (!button || !status) return;
  // Hosted mode hides the wger panel (no per-user secret): do not request a
  // route that does not exist there.
  if (SERVER_MODE || !panel || panel.classList.contains("hidden")) return;
  try {
    const res = await fetch("/api/wger/status");
    const data = await res.json();
    clearDropStatus(status);
    if (data.configured) {
      addDropStatus(status, "ok", t("import.wger.configured", { base: data.base_url }));
      button.disabled = false;
    } else {
      button.disabled = true;
      addDropStatus(
        status,
        "err",
        t("import.wger.no_key"),
      );
    }
  } catch (err) {
    // Offline is an expected state for the cached shell: no console noise.
    if (navigator.onLine !== false) console.error(err);
    button.disabled = true;
    clearDropStatus(status);
    addDropStatus(status, "err", t("import.wger.err_status"));
  }
}

async function pullFromWger() {
  const button = document.getElementById("wger-pull");
  const status = document.getElementById("status-wger");
  if (!button || !status) return;
  button.disabled = true;
  button.setAttribute("aria-busy", "true");
  clearDropStatus(status);
  const pending = addDropStatus(status, "wait", t("import.wger.pulling"));
  try {
    const res = await fetch("/api/wger/pull", { method: "POST" });
    const data = await res.json().catch(() => ({}));
    pending.remove();
    if (!res.ok) {
      addDropStatus(status, "err", serverError(data.detail, "import.wger.err_reach"));
      return;
    }
    const pulled = data.pulled || {};
    let summary = t("import.wger.summary", {
      weights: pulled.weights || 0,
      nutrition: pulled.nutrition || 0,
      sessions: pulled.sessions || 0,
    });
    if (pulled.diary_items_skipped) {
      summary += " " + t("import.wger.summary_skipped", { count: pulled.diary_items_skipped });
    }
    addDropStatus(status, "ok", summary);
    await reloadData();
  } catch (err) {
    console.error(err);
    pending.remove();
    addDropStatus(status, "err", t("import.wger.err_network"));
  } finally {
    button.removeAttribute("aria-busy");
    button.disabled = false;
  }
}

function initWgerImport() {
  const button = document.getElementById("wger-pull");
  const panel = document.getElementById("wger-panel");
  if (!button) return;
  if (SERVER_MODE || !panel || panel.classList.contains("hidden")) return;
  button.addEventListener("click", pullFromWger);
  loadWgerStatus();
}

/* --------------------- Automatic import polling -------------------- */

let dataVersion = null;
let toastTimer = null;

function hideDataToast() {
  const el = $("#data-toast");
  if (el) el.classList.add("hidden");
  if (toastTimer) { clearTimeout(toastTimer); toastTimer = null; }
}

function showDataToast(text) {
  const el = $("#data-toast");
  const label = $("#data-toast-text");
  if (!el || !label) return;
  label.textContent = text;
  el.classList.remove("hidden");
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 6000);
}

async function pollDataVersion() {
  // Nothing to do while the tab is in the background: the server watcher has
  // already imported the files, the UI only needs to catch up on return.
  if (document.hidden) return;
  try {
    const res = await fetch("/api/data-version");
    if (!res.ok) return;
    const payload = await res.json();
    if (dataVersion === null) {
      dataVersion = payload.version;
      return;
    }
    if (payload.version === dataVersion) return;
    dataVersion = payload.version;
    await reloadData();
    showDataToast(t("toast.new_data"));
  } catch (err) {
    /* offline or server restarting: try again on the next tick */
  }
}

function initDataWatcher() {
  pollDataVersion();
  setInterval(pollDataVersion, 10000);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) pollDataVersion();
  });
}

/* --------------------------- Accessibility ------------------------ */

function initTabs(tablistId, panelId) {
  const tablist = document.getElementById(tablistId);
  const panel = document.getElementById(panelId);
  if (!tablist) return;
  if (panel) {
    panel.setAttribute("role", "tabpanel");
    panel.setAttribute("tabindex", "0");
  }
  const tabs = [...tablist.querySelectorAll(".tab-btn")];
  tabs.forEach((tab, index) => {
    tab.setAttribute("role", "tab");
    tab.setAttribute("aria-controls", panelId);
    const selected = tab.classList.contains("active");
    tab.setAttribute("aria-selected", selected ? "true" : "false");
    tab.setAttribute("tabindex", selected ? "0" : "-1");
    tab.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
      e.preventDefault();
      const direction = e.key === "ArrowRight" ? 1 : -1;
      const next = tabs[(index + direction + tabs.length) % tabs.length];
      next.focus();
      next.click();
    });
  });
  tablist.addEventListener("click", () => {
    tabs.forEach((t) => {
      const selected = t.classList.contains("active");
      t.setAttribute("aria-selected", selected ? "true" : "false");
      t.setAttribute("tabindex", selected ? "0" : "-1");
    });
  });
}

/* Tab strips that scroll horizontally (Coaching tabs, activity analysis tabs): show an
 * arrow and an edge fade only on sides where hidden tabs remain, so it is obvious
 * there are more tabs to reach. Works with touch swipe and the keyboard tabs as-is. */
function initTabScrollers() {
  document.querySelectorAll("[data-tabs-scroll]").forEach((wrap) => {
    const scroller = wrap.querySelector(".tabs");
    const prev = wrap.querySelector('[data-tabs-arrow="-1"]');
    const next = wrap.querySelector('[data-tabs-arrow="1"]');
    if (!scroller || !prev || !next) return;
    const activeTab = () =>
      scroller.querySelector('.tab-btn[aria-selected="true"], .tab-btn.active');
    const update = () => {
      const max = scroller.scrollWidth - scroller.clientWidth;
      const hasLeft = scroller.scrollLeft > 1;
      const hasRight = max - scroller.scrollLeft > 1;
      wrap.dataset.overflowLeft = hasLeft ? "true" : "false";
      wrap.dataset.overflowRight = hasRight ? "true" : "false";
      const focused = document.activeElement;
      const losesFocus =
        (focused === prev && !hasLeft) || (focused === next && !hasRight);
      prev.hidden = !hasLeft;
      next.hidden = !hasRight;
      if (losesFocus) {
        const tab = activeTab();
        if (tab) tab.focus();
      }
    };
    const scrollStep = (dir) => {
      const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      const amount = Math.max(160, Math.round(scroller.clientWidth * 0.6));
      scroller.scrollBy({ left: dir * amount, behavior: reduce ? "auto" : "smooth" });
    };
    prev.addEventListener("click", () => scrollStep(-1));
    next.addEventListener("click", () => scrollStep(1));
    scroller.addEventListener("scroll", update, { passive: true });
    scroller.addEventListener("click", () => window.setTimeout(update, 60));
    if (typeof ResizeObserver !== "undefined") {
      new ResizeObserver(update).observe(scroller);
    }
    window.addEventListener("resize", update);
    if (document.fonts && document.fonts.ready) {
      document.fonts.ready.then(update).catch(() => {});
    }
    update();
  });
}

// Horizontal table wrappers that still overflow on a phone get the same edge
// fade as the tab strips. Background layers do not scroll with the content, so
// the fade stays pinned to the visible edge while the table moves under it.
function effectiveBackgroundColor(el) {
  let node = el;
  while (node && node.nodeType === 1) {
    const bg = getComputedStyle(node).backgroundColor;
    if (bg && bg !== "transparent" && bg !== "rgba(0, 0, 0, 0)") return bg;
    node = node.parentElement;
  }
  return "";
}

function initTableFades() {
  const bind = (wrap) => {
    if (!wrap || wrap.dataset.fadeBound === "true") return;
    wrap.dataset.fadeBound = "true";
    let host = wrap.parentElement && wrap.parentElement.classList.contains("table-fade-host")
      ? wrap.parentElement
      : null;
    if (!host) {
      host = document.createElement("div");
      host.className = "table-fade-host";
      wrap.parentNode.insertBefore(host, wrap);
      host.appendChild(wrap);
      const left = document.createElement("span");
      left.className = "table-fade table-fade-left";
      left.setAttribute("aria-hidden", "true");
      const right = document.createElement("span");
      right.className = "table-fade table-fade-right";
      right.setAttribute("aria-hidden", "true");
      host.append(left, right);
    }
    const setBg = () => {
      const bg = effectiveBackgroundColor(wrap);
      if (bg) host.style.setProperty("--table-fade-bg", bg);
    };
    const update = () => {
      const max = wrap.scrollWidth - wrap.clientWidth;
      const overflowLeft = wrap.scrollLeft > 1;
      const overflowRight = max - wrap.scrollLeft > 1;
      wrap.dataset.overflowLeft = overflowLeft ? "true" : "false";
      wrap.dataset.overflowRight = overflowRight ? "true" : "false";
      host.dataset.overflowLeft = overflowLeft ? "true" : "false";
      host.dataset.overflowRight = overflowRight ? "true" : "false";
    };
    setBg();
    wrap.addEventListener("scroll", update, { passive: true });
    if (typeof ResizeObserver !== "undefined") {
      new ResizeObserver(() => { setBg(); update(); }).observe(wrap);
    }
    window.addEventListener("resize", update);
    update();
  };
  const scan = (root) => {
    if (!root || root.nodeType !== 1) return;
    if (root.matches && root.matches(".table-wrap")) bind(root);
    if (root.querySelectorAll) root.querySelectorAll(".table-wrap").forEach(bind);
  };
  document.querySelectorAll(".table-wrap").forEach(bind);
  if (typeof MutationObserver !== "undefined") {
    const observer = new MutationObserver((records) => {
      for (const record of records) {
        for (const node of record.addedNodes) scan(node);
      }
    });
    observer.observe(document.body, { childList: true, subtree: true });
  }
}

/* ------------------------------ Init ------------------------------ */

document.querySelectorAll(".nav-btn").forEach((b) => {
  b.addEventListener("click", () => {
    if (!b.dataset.view) return;
    switchView(b.dataset.view);
    const details = b.closest("details");
    if (details) details.open = false;
  });
});

// Mobile bottom tabs. The app bar's "+" opens Import from Today; the detail
// screen carries its own round back button (#m-detail-back).
document.querySelectorAll(".m-tab").forEach((b) => {
  b.addEventListener("click", () => switchView(b.dataset.view));
});
const mAdd = $("#m-add");
if (mAdd) mAdd.addEventListener("click", () => switchView("import"));
const mDetailBack = $("#m-detail-back");
if (mDetailBack) mDetailBack.addEventListener("click", backToActivitiesList);
const importBack = $("#import-back");
if (importBack) importBack.addEventListener("click", backFromImport);
const fuelBack = $("#fuel-back");
if (fuelBack) fuelBack.addEventListener("click", backFromFuel);
// The other More sub-views (Profile, Stats, Records, Goals, Heatmap) share the
// same round back button: history when there is an entry, More for a deep link.
for (const id of ["profile-back", "stats-back", "records-back", "goals-back", "heatmap-back"]) {
  const back = document.getElementById(id);
  if (back) back.addEventListener("click", backFromMoreSub);
}
const rosterBack = document.getElementById("roster-back");
if (rosterBack) rosterBack.addEventListener("click", backFromRoster);

// In-view navigation buttons carrying data-view (the Today hero "+" button)
// switch views like a tab; the desktop nav buttons and mobile tabs already
// have their own listeners.
document.addEventListener("click", (e) => {
  const target = e.target.closest("[data-view]");
  if (!target || target.matches(".nav-btn, .m-tab")) return;
  switchView(target.dataset.view);
});

window.addEventListener("hashchange", routeFromLocation);
window.addEventListener("popstate", routeFromLocation);

// The language, theme and reload controls live in the desktop header from
// 1024 px and move into the More view's settings block below that width.
// Moving the same nodes keeps every listener attached.
function placeHeaderControls() {
  const controls = $("#header-controls");
  if (!controls) return;
  const host = DESKTOP_MQ.matches ? $(".topbar") : $("#m-settings-controls");
  if (host && controls.parentElement !== host) host.appendChild(controls);
}
function onDesktopChange() {
  placeHeaderControls();
  syncActivityBodyClass();
  const view = $("#view-activities");
  const detailVisible = DESKTOP_MQ.matches || (view && view.classList.contains("is-detail"));
  if (state.currentView === "activities" && state.currentDetail && detailVisible) {
    // Redraw so the phone gets the orange trace and desktop the speed scale.
    drawTrack(state.currentDetail);
    if (state.map) setTimeout(() => state.map.invalidateSize(), 50);
  }
}
placeHeaderControls();
if (DESKTOP_MQ.addEventListener) DESKTOP_MQ.addEventListener("change", onDesktopChange);
else if (DESKTOP_MQ.addListener) DESKTOP_MQ.addListener(onDesktopChange);

// The "More" menu closes when focus or a click moves outside it, so it never
// stays over the page after the athlete starts looking at something else.
document.addEventListener("click", (event) => {
  document.querySelectorAll("details.nav-more[open]").forEach((details) => {
    if (!details.contains(event.target)) details.open = false;
  });
});
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  document.querySelectorAll("details.nav-more[open]").forEach((details) => {
    details.open = false;
    const summary = details.querySelector("summary");
    if (summary) summary.focus();
  });
});
// Keyboard users: tabbing out of the menu closes it too. Deferred so that a
// click on a menu entry still lands before the menu disappears.
document.querySelectorAll("details.nav-more").forEach((details) => {
  details.addEventListener("focusout", (event) => {
    if (event.relatedTarget && details.contains(event.relatedTarget)) return;
    setTimeout(() => {
      if (!details.contains(document.activeElement)) details.open = false;
    }, 0);
  });
});

document.addEventListener("click", (e) => {
  const target = e.target.closest("[data-goto]");
  if (!target) return;
  goTo(target.dataset.goto, target.dataset.ctab || null);
});
document.querySelectorAll("#analysis-tabs .tab-btn").forEach((b) => {
  b.addEventListener("click", () => {
    setAnalysisTab(b.dataset.tab);
    renderTab();
  });
});
document.querySelectorAll("#coaching-tabs .tab-btn").forEach((b) => {
  b.addEventListener("click", () => {
    state.coachingTab = b.dataset.ctab;
    document.querySelectorAll("#coaching-tabs .tab-btn").forEach((x) => x.classList.toggle("active", x === b));
    renderCoachingTab();
  });
});
/* --- Theme toggle ------------------------------------------------------- */
function applyThemeLabel() {
  const dark = document.documentElement.dataset.theme === "dark";
  const btn = $("#theme-toggle");
  if (!btn) return;
  btn.setAttribute("aria-pressed", dark ? "true" : "false");
  btn.setAttribute("aria-label", dark ? t("theme.to_light") : t("theme.to_dark"));
  // The button holds the glyph for the desktop header and the More row markup;
  // update the parts instead of replacing its content so both layouts survive.
  const glyph = $("#theme-glyph");
  if (glyph) glyph.textContent = dark ? "☀️" : "🌙";
  const value = $("#theme-value");
  if (value) value.textContent = dark ? t("theme.dark") : t("theme.light");
}

function initTheme() {
  const btn = $("#theme-toggle");
  if (!btn) return;
  applyThemeLabel();
  btn.addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try {
      localStorage.setItem("theme", next);
    } catch (e) {
      /* storage may be unavailable (private mode): the theme still applies */
    }
    // Drop a forced ?theme=... so the explicit choice wins on reload.
    try {
      const params = new URLSearchParams(location.search);
      if (params.has("theme")) {
        params.delete("theme");
        const qs = params.toString();
        history.replaceState(null, "", location.pathname + (qs ? "?" + qs : ""));
      }
    } catch (e) {
      /* history may be unavailable */
    }
    applyThemeLabel();
  });
  // The theme is dark by default (ADR-0013) and only the explicit toggle
  // changes it; the operating-system preference is not followed.
}

/* --- Language toggle ---------------------------------------------------- */
// The page reloads on a language change so every server-rendered and dynamic
// view is rebuilt in the chosen language (ADR-0011). setLanguage persists the
// choice, updates <html lang> and drops a forced ?lang=... from the URL.
function syncExportLinks() {
  const lang = I18N.lang;
  const md = $("#export-markdown-link");
  if (md) md.setAttribute("href", `/api/export/markdown?lang=${encodeURIComponent(lang)}`);
  const report = $("#export-report-link");
  if (report) report.setAttribute("href", `/report?lang=${encodeURIComponent(lang)}`);
}

function initLanguageToggle() {
  const select = $("#lang-select");
  if (select) {
    select.value = I18N.lang;
    select.addEventListener("change", () => {
      setLanguage(select.value);
      window.location.reload();
    });
  }
  syncExportLinks();
}

/* --- PWA shell: offline banner + service worker (ADR-0013) -------------- */
function initOfflineBanner() {
  const banner = $("#offline-banner");
  if (!banner) return;
  const sync = () => {
    const offline = navigator.onLine === false;
    banner.classList.toggle("hidden", !offline);
    document.body.classList.toggle("is-offline", offline);
  };
  window.addEventListener("online", sync);
  window.addEventListener("offline", sync);
  sync();
}

function initServiceWorker() {
  if (!("serviceWorker" in navigator)) return;
  // Secure contexts only: plain-HTTP LAN addresses keep working without a
  // worker instead of failing to register.
  const host = location.hostname;
  const secure =
    location.protocol === "https:" || host === "localhost" || host === "127.0.0.1";
  if (!secure) return;
  try {
    navigator.serviceWorker.register("/sw.js").catch((err) => console.error(err));
  } catch (err) {
    console.error(err);
  }
}

initTheme();
initLanguageToggle();
initOfflineBanner();
initServiceWorker();
applyMode();
initImport();
initWgerImport();
initDataWatcher();
initTabs("analysis-tabs", "analysis-tab-body");
initTabs("coaching-tabs", "coaching-body");
initTabScrollers();
initTableFades();
const dataToastClose = $("#data-toast-close");
if (dataToastClose) dataToastClose.addEventListener("click", hideDataToast);
$("#save-note-btn").addEventListener("click", saveNote);
$("#reload-btn").addEventListener("click", reloadData);
$("#goal-form").addEventListener("submit", addGoal);
$("#goal-metric").addEventListener("change", updateGoalLabel);
$("#notes-toggle").addEventListener("click", toggleNotes);
$("#shoe-select").addEventListener("change", assignShoe);
const detailExcluded = $("#detail-excluded");
if (detailExcluded) detailExcluded.addEventListener("change", setActivityExcluded);
const detailDelete = $("#detail-delete");
if (detailDelete) detailDelete.addEventListener("click", deleteActivity);
$("#onboarding-form").addEventListener("submit", submitOnboarding);
$("#profile-form").addEventListener("submit", submitProfile);
$("#account-confirm").addEventListener("input", syncAccountDelete);
$("#account-delete-form").addEventListener("submit", deleteAccount);
$("#sharing-form").addEventListener("submit", submitSharing);
$("#sharing-email").addEventListener("input", syncSharingConsentText);
$("#sharing-list").addEventListener("click", (e) => {
  const button = e.target.closest(".sharing-revoke");
  if (button) revokeGrant(button);
});
$("#weight-form").addEventListener("submit", addWeight);
$("#shoe-form").addEventListener("submit", addShoe);
const shoeCancel = $("#shoe-cancel");
if (shoeCancel) shoeCancel.addEventListener("click", cancelShoeEdit);
$("#shoe-default").addEventListener("change", saveDefaultShoe);
$("#shoe-auto").addEventListener("change", saveDefaultShoe);
$("#planner-prev").addEventListener("click", () => shiftPlannerWeek(-7));
$("#planner-next").addEventListener("click", () => shiftPlannerWeek(7));
$("#planner-today").addEventListener("click", () => { state.plannerWeek = null; showPlanner(); });
$("#planner-add").addEventListener("click", () => renderSessionForm(null));
$("#nutrition-form").addEventListener("submit", saveNutrition);
$("#supplement-form").addEventListener("submit", addSupplement);
$("#nut-date").addEventListener("change", () => populateNutritionForm($("#nut-date").value));
document.querySelectorAll("#nut-fueling .fb-chip").forEach((chip) => {
  chip.setAttribute("aria-pressed", "false");
  chip.addEventListener("click", () => {
    chip.classList.toggle("active");
    chip.setAttribute("aria-pressed", chip.classList.contains("active") ? "true" : "false");
  });
});

// First-run gate: show onboarding until an athlete profile exists in the DB.
boot();
