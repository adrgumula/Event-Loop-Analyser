/* The Event Loop Profiler page. Plain JavaScript, no build step, nothing loaded from
   elsewhere. All text from reports is set as text, never as HTML. */

const API = "event_loop_profiler";
const LEVELS = { low: "Low", medium: "Medium", critical: "Critical" };

const STYLE = `
:host { display: block; min-height: 100%; background: var(--primary-background-color, #fafafa);
  color: var(--primary-text-color, #212121); font-family: var(--ha-font-family-body, Roboto, sans-serif);
  font-size: 14px; line-height: 1.45; }
* { box-sizing: border-box; }
header { display: flex; align-items: center; gap: 8px; height: var(--header-height, 56px); padding: 0 12px;
  background: var(--app-header-background-color, var(--primary-color, #03a9f4));
  color: var(--app-header-text-color, #fff); position: sticky; top: 0; z-index: 2; }
h1 { font-size: 20px; font-weight: 400; margin: 0; }
main { max-width: 960px; margin: 0 auto; padding: 16px; display: grid; gap: 16px; }
[hidden] { display: none !important; }
nav { display: flex; justify-content: center; gap: 8px; background: var(--card-background-color, #fff); border-bottom: 1px solid var(--divider-color, #e0e0e0); }
nav button { min-height: 48px; border: 0; border-bottom: 2px solid transparent; border-radius: 0; color: var(--secondary-text-color, #616161); }
nav button[aria-pressed=true] { border-bottom-color: var(--primary-color, #03a9f4); color: var(--primary-text-color, #212121); }
nav button:focus-visible { outline-offset: -2px; }
.tab { display: grid; gap: inherit; grid-template-columns: minmax(0, 1fr); } .tab > * { min-width: 0; }
.big { font-size: 20px; font-weight: 500; }
.progress { height: 8px; margin: 12px 0 4px; border-radius: 4px; overflow: hidden; background: var(--divider-color, #e0e0e0); }
.progress div { height: 100%; background: var(--primary-color, #03a9f4); }
.start { display: grid; grid-template-columns: 32px minmax(0, 1fr) auto; gap: 16px; align-items: center; min-height: 56px; padding: 8px 0; border-top: 1px solid var(--divider-color, #e0e0e0); }
.start .icon { display: grid; place-items: center; width: 32px; height: 32px; color: var(--secondary-text-color, #616161); } .start img { width: 100%; height: 100%; object-fit: contain; }
.start .num div + div { font-size: 12px; } .slower { color: var(--error-color, #db4437); } .faster { color: var(--success-color, #43a047); }
.starts + .actions { margin-top: 8px; }
.result { display: grid; gap: inherit; grid-template-columns: minmax(0, 1fr); }
main > * { min-width: 0; }
.card { background: var(--card-background-color, #fff); padding: 16px;
  border: 1px solid var(--divider-color, #e0e0e0); border-radius: var(--ha-card-border-radius, 12px); }
.row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.spread { justify-content: space-between; }
h2 { font-size: 16px; font-weight: 500; margin: 0 0 8px; }
.quiet { color: var(--secondary-text-color, #616161); }
button { font: inherit; font-weight: 500; min-height: 40px; padding: 0 16px; border-radius: 20px; cursor: pointer;
  border: 1px solid var(--outline-color, var(--divider-color, #bdbdbd)); background: transparent; color: inherit; }
button.main { background: var(--primary-color, #03a9f4); border-color: transparent; color: var(--text-primary-color, #fff); }
button:disabled { opacity: .45; cursor: default; }
button:focus-visible, select:focus-visible, input:focus-visible, summary:focus-visible {
  outline: 2px solid var(--primary-color, #03a9f4); outline-offset: 2px; }
label.field { display: grid; gap: 4px; font-size: 12px; color: var(--secondary-text-color, #616161); }
input[type=number], select { font: inherit; font-size: 14px; height: 40px; padding: 0 8px; border-radius: 8px;
  color: var(--primary-text-color, #212121); background: var(--card-background-color, #fff);
  border: 1px solid var(--outline-color, var(--divider-color, #bdbdbd)); }
input[type=number] { width: 112px; }
.fields { display: flex; flex-wrap: wrap; gap: 16px; align-items: end; }
.fields.levels { display: grid; grid-template-columns: repeat(3, minmax(0, 112px)); gap: 8px; } .levels input { width: 100%; }
input[type=number]:disabled, select:disabled { opacity: .6; }
.fields label.wide-field { flex: 1 1 220px; max-width: 320px; }
.section { border-top: 1px solid var(--divider-color, #e0e0e0); margin-top: 16px; padding-top: 16px; }
.section h2 { font-size: 14px; }
.state { font-size: 16px; font-weight: 500; }
.groups { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 300px), 1fr)); gap: 16px 32px; }
.groups h2 { margin-bottom: 8px; }
.dot { display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 6px; background: var(--disabled-color, #9e9e9e); }
.dot.medium { background: var(--warning-color, #ffa600); } .dot.critical { background: var(--error-color, #db4437); }
.dot.live { background: var(--success-color, #43a047); }
.verdict { border: 2px solid var(--primary-color, #03a9f4); }
.verdict h2 { font-size: 20px; }
.place { margin: 8px 0; padding: 8px 12px; border-radius: 8px; background: var(--secondary-background-color, #f0f0f0); }
code { display: block; font-family: var(--ha-font-family-code, monospace); font-size: 13px; overflow-wrap: anywhere; white-space: pre-wrap; }
p { margin: 4px 0; }
.list { display: grid; }
.head, details.cause > summary { display: grid; grid-template-columns: 24px minmax(0,1fr) 130px 64px 72px 72px 64px 92px 16px; gap: 12px; align-items: center; }
.head { font-size: 12px; padding: 4px 0; }
.num { text-align: right; font-variant-numeric: tabular-nums; }
.list { margin-bottom: 8px; }
details.cause { border-top: 1px solid var(--divider-color, #e0e0e0); }
details.cause > summary { list-style: none; cursor: pointer; min-height: 48px; }
details.cause > summary::-webkit-details-marker { display: none; }
summary .arrow { display: inline-block; justify-self: center; line-height: 1; transition: transform .15s; } details[open] > summary .arrow { transform: rotate(90deg); }
.name { font-weight: 500; overflow-wrap: anywhere; }
.body { padding: 0 0 16px 32px; }
.history { display: flex; justify-content: space-between; align-items: center; gap: 8px; padding: 8px 0; border-top: 1px solid var(--divider-color, #e0e0e0); }
.history > div:first-child { min-width: 0; }
.history > .row { flex-wrap: nowrap; }
.error { color: var(--error-color, #db4437); }
.actions { margin-top: 16px; }
.result:empty { display: none; }
a { color: var(--primary-color, #03a9f4); }
.counters { display: grid; grid-template-columns: repeat(auto-fit, minmax(136px, 1fr)); gap: 8px; }
.counter { display: grid; padding: 8px 12px; border-radius: 8px; background: var(--secondary-background-color, #f0f0f0); }
.counter b { font-size: 24px; line-height: 1.3; font-weight: 500; font-variant-numeric: tabular-nums; }
.counter small { font-size: 12px; color: var(--secondary-text-color, #616161); }
.check { display: flex; align-items: flex-start; gap: 8px; margin-top: 12px; padding: 4px 0; cursor: pointer; }
.check.first { margin-top: 0; } .check input { margin: 3px 0 0; flex: none; width: 16px; height: 16px; } .check small { display: block; font-size: 12px; }
.history.shown { box-shadow: inset 3px 0 var(--primary-color, #03a9f4); padding-left: 12px; }
.result { scroll-margin-top: 72px; }
.scroll { max-height: 420px; overflow: auto; margin: 8px 0 16px; border: 1px solid var(--divider-color, #e0e0e0); border-radius: 8px; }
table { border-collapse: collapse; width: 100%; font-size: 13px; }
th, td { text-align: left; padding: 6px 12px; border-bottom: 1px solid var(--divider-color, #e0e0e0); vertical-align: top; }
th button.sort { font-weight: 500; min-height: 32px; padding: 0 4px; margin: -4px -4px -4px 0; border: 0; border-radius: 4px; white-space: nowrap; }
th button.sort:hover { background: var(--secondary-background-color, #f0f0f0); } th button.sort:focus-visible { outline-offset: -2px; }
.sort span { display: inline-block; width: 12px; margin-left: 2px; }
th { vertical-align: middle; position: sticky; top: 0; background: var(--card-background-color, #fff); font-weight: 500; }
td.num, th.num { text-align: right; white-space: nowrap; } td.where { overflow-wrap: anywhere; min-width: 160px; }
h3 { font-size: 14px; font-weight: 500; margin: 16px 0 0; }
@media (max-width: 700px) { main { padding: 8px; gap: 8px; } }
.result { container-type: inline-size; }
@container (max-width: 720px) {
  .head { display: none; }
  details.cause > summary { grid-template-columns: 24px minmax(0,1fr) auto 16px; padding: 8px 0; }
  .wide { display: none; } .body { padding-left: 0; }
}
@container (min-width: 720.01px) { .narrow { display: none; } }
`;

