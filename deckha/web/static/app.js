"use strict";

const $ = (id) => document.getElementById(id);
const KEYS = 13;
const COLUMNS = 5;
const TURNABLE = { light: ["brightness", 5, "%"], media_player: ["volume", 5, "%"], climate: ["temperature", 0.5, "°"], cover: ["position", 10, "%"], fan: ["speed"], number: ["value"], input_number: ["value"] }; // no step: the entity says its own
const FORMS = { key: "key-form", dial: "dial-form", button: "button-form", window: "window-form", page: "page-form", fixed: "fixed-view", settings: "settings-view" };
const VIEWS = { clock: "Clock", playing: "Now playing", values: "Values", weather: "Weather" };
const VALUES = [1, 2, 3];
const STYLES = ["numbers", "arcs", "bars", "big"];
const HOME = "home";
const ADD = "+"; // the page form, for a page that does not exist yet
const MOVES = { next: "Next page", previous: "Previous page", back: "Back" };

let deck = null;        // last answer of /api/deck
let page = HOME;        // the page being edited
let entities = new Map();
let readables = new Map(); // also what can only be read, for the values of the wide window
let selected = null;    // { kind: a key of FORMS, index: a number, or the name of a page }
let opened = null;      // binding the form was filled with
let writing = false;
let version = null;     // file version the form was filled from
let dirty = false;
let hostError = "";
let entityState = "idle";
let entityRequest = 0;
let refreshRequest = 0;
let firstKey = null;
let saveSync = null;
let conflict = null;
const half = new Set(); // the forms of the settings with changes not yet saved
let timer = null;
let previewTimer = null;
let previewAsked = 0;
let previewProblem = ""; // the message the preview itself has put up
let previewUrl = null;
const knownIcons = new Set(); // names the server has confirmed
let moving = null;      // { how, kind, page, index, name }: a control waiting for its destination
let undoable = null;    // the file version "Undo" would take back
let thumbAsked = 0;
let windowAsked = 0;
let windowTimer = null;
const pictures = new Map(); // element id -> the object URL it shows
let dragged = null;     // the same while it is being dragged, or { tab: name of a page }
let hoverTimer = null;

class Refused extends Error {
  constructor(status, body) {
    super(body.error || `Request failed (${status})`);
    this.status = status;
    this.body = body;
  }
}

