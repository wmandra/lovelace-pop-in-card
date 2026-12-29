/*
 * Pop-in Card for Home Assistant
 *
 * A section that holds named panels (any card) and slides one in on demand.
 * A panel can pop in on a command from a tile (a browser event, so it only
 * affects the device you tapped on) or on a trigger entity such as a doorbell
 * sensor. Panels that slide out are removed from the page, so a camera stream
 * really stops. An optional default panel is shown when nothing else is.
 *
 * https://github.com/wmandra/lovelace-pop-in-card
 */

const PI_VERSION = "0.1.0";

const PI_DEFAULTS = {
  slide: 350,
  from: "right",
  close_button: true,
  fill: true,
  command_timeout: 0,
};

const PI_FROM = ["right", "left", "top", "bottom"];

/* ---------- helpers ---------- */

function piIsObject(v) {
  return v !== null && typeof v === "object" && !Array.isArray(v);
}

function piList(v) {
  return (Array.isArray(v) ? v : [v]).map(String);
}

const PI_EVENT_TIMEOUT = 30;

/* `conditions`: a list of { condition: screen, min_width / max_width / media_query, options: {...} } whose
   options replace the card's own while the screen condition holds. */
const PI_PANEL_OVERRIDABLE = ["from", "style"];
const PI_OVERRIDABLE = ["from", "slide", "close_button", "fill", "panel_style", "command_timeout"];

function piCssLength(v) {
  if (typeof v === "number" && isFinite(v)) return `${v}px`;
  if (typeof v === "string" && /^\s*\d+(\.\d+)?\s*(px|em|rem)?\s*$/.test(v)) return /[a-z]/i.test(v) ? v.trim() : `${v.trim()}px`;
  return null;
}

function piParseConditions(config, allowed = PI_OVERRIDABLE) {
  const raw = config.conditions;
  if (raw === undefined || raw === null) return [];
  if (!Array.isArray(raw)) throw new Error("'conditions' must be a list");
  return raw.map((entry, index) => {
    const where = `Condition ${index + 1}`;
    if (!piIsObject(entry) || entry.condition !== "screen") throw new Error(`${where} needs 'condition: screen'`);
    const parts = [];
    for (const key of ["min_width", "max_width"]) {
      if (entry[key] === undefined || entry[key] === null) continue;
      const len = piCssLength(entry[key]);
      if (len === null) throw new Error(`${where}: '${key}' must be a number of pixels or a CSS length`);
      parts.push(`(${key.replace("_", "-")}: ${len})`);
    }
    if (entry.media_query) parts.push(String(entry.media_query));
    if (!parts.length) throw new Error(`${where} needs 'min_width', 'max_width' or 'media_query'`);
    const options = entry.options;
    if (!piIsObject(options) || !Object.keys(options).length) throw new Error(`${where} needs 'options'`);
    for (const key of Object.keys(options)) {
      if (!allowed.includes(key)) {
        throw new Error(`${where}: '${key}' cannot be set by a condition (options: ${allowed.join(", ")})`);
      }
    }
    return { query: parts.join(" and "), options };
  });
}

function piCheckFrom(value, where) {
  if (value !== null && !PI_FROM.includes(value)) throw new Error(`${where}: 'from' must be one of ${PI_FROM.join(", ")}`);
}

/* The configuration with the options of every condition that holds applied in order (null: the default). */
function piEffective(config, conditions, matches) {
  const out = { ...config };
  conditions.forEach((c, i) => {
    if (!matches[i]) return;
    for (const [key, value] of Object.entries(c.options)) {
      if (value === null) delete out[key];
      else out[key] = value;
    }
  });
  return out;
}

function piNormalize(config) {
  if (!piIsObject(config)) throw new Error("Invalid configuration");
  const out = { ...config };
  if (!Array.isArray(out.panels) || out.panels.length === 0) {
    throw new Error("'panels' must be a list with at least one panel");
  }
  const names = new Set();
  out.panels = out.panels.map((p, i) => {
    if (!piIsObject(p)) throw new Error(`Panel ${i + 1} must be a mapping`);
    if (typeof p.name !== "string" || !p.name) throw new Error(`Panel ${i + 1} needs a 'name'`);
    if (names.has(p.name)) throw new Error(`Panel name '${p.name}' is used twice`);
    names.add(p.name);
    if (!piIsObject(p.card) || typeof p.card.type !== "string") {
      throw new Error(`Panel '${p.name}' needs a 'card' with a 'type'`);
    }
    const panel = { ...p };
    let fires = false;
    if (p.trigger !== undefined) {
      const hasEntity = piIsObject(p.trigger) && typeof p.trigger.entity === "string" && p.trigger.entity;
      const hasEvent = piIsObject(p.trigger) && typeof p.trigger.event === "string" && p.trigger.event;
      if (!hasEntity && !hasEvent) throw new Error(`Panel '${p.name}': 'trigger' needs an 'entity' or an 'event'`);
      if (hasEntity && hasEvent) throw new Error(`Panel '${p.name}': 'trigger' takes an 'entity' or an 'event', not both`);
      const t = { ...p.trigger };
      if (hasEvent) {
        if (t.data !== undefined && !piIsObject(t.data)) throw new Error(`Panel '${p.name}': 'trigger.data' must be a mapping`);
        fires = true;
      } else {
        if (t.state !== undefined) t.state = piList(t.state);
        if (t.not_state !== undefined) t.not_state = piList(t.not_state);
        if (t.state === undefined && t.not_state === undefined) {
          /* An event entity changes state on every event: any real state counts. */
          if (t.entity.startsWith("event.")) {
            t.not_state = [];
            fires = true;
          } else t.state = ["on"];
        }
      }
      panel.trigger = t;
    }
    /* A panel can slide in from its own side, and from another one while a screen condition holds. */
    if (p.from !== undefined && !PI_FROM.includes(p.from)) throw new Error(`Panel '${p.name}': 'from' must be one of ${PI_FROM.join(", ")}`);
    try {
      piParseConditions(p, PI_PANEL_OVERRIDABLE).forEach((c) => {
        if ("from" in c.options) piCheckFrom(c.options.from, `Panel '${p.name}'`);
        if ("style" in c.options) piCheckCss(c.options.style, "'style'");
      });
    } catch (e) {
      throw new Error(`Panel '${p.name}': ${e.message}`);
    }
    panel.priority = Number(p.priority) || 0;
    panel.hold = Math.max(0, Number(p.hold) || 0);
    /* An event, or an event entity, has no "off", so it always needs a timeout (default 30 seconds). */
    panel.timeout = Math.max(0, Number(p.timeout) || (fires ? PI_EVENT_TIMEOUT : 0));
    /* How long a panel opened by a command (a tap on a tile) stays. Without it, the card's command_timeout applies. */
    panel.commandTimeout =
      p.command_timeout === undefined || p.command_timeout === null || p.command_timeout === ""
        ? undefined
        : Math.max(0, Number(p.command_timeout) || 0);
    panel.preload = p.preload === true;
    return panel;
  });
  if (out.default === "" || out.default === null) delete out.default;
  if (out.default !== undefined && !names.has(out.default)) {
    throw new Error(`'default' names a panel that does not exist: ${out.default}`);
  }
  if (out.from === undefined) out.from = PI_DEFAULTS.from;
  if (!PI_FROM.includes(out.from)) throw new Error(`'from' must be one of ${PI_FROM.join(", ")}`);
  const slide = out.slide === undefined || out.slide === null || out.slide === "" ? PI_DEFAULTS.slide : Number(out.slide);
  if (!Number.isFinite(slide) || slide < 0) throw new Error("'slide' must be a number of milliseconds");
  out.slide = slide;
  out.close_button = out.close_button === undefined ? PI_DEFAULTS.close_button : !!out.close_button;
  out.fill = out.fill === undefined ? PI_DEFAULTS.fill : !!out.fill;
  /* How long a panel that a tap opened stays; 0 keeps it until it is closed. A panel can set its own. */
  const commandTimeout =
    out.command_timeout === undefined || out.command_timeout === null || out.command_timeout === ""
      ? PI_DEFAULTS.command_timeout
      : Number(out.command_timeout);
  if (!Number.isFinite(commandTimeout) || commandTimeout < 0) throw new Error("'command_timeout' must be a number of seconds");
  out.command_timeout = commandTimeout;
  piCheckCss(out.panel_style, "'panel_style'");
  for (const p of out.panels) piCheckCss(p.style, `Panel '${p.name}': 'style'`);
  return out;
}

function piCheckCss(value, where) {
  if (value === undefined || value === null) return;
  if (typeof value !== "string") throw new Error(`${where} must be CSS properties as text`);
  if (/[{}]/.test(value)) {
    throw new Error(`${where} is only the CSS properties (background: ...;), with no selector and no braces`);
  }
}