/** Make an element. Strings become text nodes, so nothing is read as HTML. */
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "class") node.className = value;
    else if (key === "value" || key === "checked" || key === "disabled") node[key] = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat(2)) {
    if (child !== null && child !== undefined && child !== false) node.append(child);
  }
  return node;
}

function duration(ms) {
  if (ms < 1000) return `${ms} ms`;
  if (ms < 60000) return `${(ms / 1000).toFixed(1)} s`;
  return `${Math.floor(ms / 60000)} min ${Math.round((ms % 60000) / 1000)} s`;
}

const short = (ms) => ms < 1000 ? `${ms < 10 ? ms.toFixed(1) : Math.round(ms)} ms` : duration(ms);
const clock = (seconds) => new Date(seconds * 1000).toLocaleTimeString();
const canSave = (report) => Boolean(report && (report.freezes || report.verbose));
const where = (item) => [item.file, item.line ? `line ${item.line}` : "", item.function ? `in ${item.function}` : ""].filter(Boolean).join(", ");

const IMPACT = "Impact is the share of the watched time, without pauses, in which this code kept the event loop busy. At 100% nothing else could run.";

/** The share of the watched time that something took, from 0% to 100%. */
function impact(totalMs, report) {
  const time = report.watched_ms ?? report.watched_s * 1000;
  if (!time || !totalMs) return "0%";
  const percent = Math.min(100, (100 * totalMs) / time);
  if (percent < 0.01) return "<0.01%";
  return `${percent < 1 ? percent.toFixed(2) : percent < 99.95 ? percent.toFixed(1) : "100"}%`;
}

/** How many events there were, then how many per second of watched time: 211 (5.2/s). */
function eventCount(count, report) {
  const seconds = (report.watched_ms ?? report.watched_s * 1000) / 1000;
  if (!seconds || !count) return count.toLocaleString();
  const rate = count / seconds;
  const digits = rate < 1 ? 2 : 1;
  const text = rate < 0.01 ? "<0.01" : rate.toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits });
  return `${count.toLocaleString()} (${text}/s)`;
}