async function ask(method, url, body) {
  const file = body instanceof Blob; // sent as it is
  let reply;
  try {
    reply = await fetch(url, {
      method,
      headers: { "X-DeckHA": "1", ...(body && !file ? { "Content-Type": "application/json" } : {}) },
      body: file ? body : body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Refused(0, { error: "DeckHA does not answer. Is it running?" });
  }
  if (reply.ok) return reply;
  const problem = await reply.json().catch(() => ({}));
  if (reply.status === 401) showPairing();
  throw new Refused(reply.status, problem);
}

async function call(method, url, body) {
  const reply = await ask(method, url, body);
  return reply.headers.get("Content-Type").startsWith("image/") ? reply.blob() : reply.json();
}

function status(text, kind) {
  indicator("host-status", text, kind);
}

const lights = { host: {}, deck: {}, ha: {} };

function indicator(id, text, kind) {
  lights[id.replace("-status", "")] = { text, kind: kind || "" };
  drawStatus();
}

let signedIn = false; // whether Settings and Sign out are offered

function drawStatus() {
  shell?.mountHeader($("top"), { lights, signedIn, onSettings: openSettings, onSignOut: signOut });
  shell?.mountSettingsBelow($("settings-slot"), { onClick: openSettings });
}

/* --- signing in --- */

function showPairing() {
  clearTimeout(timer);
  refreshRequest++;
  resetEntities({ clear: true });
  deck = selected = opened = null;
  firstKey = saveSync = conflict = null;
  hostError = "";
  dirty = false;
  $("editor").hidden = true;
  $("editor").classList.remove("setup");
  signedIn = false;
  $("pair").hidden = false;
  document.body.classList.remove("sheet");
  status("");
  indicator("deck-status", "");
  indicator("ha-status", "");
}

// The sign-in page is a component (ui/signin.mjs); this is what it can ask of the editor.
const signInApi = {
  request: () => call("POST", "/api/pair/request"),
  async pair(code) {
    await call("POST", "/api/pair", { code });
    await showEditor();
  },
};

async function signOut() {
  await call("POST", "/api/signout").catch(() => {});
  showPairing();
}

/* --- the deck --- */

async function showEditor() {
  $("pair").hidden = true;
  $("editor").hidden = false;
  signedIn = true;
  drawStatus();
  closeInspector();
  await refresh();
}

const read = (name = page) => call("GET", `/api/deck?page=${encodeURIComponent(name)}`);

async function refresh() {
  clearTimeout(timer);
  if (writing || $("editor").hidden) return;
  const request = ++refreshRequest;
  try {
    const asked = page;
    const answer = await read();
    // An answer for a page that is no longer open is dropped; the next one is still asked.
    if (request === refreshRequest && asked === page && !writing) {
      if (answer.ha !== "online" || answer.connection.problem) {
        if (entityState !== "idle") resetEntities();
      }
      deck = answer;
      hostError = "";
      status("");
      const synced = saveSync;
      if (deck.version) saveSync = null;
      follow();
      if (synced && !saveSync && synced.target === selected && !dirty) {
        say(synced.done || "Configuration saved.", true, synced.form);
      } else if (synced && !saveSync) {
        tell("Configuration saved. Status refreshed.");
      }
      if (entityState === "idle" && deck.ha === "online" && !deck.connection.problem) {
        void loadEntities();
      }
    }
  } catch (error) {
    if (request !== refreshRequest || error.status === 401) return;
    hostError = "DeckHA is not responding. Check that the service is running.";
    status("DeckHA unavailable", "bad");
    indicator("deck-status", deck ? "Deck: status unavailable" : "", "bad");
    indicator("ha-status", deck ? "Home Assistant: status unavailable" : "", "bad");
    drawRecovery();
  }
  if (request === refreshRequest && !writing) timer = setTimeout(refresh, 3000);
}

/* Bring the page in line with what the deck host has just answered. */
function follow() {
  if (deck.page !== page) { // the page is gone from the file
    if (selected && dirty && !conflict) showConflict(selected);
    page = deck.page;
    if (!conflict) closeInspector();
  }
  const problem = deck.connection.problem;
  const setup = $("editor").classList.contains("setup");
  // Without a working connection only the settings make sense, unless something is half typed.
  if (problem && !dirty && !setup) {
    $("editor").classList.add("setup");
    select({ kind: "settings" });
  } else if (!problem && setup) {
    $("editor").classList.remove("setup");
    closeInspector();
  } else if (selected && !dirty && !writing && deck.version !== version) {
    select(selected, true);
  }
  draw();
}

function drawBanner() {
  shell?.mountBanner($("banner"), deck?.error ? `Fix keys.yaml on the DeckHA host or replace it with a known good copy, then check the status. ${deck.error}` : "");
}

function draw() {
  const states = { online: "Home Assistant connected", offline: "Home Assistant offline", starting: "Home Assistant starting" };
  const problems = { setup: "Home Assistant not set up", token: "Home Assistant token rejected" };
  const wrong = problems[deck.connection.problem];
  if (!hostError) {
    indicator("deck-status", deck.deck ? "Deck connected" : "Deck not connected", deck.deck ? "ok" : "bad");
    indicator("ha-status", wrong || states[deck.ha], !wrong && deck.ha === "online" ? "ok" : "bad");
  }
  $("banner").hidden = !deck.error;
  drawBanner();
  drawRecovery();
  drawFirstKey();
  drawSaveRecovery();
  lockButtons();
  describeOrders();
  drawPages();
  $("note").textContent = deck.page === HOME
    ? "Choose a key, a button, a knob or the wide window to change it. A coloured corner or HOLD: hold 1 s."
    : "Dashed buttons and knobs are set on the first page. A coloured corner or HOLD: hold 1 s.";
  // "Undo" is only for the change that left the file as it is now.
  if (undoable && deck.version !== undoable) {
    undoable = null;
    drawTold();
  }
  drawArrange();
  drawPageSummary();
}

/* With nothing chosen the panel tells about the page that is open. */
function drawPageSummary() {
  const idle = !selected;
  $("page-summary").hidden = !idle;
  if (!idle) return;
  const found = deck.pages.find((one) => one.name === deck.page);
  if (!found) return;
  const set = deck.keys.filter((key) => key.binding && !key.fixed).length;
  const total = deck.keys.filter((key) => !key.fixed).length;
  const dot = found.dot === true ? "Automatic" : found.dot === false ? "Off" : `Chosen, ${found.dot.length} ${found.dot.length === 1 ? "entity" : "entities"}`;
  $("title").textContent = found.title;
  $("where").textContent = found.sub ? "Sub-page" : "Page";
  const kind = !found.sub ? (deck.page === HOME ? "First page" : "Page, in the round")
    : found.openedFrom.length ? `Sub-page, opened from ${found.openedFrom.join(", ")}` : "Sub-page, no key opens it";
  shell?.mountSummary($("page-summary"), {
    rows: [
      ["Kind", "sum-kind", kind],
      ["Keys set", "sum-keys", `${set} of ${total}`],
      ["Icon", "sum-icon", found.icon ? found.icon.replace(/^mdi:/, "") : "Automatic"],
      ["Dot", "sum-dot", dot],
    ],
    onEdit: () => $("page-edit").click(),
  });
}

function drawRecovery() {
  const connection = deck?.connection.problem || deck?.ha === "offline";
  const deckMissing = deck && !deck.deck;
  const entityError = entityState === "error" && deck?.ha === "online" && !deck.connection.problem;
  const messages = hostError ? [hostError] : [
    deckMissing ? "Check the deck’s USB cable and power." : "",
    deck?.ha === "offline" && !deck.connection.problem ? "Check that Home Assistant is running and reachable." : "",
    entityError ? "The Home Assistant entity list could not be loaded." : "",
    saveSync && saveSync.target !== selected ? "Configuration saved. Check the latest state before making another change." : "",
  ].filter(Boolean);
  const show = {
    reconnect: !hostError && Boolean(connection),
    retryEntities: !hostError && Boolean(entityError),
    retryDeck: Boolean(hostError || deckMissing || deck?.error || deck?.ha === "offline" ||
      (saveSync && saveSync.target !== selected)),
  };
  $("recovery").hidden = !(messages.length || connection || show.retryDeck);
  shell?.mountRecovery($("recovery"), {
    text: messages.join(" "),
    show,
    onReconnect: reconnect,
    onRetryDeck: refresh,
    onRetryEntities: loadEntities,
  });
}

function firstEmptyKey() {
  if (!deck?.version || hostError || !deck.deck || deck.ha !== "online" ||
      deck.connection.problem || entityState !== "ready" || !entities.size ||
      deck.page !== HOME || deck.pages.length !== 1 ||
      [deck.keys, deck.buttons, deck.dials].some((group) => group.some((slot) => slot.binding))) return null;
  return deck.keys.find((key) => !key.fixed) ?? null;
}

function drawFirstKey() {
  const guiding = firstKey !== null && isSelected("key", firstKey) && !deck.keys[firstKey].binding;
  $("first-key").hidden = Boolean(selected || moving || writing || saveSync || !firstEmptyKey());
  shell?.mountFirstKey($("first-key"), { onStart: startFirstKey });
  if (guiding !== keyGuide) { keyGuide = guiding; drawKey(); }
}

function startFirstKey() {
  const key = firstEmptyKey();
  if (!key || selected || writing) return;
  firstKey = key.index;
  select({ kind: "key", index: key.index });
  $("entity")?.focus();
}

function reconnect() {
  settingsTab = "home";
  $("settings").click();
  if (selected?.kind === "settings") showTab("home");
  if (selected?.kind === "settings") $("url")?.focus();
}

/* The keys, the wide window, the buttons and the knobs are components (ui/deck.mjs). */
function controlModels(kind, controls) {
  const word = kind === "dial" ? "Knob" : "Button";
  return controls.map((control) => {
    const binding = control.binding;
    const name = binding ? nameOf(binding) : `${word} ${control.index + 1}`;
    const inherited = deck.page !== HOME && !control.own && Boolean(binding);
    const held = Boolean(binding?.hold);
    const does = !binding ? "" : kind === "dial" ? dialDoes(binding) : "";
    const more = [does.replace("\n", ", "), held ? "hold 1 second" : "", inherited ? "set on the first page" : ""].filter(Boolean);
    return {
      index: control.index,
      empty: !binding,
      inherited,
      held,
      pressed: isSelected(kind, control.index),
      label: [`${word} ${control.index + 1}: ${binding ? name : "empty"}`, ...more].join(", "),
      title: binding ? [name, ...more].join(" · ") : "",
      glyph: control.glyph,
      name,
      detail: inherited ? [does, "from first page"].filter(Boolean).join("\n") : does,
      ...arrangement(kind, control.index, control),
    };
  });
}

// What moving asks of a place: whether it can be dragged, is being moved, or can receive.
function arrangement(kind, index, slot) {
  return {
    draggable: Boolean(deck.version) && !writing && movable(kind, index),
    source: Boolean(moving) && moving.kind === kind && moving.index === index && moving.page === deck.page,
    destination: Boolean(moving) && moving.kind === kind && !slot.fixed,
  };
}

function drawDeck() {
  if (!shell || !deck) return;
  const { stamp, shows } = deck.window;
  shell.mountDeck($("grid"), $("buttons"), $("dials"), {
    keys: deck.keys.map((key) => ({
      index: key.index,
      pressed: isSelected("key", key.index) || isSelected("fixed", key.index),
      label: `Key ${key.index + 1}: ${key.binding ? nameOf(key.binding) : "empty"}`,
      filled: Boolean(key.stamp),
      src: key.stamp ? `/api/keys/${key.index}.png?page=${encodeURIComponent(deck.page)}&s=${key.stamp}` : "",
      ...arrangement("key", key.index, key),
    })),
    wide: {
      pressed: isSelected("window", 0),
      // With a picture the label says what it shows; with text, the text is the name.
      label: stamp ? `Wide window: ${VIEWS[shows].toLowerCase()}` : undefined,
      src: stamp ? `/api/window.png?page=${encodeURIComponent(deck.page)}&s=${stamp}` : "",
    },
    buttons: controlModels("button", deck.buttons),
    dials: controlModels("dial", deck.dials),
    choose: chooseSlot,
    drag: dragControl,
  });
}

// What turning and pushing a knob do, in a few words.
function dialDoes(binding) {
  const kind = TURNABLE[binding.turn.split(".")[0]];
  const turn = binding.turn ? `turn: ${binding.adjust ? "colour temp." : kind ? kind[0] : "level"}` : "";
  const push = binding.press === "same" ? "push: same" : binding.press === "other" ? `push: ${(entities.get(binding.pressEntity) || {}).name || binding.pressEntity}` : "";
  return [turn, push].filter(Boolean).join("\n");
}

function pageTitle(name) {
  const found = deck.pages.find((one) => one.name === name);
  return found ? found.title : name;
}

function nameOf(binding) {
  if (binding.label) return binding.label;
  if (binding.page) return MOVES[binding.page] || pageTitle(binding.page);
  const id = binding.show || binding.entity || binding.turn || binding.pressEntity;
  return (readables.get(id) || entities.get(id) || {}).name || id;
}

/* --- pages --- */

function drawPages() {
  if (!shell) return;
  const nav = $("pages");
  const adding = isSelected("page", ADD);
  const signature = JSON.stringify([deck.pages, deck.page, adding, Boolean(deck.version)]);
  if (nav.dataset.shown === signature) return;
  nav.dataset.shown = signature;
  shell?.mountPages(nav, {
    pages: deck.pages,
    page: deck.page,
    adding,
    ready: Boolean(deck.version),
    moreLabel: `Rename, move or duplicate the page ${pageTitle(deck.page)}`,
    onShow: showPage,
    onAdd: () => {
      if (isSelected("page", ADD) || !mayLeave()) return;
      select({ kind: "page", index: ADD });
    },
    onMore: (button) => toggleMenu("page-menu", button),
    drag: dragTab,
  });
  $("page-menu").hidden = true;
  shell?.mountPageMenu($("page-menu"), {
    first: deck.page === HOME,
    onEdit: editPage,
    onLeft: () => step(-1),
    onRight: () => step(1),
    onDuplicate: duplicatePage,
  });
}

async function showPage(name) {
  if (name === deck.page && (!selected || dragged)) return;
  if (!mayLeave()) return;
  dirty = false;
  try {
    const answer = await read(name);
    if (dirty && !mayLeave()) return;
    page = answer.page;
    deck = answer;
    closeInspector();
    draw();
  } catch (error) {
    status(error.message, "bad");
  }
}

function chooseSlot(kind, index) {
  if (moving) {
    if (kind !== moving.kind) tell(`Choose a ${NAMES[moving.kind]} for it, or press ${moving.how === "copy" ? "Done" : "Cancel"}`, true);
    else if (moving.how === "move") { if (mayLeave()) moveTo(moving, index); }
    else if (!(kind === "key" && deck.keys[index].fixed) && !(moving.page === deck.page && moving.index === index)) pasteTo(kind, index);
    return;
  }
  if (!isSelected(kind, index) && !mayLeave()) return;
  select({ kind, index });
}

function isSelected(kind, index) {
  return Boolean(selected) && selected.kind === kind && selected.index === index;
}

function mayLeave() {
  return !dirty || window.confirm("Discard the changes you have not saved?");
}

function resetEntities({ clear = false } = {}) {
  entityRequest++;
  entityState = "idle";
  if (clear) {
    entities.clear();
    readables.clear();
    entityLists = { entities: [], turnables: [], readables: [] };
    shell?.setEntityLists(entityLists);
    drawAlarmSettings();
  }
}

async function loadEntities() {
  if (entityState === "loading" || deck?.ha !== "online" || deck.connection.problem) return;
  const request = ++entityRequest;
  entityState = "loading";
  drawRecovery();
  try {
    const all = await call("GET", "/api/entities?read=1");
    if (request !== entityRequest) return;
    const list = all.filter((entity) => entity.actionable);
    entities = new Map(list.map((entity) => [entity.id, entity]));
    const options = (wanted) => wanted.map((entity) => ({ value: entity.id, label: entity.name, hint: entity.domain }));
    readables = new Map(all.map((entity) => [entity.id, entity]));
    entityLists = {
      entities: options(list),
      turnables: options(list.filter((entity) => entity.domain in TURNABLE)),
      readables: options(all),
    };
    shell?.setEntityLists(entityLists);
    entityState = "ready";
    if (selected && selected.kind === "key") drawKey();
    if (selected && selected.kind === "settings") drawBehaviour();
    drawAlarmSettings();
    if (selected && selected.kind === "page") drawPage();
    if (selected && selected.kind === "window") drawWindowForm();
    if (selected && selected.kind === "dial") drawDial();
    if (selected && selected.kind === "button") drawButton();
    if (deck) draw();
  } catch {
    if (request !== entityRequest) return;
    entityState = "error";
    drawRecovery();
  }
}

/* --- the chosen control --- */

function currentForm() {
  if (!selected) return null;
  return selected.kind === "settings" ? $("connection-form") : $(FORMS[selected.kind]);
}

/* Fill the panel for one control. "again" keeps the view in place after a change elsewhere. */
function select(target, again) {
  if (target.kind === "key" || target.kind === "fixed") {
    // Whether a key is the Back key depends on the page as it is now.
    const kind = deck.keys[target.index].fixed ? "fixed" : "key";
    if (kind !== target.kind) target = { kind, index: target.index };
  }
  selected = target;
  if (conflict?.target !== target) conflict = null;
  if (target.kind !== "key" || target.index !== firstKey) firstKey = null;
  version = deck.version;
  if (!again) {
    shell?.mountSystem($("system-panel"), null); // a restore not yet confirmed is dropped
    shell?.mountAlarmSettings($("alarm-settings"), [], alarmCodes);
  }
  if (!again || target.kind !== "settings") half.clear();
  dirty = half.size > 0;
  disarm();
  if (!again && !undoable) tell("");
  for (const [kind, id] of Object.entries(FORMS)) $(id).hidden = kind !== target.kind;
  $("key-preview").hidden = target.kind !== "key";
  $("screen").hidden = target.kind !== "window";
  $("where").textContent = "";
  closeMenus();
  FILL[target.kind](target.index, again);
  if (!again) say("");
  $("inspector").classList.add("open");
  document.body.classList.toggle("sheet", !$("editor").classList.contains("setup"));
  lockButtons();
  draw();
  if (target.kind === "key") preview(0);
  if (target.kind === "window") previewWindow(0);
  // On a phone the sheet covers the lower rows: bring the chosen control into sight.
  if (!again && !["settings", "page"].includes(target.kind) && matchMedia("(max-width: 780px)").matches) {
    const group = { key: "grid", fixed: "grid", window: "grid", dial: "dials", button: "buttons" }[target.kind];
    const chosenOne = target.kind === "window" ? $("window") : $(group).children[target.index];
    chosenOne.scrollIntoView({ block: "start" });
  }
}

const FILL = {
  key(index, again) {
    opened = deck.keys[index].binding;
    const binding = opened || { entity: "", page: "", label: "", icon: "", style: "", hold: false, customIcon: false };
    $("title").textContent = opened ? nameOf(opened) : "Empty key";
    $("where").textContent = `${pageTitle(deck.page)} · ${placeOf("key", index)}`;
    if (!again) keyKey++;
    setKeyView({ cut: false, styleHint: "", gaugeDisabled: false, faces: {} });
    show("preview", null);
    drawKey();
    FORM_UI["key-form"].remove.hidden = !opened;
    drawForm("key-form");
  },
  dial(index) {
    opened = deck.dials[index].binding;
    $("title").textContent = `Knob ${index + 1}`;
    $("where").textContent = pageTitle(deck.page);
    dialKey++;
    drawDial();
    fillScope("dial", "knob", deck.dials[index]);
  },
  button(index) {
    opened = deck.buttons[index].binding;
    $("title").textContent = `Button ${index + 1}`;
    $("where").textContent = pageTitle(deck.page);
    buttonKey++;
    drawButton();
    fillScope("button", "button", deck.buttons[index]);
  },
  window(index, again) {
    const settings = deck.window;
    opened = null;
    $("title").textContent = "Wide window";
    $("where").textContent = pageTitle(deck.page);
    if (!again) {
      windowKey++;
      // Shown first: what the window has now, or the values if that is only the clock.
      windowShow = settings.shows === "clock" && settings.values.length ? "values" : settings.shows;
    }
    setThumbs({}); // draws the fields too
  },
  fixed(index) {
    opened = deck.keys[index].binding;
    $("title").textContent = "Back";
    $("where").textContent = `${pageTitle(deck.page)} · ${placeOf("key", index)}`;
  },
  page(name) {
    const found = deck.pages.find((one) => one.name === name);
    const form = $("page-form");
    opened = null;
    $("title").textContent = found ? `Page: ${found.title}` : "Add a page";
    if (found && found.icon) knownIcons.add(found.icon);
    pageKey++;
    drawPage(name);
    FORM_UI["page-form"].remove.hidden = !found || name === HOME;
    FORM_UI["page-form"].save = found ? "Save" : "Add page";
    drawForm("page-form");
  },
  settings() {
    const { url, hasToken, problem } = deck.connection;
    const setup = $("editor").classList.contains("setup");
    opened = null;
    showTab(setup ? "home" : settingsTab);
    $("title").textContent = !setup ? "Settings" : problem === "token" ? "Home Assistant rejected the token" : "Connect to Home Assistant";
    $("setup-intro").hidden = !setup;
    $("setup-intro").textContent = problem === "token"
      ? "Create a new long-lived access token in your Home Assistant profile, under Security, and paste it here. The deck waits until you do."
      : "Create a long-lived access token in your Home Assistant profile, under Security, and paste it here.";
    // What is being typed stays; otherwise the fields start again when what they show changes.
    const shown = JSON.stringify([url, hasToken, problem]);
    if (!half.has("connection-form") && (connectionTyped || shown !== connectionShown)) {
      connection = { url, token: "" };
      connectionKey++;
      connectionTyped = false;
    }
    connectionShown = shown;
    drawConnection();
    if (!half.has("behaviour-form")) fillBehaviour();
    else drawBehaviour(); // the pages may have changed under a draft
    drawBrightness();
  },
};

let settingsTab = "screen";

/* The Home Assistant fields are components (ui/homeassistant.mjs); this is what they show. */
let connection = { url: "", token: "" };
let connectionKey = 0;
let connectionShown = "";
let connectionTyped = false;
let testing = false;

function drawConnection() {
  if (!shell || !deck) return;
  const { hasToken, problem } = deck.connection;
  shell.mountConnection($("connection-fields"), {
    key: connectionKey,
    values: { url: connection.url, hasToken, problem },
    testing,
    onInput(next) {
      connection = next;
      connectionTyped = true;
    },
  });
}

/* The settings come in four groups; a draft in one stays while another is open. */
function showTab(name) {
  settingsTab = name;
  drawTabs(name);
  $("settings-body").setAttribute("aria-labelledby", `settings-tab-${name}`);
  for (const part of $("settings-view").querySelectorAll("[data-tab]")) part.hidden = !part.dataset.tab.split(" ").includes(name);
  if (name === "system") shell?.mountSystem($("system-panel"), systemApi);
  else shell?.mountSystem($("system-panel"), null);
  drawAlarmSettings();
  drawBehaviour();
}

/* The tabs and the theme button are components (ui/shell.mjs), loaded beside this script. */
let drawTabs = () => {};
let shell = null;
let entityLists = null; // the options of the pickers, kept for when the shell is loaded
const SETTINGS_TABS = [
  { id: "screen", label: "Screen" },
  { id: "pages", label: "Pages" },
  { id: "home", label: "Home Assistant" },
  { id: "system", label: "System" },
];
import("/ui/shell.mjs").then((loaded) => {
  shell = loaded;
  if (entityLists) shell.setEntityLists(entityLists);
  shell.mountSignIn($("pair"), signInApi);
  drawStatus();
  if (deck) { drawBanner(); delete $("pages").dataset.shown; drawPages(); drawRecovery(); drawFirstKey(); drawSaveRecovery(); drawTold(); drawPageSummary(); drawArrange(); drawConnection(); describeOrders(); drawBehaviour(); drawBrightness(); drawPage(); drawWindowForm(); drawDial(); drawButton(); drawKey(); }
  drawTabs = shell.mountSettingsTabs($("settings-tabs"), SETTINGS_TABS, showTab, "settings-body");
  shell.mountSaving($("saving"));
  drawForms();
  showTab(settingsTab);
});

function fillScope(kind, word, control) {
  const further = deck.page !== HOME;
  const note = $(`${kind}-own`);
  note.hidden = !further;
  note.textContent = control.own
    ? "Set for this page only. Removing it brings back what the first page has."
    : control.binding
      ? "The same as on the first page. Saving here changes only this page."
      : "Saving here adds it to this page only.";
  const remove = FORM_UI[FORMS[kind]].remove;
  remove.label = further ? "Remove from this page" : `Remove ${word}`;
  remove.hidden = further ? !control.own : !opened;
  drawForm(FORMS[kind]);
}

function describeOrders() {
  shell?.mountOrders($("orders"), deck.commands);
}

/* The Screen and Pages fields are components (ui/behaviour.mjs); this is what they show. */
let behaviour = null; // the body to save, as the fields last said it
let behaviourKey = 0;
let behaviourShown = "";
let behaviourTyped = false;

const noteBehaviour = (body) => { behaviour = body; };

function watchedHint(id) {
  const entity = readables.get(id);
  if (entity) return `${entity.name || id} (${entity.domain})`;
  return id && readables.size ? "Not among the suggested entities: check the id" : "";
}

function drawBehaviour() {
  if (!shell || !deck) return;
  shell.mountBehaviour($("behaviour-fields"), {
    key: behaviourKey,
    tab: settingsTab,
    initial: shell.startFields(deck.behaviour, deck.pages.map((one) => ({ name: one.name, title: one.title }))),
    hint: watchedHint,
    onChange: noteBehaviour,
    onEdit: behaviourEdited,
  });
}

function fillBehaviour() {
  const shown = JSON.stringify([deck.behaviour, deck.pages.map((one) => [one.name, one.title])]);
  if (behaviourTyped || shown !== behaviourShown) {
    behaviourKey++;
    behaviourTyped = false;
  }
  behaviourShown = shown;
  drawBehaviour();
}

function behaviourEdited() {
  behaviourTyped = true;
  $("behaviour-form").dispatchEvent(new Event("input"));
}

/* The brightness slider saves when it is let go. */
function drawBrightness() {
  if (!shell || !deck) return;
  shell.mountBrightness($("brightness-fields"), {
    value: deck.brightness,
    locked: writing || !!saveSync || !!conflict || !deck.version,
    onCommit: saveBrightness,
  });
}

function closeInspector() {
  selected = opened = null;
  firstKey = conflict = null;
  half.clear();
  dirty = false;
  $("title").textContent = deck ? pageTitle(deck.page) : "DeckHA";
  $("where").textContent = "";
  $("key-preview").hidden = $("screen").hidden = true;
  closeMenus();
  for (const id of Object.values(FORMS)) $(id).hidden = true;
  $("inspector").classList.remove("open");
  document.body.classList.remove("sheet");
  if (deck) drawPageSummary();
}

function closePanel() {
  if (!mayLeave()) return;
  closeInspector();
  draw();
}

function openSettings() {
  if (!deck || (selected && selected.kind === "settings") || !mayLeave()) return;
  select({ kind: "settings" });
}

/* The fields of the wide window are a component (ui/window.mjs). */
let windowKey = 0;
let windowShow = "values"; // the view being looked at
let windowModel = null; // the body to save, as the fields last said it
let windowThumbs = {}; // urls of how the values would look in each style
const noteWindow = (body) => { windowModel = body; };

function setThumbs(faces) {
  for (const url of Object.values(windowThumbs)) URL.revokeObjectURL(url);
  windowThumbs = {};
  for (const [style, picture] of Object.entries(faces)) if (picture) windowThumbs[style] = URL.createObjectURL(picture);
  drawWindowForm();
}

const listOf = (source, domain) => [...source.values()].filter((entity) => entity.domain === domain).map((entity) => [entity.id, entity.name || entity.id]);

function drawWindowForm() {
  if (!shell || !deck || selected?.kind !== "window") return;
  const settings = deck.window;
  const further = deck.page !== HOME;
  shell.mountWindow($("window-fields"), {
    key: windowKey,
    initial: shell.windowStart(settings, further),
    signature: JSON.stringify([deck.page, settings]),
    home: !further,
    players: listOf(entities, "media_player"),
    weathers: listOf(readables, "weather"), // a weather entity is read, not acted on
    entity: (id) => readables.get(id),
    entitiesKnown: readables.size > 0,
    thumbs: windowThumbs,
    show: windowShow,
    onChange: noteWindow,
    onShow(view) { windowShow = view; drawWindowForm(); },
  });
}

/* The fields of a key are a component (ui/controls.mjs). */
let keyKey = 0;
let keyModel = null; // the body to save, as the fields last said it
let keyThumbs = {}; // urls of the pictures the last preview drew for the form
let keyView = { cut: false, styleHint: "", gaugeDisabled: false };
let keyGuide = false;
const noteKey = (body) => { keyModel = body; };

// What the last preview says about the key, for the form to show.
function setKeyView({ faces, ...view }) {
  keyView = { ...keyView, ...view };
  for (const url of Object.values(keyThumbs)) URL.revokeObjectURL(url);
  keyThumbs = {};
  for (const [name, picture] of Object.entries(faces || {})) if (picture) keyThumbs[name] = URL.createObjectURL(picture);
  drawKey();
}

// A search of icons also draws the key when what was typed turns out to be an icon.
async function searchKeyIcons(text) {
  const found = await searchIconNames(text);
  if (knownIcons.has(text)) preview(0);
  return found;
}

// The code of an alarm panel goes to the Pi and is never read back: only "there is one" is.
function showAlarmCodeState(id, set) {
  for (const list of [entities, readables]) {
    const panel = list.get(id);
    if (panel?.code) list.set(id, { ...panel, code: { ...panel.code, set, error: null } });
  }
  drawKey();
  drawAlarmSettings();
}

const alarmCodes = {
  async save(id, code) {
    const reply = await call("PUT", `/api/alarm-codes/${id}`, { code });
    showAlarmCodeState(id, reply.set);
  },
  async clear(id) {
    const reply = await call("DELETE", `/api/alarm-codes/${id}`);
    showAlarmCodeState(id, reply.set);
  },
};

function drawAlarmSettings() {
  const panels = settingsTab === "home" && selected?.kind === "settings"
    ? [...entities.values()].filter((entity) => entity.code)
    : [];
  shell?.mountAlarmSettings($("alarm-settings"), panels, alarmCodes);
}

function drawKey() {
  if (!shell || !deck || selected?.kind !== "key") return;
  const binding = opened || { entity: "", page: "", label: "", icon: "", style: "", hold: false, customIcon: false };
  if (binding.icon) knownIcons.add(binding.icon);
  const { subs, moves } = doesPages(binding);
  shell.mountKey($("key-fields"), {
    key: keyKey,
    initial: shell.keyStart(binding, deck.pages),
    signature: JSON.stringify([deck.page, selected.index, opened]),
    subs,
    moves,
    entity: (id) => entities.get(id),
    readable: (id) => readables.get(id),
    entitiesKnown: entities.size > 0,
    opened,
    customIcon: Boolean(binding.customIcon),
    search: searchKeyIcons,
    view: { ...keyView, thumbs: keyThumbs },
    alarm: alarmCodes,
    guide: keyGuide ? "Choose an entity and an action. Check the preview, then select Save to deck." : "",
    onChange: noteKey,
  });
}

/* The fields of a knob and of a button are components (ui/controls.mjs). */
let dialKey = 0;
let dialModel = null;
let buttonKey = 0;
let buttonModel = null;
const noteDial = (body) => { dialModel = body; };
const noteButton = (body) => { buttonModel = body; };

// The pages a key or a button can open or go to, keeping one written in the file that is gone.
function doesPages(binding) {
  const others = deck.pages.filter((one) => one.name !== deck.page);
  const subs = others.filter((one) => one.sub).map((one) => [one.name, one.title]);
  const moves = [...Object.entries(MOVES), ...others.filter((one) => !one.sub).map((one) => [one.name, one.title])];
  const target = binding.page || "";
  const known = deck.pages.find((one) => one.name === target);
  if (target && !known?.sub && !moves.some(([value]) => value === target)) moves.push([target, pageTitle(target)]);
  if (target && known?.sub && !subs.some(([value]) => value === target)) subs.push([target, pageTitle(target)]);
  return { subs, moves };
}

function drawDial() {
  if (!shell || !deck || selected?.kind !== "dial") return;
  const binding = opened || { turn: "", step: null, press: "same", pressEntity: "", label: "", icon: "", hold: false, customIcon: false };
  shell.mountDial($("dial-fields"), {
    key: dialKey,
    initial: shell.dialStart(binding),
    signature: JSON.stringify([deck.page, selected.index, opened]),
    turnable: TURNABLE,
    entity: (id) => entities.get(id),
    entitiesKnown: entities.size > 0,
    customIcon: Boolean(binding.customIcon),
    search: searchIconNames,
    onChange: noteDial,
  });
}

function drawButton() {
  if (!shell || !deck || selected?.kind !== "button") return;
  const binding = opened || { entity: "", page: "", label: "", hold: false };
  const { subs, moves } = doesPages(binding);
  shell.mountButton($("button-fields"), {
    key: buttonKey,
    initial: { ...shell.doesStart(binding, deck.pages), label: binding.label },
    signature: JSON.stringify([deck.page, selected.index, opened]),
    subs,
    moves,
    entity: (id) => entities.get(id),
    entitiesKnown: entities.size > 0,
    opened,
    onChange: noteButton,
  });
}

/* --- the fields of a page are a component (ui/page.mjs) --- */

let pageKey = 0;
let pageModel = null; // the body to save, as the fields last said it
const notePage = (body) => { pageModel = body; };

async function searchIconNames(text) {
  const found = await call("GET", `/api/icons?q=${encodeURIComponent(text)}`);
  for (const icon of found) knownIcons.add(icon.name);
  return found;
}

function drawPage(name = selected?.index) {
  if (!shell || !deck || selected?.kind !== "page") return;
  shell.mountPage($("page-fields"), {
    key: pageKey,
    home: name === HOME,
    found: deck.pages.find((one) => one.name === name),
    entity: (id) => readables.get(id),
    entitiesKnown: readables.size > 0,
    search: searchIconNames,
    onChange: notePage,
  });
}

const READ = {
  key() {
    return keyModel;
  },
  dial() {
    return dialModel;
  },
  button() {
    return buttonModel;
  },
  window() {
    const body = windowModel;
    // An icon written for a value in keys.yaml stays with it: the editor has no field for it.
    return { ...body, values: body.values && body.values.map((value) => ({ ...value, icon: iconOf(value.entity) })) };
  },
  page() {
    return pageModel;
  },
};

// An icon written for a value in keys.yaml stays with it: the editor has no field for it.
function iconOf(entity) {
  const found = deck.window.values.find((value) => value.entity === entity);
  return (found && found.icon) || null;
}

/* The buttons and the message of each form are components (ui/forms.mjs); this is what they say. */
const FORM_UI = {
  "key-form": { remove: { label: "Remove key", hidden: true }, save: "Save to deck" },
  "dial-form": { remove: { label: "Remove knob", hidden: true }, save: "Save to deck" },
  "button-form": { remove: { label: "Remove button", hidden: true }, save: "Save to deck" },
  "window-form": { remove: null, save: "Save to deck" },
  "page-form": { remove: { label: "Remove page", hidden: true }, save: "Save" },
  "behaviour-form": { remove: null, save: "Save", wide: true },
  "connection-form": {},
  "brightness-form": {},
};
for (const ui of Object.values(FORM_UI)) Object.assign(ui, { armed: false, saving: false, text: "", done: false });

function drawForm(id) {
  const ui = FORM_UI[id];
  if (!shell || !ui) return;
  const locked = writing || !!saveSync || !deck?.version || !!conflict;
  if (ui.save) {
    shell.mountActions($(`${id}-actions`), {
      remove: ui.remove, save: ui.save, wide: ui.wide, armed: ui.armed, saving: ui.saving, locked, onRemove: () => removeFrom(id),
    });
  }
  shell.mountMessage($(`${id}-message`), { text: ui.text, done: ui.done });
}

function drawForms() {
  for (const id of Object.keys(FORM_UI)) drawForm(id);
}

function say(text, done, form = currentForm()) {
  for (const ui of Object.values(FORM_UI)) ui.text = ui.done = "";
  const ui = form && FORM_UI[form.id];
  if (ui) Object.assign(ui, { text, done: Boolean(done) });
  drawForms();
}

function shownMessage() {
  const form = currentForm();
  return (form && FORM_UI[form.id]?.text) || "";
}

// Show a picture the server has drawn, or nothing; the one shown before is let go.
function show(id, picture) {
  if (pictures.has(id)) URL.revokeObjectURL(pictures.get(id));
  pictures.delete(id);
  const image = $(id);
  if (picture) {
    pictures.set(id, URL.createObjectURL(picture));
    image.src = pictures.get(id);
  } else image.removeAttribute("src");
  if (id === "held-preview" || id === "window-preview") image.hidden = !picture;
}

// A picture together with what the server says about it.
async function drawn(url, body) {
  const reply = await fetch(url, { method: "POST", headers: { "X-DeckHA": "1", "Content-Type": "application/json" }, body: JSON.stringify(body) })
    .catch(() => { throw new Refused(0, { error: "DeckHA does not answer. Is it running?" }); });
  if (reply.ok) return { picture: await reply.blob(), level: reply.headers.get("X-Level"), cut: reply.headers.get("X-Name") === "cut" };
  if (reply.status === 401) showPairing();
  throw new Refused(reply.status, await reply.json().catch(() => ({})));
}

function levelHint(level, wanted) {
  const entity = entities.get(keyModel.entity);
  const number = entity && ["number", "input_number"].includes(entity.domain);
  if (number && !keyModel.service) return "A number is always drawn as a level.";
  const name = (entity && entity.name) || "This";
  if (level === "never") return `${name} has no level to show here.${wanted ? " The key stays as Icon." : ""}`;
  if (level === "later") return `No level right now (off or not reported): the key looks like Icon until there is one.`;
  return "Level draws the value with a bar: brightness, speed, volume, temperature or position.";
}

function preview(delay = 350) {
  clearTimeout(previewTimer);
  previewTimer = setTimeout(async () => {
    if (!selected || selected.kind !== "key") return;
    const index = selected.index;
    const body = READ.key();
    // Text still being searched is not an icon yet: draw the default meanwhile.
    if (body.icon && !knownIcons.has(body.icon)) body.icon = "";
    if (!body.entity && !body.page_to && !body.show) {
      show("preview", null);
      setKeyView({ cut: false, styleHint: "", gaugeDisabled: false, faces: {} });
      return;
    }
    const asked = ++previewAsked;
    const still = () => isSelected("key", index) && asked === previewAsked;
    const ask = (more) => drawn("/api/preview", { index, page: deck.page, ...body, ...more });
    try {
      if (body.page_to || !body.entity) {
        const face = await ask({});
        if (still()) {
          show("preview", face.picture);
          setKeyView({ cut: face.cut, styleHint: "", gaugeDisabled: false, faces: {} });
        }
      } else {
        const [tile, gauge, waiting] = await Promise.all([ask({ style: "" }), ask({ style: "gauge" }), body.hold ? ask({ held: true }) : null]);
        if (!still()) return;
        const wanted = body.style === "gauge";
        show("preview", (wanted ? gauge : tile).picture);
        setKeyView({
          cut: (wanted ? gauge : tile).cut,
          faces: { tile: tile.picture, gauge: gauge.picture, held: waiting && waiting.picture },
          // Not offered where there will never be a level; one already written can still be undone.
          gaugeDisabled: gauge.level === "never" && !wanted,
          styleHint: levelHint(gauge.level, wanted),
        });
      }
      // Only take down its own message: a refused save must stay readable.
      if (previewProblem && shownMessage() === previewProblem) say("");
    } catch (error) {
      if (still()) say((previewProblem = error.message));
    }
  }, delay);
}

function previewWindow(delay = 350) {
  clearTimeout(windowTimer);
  windowTimer = setTimeout(async () => {
    if (!selected || selected.kind !== "window") return;
    const asked = ++windowAsked;
    const still = () => selected && selected.kind === "window" && asked === windowAsked;
    const form = READ.window();
    const view = windowShow;
    // Limits being typed may not make sense yet.
    const body = { view, values: form.values, player: form.player, weather: form.weather, style: form.style };
    if (view === "clock") {
      show("window-preview", null);
      $("window-why").textContent = "The deck's own clock: it is not drawn here.";
    } else {
      try {
        const face = await drawn("/api/window/preview", body);
        if (!still()) return;
        show("window-preview", face.picture);
        $("window-why").textContent = "";
      } catch (error) {
        if (!still()) return;
        show("window-preview", null);
        $("window-why").textContent = error.message;
      }
    }
    const faces = await Promise.all(STYLES.map((style) => drawn("/api/window/preview", { ...body, view: "values", style }).catch(() => null)));
    if (!still()) return;
    setThumbs(Object.fromEntries(STYLES.map((style, at) => [style, faces[at] && faces[at].picture])));
  }, delay);
}

function edited(id) {
  if (selected && selected.kind === "settings") half.add(id);
  dirty = true;
  disarm();
  say("");
  if (selected && selected.kind === "key") preview();
  if (selected && selected.kind === "window") previewWindow();
}

for (const id of ["key-form", "dial-form", "button-form", "window-form", "page-form", "behaviour-form", "connection-form"]) {
  $(id).addEventListener("input", (event) => {
    // Choosing which view to look at changes nothing.
    if (event.target.name === "show") previewWindow(0);
    else edited(id);
  });
}

/* --- saving --- */

function lockButtons() {
  for (const button of document.querySelectorAll("#pages .add, #pages .page-more, #page-menu button, #restore-pick")) {
    button.disabled = writing || !!saveSync || !deck?.version || (!!conflict && $("inspector").contains(button));
  }
  if (deck) drawArrange();
  drawBrightness();
  drawTold();
  drawForms();
}

function drawSaveRecovery() {
  const pending = saveSync && saveSync.target === selected;
  $("save-recovery").hidden = !(pending || conflict);
  const message = pending
    ? "Configuration saved. The editor could not confirm the latest state."
    : conflict?.canKeep
      ? "The saved configuration changed while you were editing. Compare the saved values below with your draft in the form before saving again."
      : conflict
        ? "The saved configuration changed while you were editing. Your draft is still here. Load the latest version before making another change."
        : "";
  shell?.mountSaveRecovery($("save-recovery"), {
    text: message,
    changes: conflict?.changes ?? [],
    show: { retry: Boolean(pending), keep: Boolean(conflict?.canKeep), load: Boolean(conflict), changes: Boolean(conflict?.canKeep) },
    onRetry: refresh,
    onKeep: keepDraft,
    onLoad: loadSaved,
  });
}

function showConflict(target) {
  const samePage = deck.page === page;
  const group = { key: "keys", dial: "dials", button: "buttons" }[target.kind];
  const canKeep = Boolean(group && samePage);
  const changes = [];
  conflict = { target, version: deck.version, canKeep, samePage, changes };
  if (!canKeep) return;
  const binding = deck[group][target.index].binding;
  const labels = {
    entity: "Entity", service: "Action", page: "Target page", label: "Label", icon: "Icon",
    customIcon: "Custom image", style: "Look", adjust: "Parameter", knobs: "Knob assignments",
    activate: "How the key activates the knobs", hold: "Hold required", hide: "Hidden parts",
    order: "Order of parts", turn: "Turn controls", step: "Step", press: "Push action",
    pressEntity: "Push controls", pressService: "Push command",
  };
  const changed = Object.keys(labels).filter((key) =>
    JSON.stringify(opened?.[key]) !== JSON.stringify(binding?.[key]));
  const add = (name, value) => changes.push([name, value]);
  if (!changed.length) add("Saved control", "Unchanged. Another part of the configuration was edited.");
  else if (!binding) add("Saved control", "Empty");
  else for (const key of changed) {
    const value = binding[key];
    add(labels[key], value == null || value === "" ? "Default" :
      typeof value === "boolean" ? value ? "Yes" : "No" :
      typeof value === "object" ? JSON.stringify(value) : String(value));
  }
}

function keepDraft() {
  if (!conflict?.canKeep) return;
  version = conflict.version;
  conflict = null;
  draw();
  say("Draft kept. Select Save to deck to apply it.");
  currentForm().querySelector(".save").focus();
}

async function loadSaved() {
  if (!conflict) return;
  const { target, samePage } = conflict;
  await refresh();
  if (hostError || selected !== target || !deck?.version) return;
  conflict = null;
  half.clear();
  if (!samePage || (target.kind === "page" && target.index !== ADD &&
      !deck.pages.some((entry) => entry.name === target.index))) {
    closeInspector();
    draw();
    return;
  }
  select(target, true);
  currentForm().querySelector(".save")?.focus();
}

async function write(request, done, form = currentForm()) {
  if (writing || saveSync || conflict || !deck?.version) return false;
  const target = selected;
  const ui = FORM_UI[form.id];
  writing = true;
  refreshRequest++;
  clearTimeout(timer);
  tell("");
  say("", false, form);
  $("saving").hidden = false;
  if (ui?.save) ui.saving = true;
  // Nothing can be typed while saving: it would be lost when the answer fills the form again.
  form.inert = true;
  lockButtons();
  try {
    await request();
    // Another control may have been chosen meanwhile: what is typed there is not saved.
    if (target === selected) {
      half.delete(form.id);
      dirty = half.size > 0;
    }
    try {
      const answer = await read();
      if (!answer.version) throw new Error("Cannot read saved configuration");
      deck = answer;
      hostError = "";
      status("");
      if (target === selected) {
        select(target, true);
        say(done, true, form);
      }
    } catch (error) {
      if (error.status !== 401) {
        saveSync = { target, done, form };
        if (target !== selected) tell("Configuration saved. Checking the latest state.");
      }
    }
    return true;
  } catch (error) {
    if (target !== selected) return false;
    if (error.status === 409) {
      const latest = await read().catch(() => null);
      if (target === selected && latest?.version) {
        deck = latest;
        dirty = true;
        showConflict(target);
      } else {
        say("The configuration changed. Your draft is still here. Check the connection and try again to review the saved version.", false, form);
      }
    } else {
      say(error.status === 0
        ? "DeckHA did not confirm the save. Your draft is still here. Check the connection and try again."
        : error.message, false, form);
    }
    return false;
  } finally {
    writing = false;
    form.inert = false;
    if (ui) ui.saving = false;
    $("saving").hidden = true;
    if (deck) {
      lockButtons();
      draw();
      if (target === selected && (saveSync || conflict)) $("save-recovery").focus();
      clearTimeout(timer);
      timer = setTimeout(refresh, 800);
    }
  }
}

const PLACES = { key: "keys", dial: "dials", button: "buttons" };

for (const kind of Object.keys(PLACES)) {
  const form = $(FORMS[kind]);
  const place = () => `/api/${PLACES[kind]}/${selected.index}`;
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    write(() => call("PUT", place(), { version, page: deck.page, ...READ[kind]() }), "Configuration saved.");
  });
}