/* The CSS a panel gets: its own 'style' if it has one (empty or 'none' means no style), else the card's 'panel_style'. */
function piPanelCss(config, panel, matches = (q) => window.matchMedia(q).matches) {
  const own = panel.style;
  const css = own === undefined || own === null ? config.panel_style : own;
  const clean = (v) => {
    const t = typeof v === "string" ? v.trim() : "";
    return t.toLowerCase() === "none" ? "" : t;
  };
  let text = clean(css);
  /* A condition that holds adds its `style` after the panel's, so what it sets wins; `none` or an empty
     style takes everything away while it holds, and null goes back to the panel's own. */
  for (const c of piParseConditions(panel, PI_PANEL_OVERRIDABLE)) {
    if (!("style" in c.options) || !matches(c.query)) continue;
    const v = c.options.style;
    if (v === null) text = clean(css);
    else if (clean(v) === "") text = "";
    else text = text ? `${text.replace(/;?\s*$/, ";")}\n${clean(v)}` : clean(v);
  }
  if (text === "") return "";
  // The style is only properties; they are put on the card.
  return `ha-card {\n${text}\n}`;
}

/* ---------- panel style ---------- */

const PI_STYLE_ATTR = "data-pop-in-panel-style";
const PI_STYLE_SKIP = new Set(["gap-card", "style", "script", "svg", "canvas"]);
const PI_SCAN_LIMIT = 6000;
const PI_RESCAN_MS = [300, 1500];

function piHasBackground(el) {
  const cs = getComputedStyle(el);
  if (cs.backgroundImage && cs.backgroundImage !== "none") return true;
  const c = (cs.backgroundColor || "").trim().toLowerCase();
  if (c === "" || c === "transparent") return false;
  const slash = c.match(/\/\s*([\d.]+)(%?)/);
  if (slash) return parseFloat(slash[1]) / (slash[2] ? 100 : 1) > 0;
  const comma = c.match(/^rgba?\(([^)]*)\)$/);
  if (comma) {
    const parts = comma[1].split(",");
    if (parts.length === 4) return parseFloat(parts[3]) > 0;
  }
  return true;
}

/* Puts the panel style on the outermost ha-card that paints a background, down each branch of a panel's card
   tree (stacks have none of their own, a gap card is skipped, and nothing goes inside a styled card). The
   CSS sits in a cascade layer in the shadow root that holds the ha-card, so card_mod styles win where they
   conflict and both apply where they do not. */
class PiPanelStyler {
  constructor(card, css) {
    this._card = card;
    this._css = css;
    this._layer = typeof CSSLayerBlockRule !== "undefined";
    this._observers = new Map();
    this._styled = new Set();
    this._strong = new Set();
    this._timers = [];
    this._frame = 0;
    this._dead = false;
    this._mutated = (records) => {
      const ours = (n) => n.nodeType === 1 && n.hasAttribute && n.hasAttribute(PI_STYLE_ATTR);
      const real = records.some((r) => [...r.addedNodes, ...r.removedNodes].some((n) => !ours(n)) || r.type !== "childList");
      if (real) this._schedule(true);
    };
    this._schedule(true);
  }

  /* The style changed (a screen condition started or stopped holding): put the new one on every styled card. */
  setCss(css) {
    if (this._dead || css === this._css) return;
    this._css = css;
    for (const root of this._styled) this._inject(root);
    this._schedule(false);
  }

  dispose() {
    this._dead = true;
    if (this._frame) cancelAnimationFrame(this._frame);
    for (const t of this._timers) clearTimeout(t);
    this._timers = [];
    for (const o of this._observers.values()) o.disconnect();
    this._observers.clear();
    for (const root of this._styled) {
      const el = root.querySelector && root.querySelector(`style[${PI_STYLE_ATTR}]`);
      if (el) el.remove();
    }
    this._styled.clear();
  }

  _schedule(withTimers) {
    if (this._dead) return;
    if (!this._frame) {
      this._frame = requestAnimationFrame(() => {
        this._frame = 0;
        this.scan();
      });
    }
    if (withTimers) {
      for (const t of this._timers) clearTimeout(t);
      this._timers = PI_RESCAN_MS.map((ms) => setTimeout(() => this.scan(), ms));
    }
  }

  scan() {
    if (this._dead) return;
    this._count = 0;
    this._found = 0;
    this._force = false;
    this._visit(this._card);
    // No card had a visible background (a graph card that paints nothing): style the
    // outermost real card instead.
    if (!this._found) {
      this._count = 0;
      this._force = true;
      this._visit(this._card);
      this._force = false;
    }
    // A card that rebuilt its shadow root has lost the style: put it back.
    for (const root of this._styled) {
      if (root.isConnected !== false && !root.querySelector(`style[${PI_STYLE_ATTR}]`)) this._inject(root);
    }
  }

  _observe(root) {
    if (this._observers.has(root)) return;
    const o = new MutationObserver(this._mutated);
    o.observe(root, { childList: true, subtree: true });
    this._observers.set(root, o);
  }

  _inject(root) {
    let el = root.querySelector(`style[${PI_STYLE_ATTR}]`);
    if (!el) {
      el = document.createElement("style");
      el.setAttribute(PI_STYLE_ATTR, "");
      root.insertBefore(el, root.firstChild);
    }
    // A card whose own stylesheet sets what we set wins over a layered rule; for such a card
    // (checked in _visit) the style goes in unlayered with a selector that is a bit stronger.
    const strong = this._strong.has(root);
    const text = strong
      ? this._css.replace(/^ha-card\b/, `ha-card[${PI_STYLE_ATTR}]`)
      : this._layer
        ? `@layer pop-in-panel {\n${this._css}\n}`
        : this._css;
    if (el.textContent !== text) el.textContent = text;
    this._styled.add(root);
  }

  _visitChildren(parent) {
    for (const child of parent.children) this._visit(child);
  }

  _visit(el) {
    if (this._dead || ++this._count > PI_SCAN_LIMIT) return;
    if (el.nodeType !== 1 || PI_STYLE_SKIP.has(el.localName)) return;
    if (el.localName === "ha-card") {
      const root = el.getRootNode();
      if (el.hasAttribute(PI_STYLE_ATTR) || this._force || piHasBackground(el)) {
        if (root instanceof ShadowRoot) {
          this._found++;
          el.setAttribute(PI_STYLE_ATTR, "");
          this._inject(root);
          // The card's own rules beat ours: say so and go stronger.
          if (this._force && /background/.test(this._css) && !this._strong.has(root) && !piHasBackground(el)) {
            this._strong.add(root);
            this._inject(root);
          }
        }
        return;
      }
      this._visitChildren(el);
      return;
    }
    if (el.shadowRoot) {
      this._observe(el.shadowRoot);
      this._visitChildren(el.shadowRoot);
    }
    this._visitChildren(el);
  }
}

/* ---------- the card ---------- */

class PopInCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = null;
    this._hass = null;
    this._recs = new Map();
    this._shown = null;
    this._manual = null;
    this._manualTimer = null;
    this._baseTimer = null;
    this._dismissed = new Set();
    this._held = new Map();
    this._active = new Map();
    this._since = new Map();
    this._eventUnsubs = null;
    this._timers = new Set();
    this._z = 1;
    this._onEvent = (ev) => this._command(ev.detail || {});
    this._onVisible = () => {
      if (document.visibilityState === "hidden" || !this._config) return;
      /* Back from a sleeping screen: drop what ran out meanwhile, and show only what is still current. */
      this._updateTriggers();
      this._evaluate();
    };
    this._onPreview = () => {
      if (this._config && this._previewing()) this._evaluate();
    };
    this._onCustom = (ev) => {
      const d = ev.detail;
      if (d && piIsObject(d.pop_in)) this._command(d.pop_in);
    };
  }

  static getStubConfig() {
    return { panels: [{ name: "example", card: { type: "markdown", content: "Hello" } }], default: "example" };
  }

  static getConfigElement() {
    return document.createElement("pop-in-card-editor");
  }

  setConfig(config) {
    piNormalize(config);
    this._raw = config;
    this._conditions = piParseConditions(config);
    this._unwatchMedia();
    this._mqls = this._conditions.map((c) => window.matchMedia(c.query));
    const queries = new Set();
    for (const p of config.panels || []) for (const c of piParseConditions(p, PI_PANEL_OVERRIDABLE)) queries.add(c.query);
    this._panelMqls = [...queries].map((q) => window.matchMedia(q));
    /* each condition's options must be valid by themselves, so a mistake shows now and not on a phone */
    this._conditions.forEach((c) => piNormalize(piEffective(config, [c], [true])));
    this._config = piNormalize(this._effectiveRaw());
    if (this.isConnected) this._watchMedia();
    this._reset();
    this._build();
    this._updateTriggers();
    this._evaluate();
    this._schedulePreload();
  }

  _effectiveRaw() {
    return piEffective(this._raw, this._conditions, (this._mqls || []).map((m) => m.matches));
  }

  _watchMedia() {
    if (!this._onMedia) this._onMedia = () => this._mediaChanged();
    (this._mqls || []).forEach((m) => m.addEventListener("change", this._onMedia));
    /* a panel's own conditions can change its style while a panel is on screen */
    if (!this._onPanelMedia) this._onPanelMedia = () => this._restylePanels();
    (this._panelMqls || []).forEach((m) => m.addEventListener("change", this._onPanelMedia));
  }

  _unwatchMedia() {
    (this._mqls || []).forEach((m) => this._onMedia && m.removeEventListener("change", this._onMedia));
    (this._panelMqls || []).forEach((m) => this._onPanelMedia && m.removeEventListener("change", this._onPanelMedia));
  }

  /* The style of every panel that is built, for the conditions that hold now. */
  _restylePanels() {
    for (const [name, rec] of this._recs || []) {
      const panel = this._panel(name);
      if (!panel || !rec.card) continue;
      const css = piPanelCss(this._config, panel);
      if (rec.styler && !css) {
        rec.styler.dispose();
        rec.styler = null;
      } else if (rec.styler) rec.styler.setCss(css);
      else if (css && !(rec.card instanceof HTMLDivElement && rec.card.className === "error")) rec.styler = new PiPanelStyler(rec.card, css);
    }
  }

  /* A condition started or stopped holding: rebuild only if the settings are now different. */
  _mediaChanged() {
    if (!this._raw) return;
    const next = piNormalize(this._effectiveRaw());
    const same = (c) => JSON.stringify({ ...c, panels: 0 });
    if (same(next) === same(this._config)) return;
    this._config = next;
    this._reset();
    this._build();
    this._updateTriggers();
    this._evaluate();
    this._schedulePreload();
  }

  getCardSize() {
    return 6;
  }

  getGridOptions() {
    return { columns: "full", rows: 6, min_rows: 2 };
  }

  connectedCallback() {
    window.addEventListener("pop-in-card-command", this._onEvent);
    window.addEventListener("ll-custom", this._onCustom);
    window.addEventListener("pop-in-card-preview", this._onPreview);
    document.addEventListener("visibilitychange", this._onVisible);
    this._watchMedia();
    if (this._raw) this._mediaChanged();
    if (this._config) {
      this._subscribeEvents();
      this._updateTriggers();
      this._evaluate();
      this._schedulePreload();
    }
  }

  disconnectedCallback() {
    window.removeEventListener("pop-in-card-command", this._onEvent);
    window.removeEventListener("ll-custom", this._onCustom);
    window.removeEventListener("pop-in-card-preview", this._onPreview);
    document.removeEventListener("visibilitychange", this._onVisible);
    this._unwatchMedia();
    this._dropEvents();
    this._clearTimers();
    for (const [name, rec] of [...this._recs]) {
      if (!rec.leaving) continue;
      rec.dead = true;
      if (rec.styler) rec.styler.dispose();
      rec.wrap.remove();
      this._recs.delete(name);
    }
  }

  set hass(hass) {
    this._hass = hass;
    for (const rec of this._recs.values()) if (rec.card) rec.card.hass = hass;
    if (!this._config) return;
    this._subscribeEvents();
    this._updateTriggers();
    this._evaluate();
  }

  /* ----- public helpers ----- */

  show(name) {
    this._command({ show: name });
  }

  hide(name) {
    this._command({ hide: name === undefined ? true : name });
  }

  /* ----- structure ----- */

  _build() {
    const c = this._config;
    this.shadowRoot.innerHTML = `
      <style>
        :host { display: block; height: 100%; position: relative; overflow: hidden; }
        .stage { display: grid; grid-template: 1fr / 1fr; height: 100%; min-width: 0; }
        .panel {
          grid-area: 1 / 1;
          min-width: 0;
          min-height: 0;
          overflow: auto;
          transition: transform var(--pop-in-card-slide, 350ms) ease;
        }
        .panel > * { display: block; }
        .fill .panel > * { height: 100%; box-sizing: border-box; }
        .panel.pre { visibility: hidden; pointer-events: none; }
        .panel.from-right.off { transform: translateX(100%); }
        .panel.from-left.off { transform: translateX(-100%); }
        .panel.from-top.off { transform: translateY(-100%); }
        .panel.from-bottom.off { transform: translateY(100%); }
        .close {
          position: absolute;
          top: var(--pop-in-card-close-offset, 8px);
          right: var(--pop-in-card-close-offset, 8px);
          z-index: 1000000;
          width: var(--pop-in-card-close-size, 32px);
          height: var(--pop-in-card-close-size, 32px);
          padding: 0;
          border: 1px solid var(--pop-in-card-close-border, rgba(255, 255, 255, 0.3));
          border-radius: 50%;
          background: var(--pop-in-card-close-background, rgba(20, 22, 26, 0.45));
          -webkit-backdrop-filter: blur(10px);
          backdrop-filter: blur(10px);
          color: var(--pop-in-card-close-color, #fff);
          cursor: pointer;
          display: flex;
          align-items: center;
          justify-content: center;
          -webkit-tap-highlight-color: transparent;
        }
        .close[hidden] { display: none; }
        .error { padding: 16px; color: var(--error-color, #db4437); }
      </style>
      <div class="stage from-${c.from}${c.fill ? " fill" : ""}"></div>
      <button class="close" type="button" aria-label="Close" hidden><ha-icon icon="mdi:close"></ha-icon></button>`;
    this.style.setProperty("--pop-in-card-slide", `${c.slide}ms`);
    this._stage = this.shadowRoot.querySelector(".stage");
    this._closeEl = this.shadowRoot.querySelector(".close");
    this._closeEl.addEventListener("click", () => this._dismiss(this._shown));
  }

  _reset() {
    this._clearTimers();
    for (const rec of this._recs.values()) {
      rec.dead = true;
      if (rec.styler) rec.styler.dispose();
    }
    this._recs.clear();
    this._shown = null;
    this._manual = null;
    this._dismissed.clear();
    this._held.clear();
    this._active.clear();
    this._since.clear();
    this._dropEvents();
  }

  _clearTimers() {
    for (const t of this._timers) clearTimeout(t);
    this._timers.clear();
    this._manualTimer = null;
    for (const rec of this._recs.values()) if (rec.timer) clearTimeout(rec.timer);
  }

  _later(ms, fn) {
    const t = setTimeout(() => {
      this._timers.delete(t);
      fn();
    }, ms);
    this._timers.add(t);
    return t;
  }

  _panel(name) {
    return this._config.panels.find((p) => p.name === name);
  }

  /* ----- what should be showing ----- */

  _matches(trigger) {
    const st = this._hass && this._hass.states && this._hass.states[trigger.entity];
    if (!st) return false;
    if (trigger.state !== undefined) return trigger.state.includes(String(st.state));
    if (st.state === "unavailable" || st.state === "unknown") return false;
    return !trigger.not_state.includes(String(st.state));
  }

  /* When the trigger entity last changed (the server's clock), or null. */
  _changedAt(entity) {
    const st = this._hass && this._hass.states && this._hass.states[entity];
    const t = st && st.last_changed ? Date.parse(st.last_changed) : NaN;
    return Number.isFinite(t) ? t : null;
  }

  /* A trigger panel with a timeout shows for that long from when its trigger began, not from when this
     card noticed. So a trigger that began while the screen slept is already over when the screen wakes. */
  _expired(p, now) {
    if (!(p.timeout > 0)) return false;
    const since = this._since.get(p.name);
    return since !== undefined && now >= since + p.timeout * 1000;
  }

  _updateTriggers() {
    if (!this._hass) return;
    const now = Date.now();
    for (const p of this._config.panels) {
      if (!p.trigger || p.trigger.event) continue;
      const m = this._matches(p.trigger);
      const was = this._active.get(p.name) || false;
      const changed = this._changedAt(p.trigger.entity);
      if (m && was) {
        /* Still matching, but the entity changed again (an event entity, or one state to another in the list): a new start. */
        if (changed !== null && changed !== this._since.get(p.name)) this._begin(p, changed, now, true);
        continue;
      }
      if (m === was) continue;
      this._active.set(p.name, m);
      if (m) {
        this._begin(p, changed === null ? now : changed, now, false);
      } else {
        const wasDismissed = this._dismissed.delete(p.name);
        const ran = this._expired(p, now);
        this._since.delete(p.name);
        if (!wasDismissed && !ran && p.hold > 0) {
          /* Hold counts from when the trigger cleared, so one that cleared while the screen slept is over. */
          const until = (changed === null ? now : changed) + p.hold * 1000;
          if (until > now) {
            this._held.set(p.name, until);
            this._later(until - now + 20, () => this._evaluate());
          }
        }
      }
    }
  }

  _begin(p, since, now, again) {
    this._since.set(p.name, since);
    this._held.delete(p.name);
    if (again) this._dismissed.delete(p.name);
    if (p.timeout > 0) {
      const left = since + p.timeout * 1000 - now;
      if (left > 0) this._later(left + 20, () => this._evaluate());
    }
  }

  /* ----- events ----- */

  _dropEvents() {
    for (const u of this._eventUnsubs || []) Promise.resolve(u).then((f) => typeof f === "function" && f()).catch(() => {});
    this._eventUnsubs = null;
  }

  _subscribeEvents() {
    const conn = this._hass && this._hass.connection;
    if (!this._config || this._eventUnsubs || !conn || !conn.subscribeEvents || !this.isConnected) return;
    const types = [...new Set(this._config.panels.filter((p) => p.trigger && p.trigger.event).map((p) => p.trigger.event))];
    if (!types.length) return;
    this._eventUnsubs = types.map((type) => conn.subscribeEvents((ev) => this._onHaEvent(type, ev), type));
  }

  _onHaEvent(type, ev) {
    if (!this._config) return;
    const data = (ev && ev.data) || {};
    const now = Date.now();
    for (const p of this._config.panels) {
      const t = p.trigger;
      if (!t || t.event !== type) continue;
      if (t.data && !Object.entries(t.data).every(([k, v]) => JSON.stringify(data[k]) === JSON.stringify(v))) continue;
      this._active.set(p.name, true);
      this._begin(p, now, now, true);
    }
    this._evaluate();
  }

  _desired() {
    if (this._previewing()) return this._previewPanel();
    const now = Date.now();
    let best = null;
    const consider = (name, manual) => {
      const pr = this._panel(name).priority;
      if (!best || pr > best.priority || (pr === best.priority && manual && !best.manual)) {
        best = { name, priority: pr, manual };
      }
    };
    if (this._manual) consider(this._manual, true);
    for (const p of this._config.panels) {
      if (!p.trigger || this._dismissed.has(p.name)) continue;
      const live = this._active.get(p.name) && !this._expired(p, now);
      if (live || (this._held.get(p.name) || 0) > now) consider(p.name, false);
    }
    return best ? best.name : this._config.default || null;
  }

  // True when this card is the live preview in the card editor dialog. Only
  // then does it follow the editor's selected tab; on a dashboard it never does.
  _previewing() {
    if (this.preview === true || this.hasAttribute("preview")) return true;
    for (let n = this; n; n = n.parentNode || n.host) {
      const t = n.localName;
      if (t === "hui-dialog-edit-card" || t === "hui-card-preview" || (t === "hui-card" && n.preview === true)) return true;
    }
    return false;
  }

  _previewPanel() {
    const names = this._config.panels.map((p) => p.name);
    return names.includes(window.__piPreviewPanel) ? window.__piPreviewPanel : names[0] || null;
  }

  _evaluate() {
    if (!this._config || !this._stage) return;
    const next = this._desired();
    if (next === this._shown && (next === null || this._recs.has(next))) return;
    this._transition(next);
  }

  /* ----- commands ----- */

  _command(c) {
    if (!this._config || !piIsObject(c)) return;
    if (c.id !== undefined && c.id !== this._config.id) return;
    if (typeof c.show === "string") this._setManual(c.show);
    else if (typeof c.toggle === "string") {
      if (this._shown === c.toggle) this._dismiss(c.toggle);
      else this._setManual(c.toggle);
    } else if (c.hide === true) {
      this._dismiss(this._shown);
    } else if (typeof c.hide === "string") {
      if (this._shown === c.hide) this._dismiss(c.hide);
      else if (this._manual === c.hide) this._dismiss(c.hide);
    }
  }

  _setManual(name) {
    const p = this._panel(name);
    if (!p) {
      console.warn(`pop-in-card: no panel named '${name}'`);
      return;
    }
    this._manual = name;
    this._dismissed.delete(name);
    this._held.delete(name);
    if (this._manualTimer) clearTimeout(this._manualTimer);
    this._manualTimer = null;
    const closeAfter = p.commandTimeout !== undefined ? p.commandTimeout : this._config.command_timeout;
    if (closeAfter > 0) {
      this._manualTimer = this._later(closeAfter * 1000, () => {
        if (this._manual === name) {
          this._manual = null;
          this._evaluate();
        }
      });
    }
    this._evaluate();
  }

  _dismiss(name) {
    if (!name || name === this._config.default) return;
    if (this._manual === name) {
      this._manual = null;
      if (this._manualTimer) clearTimeout(this._manualTimer);
      this._manualTimer = null;
    }
    if (this._active.get(name)) this._dismissed.add(name);
    this._held.delete(name);
    this._evaluate();
  }

  /* ----- showing and hiding ----- */

  _index(name) {
    return this._config.panels.findIndex((p) => p.name === name);
  }

  _transition(next) {
    const prev = this._shown;
    const def = this._config.default || null;
    this._shown = next;
    // Going to a panel further down the list slides it in over the current one.
    // Going back up the list slides the current one out again, with the
    // earlier panel already waiting underneath. The default panel is the base.
    const back = !!(prev && next && prev !== def && next !== def && this._index(next) < this._index(prev));
    if (next) {
      if (back) {
        this._mount(next, false);
        const prevRec = this._recs.get(prev);
        if (prevRec) prevRec.wrap.style.zIndex = String(++this._z);
      } else {
        this._mount(next, next !== def && prev !== next);
      }
    }
    if (prev && prev !== next && prev !== def) {
      this._unmount(prev, next !== null && next !== def && !back);
    }
    this._syncBase();
    this._syncClose();
  }

  _syncBase() {
    const def = this._config.default || null;
    const rec = def && this._recs.get(def);
    if (!rec) return;
    if (this._baseTimer) clearTimeout(this._baseTimer);
    this._baseTimer = null;
    if (this._shown === def || this._shown === null) {
      rec.wrap.style.visibility = "";
      return;
    }
    // The default panel stays mounted underneath, but is hidden once the
    // panel on top has landed so it cannot show through.
    this._baseTimer = this._later(this._config.slide + 30, () => {
      if (this._shown && this._shown !== def) rec.wrap.style.visibility = "hidden";
    });
  }

  _mount(name, animate) {
    const def = this._config.default || null;
    let rec = this._recs.get(name);
    if (rec && rec.pre && !rec.card) {
      // Asked for before its preload finished: start over the normal way.
      rec.dead = true;
      rec.wrap.remove();
      this._recs.delete(name);
      rec = undefined;
    }
    if (rec) {
      if (rec.timer) clearTimeout(rec.timer);
      rec.timer = null;
      rec.leaving = false;
      if (name !== def) rec.wrap.style.zIndex = String(++this._z);
      if (rec.pre) {
        // A preloaded panel is already built and drawn: show it, then let it slide in.
        rec.pre = false;
        rec.wrap.classList.remove("pre");
        void rec.wrap.offsetWidth;
      }
      rec.wrap.classList.remove("off");
      return;
    }
    const panel = this._panel(name);
    const wrap = document.createElement("div");
    wrap.className = `panel from-${this._panelFrom(panel)}`;
    wrap.dataset.panel = name;
    wrap.style.zIndex = name === def ? "0" : String(++this._z);
    rec = { name, wrap, card: null, timer: null, leaving: false, dead: false };
    this._recs.set(name, rec);
    if (animate) wrap.classList.add("off");
    this._stage.appendChild(wrap);
    // A heavy card (a long list, say) can block the page while it first
    // renders, and a slide that runs during that is skipped. So the panel
    // waits off to the side until its card exists and has drawn once, then
    // slides in.
    const land = () => {
      if (!animate || rec.dead || rec.leaving) return;
      rec.landed = true;
      void wrap.offsetWidth;
      wrap.classList.remove("off");
    };
    const frames = (fn) => requestAnimationFrame(() => requestAnimationFrame(fn));
    const fallback = animate ? setTimeout(land, 1500) : null;
    this._makeCard(panel.card).then((card) => {
      if (rec.dead) return;
      if (card) {
        rec.card = card;
        if (this._hass) card.hass = this._hass;
        wrap.appendChild(card);
        const css = piPanelCss(this._config, panel);
        if (css && !(card instanceof HTMLDivElement && card.className === "error")) rec.styler = new PiPanelStyler(card, css);
      }
      if (animate) frames(() => {
        if (fallback) clearTimeout(fallback);
        land();
      });
    });
  }

  /* Panels with preload: true are built shortly after the card loads, hidden and inert, so they are
     ready (and drawn at their real size) when something asks for them. */
  _schedulePreload() {
    if (!this._config || !this._config.panels.some((p) => p.preload)) return;
    if (this._preloadTimer) clearTimeout(this._preloadTimer);
    this._preloadTimer = this._later(300, () => {
      this._preloadTimer = null;
      this._preload();
    });
  }

  _preload() {
    if (!this._config || !this._stage || !this.isConnected || this._previewing()) return;
    const def = this._config.default || null;
    for (const panel of this._config.panels) {
      if (!panel.preload || panel.name === def || this._recs.has(panel.name)) continue;
      this._mountHidden(panel);
    }
  }

  _mountHidden(panel) {
    const name = panel.name;
    const wrap = document.createElement("div");
    wrap.className = `panel from-${this._panelFrom(panel)} off pre`;
    wrap.dataset.panel = name;
    const rec = { name, wrap, card: null, timer: null, leaving: false, dead: false, pre: true };
    this._recs.set(name, rec);
    this._stage.appendChild(wrap);
    this._makeCard(panel.card).then((card) => {
      if (rec.dead) return;
      if (card) {
        rec.card = card;
        if (this._hass) card.hass = this._hass;
        wrap.appendChild(card);
        const css = piPanelCss(this._config, panel);
        if (css && !(card instanceof HTMLDivElement && card.className === "error")) rec.styler = new PiPanelStyler(card, css);
      }
    });
  }

  /* The side a panel slides in from: its own `from` (or the card's), changed by its conditions that hold now. */
  _panelFrom(panel) {
    let from = panel.from || this._config.from;
    for (const c of piParseConditions(panel, PI_PANEL_OVERRIDABLE)) {
      if (!("from" in c.options) || !window.matchMedia(c.query).matches) continue;
      from = c.options.from === null ? this._config.from : c.options.from;
    }
    return from;
  }

  _unmount(name, covered) {
    const rec = this._recs.get(name);
    if (!rec || rec.leaving) return;
    rec.leaving = true;
    if (!covered) rec.wrap.classList.add("off");
    rec.timer = setTimeout(() => {
      if (!rec.leaving) return;
      const panel = this._panel(name);
      if (panel && panel.preload && name !== (this._config.default || null) && rec.card) {
        // A preloaded panel stays built, hidden off to the side, for the next time.
        rec.leaving = false;
        rec.timer = null;
        rec.pre = true;
        rec.wrap.classList.add("off", "pre");
        return;
      }
      rec.dead = true;
      if (rec.styler) rec.styler.dispose();
      rec.wrap.remove();
      if (this._recs.get(name) === rec) this._recs.delete(name);
    }, this._config.slide + 40);
  }

  async _makeCard(config) {
    try {
      const helpers = await window.loadCardHelpers();
      return helpers.createCardElement(config);
    } catch (err) {
      console.error("pop-in-card: could not create a panel card", err);
      const el = document.createElement("div");
      el.className = "error";
      el.textContent = "Could not create the card";
      return el;
    }
  }

  _syncClose() {
    const def = this._config.default || null;
    this._closeEl.hidden = !(this._config.close_button && this._shown && this._shown !== def);
  }
}