/** The columns that the table by source can be sorted by, and the value that each one shows. */
const SORTS = { Events: "count", Longest: "longest_ms", Total: "total_ms", Impact: "total_ms" };

function sorted(groups, { by, up }) {
  const field = SORTS[by];
  return [...groups].sort((a, b) => up ? a[field] - b[field] : b[field] - a[field]);
}

/** Seconds as the Startup tab shows them. */
const startSeconds = (seconds) => seconds < 0.05 ? "<0.1 s" : seconds < 60 ? `${seconds.toFixed(1)} s` : duration(seconds * 1000);
const TOP_STARTS = 10;

/** How much slower or faster something was than before: +1.2 s. Below 0.1 s it is the same. */
function change(now, before) {
  const seconds = now - before;
  if (Math.abs(seconds) < 0.1) return el("div", { class: "quiet" }, "same");
  return el("div", { class: seconds > 0 ? "slower" : "faster" }, `${seconds > 0 ? "+" : "−"}${startSeconds(Math.abs(seconds))}`);
}
const INSTALLED = { os: "Home Assistant OS", supervised: "Home Assistant Supervised", container: "Docker container" };

/** Every event that is listed one by one, newest first. */
function allEvents(report) {
  const levels = LEVELS;
  return [
    ...(report.short?.events || []).map((item) => ({ ...item, level: "Below level" })),
    ...report.recent.map((item) => ({ ...item, level: levels[item.severity] })),
  ].sort((a, b) => b.at - a.at);
}

function watched(seconds) {
  if (seconds < 60) return `${seconds} s`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ${seconds % 60} s`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} h ${Math.floor((seconds % 3600) / 60)} min`;
  return `${Math.floor(seconds / 86400)} d ${Math.floor((seconds % 86400) / 3600)} h`;
}

const POLL_MS = 5000;
const plural = (count, word) => `${count.toLocaleString()} ${word}${count === 1 ? "" : "s"}`;

function typeOf(cause) {
  if (cause.waits_on === "addon") return "Waits on add-on";
  if (cause.waits_on === "container") return "Waits on container";
  return { custom: "Custom", builtin: "Built-in", core: "Core" }[cause.type];
}

function place(spot) {
  if (spot.line) return `${spot.file}, line ${spot.line}, in ${spot.function}`;
  return spot.function || "The line could not be seen";
}

/** The report as text, for a bug report. */
function asText(report, everything) {
  const lines = [
    "Event Loop Profiler report",
    `Started ${new Date(report.started).toLocaleString()}`,
    `Home Assistant ${report.ha_version}, ${report.mode} mode, delay level ${report.threshold_ms} ms`,
    `Watched ${watched(report.watched_s)}: ${plural(report.freezes, "freeze")}, ${duration(report.frozen_ms)} in total, longest ${duration(report.longest_ms)}`,
    "",
  ];
  report.causes.slice(0, report.top).forEach((cause, index) => {
    const version = cause.version ? ` ${cause.version}` : "";
    lines.push(
      `${index + 1}. ${cause.name}${version} (${cause.domain}, ${typeOf(cause)})${cause.likely ? " - likely" : ""}`,
      `   Impact ${impact(cause.total_ms, report)}, ${plural(cause.freezes, "freeze")}, ${duration(cause.total_ms)} in total, longest ${duration(cause.longest_ms)}, ${LEVELS[cause.severity]}`,
    );
    for (const spot of cause.spots.slice(0, 3)) {
      lines.push(`   ${place(spot)} (${duration(spot.total_ms)})`);
      if (spot.code) lines.push(`     ${spot.code}`);
      if (spot.library) lines.push(`     in library: ${spot.library}`);
    }
  });
  if (report.unattributed) lines.push(`Unattributed: ${plural(report.unattributed.freezes, "freeze")}, ${duration(report.unattributed.total_ms)}`);
  if (report.unattributed?.spots.length) lines.push(...report.unattributed.spots.slice(0, 3).map((spot) => `   Seen: ${place(spot)} (${duration(spot.total_ms)})`));
  if (report.system) lines.push(`Whole computer paused or busy: ${plural(report.system.freezes, "freeze")}, ${duration(report.system.total_ms)}`);
  for (const note of report.notes) lines.push(`Note: ${note}`);
  if (report.short && everything) {
    lines.push("", `Below the delay level: ${plural(report.short.count, "event")}`, "", "By source (events and average per second, total, longest, impact):");
    for (const item of report.short.groups) {
      lines.push(`  ${eventCount(item.count, report)}  ${short(item.total_ms)}  ${short(item.longest_ms)}  ${impact(item.total_ms, report)}  ${item.name}: ${where(item)}`);
    }
    lines.push("", "Latest events of 1 ms or longer, newest first:");
    for (const item of allEvents(report)) lines.push(`  ${clock(item.at)}  ${short(item.ms)}  ${item.level}  ${item.name}: ${where(item)}`);
  } else if (report.short) {
    lines.push(`Below the delay level: ${plural(report.short.count, "event")}`);
  }
  return lines.join("\n");
}

class EventLoopProfilerPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._open = new Set();
    this._all = false;
    this._tab = "loop";
    this._startup = null;
    this._allStarts = false;
    this._startups = [];
    this._compared = null;
    this._sort = { by: "Total", up: false };
    this._busy = false;
    this._error = "";
    this._saved = null;
    this._status = null;
  }

  set hass(hass) {
    this._hass = hass;
    if (this._menu) this._menu.hass = hass;
    if (!this._started && this.isConnected) this._begin();
  }

  set narrow(narrow) {
    this._narrow = narrow;
    if (this._menu) this._menu.narrow = narrow;
  }

  connectedCallback() {
    if (this._hass && !this._started) this._begin();
  }

  disconnectedCallback() {
    clearInterval(this._poll);
    this._started = false;
  }

  _begin() {
    this._started = true;
    this._menu = el("ha-menu-button");
    this._menu.hass = this._hass;
    this._menu.narrow = this._narrow;
    this._top = el("div", { class: "card" });
    this._result = el("div", { class: "result" });
    this._history = el("div", { class: "card" });
    this.shadowRoot.replaceChildren(
      el("style", {}, STYLE),
      el("header", {}, this._menu, el("h1", {}, "Event Loop Profiler")),
      this._nav = el("nav"),
      el("main", {},
        this._loopTab = el("div", { class: "tab" }, this._top, this._result, this._history),
        this._startupTab = el("div", { class: "tab" })),
    );
    this._startupDrawn = null;
    this._showTab(this._tab);
    this._load(true);
    clearInterval(this._poll);
    this._poll = setInterval(() => {
      if (document.hidden) return;
      if (!this._busy) this._load(false);
      if (this._tab === "startup") this._loadStartup();
    }, POLL_MS);
  }

  _showTab(tab) {
    this._tab = tab;
    const button = (name, key) => el("button", { "aria-pressed": String(key === tab), onclick: () => this._showTab(key) }, name);
    const focused = this._nav.contains(this.shadowRoot.activeElement);
    this._nav.replaceChildren(button("Event loop", "loop"), button("Startup", "startup"));
    if (focused) this._nav.querySelector("[aria-pressed=true]").focus();
    this._loopTab.hidden = tab !== "loop";
    this._startupTab.hidden = tab !== "startup";
    if (tab === "startup") {
      this._drawStartup();
      this._loadStartup();
    }
  }

  async _loadStartup() {
    try {
      // The brand images need a token, which Home Assistant changes now and then.
      const [startup, brands] = await Promise.all([
        this._call("startup"),
        this._hass.callWS({ type: "brands/access_token" }).catch(() => null),
      ]);
      this._startup = startup.report;
      this._startupOn = startup.enabled;
      this._startups = startup.history;
      await this._loadCompared();
      this._brandToken = brands?.token;
      this._startupError = "";
    } catch (err) {
      this._startupError = err?.message || "Home Assistant does not answer";
    }
    this._drawStartup();
  }

  /** Get the startup to compare with: the chosen one, or else the one before this. */
  async _loadCompared() {
    const earlier = this._earlierStartups();
    const wanted = (earlier.find((item) => item.started === this._chosen) || earlier[0])?.started;
    if (!wanted) this._compared = null;
    else if (this._compared?.started !== wanted) this._compared = await this._call("startup_get", { started: wanted });
  }

  _earlierStartups() {
    return this._startup ? this._startups.filter((item) => item.started !== this._startup.started) : [];
  }

  /** Do something on the Startup tab, then show the new state or what went wrong. */
  async _startupDo(work) {
    let failed = "";
    try {
      await work();
    } catch (err) {
      failed = err?.message || "That did not work";
    }
    await this._loadStartup();
    this._startupDrawn = null;
    if (failed) this._startupError = failed;
    this._drawStartup();
  }

  /** The integration's own icon, or a plain one when there is none. */
  _icon(domain) {
    const box = el("div", { class: "icon" });
    const plain = () => el("ha-icon", { icon: "mdi:puzzle-outline" });
    if (!this._brandToken) {
      box.append(plain());
      return box;
    }
    const names = this._hass.themes?.darkMode ? ["dark_icon.png", "icon.png"] : ["icon.png"];
    const image = el("img", { alt: "", loading: "lazy" });
    const next = () => {
      const name = names.shift();
      if (name) image.src = `/api/brands/integration/${encodeURIComponent(domain)}/${name}?token=${encodeURIComponent(this._brandToken)}&placeholder=no`;
      else image.replaceWith(plain());
    };
    image.addEventListener("error", next);
    box.append(image);
    next();
    return box;
  }

  /** How long each integration took when Home Assistant started. */
  _drawStartup() {
    const data = this._startup;
    // Redraw only on a change, so that a tap or a selection is not lost.
    const key = JSON.stringify([data, this._startups, this._compared?.started, this._startupOn, this._allStarts, this._startupError, Boolean(this._brandToken)]);
    if (key === this._startupDrawn) return;
    this._startupDrawn = key;
    const error = this._startupError ? el("p", { class: "error", role: "alert" }, this._startupError) : null;
    const toggle = this._startupOn === undefined ? null : el("div", { class: "card" },
      el("label", { class: "check first" },
        el("input", { type: "checkbox", checked: this._startupOn, onchange: (event) => this._startupDo(() => this._call("settings", { startup_times: event.target.checked })) }),
        el("span", {}, "Show startup times", el("small", { class: "quiet" }, "Home Assistant measures them itself at every start, so this adds no load"))),
      error);
    if (!data) {
      this._startupTab.replaceChildren(toggle || el("div", { class: "card" }, error || "Loading"));
      return;
    }
    // Times are only final, and so only comparable, once the startup is over.
    const compared = data.finished ? this._compared : null;
    const before = new Map(compared?.integrations.map((item) => [item.domain, item.seconds]));
    const when = (item) => new Date(item.started).toLocaleString();
    const row = (item) => el("div", { class: "start" }, this._icon(item.domain),
      el("div", {}, el("div", { class: "name" }, item.name), item.type ? el("div", { class: "quiet" }, typeOf(item)) : null),
      el("div", { class: "num" }, el("div", {}, startSeconds(item.seconds)),
        !compared ? null : before.has(item.domain) ? change(item.seconds, before.get(item.domain)) : el("div", { class: "quiet" }, "new")));
    const list = data.integrations;
    const shown = this._allStarts ? list : list.slice(0, TOP_STARTS);
    const count = data.total === null ? "" : `${data.done} of ${plural(data.total, "integration")} set up`;
    const cards = [toggle, el("div", { class: "card" },
      el("h2", {}, data.finished ? "Last startup of Home Assistant" : "Home Assistant is starting"),
      data.elapsed === null ? null : el("p", { class: "big" }, data.finished ? `Took ${startSeconds(data.elapsed)}` : `${startSeconds(data.elapsed)} so far`),
      compared && data.elapsed !== null && compared.elapsed !== null
        ? el("p", {}, `It took ${startSeconds(compared.elapsed)} on ${when(compared)}.`) : null,
      el("p", { class: "quiet" }, [data.finished ? when(data) : "", `Home Assistant ${data.ha_version}`, count, INSTALLED[data.installation]].filter(Boolean).join(" · ")),
      !data.finished && data.total ? el("div", { class: "progress" }, el("div", { style: `width: ${(100 * data.done) / data.total}%` })) : null,
      data.failed.length ? el("p", { class: "error" }, `Could not be set up: ${data.failed.join(", ")}`) : null)];
    if (data.active.length) cards.push(el("div", { class: "card" }, el("h2", {}, "Setting up now"), el("div", { class: "starts" }, data.active.map(row))));
    cards.push(el("div", { class: "card" },
      el("h2", {}, "Time to start, by integration"),
      el("p", { class: "quiet" }, "Slowest first. Integrations start side by side, so the times add up to more than the whole startup. A long time is often spent waiting for a device or the internet."),
      compared ? el("p", { class: "quiet" }, `The second number is the difference from the startup on ${when(compared)}.`) : null,
      list.length ? el("div", { class: "starts" }, shown.map(row)) : el("p", {}, "No times yet."),
      list.length > TOP_STARTS ? el("div", { class: "row actions" },
        el("button", { onclick: () => { this._allStarts = !this._allStarts; this._drawStartup(); } },
          this._allStarts ? `Show the slowest ${TOP_STARTS}` : `Show all ${list.length}`)) : null));
    if (data.installation === "os" || data.installation === "supervised") {
      cards.push(el("div", { class: "card" }, el("h2", {}, "Add-ons"),
        el("p", { class: "quiet" }, "Add-ons are not timed. They start outside Home Assistant, and it is not told how long they took.")));
    }
    const earlier = this._earlierStartups();
    if (earlier.length) {
      cards.push(el("div", { class: "card" }, el("h2", {}, "Earlier startups"), earlier.map((item) => {
        const active = item.started === this._compared?.started;
        return el("div", { class: `history ${active ? "shown" : ""}` },
          el("div", {}, el("div", {}, when(item)),
            el("div", { class: "quiet" }, [item.elapsed === null ? "" : `Took ${startSeconds(item.elapsed)}`, item.slowest ? `slowest: ${item.slowest}` : "", `Home Assistant ${item.ha_version}`].filter(Boolean).join(", "))),
          el("div", { class: "row" },
            el("button", { disabled: active, onclick: () => this._startupDo(async () => { this._chosen = item.started; }) }, active ? "Compared" : "Compare"),
            el("button", { onclick: () => {
              if (confirm("Delete this startup?")) this._startupDo(() => this._call("startup_delete", { started: item.started }));
            } }, "Delete")));
      })));
    }
    this._startupTab.replaceChildren(...cards);
  }

  _call(type, data = {}) {
    return this._hass.callWS({ type: `${API}/${type}`, ...data });
  }

  async _load(full) {
    try {
      const before = this._status?.state;
      this._status = await this._call("status");
      const lost = this._lost;
      this._lost = false;
      if (lost) this._error = "";
      if (full && this._status.state === "idle" && !this._saved && this._status.history.length) {
        this._saved = await this._call("report", { report_id: this._status.history[0].id });
      }
      if (full || lost || before !== this._status.state) this._draw();
      else if (this._status.state === "running") {
        this._drawState();
        this._drawCounters();
        this._drawResult();
      }
    } catch (err) {
      if (!this._lost) {
        this._lost = true;
        this._error = err?.message || "Home Assistant does not answer";
        this._draw();
      }
    }
  }

  async _do(work) {
    if (this._busy) return;
    this._busy = true;
    this._error = "";
    this._draw();
    try {
      await work();
    } catch (err) {
      this._error = err?.message || "That did not work";
    }
    this._busy = false;
    await this._load(true);
    this._draw();
  }

  _control(action) {
    return this._do(async () => {
      const answer = await this._call("control", { action });
      this._status = answer.status;
      if (action === "start") {
        this._saved = null;
        this._all = false;
        this._open.clear();
      }
      if (action === "stop") this._saved = answer.report;
    });
  }

  _setting(key, value) {
    return this._do(() => this._call("settings", { [key]: value }));
  }

  _draw() {
    this._drawTop();
    this._drawResult();
    this._drawHistory();
  }

  _drawState() {
    const status = this._status;
    const live = status.current;
    let text = "Not running";
    if (status.state === "running") {
      text = `Watching for ${watched(live.watched_s)}`;
      if (status.deep_seconds_left !== null) text += `, deep mode for ${watched(status.deep_seconds_left)} more`;
    }
    if (status.state === "paused") text = `Paused after ${watched(live.watched_s)}`;
    this._state.replaceChildren(el("span", { class: `dot ${status.state === "running" ? "live" : ""}` }), text);
  }

  /** The numbers of the scan that is running, or of the report that is shown. */
  _drawCounters() {
    const live = this._status.state !== "idle";
    const report = live ? this._status.current : this._saved;
    const limits = report || this._status.settings;
    const counter = (level, name, count, hint) => el("div", { class: "counter" },
      el("span", {}, level ? el("span", { class: `dot ${level}` }) : null, name),
      el("b", {}, (count || 0).toLocaleString()),
      el("small", {}, hint));
    const verbose = report ? report.verbose : this._status.settings.verbose;
    this._countersTitle.textContent = live ? "Events in this scan"
      : report ? `Events in the scan from ${new Date(report.started).toLocaleString()}` : "Events";
    this._counters.replaceChildren(
      counter("low", "Low", report?.severity.low, `${limits.threshold_ms} to ${limits.medium_ms - 1} ms`),
      counter("medium", "Medium", report?.severity.medium, `${limits.medium_ms} to ${limits.critical_ms - 1} ms`),
      counter("critical", "Critical", report?.severity.critical, `${limits.critical_ms} ms or more`),
      ...(verbose ? [counter("", "Skipped", report?.short?.count, `below ${limits.threshold_ms} ms`)] : []));
  }

  _drawTop() {
    if (!this._status) {
      this._top.replaceChildren(this._error ? el("p", { class: "error", role: "alert" }, this._error) : "Loading");
      return;
    }
    const { state, settings, mode } = this._status;
    const idle = state === "idle";
    const button = (name, action, enabled, main) =>
      el("button", { class: main && enabled ? "main" : "", disabled: !enabled || this._busy, onclick: () => this._control(action) }, name);
    this._state = el("div", { class: "state", "aria-live": "off" });
    this._countersTitle = el("h2");
    this._counters = el("div", { class: "counters" });
    const check = (name, hint, key, enabled) => el("label", { class: "check" },
      el("input", { type: "checkbox", checked: settings[key], disabled: !enabled || this._busy,
        onchange: (event) => this._setting(key, event.target.checked) }),
      el("span", {}, name, el("small", { class: "quiet" }, hint)));
    const number = (name, key) =>
      el("label", { class: "field" }, name,
        el("input", {
          type: "number", min: 20, max: 60000, step: 10, value: settings[key], disabled: !idle || this._busy,
          onchange: (event) => {
            const value = Math.round(Number(event.target.value));
            if (value >= 20 && value <= 60000) this._setting(key, value);
            else { this._error = "Use a number from 20 to 60000"; this._draw(); }
          },
        }));
    const select = el("select", { disabled: !idle || this._busy, onchange: (event) => this._setting("mode", event.target.value) },
      el("option", { value: "light" }, "Light, safe to leave on"),
      el("option", { value: "deep" }, "Deep, for up to 30 minutes"));
    select.value = idle ? settings.mode : mode;
    this._top.replaceChildren(
      el("div", { class: "row spread" },
        this._state,
        el("div", { class: "row" },
          button("Start", "start", idle, true),
          state === "paused" ? button("Resume", "resume", true, true) : button("Pause", "pause", state === "running"),
          button("Stop", "stop", !idle, state === "running"))),
      ...(this._error ? [el("p", { class: "error", role: "alert" }, this._error)] : []),
      el("section", { class: "section" }, this._countersTitle, this._counters),
      el("div", { class: "section" },
        el("div", { class: "groups" },
          el("section", {},
            el("h2", {}, "How to scan"),
            el("div", { class: "fields" }, el("label", { class: "field wide-field" }, "Mode", select)),
            check("Continue after a restart", "Picks up the scan when Home Assistant starts again", "resume_after_restart", true)),
          el("section", {},
            el("h2", {}, "What to record"),
            el("div", { class: "fields levels" },
              number("Delay level (ms)", "threshold_ms"),
              number("Medium from (ms)", "medium_ms"),
              number("Critical from (ms)", "critical_ms")),
            check("Verbose", "Also lists events below the delay level", "verbose", idle))),
        idle ? null : el("p", { class: "quiet" }, "Press Stop to change the mode, the levels or Verbose.")),
    );
    this._drawState();
    this._drawCounters();
  }

  _drawResult() {
    if (!this._status) return;
    const live = this._status.state !== "idle";
    const report = live ? this._status.current : this._saved;
    // Redraw only on a change, so that a tap or a selection is not lost.
    const key = JSON.stringify([report && { ...report, watched_ms: 0 }, live, this._all, this._sort, this._status.state]);
    if (key === this._drawn) return;
    this._drawn = key;
    if (!report) {
      this._result.replaceChildren(el("div", { class: "card" },
        el("h2", {}, "No report yet"),
        el("p", { class: "quiet" }, "Press Start and use Home Assistant as usual. Press Stop when it has been slow, and the report will name what froze it.")));
      return;
    }
    const scrolled = [...this._result.querySelectorAll(".scroll")].map((node) => [node.scrollTop, node.scrollLeft]);
    const focused = this.shadowRoot.activeElement?.dataset?.sort;
    const cards = [];
    const top = report.causes[0];
    if (!report.freezes) {
      cards.push(el("div", { class: "card" },
        el("h2", {}, live ? "No freezes so far" : "No freezes found"),
        el("p", { class: "quiet" }, `Nothing held the event loop for ${report.threshold_ms} ms or longer.`)));
    } else if (!live && top) {
      const spot = top.spots[0];
      cards.push(el("div", { class: "card verdict" },
        el("h2", {}, `${top.likely ? "Likely culprit" : "Main culprit"}: ${top.name}`),
        el("p", {}, `Part of ${top.freezes} of ${plural(report.freezes, "freeze")}, and ${duration(top.total_ms)} of the ${duration(report.frozen_ms)} lost.`),
        spot ? this._place(spot) : null,
        el("p", { class: "quiet" }, spot ? `${spot.explanation} ` : "", top.suggestion),
        this._tracker(top)));
    }
    if (report.freezes) cards.push(this._ranking(report, live));
    if (report.verbose && report.short) cards.push(this._verbose(report, live));
    if (!live) {
      cards.push(el("div", { class: "card report-head" },
        el("h2", {}, `Report from ${new Date(report.started).toLocaleString()}`),
        el("p", { class: "quiet" }, `Watched ${watched(report.watched_s)} in ${report.mode} mode, delay level ${report.threshold_ms} ms${report.verbose ? ", verbose" : ""}. ${plural(report.freezes, "freeze")}.`),
        canSave(report) ? el("div", { class: "row actions" },
          el("button", { class: "main", onclick: () => this._file(asText(report, true), "text/plain", report, "txt") }, "Save report"),
          el("button", { onclick: (event) => this._copy(event.currentTarget, asText(report, false)) }, "Copy report"),
          el("button", { onclick: () => this._file(JSON.stringify(report, null, 2), "application/json", report, "json") }, "Save data (JSON)"))
          : el("p", { class: "quiet" }, "Nothing was caught, so this scan is not kept in Earlier reports. Tick Verbose to record shorter events too.")));
    }
    this._result.replaceChildren(...cards);
    this._result.querySelectorAll(".scroll").forEach((node, index) => { [node.scrollTop, node.scrollLeft] = scrolled[index] || [0, 0]; });
    if (focused) this._result.querySelector(`[data-sort="${focused}"]`)?.focus({ preventScroll: true });
  }

  /** Sort the table by source. The same column again turns the order around. */
  _sortBy(by) {
    this._sort = { by, up: this._sort.by === by && !this._sort.up };
    this._result.querySelector(".scroll").scrollTop = 0;
    this._drawResult();
  }

  /** A column header that sorts. The arrow points up when the lowest value is first. */
  _sortHead(by) {
    const active = this._sort.by === by;
    const up = active && this._sort.up;
    return el("th", { class: "num", "aria-sort": active ? (up ? "ascending" : "descending") : "none" },
      el("button", { class: "sort", "data-sort": by, title: `Sort by ${by}, ${active && !up ? "lowest" : "highest"} first`, onclick: () => this._sortBy(by) },
        by, el("span", { "aria-hidden": "true" }, active ? (up ? "↑" : "↓") : "")));
  }

  /** Everything the event loop did, including what is below the delay level. */
  _verbose(report, live) {
    const { count, listed, sources, groups, events } = report.short;
    const table = (heads, rows) => el("div", { class: "scroll", tabindex: "0" }, el("table", {},
      el("thead", {}, el("tr", {}, heads.map((head) => Array.isArray(head) ? el("th", { class: head[1] ? "num" : "" }, head[0]) : head))),
      el("tbody", {}, rows)));
    const rows = allEvents(report);
    return el("div", { class: "card" },
      el("h2", {}, "Verbose: all events"),
      el("p", { class: "quiet" }, `${plural(count, "event")} stayed below the delay level of ${report.threshold_ms} ms. They are skipped in the ranking above.`),
      el("p", { class: "quiet" }, `${report.causes.length ? "" : `${IMPACT} `}For events below the level, the line is where the function starts. Events shows how many there were and, in brackets, the average per second of watched time.`),
      el("h3", {}, "Below the delay level, by source"),
      sources > groups.length ? el("p", { class: "quiet" }, `Shown are ${groups.length} of ${sources.toLocaleString()} sources: those with the most events, the longest events or the most time in total.`) : null,
      table([["Integration"], ["Where"], ...Object.keys(SORTS).map((by) => this._sortHead(by))], sorted(groups, this._sort).map((item) => el("tr", {},
        el("td", {}, item.name), el("td", { class: "where" }, where(item)), el("td", { class: "num" }, eventCount(item.count, report)),
        el("td", { class: "num" }, short(item.longest_ms)), el("td", { class: "num" }, short(item.total_ms)), el("td", { class: "num" }, impact(item.total_ms, report))))),
      el("h3", {}, "Event list, newest first"),
      el("p", { class: "quiet" }, `Events shorter than 1 ms are counted above, but not listed one by one.${listed > events.length ? ` Shown are the latest ${events.length} of ${listed.toLocaleString()} below the level${live ? ". The report keeps up to 500" : ""}.` : ""}`),
      table([["Time"], ["Duration", 1], ["Level"], ["Integration"], ["Where"]], rows.map((item) => el("tr", {},
        el("td", {}, clock(item.at)), el("td", { class: "num" }, short(item.ms)), el("td", {}, item.level),
        el("td", {}, item.name || item.domain), el("td", { class: "where" }, where(item))))));
  }

  _place(spot) {
    return el("div", { class: "place" }, el("div", {}, place(spot)),
      spot.code ? el("code", {}, spot.code) : null,
      spot.library ? el("div", { class: "quiet" }, `Slow part, in a library: ${spot.library}`) : null);
  }

  _tracker(cause) {
    if (!/^https?:\/\//.test(cause.issue_tracker || "")) return null;
    return el("p", {}, el("a", { href: cause.issue_tracker, target: "_blank", rel: "noreferrer noopener" }, "Open its issue tracker"));
  }

  _ranking(report, live) {
    const shown = this._all ? report.causes : report.causes.slice(0, report.top);
    const hidden = report.causes.length - report.top;
    const levels = report.severity;
    const extra = (item, name, hint) => item && el("div", { class: "history" },
      el("div", {}, el("div", {}, name), el("div", { class: "quiet" }, hint),
        item.spots[0] ? el("div", { class: "quiet" }, `Seen most: ${place(item.spots[0])}`) : null),
      el("div", { class: "num" }, `${plural(item.freezes, "freeze")}, ${duration(item.total_ms)}`));
    return el("div", { class: "card" },
      el("h2", {}, `Top ${report.top} by impact on the event loop`),
      el("p", { class: "quiet" }, `${plural(report.freezes, "freeze")} in ${watched(report.watched_s)}: ${levels.critical} critical, ${levels.medium} medium, ${levels.low} low. Longest ${duration(report.longest_ms)}.`),
      report.causes.length ? el("p", { class: "quiet" }, IMPACT) : null,
      report.causes.length ? el("div", { class: "head quiet" }, el("span"), el("span", {}, "Integration"), el("span", {}, "Type"),
        el("span", { class: "num" }, "Freezes"), el("span", { class: "num" }, "Longest"), el("span", { class: "num" }, "Total"), el("span", { class: "num" }, "Impact"), el("span", {}, "Severity"), el("span")) : null,
      el("div", { class: "list" }, shown.map((cause, index) => this._cause(cause, index, report))),
      hidden > 0 ? el("button", { onclick: () => { this._all = !this._all; this._drawResult(); } }, this._all ? `Show top ${report.top}` : `Show all ${report.causes.length}`) : null,
      extra(report.unattributed, "Unattributed", report.mode === "deep" ? "No integration was seen at that moment." : "Try deep mode to name the cause."),
      extra(report.system, "Whole computer paused or busy", "Home Assistant got no time to run. No integration is to blame."),
      report.notes.map((note) => el("p", { class: "quiet" }, note)));
  }

  _cause(cause, index, report) {
    const details = el("details", { class: "cause", open: this._open.has(cause.domain),
      ontoggle: (event) => event.target.open ? this._open.add(cause.domain) : this._open.delete(cause.domain) },
      el("summary", {},
        el("span", { class: "quiet" }, String(index + 1)),
        el("span", {}, el("span", { class: "name" }, cause.name), cause.likely ? el("span", { class: "quiet" }, " (likely)") : null,
          el("div", { class: "quiet narrow" }, `${typeOf(cause)}, ${plural(cause.freezes, "freeze")}, longest ${duration(cause.longest_ms)}, impact ${impact(cause.total_ms, report)}`)),
        el("span", { class: "wide" }, typeOf(cause)),
        el("span", { class: "num wide" }, String(cause.freezes)),
        el("span", { class: "num wide" }, duration(cause.longest_ms)),
        el("span", { class: "num wide" }, duration(cause.total_ms)),
        el("span", { class: "num wide" }, impact(cause.total_ms, report)),
        el("span", {}, el("span", { class: `dot ${cause.severity}` }), LEVELS[cause.severity],
          el("div", { class: "narrow num" }, duration(cause.total_ms))),
        el("span", { class: "arrow quiet", "aria-hidden": "true" }, "›")),
      el("div", { class: "body" },
        cause.spots.map((spot) => [this._place(spot), el("p", { class: "quiet" }, `${spot.explanation} ${plural(spot.freezes, "freeze")}, ${duration(spot.total_ms)} in total.`)]),
        el("p", {}, cause.suggestion), this._tracker(cause)));
    return details;
  }

  async _copy(button, text) {
    let done = false;
    try {
      await navigator.clipboard.writeText(text);
      done = true;
    } catch (_err) {
      // Browsers only offer the clipboard over HTTPS, so use the old way.
      const area = el("textarea", { style: "position:fixed;opacity:0" });
      area.value = text;
      this.shadowRoot.append(area);
      area.select();
      done = document.execCommand("copy");
      area.remove();
    }
    button.textContent = done ? "Copied" : "Could not copy";
    setTimeout(() => { button.textContent = "Copy report"; }, 2000);
  }

  _file(text, type, report, ending) {
    const url = URL.createObjectURL(new Blob([text], { type }));
    const stamp = report.started.slice(0, 19).replace("T", "-").replaceAll(":", "");
    const link = el("a", { href: url, download: `event-loop-report-${stamp}.${ending}` });
    this.shadowRoot.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  _drawHistory() {
    const history = this._status?.history || [];
    this._history.hidden = !history.length;
    const idle = this._status?.state === "idle";
    this._history.replaceChildren(el("h2", {}, "Earlier reports"),
      ...history.map((item) => el("div", { class: `history ${this._saved?.id === item.id && idle ? "shown" : ""}` },
        el("div", {}, el("div", {}, new Date(item.started).toLocaleString()),
          el("div", { class: "quiet" }, `${watched(item.watched_s)}, ${plural(item.freezes, "freeze")}${item.top ? `, mostly ${item.top}` : ""}${item.verbose ? ", verbose" : ""}`)),
        el("div", { class: "row" },
          el("button", { disabled: !idle || this._busy || this._saved?.id === item.id, onclick: () => this._do(async () => {
            this._saved = await this._call("report", { report_id: item.id });
            this._all = false;
            this._open.clear();
          }).then(() => this._result.scrollIntoView({ behavior: "smooth", block: "start" })) }, this._saved?.id === item.id && idle ? "Shown" : "Open"),
          el("button", { disabled: this._busy, onclick: () => {
            if (!confirm("Delete this report?")) return;
            this._do(async () => {
              await this._call("delete", { report_id: item.id });
              if (this._saved?.id === item.id) this._saved = null;
            });
          } }, "Delete")))));
  }
}

if (!customElements.get("event-loop-profiler-panel")) {
  customElements.define("event-loop-profiler-panel", EventLoopProfilerPanel);
}