$("window-form").addEventListener("submit", (event) => {
  event.preventDefault();
  write(() => call("PUT", "/api/window", { version, page: deck.page, ...READ.window() }), "Configuration saved.");
});

$("page-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const name = selected.index;
  if (name !== ADD) {
    await write(() => call("PUT", `/api/pages/${name}`, { version, ...READ.page() }), "Saved.");
    return;
  }
  const body = { version, ...READ.page() };
  const added = await write(async () => { page = (await call("POST", "/api/pages", body)).name; }, "");
  if (added && deck && !saveSync) {
    closeInspector();
    draw();
  }
});

// The second press of a remove button does it; the first only asks.
function removeFrom(id) {
  const ui = FORM_UI[id];
  if (!ui.armed) {
    ui.armed = true;
    drawForm(id);
    return;
  }
  disarm();
  if (id === "page-form") removePage();
  else removeControl(Object.keys(PLACES).find((kind) => FORMS[kind] === id));
}

function removeControl(kind) {
  const place = `/api/${PLACES[kind]}/${selected.index}`;
  const gone = write(() => call("DELETE", `${place}?version=${encodeURIComponent(version)}&page=${encodeURIComponent(deck.page)}`), "");
  gone.then((done) => { if (done && deck && !saveSync) tell("Removed.", false, deck.version); });
}