if (!customElements.get("pop-in-card")) customElements.define("pop-in-card", PopInCard);

/* ---------- visual editor ---------- */

const PI_LABELS = {
  id: "Id",
  default: "Default panel",
  close_button: "Show close",
  fill: "Fill height",
  from: "Slide in from",
  slide: "Slide time (ms)",
  command_timeout: "Close after a tap (seconds)",
  panel_style: "CSS",
};

const PI_HELPERS = {
  id: "Optional. A command that names this id only reaches this card.",
  default: "The panel shown when nothing else is. Leave it on None to show nothing.",
  close_button: "A round button that closes the panel on top.",
  fill: "Stretch each panel card to the height of the section, so every panel is the same size. The card needs to fill its own height too; see the README.",
  from: "The side a panel slides in from.",
  slide: "How long the slide takes.",
  command_timeout: "Close a panel by itself this many seconds after a tap opened it. 0 keeps it until it is closed. A panel can set its own.",
  panel_style: "CSS added to the outermost card of every panel that has a background, for example one frosted look for all panels. Only the properties, for example background: red; no selector and no braces. Do not use !important, so card_mod on a card still wins. A panel can replace it with its own style.",
};

const PI_PANEL_LABELS = {
  name: "Name",
  from: "Slide in from",
  trigger_entity: "Trigger entity",
  trigger_event: "Trigger event",
  trigger_state: "Show while the state is",
  trigger_not_state: "Show while the state is not",
  style: "CSS",
  priority: "Priority",
  hold: "Hold (seconds)",
  timeout: "Close after (seconds)",
  command_timeout: "Close after a tap (seconds)",
  preload: "Build when the card loads",
};