async function removePage() {
  const name = selected.index;
  const removed = await write(async () => {
    await call("DELETE", `/api/pages/${name}?version=${encodeURIComponent(version)}`);
    page = HOME;
  }, "");
  if (removed && deck && !saveSync) {
    closeInspector();
    draw();
    tell("Page removed.", false, deck.version);
  }
}

function disarm() {
  for (const ui of Object.values(FORM_UI)) ui.armed = false;
  drawForms();
}

$("connection-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const body = { url: connection.url, token: connection.token };
  testing = true;
  drawConnection();
  const saved = await write(() => call("PUT", "/api/connection", { version, ...body }), "Connection saved.");
  testing = false;
  if (saved) {
    connectionTyped = true; // the token is not kept: the fields start again
    resetEntities({ clear: true }); // another Home Assistant may know other entities
    if (deck && !saveSync) follow();
  }
  drawConnection();
});

$("behaviour-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const body = behaviour;
  behaviourTyped = true; // saved or not, the fields start from what the file holds
  await write(() => call("PUT", "/api/behaviour", { version, ...body }), "Configuration saved.", $("behaviour-form"));
});

$("brightness-form").addEventListener("submit", (event) => event.preventDefault());
async function saveBrightness(level) {
  const form = $("brightness-form");
  const current = version === deck.version; // the forms below were filled from this file
  try {
    await call("PUT", "/api/brightness", { version: deck.version, brightness: level });
    deck = await read();
    // The settings forms keep what is being typed in them.
    if (!dirty || current) version = deck.version;
    say("Saved. The deck is updated.", true, form);
  } catch (error) {
    say(error.message, false, form);
    deck = await read().catch(() => deck);
  }
  drawBrightness();
}

/* --- moving, copying and pages --- */

const NAMES = { key: "key", dial: "knob", button: "button" };
const slots = { key: () => deck.keys, dial: () => deck.dials, button: () => deck.buttons };

const placeOf = (kind, index) => (kind === "key" ? `row ${Math.floor(index / COLUMNS) + 1}, key ${(index % COLUMNS) + 1}` : `${NAMES[kind]} ${index + 1}`);

/* What happened, beside the deck; with a version, it can be taken back. */
let told = { text: "", bad: false };

function tell(text, bad, version) {
  told = { text, bad: Boolean(bad) };
  undoable = version || null;
  $("toast").classList.toggle("shown", Boolean(text));
  drawTold();
}

function drawTold() {
  shell?.mountTold($("toast"), {
    ...told,
    undo: Boolean(undoable),
    busy: writing || !!saveSync || !deck?.version,
    onUndo: undo,
  });
}

function closeMenus() {
  for (const id of ["menu", "page-menu"]) $(id).hidden = true;
  for (const button of document.querySelectorAll("[aria-haspopup]")) button.setAttribute("aria-expanded", "false");
}

function toggleMenu(id, button) {
  const open = $(id).hidden;
  closeMenus();
  $(id).hidden = !open;
  button.setAttribute("aria-expanded", String(open));
  if (open) $(id).querySelector("button:not([hidden]):not(:disabled)")?.focus();
}