const PI_PANEL_HELPERS = {
  name: "What a command or the default panel calls this panel. Must be unique.",
  from: "The side this panel slides in from. Screen conditions below can change it.",
  trigger_entity: "Optional. The panel shows itself while this entity matches.",
  trigger_event: "Optional, instead of an entity. The panel shows when this Home Assistant event fires, for the time set in Close after (30 seconds if empty). An event that fires while the screen sleeps is missed.",
  trigger_state: "One state or several, separated by commas. Empty means on.",
  trigger_not_state: "One state or several, separated by commas. Use this instead of a state to match everything else.",
  priority: "The highest priority wins when several panels want to show. A command wins a tie.",
  hold: "Seconds the panel stays after its trigger clears.",
  timeout: "Close the panel after this many seconds. A command counts from when it opened the panel; a trigger from when its entity changed, so one that started while the screen slept is not shown when it wakes; an event from the event. 0 keeps it open.",
  command_timeout: "Optional. Close the panel after this many seconds when a tap opened it. Empty uses the card's setting. 0 keeps it until it is closed.",
  preload: "Build this panel when the card loads and keep it, so it appears at once. Its data stays live while hidden. Not for cameras.",
  style: "Leave empty to use the card's panel style. Write none for no style on this panel, or your own CSS to replace it.",
};

const PI_NONE = "__none__";
const PI_INHERIT = "__inherit__";
const PI_UNSET = "__unset__";
const PI_COND_LABELS = {
  min_width: "Screen at least this wide",
  max_width: "Screen at most this wide",
  media_query: "Or a media query",
  from: "Slide in from",
  close_button: "Show close",
  panel_style: "CSS",
  style: "CSS",
};
const PI_COND_HELPERS = {
  min_width: "Pixels or a CSS length, for example 768.",
  max_width: "Pixels or a CSS length, for example 767.",
  media_query: "For example (orientation: portrait). Combined with the widths.",
  slide: "Leave empty to keep the card's.",
  command_timeout: "Leave empty to keep the card's.",
};
const PI_FROM_OPTIONS = [
  { value: "right", label: "Right" },
  { value: "left", label: "Left" },
  { value: "top", label: "Top" },
  { value: "bottom", label: "Bottom" },
];

function piSplitList(text) {
  const items = String(text === undefined || text === null ? "" : text)
    .split(",")
    .map((s) => s.trim())
    .filter((s) => s !== "");
  return items.length === 0 ? undefined : items.length === 1 ? items[0] : items;
}