document.addEventListener("click", (event) => {
  if (!event.target.closest(".menu, [aria-haspopup]")) closeMenus();
});

// Only what the open page itself sets can be taken away from it.
function movable(kind, index) {
  const slot = slots[kind]()[index];
  return Boolean(slot.binding) && !slot.fixed && (kind === "key" || deck.page === HOME || slot.own);
}

function drawArrange() {
  drawDeck();
  const kind = selected && selected.kind;
  const on = kind in NAMES && Boolean($("grid").children.length) && Boolean(slots[kind]()[selected.index].binding);
  const locked = writing || !deck.version;
  shell?.mountHeadActions($("head-actions"), { more: on, locked, onMore: (button) => toggleMenu("menu", button), onClose: closePanel });
  if (on) {
    shell?.mountKeyMenu($("menu"), { locked, own: movable(kind, selected.index), onMove: startMove, onCopy: startCopy });
  } else $("menu").hidden = true;
  $("moving").hidden = !moving;
  $("note").hidden = Boolean(moving);
  if (moving) {
    const verb = moving.how === "copy" ? "Copy" : "Move";
    const many = moving.how === "copy" ? " You can choose several." : "";
    shell?.mountMoving($("moving"), {
      text: `${verb} “${moving.name}”: choose a ${NAMES[moving.kind]}, on this or another page.${many}`,
      done: moving.how === "copy" ? "Done" : "Cancel",
      onStop: stopMoving,
    });
  }
}

/* Run a change that is not a form being saved, and say how it went. */
async function arrange(request, then) {
  if (writing || saveSync || conflict || !deck?.version) return;
  writing = true;
  refreshRequest++;
  clearTimeout(timer);
  lockButtons();
  try {
    await request();
    deck = await read();
    page = deck.page; // the page that was open may be gone
    writing = false;
    then();
  } catch (error) {
    deck = await read().catch(() => deck);
    tell(error.status === 409 ? error.message.replace("keys.yaml has changed: reload the page and try again", "keys.yaml changed meanwhile. Try again.") : error.message, true);
  } finally {
    writing = false;
    lockButtons();
    draw();
    clearTimeout(timer);
    timer = setTimeout(refresh, 800);
  }
}

function moveTo(from, index) {
  const to = { page: deck.page, index };
  moving = null;
  if (from.page === to.page && from.index === index) { draw(); return; }
  const swapped = movable(from.kind, index);
  const body = { kind: PLACES[from.kind], from: { page: from.page, index: from.index }, to };
  arrange(() => call("POST", "/api/move", { version: deck.version, ...body }), () => {
    select({ kind: from.kind, index });
    tell(`${swapped ? "Swapped with" : "Moved to"} ${placeOf(from.kind, index)}. The deck is updated.`, false, deck.version);
  });
}