class PopInCardEditor extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._hass = null;
    this._lovelace = null;
    this._built = false;
    this._last = {};
    this._selected = 0;
    this._generation = 0;
    this._guiMode = true;
    this._guiAvailable = true;
    this._cardKey = null;
    this._mode = null;
  }

  set lovelace(lovelace) {
    this._lovelace = lovelace;
    if (this._cardEditor) this._cardEditor.lovelace = lovelace;
    if (this._picker) this._picker.lovelace = lovelace;
  }

  set hass(hass) {
    this._hass = hass;
    if (this._form) this._form.hass = hass;
    if (this._panelForm) this._panelForm.hass = hass;
    if (this._cardEditor) this._cardEditor.hass = hass;
    if (this._picker) this._picker.hass = hass;
    if (this._yaml) this._yaml.hass = hass;
  }

  setConfig(config) {
    this._config = { ...(config || {}) };
    if (!this._built) this._build();
    this._refresh();
  }

  _panels() {
    return Array.isArray(this._config.panels) ? this._config.panels : [];
  }

  _names() {
    return this._panels().filter((p) => p && typeof p.name === "string").map((p) => p.name);
  }

  /* Id and the default panel are always there; the rest sits in two groups. Nameless groups write their
     fields straight into the top-level data. */
  _schema() {
    const names = this._names();
    return [
      { name: "id", selector: { text: {} } },
      {
        name: "default",
        selector: {
          select: {
            mode: "dropdown",
            options: [{ value: PI_NONE, label: "None" }, ...names.map((n) => ({ value: n, label: n }))],
          },
        },
      },
      {
        type: "expandable",
        name: "appearance",
        flatten: true,
        title: "Appearance",
        icon: "mdi:palette-outline",
        schema: [
          { name: "close_button", selector: { boolean: {} } },
          { name: "fill", selector: { boolean: {} } },
        ],
      },
      {
        type: "expandable",
        name: "behavior",
        flatten: true,
        title: "Behavior",
        icon: "mdi:animation-play-outline",
        schema: [
          {
            name: "from",
            selector: {
              select: {
                mode: "dropdown",
                options: [
                  { value: "right", label: "Right" },
                  { value: "left", label: "Left" },
                  { value: "top", label: "Top" },
                  { value: "bottom", label: "Bottom" },
                ],
              },
            },
          },
          { name: "slide", selector: { number: { min: 0, max: 3000, step: 50, mode: "box" } } },
          { name: "command_timeout", selector: { number: { min: 0, mode: "box" } } },
        ],
      },
      {
        type: "expandable",
        name: "card_css",
        flatten: true,
        title: "Panel style",
        icon: "mdi:format-paint",
        schema: [{ name: "panel_style", selector: { text: { multiline: true } } }],
      },
    ];
  }

  _panelSchema() {
    return [
      { name: "name", selector: { text: {} } },
      { name: "from", selector: { select: { mode: "dropdown", options: [{ value: PI_INHERIT, label: "Same as the card" }, ...PI_FROM_OPTIONS] } } },
      {
        type: "expandable",
        name: "panel_css",
        flatten: true,
        title: "Panel style",
        icon: "mdi:format-paint",
        schema: [{ name: "style", selector: { text: { multiline: true } } }],
      },
      {
        type: "expandable",
        name: "trigger",
        flatten: true,
        title: "Trigger and timing",
        icon: "mdi:flash-outline",
        schema: [
          { name: "trigger_entity", selector: { entity: {} } },
          { name: "trigger_event", selector: { text: {} } },
          { name: "trigger_state", selector: { text: {} } },
          { name: "trigger_not_state", selector: { text: {} } },
          { name: "priority", selector: { number: { mode: "box" } } },
          { name: "hold", selector: { number: { min: 0, mode: "box" } } },
          { name: "timeout", selector: { number: { min: 0, mode: "box" } } },
          { name: "command_timeout", selector: { number: { min: 0, mode: "box" } } },
        ],
      },
      {
        type: "expandable",
        name: "loading",
        flatten: true,
        title: "Loading",
        icon: "mdi:timer-sand",
        schema: [{ name: "preload", selector: { boolean: {} } }],
      },
    ];
  }

  _build() {
    this._built = true;
    this.shadowRoot.innerHTML = `
      <style>
        .section { margin-top: 16px; }
        .title { font-weight: 500; margin-bottom: 4px; }
        .help { color: var(--secondary-text-color); font-size: 12px; margin-bottom: 8px; }
        textarea { width: 100%; min-height: 160px; box-sizing: border-box; font-family: monospace; }
        .tabs { display: flex; align-items: center; border-bottom: 1px solid var(--divider-color); overflow-x: auto; }
        .tab { appearance: none; background: none; border: 0; border-bottom: 2px solid transparent; color: var(--secondary-text-color); font: inherit; font-weight: 500; padding: 12px 16px; cursor: pointer; flex: 0 0 auto; max-width: 160px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
        .tab.active { color: var(--primary-color); border-bottom-color: var(--primary-color); }
        .tab.add { margin-left: auto; padding: 8px 12px; }
        .toolbar { display: flex; align-items: center; justify-content: flex-end; gap: 4px; padding: 8px 0; color: var(--secondary-text-color); }
        .toolbar .grow { flex: 1; }
        .iconbtn { appearance: none; background: none; border: 0; border-radius: 50%; width: 40px; height: 40px; padding: 0; display: inline-flex; align-items: center; justify-content: center; cursor: pointer; color: inherit; }
        .iconbtn:hover { background: var(--secondary-background-color); }
        .iconbtn[disabled] { opacity: 0.35; cursor: default; pointer-events: none; }
        .cardeditor { margin-top: 4px; }
        .panelform { display: block; margin-top: 16px; }
        ha-expansion-panel.condpanel { display: block; margin-top: 16px; }
        .condbox { border: 1px solid var(--divider-color); border-radius: 8px; padding: 8px 12px; margin: 8px 0; }
        .condbox button, .addcond { font: inherit; padding: 6px 12px; border-radius: 6px; border: 1px solid var(--divider-color); background: none; color: var(--primary-text-color); cursor: pointer; }
        .condinner { padding: 0 8px 8px; }
        [hidden] { display: none !important; }
        .typeform { margin-top: 8px; }
        .typeform button { margin-top: 8px; padding: 8px 16px; border-radius: 8px; border: 1px solid var(--primary-color); background: none; color: var(--primary-color); font: inherit; cursor: pointer; }
        .error { color: var(--error-color, #db4437); font-size: 12px; }
      </style>
      <ha-form id="main"></ha-form>
      <ha-expansion-panel class="condpanel" id="cardconds" outlined header="Conditions"></ha-expansion-panel>
      <div class="section">
        <div class="title">Panels</div>
        <div id="panels"></div>
        <div class="error" id="panels-error"></div>
      </div>`;
    this._form = this.shadowRoot.querySelector("#main");
    this._form.computeLabel = (s) => PI_LABELS[s.name] || s.name;
    this._form.computeHelper = (s) => {
      const h = PI_HELPERS[s.name];
      const d = PI_DEFAULTS[s.name];
      if (h && d !== undefined) return `${h} (Default: ${d})`;
      return h;
    };
    this._form.addEventListener("value-changed", (ev) => this._formChanged(ev));
    if (this._hass) this._form.hass = this._hass;
    this._cardConds = this.shadowRoot.querySelector("#cardconds");
    this._holder = this.shadowRoot.querySelector("#panels");
    this._error = this.shadowRoot.querySelector("#panels-error");
  }

  /* One tab per panel, each with its own visual card editor, when Home Assistant's card editor is
     available. Otherwise the panels are one YAML list. */
  _useCardEditor() {
    return !!customElements.get("hui-card-element-editor");
  }

  _buildFallback() {
    const holder = this._holder;
    holder.innerHTML = '<div class="help">YAML list. Each panel: <code>name</code>, <code>card</code> (any card), optional <code>trigger</code> (<code>entity</code>, <code>state</code>), <code>priority</code>, <code>hold</code> (seconds), <code>timeout</code> (seconds). See the README.</div>';
    this._cardEditor = null;
    this._picker = null;
    this._panelForm = null;
    if (customElements.get("ha-yaml-editor")) {
      const y = document.createElement("ha-yaml-editor");
      y.addEventListener("value-changed", (ev) => this._yamlChanged(ev));
      if (this._hass) y.hass = this._hass;
      holder.appendChild(y);
      this._yaml = y;
    } else {
      const area = document.createElement("textarea");
      area.addEventListener("change", () => {
        try {
          const text = area.value.trim();
          this._yamlChanged({ stopPropagation() {}, detail: { value: text ? JSON.parse(text) : null } });
        } catch (err) {
          this._error.textContent = "Must be valid JSON here.";
        }
      });
      holder.appendChild(area);
      this._yaml = area;
    }
    this._last.panels = undefined;
    this._mode = "fallback";
  }

  _buildPanels() {
    this._holder.innerHTML = `
      <div class="tabs"></div>
      <div class="toolbar"></div>
      <div class="cardeditor"></div>
      <ha-form class="panelform"></ha-form>
      <ha-expansion-panel class="condpanel" id="panelconds" outlined header="Conditions"></ha-expansion-panel>`;
    this._panelConds = this._holder.querySelector("#panelconds");
    this._tabsEl = this._holder.querySelector(".tabs");
    this._toolbarEl = this._holder.querySelector(".toolbar");
    this._editorHolder = this._holder.querySelector(".cardeditor");
    this._panelForm = this._holder.querySelector(".panelform");
    this._panelForm.computeLabel = (s) => PI_PANEL_LABELS[s.name] || s.name;
    this._panelForm.computeHelper = (s) => PI_PANEL_HELPERS[s.name];
    this._panelForm.schema = this._panelSchema();
    this._panelForm.addEventListener("value-changed", (ev) => this._panelOptionsChanged(ev));
    if (this._hass) this._panelForm.hass = this._hass;
    this._yaml = null;
    this._cardKey = null;
    this._mode = "panels";
  }

  _split(panel) {
    const { card, ...rest } = panel || {};
    return { card: card || {}, rest };
  }

  _panelData(panel) {
    const t = panel.trigger && typeof panel.trigger === "object" ? panel.trigger : null;
    const list = (v) => (v === undefined ? "" : (Array.isArray(v) ? v : [v]).join(", "));
    return {
      name: panel.name || "",
      from: typeof panel.from === "string" ? panel.from : PI_INHERIT,
      style: typeof panel.style === "string" ? panel.style : "",
      trigger_entity: t ? t.entity || "" : "",
      trigger_event: t ? t.event || "" : "",
      trigger_state: t && !t.event ? (t.state === undefined && t.not_state === undefined ? "on" : list(t.state)) : "",
      trigger_not_state: t ? list(t.not_state) : "",
      priority: panel.priority === undefined ? 0 : panel.priority,
      hold: panel.hold === undefined ? 0 : panel.hold,
      timeout: panel.timeout === undefined ? 0 : panel.timeout,
      command_timeout: panel.command_timeout === undefined ? undefined : panel.command_timeout,
      preload: panel.preload === true,
    };
  }

  _renderPanels() {
    const panels = this._panels();
    if (this._selected > panels.length) this._selected = panels.length;
    if (this._selected < 0) this._selected = 0;
    const sel = this._selected;
    // Tell the preview card which panel to show.
    const chosen = panels[sel];
    window.__piPreviewPanel = chosen ? chosen.name : undefined;
    window.dispatchEvent(new CustomEvent("pop-in-card-preview"));
    const adding = sel >= panels.length;

    this._tabsEl.innerHTML = "";
    panels.forEach((p, i) => {
      const b = document.createElement("button");
      b.className = `tab${i === sel ? " active" : ""}`;
      b.textContent = (p && p.name) || String(i + 1);
      b.title = b.textContent;
      b.addEventListener("click", () => this._select(i));
      this._tabsEl.appendChild(b);
    });
    const add = document.createElement("button");
    add.className = `tab add${adding ? " active" : ""}`;
    add.title = "Add panel";
    add.innerHTML = '<ha-icon icon="mdi:plus"></ha-icon>';
    add.addEventListener("click", () => this._select(panels.length));
    this._tabsEl.appendChild(add);

    this._toolbarEl.innerHTML = "";
    this._panelForm.hidden = adding;
    this._panelConds.hidden = adding;
    if (adding) {
      this._renderCardEditor(null);
      return;
    }
    const btn = (icon, title, action, disabled) => {
      const b = document.createElement("button");
      b.className = "iconbtn";
      b.title = title;
      b.disabled = !!disabled;
      b.innerHTML = `<ha-icon icon="${icon}"></ha-icon>`;
      b.addEventListener("click", action);
      this._toolbarEl.appendChild(b);
      return b;
    };
    const toggle = btn(this._guiMode ? "mdi:code-braces" : "mdi:list-box-outline", this._guiMode ? "Show code editor" : "Show visual editor", () => {
      if (this._cardEditor && this._cardEditor.toggleMode) this._cardEditor.toggleMode();
    }, !this._guiAvailable);
    toggle.classList.add("toggle");
    const grow = document.createElement("span");
    grow.className = "grow";
    this._toolbarEl.appendChild(grow);
    btn("mdi:arrow-left", "Move before", () => this._move(-1), sel === 0).classList.add("prev");
    btn("mdi:arrow-right", "Move after", () => this._move(1), sel === panels.length - 1).classList.add("next");
    btn("mdi:content-copy", "Copy", () => this._copy()).classList.add("copy");
    btn("mdi:content-cut", "Cut", () => this._cut()).classList.add("cut");
    btn("mdi:delete", "Delete", () => this._delete()).classList.add("delete");

    const { card } = this._split(panels[sel]);
    this._panelForm.data = this._panelData(panels[sel]);
    this._renderConds("panel");
    this._renderCardEditor(card);
  }

  _renderCardEditor(card) {
    const key = `${this._selected}:${this._generation}`;
    const json = card ? JSON.stringify(card) : "";
    if (this._cardKey === key && this._cardJson === json) return;
    if (this._cardKey === key && card && json === this._emittedJson) {
      this._cardJson = json;
      return;
    }
    this._cardKey = key;
    this._cardJson = json;
    this._editorHolder.innerHTML = "";
    this._cardEditor = null;
    this._picker = null;
    if (!card) {
      const holder = this._editorHolder;
      const make = () => {
        if (this._cardKey !== key) return;
        holder.innerHTML = "";
        const picker = document.createElement("hui-card-picker");
        picker.hass = this._hass;
        if (this._lovelace) picker.lovelace = this._lovelace;
        picker.addEventListener("config-changed", (ev) => this._picked(ev));
        this._picker = picker;
        holder.appendChild(picker);
      };
      if (customElements.get("hui-card-picker")) make();
      else {
        holder.innerHTML = '<div class="help">Loading the card picker...</div>';
        this._loadPicker().then((ok) => {
          if (this._cardKey !== key) return;
          if (ok) make();
          else this._typeFallback(holder);
        });
      }
      return;
    }
    this._guiMode = true;
    this._guiAvailable = true;
    const ed = document.createElement("hui-card-element-editor");
    ed.hass = this._hass;
    if (this._lovelace) ed.lovelace = this._lovelace;
    ed.value = card;
    ed.addEventListener("config-changed", (ev) => this._cardChanged(ev));
    ed.addEventListener("GUImode-changed", (ev) => {
      ev.stopPropagation();
      const d = ev.detail || {};
      this._guiMode = d.guiMode !== false;
      this._guiAvailable = d.guiModeAvailable !== false;
      this._syncToggle();
    });
    this._cardEditor = ed;
    this._editorHolder.appendChild(ed);
  }

  /* Home Assistant only defines hui-card-picker once an editor that uses it has loaded (the stack card
     editors do), so ask for one of those first. */
  async _loadPicker() {
    if (customElements.get("hui-card-picker")) return true;
    try {
      const helpers = await window.loadCardHelpers();
      const stack = await helpers.createCardElement({ type: "vertical-stack", cards: [] });
      if (stack && stack.constructor && stack.constructor.getConfigElement) await stack.constructor.getConfigElement();
    } catch (err) {
      /* fall through to the wait below */
    }
    if (customElements.get("hui-card-picker")) return true;
    await Promise.race([customElements.whenDefined("hui-card-picker"), new Promise((r) => setTimeout(r, 3000))]);
    return !!customElements.get("hui-card-picker");
  }

  /* No picker available: add a panel by its card type, then edit it like any other. */
  _typeFallback(holder) {
    holder.innerHTML = '<div class="help">The card picker did not load. Enter the card type, for example <code>thermostat</code> or <code>custom:entity-control-card</code>.</div><div class="typeform"><input type="text" class="typeinput" placeholder="Card type"><br><button type="button" class="typeadd">Add panel</button></div>';
    const input = holder.querySelector(".typeinput");
    holder.querySelector(".typeadd").addEventListener("click", () => {
      const t = input.value.trim();
      if (!t) return;
      this._picked({ stopPropagation() {}, detail: { config: { type: t } } });
    });
  }

  _syncToggle() {
    const t = this._toolbarEl && this._toolbarEl.querySelector(".toggle");
    if (!t) return;
    t.disabled = !this._guiAvailable;
    t.title = this._guiMode ? "Show code editor" : "Show visual editor";
    t.innerHTML = `<ha-icon icon="${this._guiMode ? "mdi:code-braces" : "mdi:list-box-outline"}"></ha-icon>`;
  }

  _select(i) {
    this._selected = i;
    this._guiMode = true;
    this._guiAvailable = true;
    this._generation += 1;
    this._cardKey = null;
    this._error.textContent = "";
    this._renderPanels();
  }

  _setPanels(panels, select) {
    this._generation += 1;
    if (select !== undefined) this._selected = select;
    this._cardKey = null;
    this._error.textContent = "";
    const out = { ...this._config };
    if (panels.length) out.panels = panels;
    else delete out.panels;
    if (out.default !== undefined && !panels.some((p) => p.name === out.default)) delete out.default;
    this._last.panels = JSON.stringify(panels);
    this._fire(out);
  }

  _cardChanged(ev) {
    ev.stopPropagation();
    const d = ev.detail || {};
    if (!d.config) return;
    if (d.guiModeAvailable !== undefined && d.guiModeAvailable !== this._guiAvailable) {
      this._guiAvailable = d.guiModeAvailable;
      this._syncToggle();
    }
    const panels = this._panels().slice();
    panels[this._selected] = { ...panels[this._selected], card: d.config };
    this._emittedJson = JSON.stringify(d.config);
    this._last.panels = JSON.stringify(panels);
    this._fire({ ...this._config, panels });
  }

  _panelOptionsChanged(ev) {
    ev.stopPropagation();
    const value = ev.detail && ev.detail.value;
    if (!value) return;
    const panels = this._panels().slice();
    const current = panels[this._selected];
    if (!current) return;
    const name = typeof value.name === "string" ? value.name.trim() : "";
    if (!name) {
      this._error.textContent = "A panel needs a name.";
      return;
    }
    if (panels.some((p, i) => i !== this._selected && p.name === name)) {
      this._error.textContent = `The name '${name}' is used by another panel.`;
      return;
    }
    this._error.textContent = "";
    const { card, rest } = this._split(current);
    const out = { name };
    const css = typeof value.style === "string" ? value.style : "";
    if (css.trim() !== "") out.style = css;
    const num = (v) => (v === "" || v === undefined || v === null ? 0 : Number(v));
    const priority = num(value.priority);
    const hold = num(value.hold);
    const timeout = num(value.timeout);
    if (priority) out.priority = priority;
    if (hold) out.hold = hold;
    if (timeout) out.timeout = timeout;
    const ct = value.command_timeout;
    if (ct !== undefined && ct !== null && ct !== "") out.command_timeout = Number(ct) || 0;
    if (value.preload === true) out.preload = true;
    if (typeof value.from === "string" && value.from !== PI_INHERIT) out.from = value.from;
    const entity = typeof value.trigger_entity === "string" ? value.trigger_entity.trim() : "";
    if (entity) {
      const trigger = { entity };
      const state = piSplitList(value.trigger_state);
      const notState = piSplitList(value.trigger_not_state);
      if (state !== undefined && !(state === "on" && notState === undefined)) trigger.state = state;
      if (notState !== undefined) trigger.not_state = notState;
      out.trigger = trigger;
    } else if (typeof value.trigger_event === "string" && value.trigger_event.trim()) {
      const event = value.trigger_event.trim();
      const old = current.trigger;
      out.trigger = { event, ...(old && old.event === event && old.data ? { data: old.data } : {}) };
    }
    for (const [k, v] of Object.entries(rest)) {
      if (!["name", "from", "priority", "hold", "timeout", "command_timeout", "trigger", "style", "preload"].includes(k)) out[k] = v;
    }
    out.card = card;
    panels[this._selected] = out;
    const config = { ...this._config, panels };
    if (this._config.default === current.name && name !== current.name) config.default = name;
    this._last.panels = JSON.stringify(panels);
    this._fire(config);
  }

  /* ---- screen conditions: one box per condition, for the card (options) or the selected panel (from, style) ---- */
  _condHost(kind) {
    return kind === "card" ? this._cardConds : this._panelConds;
  }

  _condList(kind) {
    const src = kind === "card" ? this._config : this._panels()[this._selected];
    const list = src && src.conditions;
    return Array.isArray(list) ? list : [];
  }

  _setConds(kind, list) {
    if (kind === "card") {
      const out = { ...this._config };
      if (list.length) out.conditions = list;
      else delete out.conditions;
      this._fire(out);
      return;
    }
    const panels = this._panels().slice();
    const cur = { ...panels[this._selected] };
    if (list.length) cur.conditions = list;
    else delete cur.conditions;
    panels[this._selected] = cur;
    this._last.panels = JSON.stringify(panels);
    this._fire({ ...this._config, panels });
  }

  _condSchema(kind) {
    const text = (name, multiline) => ({ name, selector: { text: multiline ? { multiline: true } : {} } });
    const pick = (name, options) => ({ name, selector: { select: { mode: "dropdown", options } } });
    const unset = { value: PI_UNSET, label: "Unchanged" };
    const tri = [unset, { value: "true", label: "On" }, { value: "false", label: "Off" }];
    const screen = [text("min_width"), text("max_width"), text("media_query")];
    const from = pick("from", [unset, ...PI_FROM_OPTIONS]);
    if (kind === "panel") return [...screen, from, text("style", true)];
    return [
      ...screen,
      from,
      { name: "slide", selector: { number: { min: 0, max: 3000, step: 50, mode: "box" } } },
      pick("close_button", tri),
      pick("fill", tri),
      { name: "command_timeout", selector: { number: { min: 0, mode: "box" } } },
      text("panel_style", true),
    ];
  }

  _condData(c) {
    const o = piIsObject(c.options) ? c.options : {};
    const str = (v) => (v === undefined || v === null ? "" : String(v));
    const tri = (v) => (v === true ? "true" : v === false ? "false" : PI_UNSET);
    return {
      min_width: str(c.min_width),
      max_width: str(c.max_width),
      media_query: str(c.media_query),
      from: typeof o.from === "string" ? o.from : PI_UNSET,
      slide: typeof o.slide === "number" ? o.slide : undefined,
      close_button: tri(o.close_button),
      fill: tri(o.fill),
      command_timeout: typeof o.command_timeout === "number" ? o.command_timeout : undefined,
      panel_style: str(o.panel_style),
      style: str(o.style),
    };
  }

  /* A field that was not touched keeps the value as written (null, 767 as a number, anything else). */
  _condMerge(orig, value) {
    const was = this._condData(orig);
    const out = { ...orig, condition: "screen" };
    const opts = { ...(piIsObject(orig.options) ? orig.options : {}) };
    const num = (v) => (v === "" || v === undefined || v === null || Number.isNaN(Number(v)) ? undefined : Number(v));
    const put = (target, key, v) => {
      if (v === undefined || v === "") delete target[key];
      else target[key] = v;
    };
    for (const k of ["min_width", "max_width", "media_query"]) {
      if (value[k] === was[k]) continue;
      const t = String(value[k] === undefined || value[k] === null ? "" : value[k]).trim();
      put(out, k, k !== "media_query" && /^\d+(\.\d+)?$/.test(t) ? Number(t) : t);
    }
    for (const k of ["from", "close_button", "fill"]) {
      if (value[k] === was[k]) continue;
      const v = value[k];
      put(opts, k, v === PI_UNSET || v === undefined ? undefined : v === "true" ? true : v === "false" ? false : v);
    }
    for (const k of ["slide", "command_timeout"]) {
      if (value[k] !== was[k]) put(opts, k, num(value[k]));
    }
    for (const k of ["panel_style", "style"]) {
      if (value[k] === was[k]) continue;
      put(opts, k, typeof value[k] === "string" && value[k].trim() !== "" ? value[k] : undefined);
    }
    out.options = opts;
    return out;
  }

  _renderConds(kind) {
    const host = this._condHost(kind);
    if (!host) return;
    const list = this._condList(kind);
    if (!host._built) {
      host._built = true;
      host.setAttribute("outlined", "");
      host.setAttribute("header", "Conditions");
      host.header = "Conditions";
      host.innerHTML = '<div class="condinner"><div class="help"></div><div class="condlist"></div><button class="addcond">Add a condition</button></div>';
      host.querySelector(".help").textContent =
        kind === "card"
          ? "Change the card's options while the screen matches, for example slide in from the bottom on a phone. Later conditions win. Each needs a width or a media query and at least one option."
          : "Change where this panel slides in from, or its CSS, while the screen matches. Each needs a width or a media query and an option.";
      host.querySelector(".addcond").addEventListener("click", () => {
        const seed = { condition: "screen", max_width: 767, options: { from: "bottom" } };
        this._setConds(kind, [...this._condList(kind), seed]);
      });
    }
    const box = host.querySelector(".condlist");
    if (host._sig !== list.length) {
      host._sig = list.length;
      box.innerHTML = "";
      list.forEach((_, r) => {
        const b = document.createElement("div");
        b.className = "condbox";
        const f = document.createElement("ha-form");
        f.computeLabel = (sc) => PI_COND_LABELS[sc.name] || PI_LABELS[sc.name] || sc.name;
        f.computeHelper = (sc) => PI_COND_HELPERS[sc.name];
        f.schema = this._condSchema(kind);
        f.addEventListener("value-changed", (ev) => {
          ev.stopPropagation();
          const cur = this._condList(kind).slice();
          if (!cur[r] || !ev.detail || !ev.detail.value) return;
          cur[r] = this._condMerge(cur[r], ev.detail.value);
          this._setConds(kind, cur);
        });
        const rm = document.createElement("button");
        rm.className = "rmcond";
        rm.textContent = "Remove this condition";
        rm.addEventListener("click", () => {
          const cur = this._condList(kind).slice();
          cur.splice(r, 1);
          this._setConds(kind, cur);
        });
        b.append(f, rm);
        box.appendChild(b);
      });
    }
    [...box.querySelectorAll("ha-form")].forEach((f, r) => {
      f.data = this._condData(list[r] || {});
      if (this._hass) f.hass = this._hass;
    });
  }

  _picked(ev) {
    ev.stopPropagation();
    const config = ev.detail && ev.detail.config;
    if (!config) return;
    const panels = this._panels().slice();
    const taken = new Set(this._names());
    let n = panels.length + 1;
    while (taken.has(`panel${n}`)) n += 1;
    panels.push({ name: `panel${n}`, card: config });
    this._setPanels(panels, panels.length - 1);
  }

  _move(dir) {
    const panels = this._panels().slice();
    const from = this._selected;
    const to = from + dir;
    if (to < 0 || to >= panels.length) return;
    [panels[from], panels[to]] = [panels[to], panels[from]];
    this._setPanels(panels, to);
  }

  _copy() {
    try {
      const { card } = this._split(this._panels()[this._selected]);
      sessionStorage.setItem("dashboardCardClipboard", JSON.stringify(card));
    } catch (err) {
      /* the clipboard is optional */
    }
  }

  _cut() {
    this._copy();
    this._delete();
  }

  _delete() {
    const panels = this._panels().slice();
    panels.splice(this._selected, 1);
    this._setPanels(panels, Math.max(0, this._selected - 1));
  }

  _refresh() {
    const data = {};
    for (const key of Object.keys(PI_DEFAULTS)) {
      const v = this._config[key];
      data[key] = v === undefined || v === null ? PI_DEFAULTS[key] : v;
    }
    if (this._config.id !== undefined) data.id = this._config.id;
    data.panel_style = typeof this._config.panel_style === "string" ? this._config.panel_style : "";
    data.default = this._config.default === undefined ? PI_NONE : this._config.default;
    this._form.data = data;
    this._form.schema = this._schema();
    this._renderConds("card");
    const wantPanels = this._useCardEditor();
    if (!this._mode || (wantPanels && this._mode !== "panels") || (!wantPanels && this._mode !== "fallback")) {
      if (wantPanels) this._buildPanels();
      else this._buildFallback();
    }
    if (this._mode === "panels") {
      this._renderPanels();
      return;
    }
    const panels = this._config.panels;
    const json = JSON.stringify(panels === undefined ? null : panels);
    if (json !== this._last.panels) {
      this._last.panels = json;
      if (this._yaml.tagName === "TEXTAREA") this._yaml.value = panels === undefined ? "" : JSON.stringify(panels, null, 2);
      else this._yaml.defaultValue = panels;
    }
  }

  _formChanged(ev) {
    ev.stopPropagation();
    const value = ev.detail && ev.detail.value;
    if (!value) return;
    const keys = [...Object.keys(PI_DEFAULTS), "id", "default", "panel_style"];
    const out = { ...this._config };
    for (const key of keys) delete out[key];
    for (const key of keys) {
      const v = value[key];
      if (v === undefined || v === null || v === "" || v === PI_NONE) continue;
      if (PI_DEFAULTS[key] !== undefined && String(v) === String(PI_DEFAULTS[key])) continue;
      out[key] = v;
    }
    this._fire(out);
  }

  _yamlChanged(ev) {
    ev.stopPropagation();
    const detail = ev.detail || {};
    if (detail.isValid === false) return;
    const value = detail.value;
    const out = { ...this._config };
    if (value === null || value === undefined || (Array.isArray(value) && value.length === 0)) {
      delete out.panels;
    } else if (!Array.isArray(value)) {
      this._error.textContent = "Must be a list of panels.";
      return;
    } else {
      out.panels = value;
    }
    this._error.textContent = "";
    this._last.panels = JSON.stringify(out.panels === undefined ? null : out.panels);
    this._fire(out);
  }

  _fire(out) {
    this._config = out;
    this.dispatchEvent(new CustomEvent("config-changed", { detail: { config: out }, bubbles: true, composed: true }));
    this._refresh();
  }
}

if (!customElements.get("pop-in-card-editor")) customElements.define("pop-in-card-editor", PopInCardEditor);

window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "pop-in-card")) {
  window.customCards.push({
    type: "pop-in-card",
    name: "Pop-in Card",
    description: "A section of named panels that slide in on a command from a tile or on a trigger entity.",
    preview: true,
    documentationURL: "https://github.com/wmandra/lovelace-pop-in-card",
  });
}

console.info(
  `%c POP-IN-CARD %c v${PI_VERSION} `,
  "color: white; background: #f59e0b; font-weight: 700;",
  "color: #f59e0b; background: white; font-weight: 700;"
);