/* Take a copy of the chosen control, as saved. */
function copy(then) {
  const { kind, index } = selected;
  const slot = slots[kind]()[index];
  if (!slot.binding || writing || !deck.version) return;
  const source = { kind, page: deck.page, index, name: nameOf(slot.binding) };
  arrange(() => call("POST", "/api/copy", { kind: PLACES[kind], page: deck.page, index }), () => then(source));
}

// Put the copy somewhere. Whatever was there can be brought back with Undo.
function pasteTo(kind, index) {
  if (!mayLeave()) return;
  const body = { kind: PLACES[kind], page: deck.page, index };
  const replaced = movable(kind, index);
  arrange(() => call("POST", "/api/paste", { version: deck.version, ...body }), () => {
    if (!moving) select({ kind, index });
    tell(`${replaced ? "Replaced" : "Copied to"} ${placeOf(kind, index)}. The deck is updated.`, false, deck.version);
  });
}

function startMoving(how, source) {
  moving = { ...source, how };
  closeInspector();
  tell("");
  draw();
}

function startMove() {
  if (!mayLeave()) return;
  const { kind, index } = selected;
  startMoving("move", { kind, page: deck.page, index, name: nameOf(slots[kind]()[index].binding) });
}

function startCopy() {
  if (!mayLeave()) return;
  copy((source) => startMoving("copy", source));
}

function stopMoving() {
  moving = null;
  draw();
}


/* --- backup and diagnostics: the System tab asks for these --- */

const systemApi = {
  call,
  async check(file) {
    return (await ask("POST", "/api/restore/check", file)).json();
  },
  async download(url, say) {
    say("");
    try {
      const reply = await ask("GET", url);
      const link = document.createElement("a");
      link.href = URL.createObjectURL(await reply.blob());
      link.download = /filename="([^"]+)"/.exec(reply.headers.get("Content-Disposition"))[1];
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 10000);
      say(`Downloaded ${link.download}`, true);
    } catch (error) {
      say(error.message);
    }
  },
  restore(file, forget) {
    if (!mayLeave()) return;
    const url = `/api/restore?version=${encodeURIComponent(deck.version)}`;
    arrange(() => call("POST", url, file), () => {
      half.clear();
      forget();
      select({ kind: "settings" }, true);
      tell("Restored. The deck is updated.", false, deck.version);
    });
  },
};

function undo() {
  if (!undoable || !mayLeave()) return;
  const version = undoable;
  arrange(() => call("POST", "/api/undo", { version }), () => {
    if (selected) {
      if (selected.kind === "page" && !deck.pages.some((one) => one.name === selected.index)) closeInspector();
      else select(selected, true);
    }
    tell("Undone. The deck is updated.");
  });
}

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    closeMenus();
    if (moving) stopMoving();
    return;
  }
  if (!(event.metaKey || event.ctrlKey) || event.shiftKey || event.altKey) return;
  if (!deck || event.target.closest("input, select, textarea") || String(getSelection())) return;
  if (!selected || !(selected.kind in NAMES)) return;
  if (event.key === "c") {
    event.preventDefault();
    copy((source) => tell(`Copied “${source.name}”, as saved. Choose a ${NAMES[source.kind]} and press ⌘V or Ctrl+V.`));
  }
  if (event.key === "v") {
    event.preventDefault();
    if (deck.clipboard && deck.clipboard.kind === PLACES[selected.kind]) pasteTo(selected.kind, selected.index);
  }
});

function dragControl(kind, index) {
  const takes = () => dragged && dragged.kind === kind && !(kind === "key" && deck.keys[index].fixed);
  return {
    onDragStart: (event) => {
      dragged = { kind, index, page: deck.page };
      event.dataTransfer.setData("text/plain", NAMES[kind]);
      event.dataTransfer.effectAllowed = "move";
    },
    onDragOver: (event) => {
      if (!takes()) return;
      event.preventDefault();
      event.currentTarget.classList.add("target");
    },
    onDragLeave: (event) => event.currentTarget.classList.remove("target"),
    onDrop: (event) => {
      event.currentTarget.classList.remove("target");
      if (!takes()) return;
      event.preventDefault();
      const from = dragged;
      dragged = null;
      // Asked once the gesture is over: a question during it would break it off.
      setTimeout(() => { if (mayLeave()) moveTo(from, index); });
    },
    onDragEnd: () => { dragged = null; clearTimeout(hoverTimer); },
  };
}

// A page tab can be dragged to another place; a control held over it opens the page.
function dragTab(one) {
  return {
    draggable: one.name !== HOME,
    onDragStart: (event) => {
      dragged = { tab: one.name };
      event.dataTransfer.setData("text/plain", one.title);
      event.dataTransfer.effectAllowed = "move";
    },
    onDragEnter: () => {
      if (!dragged || dragged.tab) return;
      clearTimeout(hoverTimer);
      hoverTimer = setTimeout(() => {
        if (dirty) tell("Save your changes before moving to another page.", true);
        else showPage(one.name);
      }, 600);
    },
    onDragLeave: (event) => {
      if (event.currentTarget.contains(event.relatedTarget)) return; // still over the tab
      clearTimeout(hoverTimer);
      event.currentTarget.classList.remove("target");
    },
    onDragOver: (event) => {
      if (!dragged || !dragged.tab || one.name === HOME || dragged.tab === one.name) return;
      event.preventDefault();
      event.currentTarget.classList.add("target");
    },
    onDrop: (event) => {
      if (!dragged || !dragged.tab) return;
      event.preventDefault();
      const name = dragged.tab;
      dragged = null;
      const names = deck.pages.map((other) => other.name);
      const forward = names.indexOf(name) < names.indexOf(one.name);
      const before = forward ? names[names.indexOf(one.name) + 1] ?? null : one.name;
      setTimeout(() => reorder(name, before));
    },
    onDragEnd: () => { dragged = null; },
  };
}

function reorder(name, before) {
  if (!mayLeave()) return;
  const again = isSelected("page", name);
  arrange(() => call("POST", `/api/pages/${name}/move`, { version: deck.version, before }), () => {
    // Anything typed was given up when the question was answered.
    if (again) select({ kind: "page", index: name });
    else if (selected) select(selected, true);
    tell("Pages reordered.", false, deck.version);
  });
}

// One step among the tabs of the same kind, as they are shown.
function step(way) {
  closeMenus();
  const name = deck.page;
  const names = deck.pages.map((one) => one.name).filter((one) => one !== HOME);
  const sub = deck.pages.find((one) => one.name === name).sub;
  const alike = deck.pages.filter((one) => one.name !== HOME && one.sub === sub).map((one) => one.name);
  const other = alike[alike.indexOf(name) + way];
  if (!other) { tell(way < 0 ? "It is already the first it can be." : "It is already the last."); return; }
  reorder(name, way < 0 ? other : names[names.indexOf(other) + 1] ?? null);
}

function editPage() {
  closeMenus();
  if (isSelected("page", deck.page) || !mayLeave()) return;
  select({ kind: "page", index: deck.page });
}

function duplicatePage() {
  closeMenus();
  if (!mayLeave()) return;
  const name = deck.page;
  arrange(async () => {
    page = (await call("POST", `/api/pages/${name}/duplicate`, { version: deck.version })).name;
  }, () => {
    closeInspector();
    tell("Page duplicated.", false, deck.version);
  });
}

window.addEventListener("beforeunload", (event) => { if (dirty) event.preventDefault(); });

(async () => {
  try {
    const { signedIn } = await call("GET", "/api/session");
    if (signedIn) await showEditor();
    else showPairing();
  } catch (error) {
    status(error.message, "bad");
  }
})();
