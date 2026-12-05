"use strict";

const $ = (id) => document.getElementById(id);
const KEYS = 13;
const COLUMNS = 5;
const TURNABLE = { light: ["brightness", 5, "%"], media_player: ["volume", 5, "%"], climate: ["temperature", 0.5, "°"], cover: ["position", 10, "%"], fan: ["speed"], number: ["value"], input_number: ["value"] }; // no step: the entity says its own
const FORMS = { key: "key-form", dial: "dial-form", button: "button-form", window: "window-form", page: "page-form", fixed: "fixed-view", settings: "settings-view" };
const VIEWS = { clock: "Clock", playing: "Now playing", values: "Values" };
const VALUES = [1, 2, 3];
const STYLES = ["numbers", "arcs", "bars", "big"];
const PARTS = ["state", "icon", "label"]; // of a key, from the top as usually drawn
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
const half = new Set(); // the forms of the settings with changes not yet saved
let timer = null;
let previewTimer = null;
let nameCut = false; // the last preview could not show the whole name
let previewAsked = 0;
let previewProblem = ""; // the message the preview itself has put up
let iconTimer = null;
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
  $("status").textContent = text;
  $("status").className = kind || "";
}

/* --- signing in --- */

function showPairing() {
  clearTimeout(timer);
  deck = selected = opened = null;
  dirty = false;
  $("editor").hidden = true;
  $("editor").classList.remove("setup");
  $("signout").hidden = $("settings").hidden = true;
  $("pair").hidden = false;
  document.body.classList.remove("sheet");
  status("");
}

$("ask").addEventListener("click", async () => {
  $("pair-message").textContent = "";
  $("ask").disabled = true;
  try {
    const { seconds } = await call("POST", "/api/pair/request");
    $("ask").textContent = `Code on the deck for ${seconds} s`;
    $("code").focus();
    setTimeout(resetAsk, 5000);
  } catch (error) {
    $("pair-message").textContent = error.message;
    resetAsk();
  }
});

function resetAsk() {
  $("ask").disabled = false;
  $("ask").textContent = "Show the code on the deck";
}

$("code-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("pair-message").textContent = "";
  try {
    await call("POST", "/api/pair", { code: $("code").value.replace(/\s/g, "") });
    $("code").value = "";
    await showEditor();
  } catch (error) {
    $("pair-message").textContent = error.message;
  }
});

$("signout").addEventListener("click", async () => {
  await call("POST", "/api/signout").catch(() => {});
  showPairing();
});

/* --- the deck --- */

async function showEditor() {
  $("pair").hidden = true;
  $("editor").hidden = false;
  $("signout").hidden = $("settings").hidden = false;
  closeInspector();
  await refresh();
  await loadEntities();
}

const read = (name = page) => call("GET", `/api/deck?page=${encodeURIComponent(name)}`);

async function refresh() {
  clearTimeout(timer);
  try {
    const asked = page;
    const answer = await read();
    // An answer for a page that is no longer open is dropped; the next one is still asked.
    if (asked === page) {
      deck = answer;
      follow();
      if (entities.size === 0 && deck.ha === "online") await loadEntities();
    }
  } catch (error) {
    if (error.status === 401) return;
    status(error.message, "bad");
  }
  clearTimeout(timer);
  timer = setTimeout(refresh, 3000);
}

/* Bring the page in line with what the deck host has just answered. */
function follow() {
  if (deck.page !== page) { // the page is gone from the file
    page = deck.page;
    closeInspector();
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

function draw() {
  const states = { online: "Home Assistant connected", offline: "Home Assistant offline", starting: "Home Assistant starting" };
  const problems = { setup: "Not set up", token: "Token rejected" };
  const wrong = problems[deck.connection.problem];
  status(deck.deck ? wrong || states[deck.ha] : "Deck not connected", deck.deck && !wrong && deck.ha === "online" ? "ok" : "bad");
  $("banner").hidden = !deck.error;
  $("banner").textContent = deck.error ? `keys.yaml has an error, so nothing can be saved. ${deck.error}` : "";
  lockButtons();
  describeOrders();
  drawPages();
  $("note").textContent = deck.page === HOME
    ? "Choose a key, a button, a knob or the wide window to change it. A coloured corner or HOLD: hold 1 s."
    : "Dashed buttons and knobs are set on the first page. A coloured corner or HOLD: hold 1 s.";
  const grid = $("grid");
  if (!grid.children.length) build();
  for (const key of deck.keys) {
    const button = grid.children[key.index];
    const shown = `${deck.page} ${key.stamp || (key.binding ? "file" : "empty")}`;
    button.setAttribute("aria-pressed", String(isSelected("key", key.index) || isSelected("fixed", key.index)));
    button.setAttribute("aria-label", `Key ${key.index + 1}: ${key.binding ? nameOf(key.binding) : "empty"}`);
    if (button.dataset.shown === shown) continue;
    button.dataset.shown = shown;
    button.classList.toggle("filled", Boolean(key.stamp));
    if (key.stamp) {
      const image = new Image();
      image.alt = "";
      image.src = `/api/keys/${key.index}.png?page=${encodeURIComponent(deck.page)}&s=${key.stamp}`;
      image.draggable = false;
      button.replaceChildren(image);
    } else {
      button.textContent = "+";
    }
  }
  // "Undo" is only for the change that left the file as it is now.
  if (undoable && deck.version !== undoable) {
    undoable = null;
    $("undo").hidden = true;
  }
  drawWindow();
  drawControls("button", $("buttons"), deck.buttons);
  drawControls("dial", $("dials"), deck.dials);
  drawArrange();
}

function drawWindow() {
  const button = $("window");
  const { stamp, shows } = deck.window;
  button.setAttribute("aria-pressed", String(isSelected("window", 0)));
  button.setAttribute("aria-label", `Wide window: ${VIEWS[shows].toLowerCase()}`);
  const shown = `${deck.page} ${stamp || "clock"}`;
  if (button.dataset.shown === shown) return;
  button.dataset.shown = shown;
  if (stamp) {
    const image = new Image();
    image.alt = "";
    image.src = `/api/window.png?page=${encodeURIComponent(deck.page)}&s=${stamp}`;
    button.replaceChildren(image);
  } else {
    button.textContent = "Wide window: the deck's clock";
  }
}

function drawControls(kind, group, controls) {
  const word = kind === "dial" ? "Knob" : "Button";
  for (const control of controls) {
    const button = group.children[control.index];
    const binding = control.binding;
    const name = binding ? nameOf(binding) : `${word} ${control.index + 1}`;
    const inherited = deck.page !== HOME && !control.own && Boolean(binding);
    const held = Boolean(binding && binding.hold);
    const does = !binding ? "" : kind === "dial" ? dialDoes(binding) : "";
    const [glyph, title, detail, mark] = button.children;
    button.classList.toggle("empty", !binding);
    button.classList.toggle("inherited", inherited);
    button.setAttribute("aria-pressed", String(isSelected(kind, control.index)));
    const more = [does.replace("\n", ", "), held ? "hold 1 second" : "", inherited ? "set on the first page" : ""].filter(Boolean);
    button.setAttribute("aria-label", [`${word} ${control.index + 1}: ${binding ? name : "empty"}`, ...more].join(", "));
    glyph.textContent = control.glyph;
    title.textContent = name;
    detail.textContent = inherited ? [does, "from first page"].filter(Boolean).join("\n") : does;
    mark.textContent = "HOLD";
    mark.hidden = !held;
    button.title = binding ? [name, ...more].join(" · ") : "";
  }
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
  const id = binding.entity || binding.turn || binding.pressEntity;
  return (entities.get(id) || {}).name || id;
}

/* --- pages --- */

function drawPages() {
  const nav = $("pages");
  const adding = isSelected("page", ADD);
  const signature = JSON.stringify([deck.pages, deck.page, adding, Boolean(deck.version)]);
  if (nav.dataset.shown === signature) return;
  nav.dataset.shown = signature;
  const button = (text, kind, action, pressed) => {
    const made = document.createElement("button");
    made.type = "button";
    made.className = `small ${kind}`;
    made.textContent = text;
    if (pressed !== undefined) made.setAttribute("aria-pressed", String(pressed));
    made.addEventListener("click", action);
    return made;
  };
  const tab = (one) => {
    const made = button(one.sub ? `${one.title} ›` : one.title, "ghost tab", () => showPage(one.name), one.name === deck.page);
    made.dataset.page = one.name;
    if (one.sub) {
      const from = document.createElement("small");
      from.textContent = one.openedFrom.length ? `from ${one.openedFrom.join(", ")}` : "no key opens it";
      made.append(from);
    }
    dragTab(made, one);
    return made;
  };
  const edit = (name) => () => {
    if (isSelected("page", name) || !mayLeave()) return;
    select({ kind: "page", index: name });
  };
  const rounds = deck.pages.filter((one) => !one.sub).map(tab);
  const subs = deck.pages.filter((one) => one.sub).map(tab);
  if (subs.length) {
    const label = document.createElement("span");
    label.textContent = "Sub-pages:";
    subs.unshift(label);
  }
  const add = button("+ Page", "ghost add", edit(ADD), adding);
  add.disabled = !deck.version;
  const more = button("⋯", "ghost page-more", () => toggleMenu("page-menu", more));
  more.setAttribute("aria-label", `Rename, move or duplicate the page ${pageTitle(deck.page)}`);
  more.setAttribute("aria-haspopup", "true");
  more.setAttribute("aria-expanded", "false");
  more.disabled = !deck.version;
  const after = (list) => {
    const at = list.findIndex((made) => made.dataset.page === deck.page);
    if (at >= 0) list.splice(at + 1, 0, more);
    return list;
  };
  nav.replaceChildren(...after(rounds), add, ...after(subs));
  $("page-menu").hidden = true;
  const first = deck.page === HOME;
  $("page-left").hidden = $("page-right").hidden = first;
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

function build() {
  const choose = (kind, index) => () => {
    if (moving) {
      if (kind !== moving.kind) tell(`Choose a ${NAMES[moving.kind]} for it, or press ${moving.how === "copy" ? "Done" : "Cancel"}`, true);
      else if (moving.how === "move") { if (mayLeave()) moveTo(moving, index); }
      else if (!(kind === "key" && deck.keys[index].fixed) && !(moving.page === deck.page && moving.index === index)) pasteTo(kind, index);
      return;
    }
    if (!isSelected(kind, index) && !mayLeave()) return;
    select({ kind, index });
  };
  for (let index = 0; index < KEYS; index++) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "key";
    button.addEventListener("click", choose("key", index));
    dragControl(button, "key", index);
    $("grid").append(button);
  }
  const wide = document.createElement("button");
  wide.type = "button";
  wide.id = "window";
  wide.className = "window";
  wide.addEventListener("click", choose("window", 0));
  $("grid").append(wide);
  for (const [kind, group, count] of [["button", $("buttons"), deck.buttons.length], ["dial", $("dials"), deck.dials.length]]) {
    for (let index = 0; index < count; index++) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "control";
      button.append(document.createElement("i"), document.createElement("span"), document.createElement("em"), document.createElement("b"));
      button.firstChild.setAttribute("aria-hidden", "true");
      button.addEventListener("click", choose(kind, index));
      dragControl(button, kind, index);
      group.append(button);
    }
  }
}

function isSelected(kind, index) {
  return Boolean(selected) && selected.kind === kind && selected.index === index;
}

function mayLeave() {
  return !dirty || window.confirm("Discard the changes you have not saved?");
}

async function loadEntities() {
  try {
    const list = await call("GET", "/api/entities");
    entities = new Map(list.map((entity) => [entity.id, entity]));
    const options = (wanted) => wanted.map((entity) => {
      const option = document.createElement("option");
      option.value = entity.id;
      option.label = entity.name;
      return option;
    });
    $("entities").replaceChildren(...options(list));
    $("turnables").replaceChildren(...options(list.filter((entity) => entity.domain in TURNABLE)));
    const all = await call("GET", "/api/entities?read=1");
    readables = new Map(all.map((entity) => [entity.id, entity]));
    $("readables").replaceChildren(...options(all));
    describe();
    if (selected && selected.kind === "settings") describeBehaviour();
    if (deck) draw();
  } catch { /* the status line already tells */ }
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
  nameCut = false; // until its own preview says otherwise
  version = deck.version;
  if (!again) forgetRestore();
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
  describe();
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
    fillDoes("", binding);
    fillKnobs(binding);
    $("adjust").value = binding.adjust || "";
    $("entity").value = binding.entity;
    $("label").value = binding.label;
    fillIcon("icon", binding);
    for (const id of ["preview", "thumb-tile", "thumb-gauge", "held-preview"]) show(id, null);
    $("style-hint").textContent = "";
    document.querySelector("input[name=style][value=gauge]").disabled = false;
    for (const one of $("key-form").querySelectorAll("details")) if (!again) one.open = false;
    document.querySelector(`input[name=style][value="${binding.style}"]`).checked = true;
    setHold("", binding.hold);
    fillParts(binding.order || [], binding.hide || []);
    $("key-form").querySelector(".remove").hidden = !opened;
  },
  dial(index) {
    opened = deck.dials[index].binding;
    const binding = opened || { turn: "", step: null, press: "same", pressEntity: "", label: "", icon: "", hold: false, customIcon: false };
    $("title").textContent = `Knob ${index + 1}`;
    $("where").textContent = pageTitle(deck.page);
    $("turn").value = binding.turn;
    $("step").value = binding.step ?? "";
    $("dial-adjust").value = binding.adjust || "";
    document.querySelector(`input[name=press][value="${binding.press}"]`).checked = true;
    $("press-entity").value = binding.pressEntity;
    $("dial-label").value = binding.label;
    fillIcon("dial-icon", binding);
    setHold("dial-", binding.hold);
    fillScope("dial", "knob", deck.dials[index]);
  },
  button(index) {
    opened = deck.buttons[index].binding;
    const binding = opened || { entity: "", page: "", label: "", hold: false };
    $("title").textContent = `Button ${index + 1}`;
    $("where").textContent = pageTitle(deck.page);
    fillDoes("button-", binding);
    $("button-entity").value = binding.entity;
    $("button-label").value = binding.label;
    setHold("button-", binding.hold);
    fillScope("button", "button", deck.buttons[index]);
  },
  window(index, again) {
    const settings = deck.window;
    const further = deck.page !== HOME;
    opened = null;
    $("title").textContent = "Wide window";
    $("where").textContent = pageTitle(deck.page);
    for (const box of document.querySelectorAll("input[name=view]")) box.checked = settings.views.includes(box.value);
    $("player").dataset.signature = "";
    $("player").dataset.wanted = settings.player;
    choices("preferred", [["", "No preference"], ...Object.entries(VIEWS)], settings.preferred);
    $("own-part").hidden = !further;
    $("own").checked = settings.own;
    for (const number of VALUES) {
      const value = settings.values[number - 1] || { entity: "", label: "" };
      $(`value-${number}`).value = value.entity;
      $(`value-${number}-label`).value = value.label;
      $(`value-${number}-min`).value = value.min ?? "";
      $(`value-${number}-max`).value = value.max ?? "";
      if (!again) $(`value-${number}`).closest("details").open = false;
    }
    $("style-same").hidden = !further;
    const style = settings.style || (further ? "" : "numbers");
    document.querySelector(`input[name=values-style][value="${style}"]`).checked = true;
    // Shown first: what the window has now, or the values if that is only the clock.
    if (!again) document.querySelector(`input[name=show][value="${settings.shows === "clock" && settings.values.length ? "values" : settings.shows}"]`).checked = true;
    for (const id of ["window-preview", ...STYLES.map((one) => `thumb-${one}`)]) show(id, null);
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
    $("page-title").value = found ? found.named : "";
    $("page-title").placeholder = name === HOME ? "Home" : found ? found.name : "For example Media";
    $("page-title-hint").textContent = name === HOME ? "The first page. Empty: Home" : "";
    document.querySelector(`input[name=kind][value="${found && found.sub ? "sub" : ""}"]`).checked = true;
    $("page-kind").hidden = name === HOME;
    $("page-icon").value = found ? found.icon : "";
    if (found && found.icon) knownIcons.add(found.icon);
    $("page-icons").replaceChildren();
    const dot = found ? found.dot : true;
    const mode = dot === true ? "auto" : dot === false ? "off" : "chosen";
    document.querySelector(`input[name=dot][value=${mode}]`).checked = true;
    fillDot(Array.isArray(dot) ? dot : []);
    form.querySelector(".remove").hidden = !found || name === HOME;
    form.querySelector(".save").textContent = found ? "Save" : "Add page";
  },
  settings() {
    const { url, hasToken, problem } = deck.connection;
    const setup = $("editor").classList.contains("setup");
    opened = null;
    $("title").textContent = !setup ? "Settings" : problem === "token" ? "Home Assistant rejected the token" : "Connect to Home Assistant";
    $("setup-intro").hidden = !setup;
    $("setup-intro").textContent = problem === "token"
      ? "Create a new long-lived access token in your Home Assistant profile, under Security, and paste it here. The deck waits until you do."
      : "Create a long-lived access token in your Home Assistant profile, under Security, and paste it here.";
    if (!half.has("connection-form")) { // what is being typed stays
      $("url").value = url;
      $("token").value = "";
    }
    $("token").placeholder = hasToken && !problem ? "Saved. Type a new one to replace it" : "Paste a long-lived access token";
    if (!half.has("behaviour-form")) fillBehaviour();
    fillBrightness();
  },
};

const chosen = (name) => document.querySelector(`input[name=${name}]:checked`).value;

function choices(id, list, wanted) {
  $(id).replaceChildren(...list.map(([value, text]) => new Option(text, value)));
  $(id).value = list.some(([value]) => value === wanted) ? wanted : list.length ? list[0][0] : "";
}

// What a key or a button does: act on an entity, open a sub-page or change page.
function fillDoes(prefix, binding) {
  const others = deck.pages.filter((one) => one.name !== deck.page);
  const subs = others.filter((one) => one.sub).map((one) => [one.name, one.title]);
  const moves = [...Object.entries(MOVES), ...others.filter((one) => !one.sub).map((one) => [one.name, one.title])];
  const target = binding.page || "";
  const known = deck.pages.find((one) => one.name === target);
  const mode = !target ? "entity" : known && known.sub ? "sub" : "page";
  if (mode === "page" && !moves.some(([value]) => value === target)) moves.push([target, pageTitle(target)]);
  if (mode === "sub" && !subs.some(([value]) => value === target)) subs.push([target, pageTitle(target)]);
  document.querySelector(`input[name=${prefix}does][value=${mode}]`).checked = true;
  choices(`${prefix}sub-target`, subs, target);
  choices(`${prefix}page-target`, moves, target);
  $(`${prefix}sub-hint`).textContent = subs.length ? "" : "There is no sub-page yet. Add one with + Page.";
  const action = $(`${prefix}service`);
  action.dataset.signature = "";
  action.dataset.wanted = binding.service || "";
}

function fillScope(kind, word, control) {
  const further = deck.page !== HOME;
  const note = $(`${kind}-own`);
  note.hidden = !further;
  note.textContent = control.own
    ? "Set for this page only. Removing it brings back what the first page has."
    : control.binding
      ? "The same as on the first page. Saving here changes only this page."
      : "Saving here adds it to this page only.";
  const remove = $(FORMS[kind]).querySelector(".remove");
  remove.textContent = further ? "Remove from this page" : `Remove ${word}`;
  remove.hidden = further ? !control.own : !opened;
}

// The actions offered for the chosen entity, and the one written by hand if any.
function services(prefix, entity, id) {
  const select = $(`${prefix}service`);
  const written = opened && opened.entity === id ? opened.service || "" : "";
  const list = [...((entity && entity.actions) || [])];
  if (written && !list.some((one) => one.service === written)) list.push({ service: written, text: `As written in keys.yaml (${written})`, risk: entity && entity.risk });
  const signature = `${id}|${list.map((one) => one.service).join()}`;
  if (select.dataset.signature !== signature) {
    select.dataset.signature = signature;
    // Kept through other entities, and through the half-typed ids between them.
    choices(select.id, list.map((one) => [one.service, one.text]), select.dataset.wanted);
  }
  $(`${prefix}service-part`).hidden = !list.length;
  const picked = list.find((one) => one.service === select.value);
  return entity && picked ? { ...entity, risk: picked.risk } : entity;
}

function describeDoes(prefix, what) {
  const mode = chosen(`${prefix}does`);
  for (const part of ["entity", "sub", "page"]) $(`${prefix}${part}-part`).hidden = part !== mode;
  $(`${prefix}entity-extras`).hidden = mode !== "entity";
  const id = $(`${prefix}entity`).value.trim();
  const entity = entityHint(`${prefix}entity`, `${prefix}entity-hint`);
  const acting = services(prefix, entity, id);
  holdHint(prefix, acting, what);
  if (mode === "entity") {
    const action = $(`${prefix}service`);
    const picked = entity && entity.actions.find((one) => one.service === action.value);
    return (picked && picked.label) || (entity ? entity.name : "");
  }
  const target = $(`${prefix}${mode}-target`);
  return target.value ? target.selectedOptions[0].text : "";
}

function describeOrders() {
  const text = deck.commands === true ? "Automations can reach the deck."
    : deck.commands === false ? "Automations cannot reach the deck: the token's user is not an administrator. Everything else works."
    : "Known once the deck is connected to Home Assistant.";
  if ($("orders-state").textContent !== text) $("orders-state").textContent = text;
  $("orders-state").classList.toggle("bad", deck.commands === false);
}

function fillBrightness() {
  if (document.activeElement === $("brightness")) return;
  $("brightness").value = deck.brightness ?? 100;
  $("brightness-value").textContent = deck.brightness === null ? "not set" : `${deck.brightness}%`;
}

/* --- screen rest and automatic pages --- */

function fillBehaviour() {
  const { standby, homeAfter, rules } = deck.behaviour;
  const rest = standby || { after: 5, dim: 20, offAfter: 15, hours: "", entity: "", state: "on" };
  const [from = "", to = ""] = rest.hours ? rest.hours.split("-") : [];
  $("rest").checked = Boolean(standby);
  $("rest-after").value = rest.after ?? "";
  $("rest-off").value = rest.offAfter ?? "";
  $("rest-dim").value = rest.dim;
  $("quiet-from").value = from;
  $("quiet-to").value = to;
  $("quiet-entity").value = rest.entity;
  $("quiet-state").value = rest.state;
  $("home-after").value = homeAfter ?? "";
  $("knob-seconds").value = deck.behaviour.knobSeconds;
  $("rules").replaceChildren();
  for (const rule of rules) addRule(rule);
  describeBehaviour();
}

function addRule(rule) {
  const row = $("rule-template").content.firstElementChild.cloneNode(true);
  const select = row.querySelector(".rule-page");
  select.replaceChildren(...deck.pages.map((one) => new Option(one.title, one.name)));
  select.value = rule.page;
  row.querySelector(".rule-entity").value = rule.entity;
  row.querySelector(".rule-state").value = rule.state;
  row.querySelector(".rule-remove").addEventListener("click", () => {
    row.remove();
    $("add-rule").focus();
    behaviourEdited();
  });
  $("rules").append(row);
  return row;
}

function watchedHint(id) {
  const entity = readables.get(id);
  if (entity) return `${entity.name || id} (${entity.domain})`;
  return id && readables.size ? "Not among the suggested entities: check the id" : "";
}

function describeBehaviour() {
  $("rest-part").hidden = !$("rest").checked;
  $("rest-dim-value").textContent = `${$("rest-dim").value}%`;
  const quiet = $("quiet-entity").value.trim();
  $("quiet-entity-hint").textContent = watchedHint(quiet);
  $("quiet-state-part").hidden = !quiet;
  [...$("rules").children].forEach((row, at) => {
    row.setAttribute("aria-label", `Rule ${at + 1}`);
    row.querySelector(".rule-hint").textContent = watchedHint(row.querySelector(".rule-entity").value.trim());
  });
}

// What is written in a box for minutes: empty is never; anything unreadable is refused by the server.
const minutes = (input) => (input.validity.badInput ? -1 : input.value === "" ? null : Number(input.value));

function behaviourForm() {
  const from = $("quiet-from").value;
  const to = $("quiet-to").value;
  return {
    standby: !$("rest").checked ? null : {
      after: minutes($("rest-after")),
      dim: Number($("rest-dim").value),
      offAfter: minutes($("rest-off")),
      hours: from || to ? `${from}-${to}` : "",
      entity: $("quiet-entity").value.trim(),
      state: $("quiet-state").value,
    },
    homeAfter: minutes($("home-after")),
    // Empty is the usual ten seconds.
    knobSeconds: $("knob-seconds").validity.badInput ? -1 : Number($("knob-seconds").value || 10),
    rules: [...$("rules").children].map((row) => ({
      entity: row.querySelector(".rule-entity").value.trim(),
      state: row.querySelector(".rule-state").value,
      page: row.querySelector(".rule-page").value,
    })),
  };
}

function behaviourEdited() {
  $("behaviour-form").dispatchEvent(new Event("input"));
}

function fillIcon(id, binding) {
  $(id).value = binding.icon;
  if (binding.icon) knownIcons.add(binding.icon);
  $(`${id}-hint`).textContent = binding.customIcon ? "An image file is set in keys.yaml. It stays unless you choose an icon here." : "";
  $(`${id}s`).replaceChildren();
}

function closeInspector() {
  selected = opened = null;
  half.clear();
  dirty = false;
  $("title").textContent = "Nothing chosen";
  $("where").textContent = "";
  $("key-preview").hidden = $("screen").hidden = true;
  closeMenus();
  for (const id of Object.values(FORMS)) $(id).hidden = true;
  $("inspector").classList.remove("open");
  document.body.classList.remove("sheet");
}

$("close").addEventListener("click", () => {
  if (!mayLeave()) return;
  closeInspector();
  draw();
});

for (const id of ["settings", "settings-below"]) {
  $(id).addEventListener("click", () => {
    if (!deck || (selected && selected.kind === "settings") || !mayLeave()) return;
    select({ kind: "settings" });
  });
}

/* --- what the panel says about the choices --- */

function entityHint(input, hint) {
  const id = $(input).value.trim();
  const entity = entities.get(id);
  let text = "";
  if (entity) text = `${entity.name || id} (${entity.domain})`;
  else if (id && entities.size) text = "Home Assistant has no entity with this id that can be used here";
  $(hint).textContent = text;
  return entity;
}

const held = (prefix) => document.querySelector(`input[name=${prefix}press-how]:checked`).value === "hold";

function setHold(prefix, on) {
  document.querySelector(`input[name=${prefix}press-how][value="${on ? "hold" : ""}"]`).checked = true;
}

function holdHint(prefix, entity, what) {
  const shows = entity && ["number", "input_number"].includes(entity.domain);
  const text = shows
    ? "A number only shows its value: pressing does nothing. Turn a knob to set it."
    : entity && entity.risk
    ? `Choose Hold here (${entity.risk}): a ${what} that acts at once is refused.`
    : held(prefix) ? "The same action, only after 1 second of holding, so it is not run by mistake. There is no second action."
      : "Runs as soon as it is pressed.";
  $(`${prefix}hold-hint`).textContent = text;
}

// The media players to choose from, keeping one that Home Assistant does not list now.
function players() {
  const select = $("player");
  const wanted = select.dataset.wanted || "";
  const list = [...entities.values()].filter((entity) => entity.domain === "media_player").map((entity) => [entity.id, entity.name || entity.id]);
  if (wanted && !list.some(([id]) => id === wanted)) list.push([wanted, wanted]);
  const signature = JSON.stringify(list);
  if (select.dataset.signature === signature) return;
  select.dataset.signature = signature;
  choices("player", [["", "None"], ...list], wanted);
}

function describeWindow() {
  players();
  const playing = document.querySelector("input[name=view][value=playing]").checked;
  $("player-hint").textContent = playing && !$("player").value ? "Choose one, or there is never a track to show" : "Whose track is shown";
  const mine = deck.page === HOME || $("own").checked;
  const style = chosen("values-style") || "";
  for (const number of VALUES) {
    const input = $(`value-${number}`);
    const label = $(`value-${number}-label`);
    const id = input.value.trim();
    const entity = readables.get(id);
    input.disabled = label.disabled = !mine;
    $(`value-${number}-more`).hidden = !id;
    const range = $(`value-${number}-min`).closest(".range");
    range.hidden = style === "numbers";
    for (const limit of range.querySelectorAll("input")) limit.disabled = !mine;
    label.placeholder = (entity && entity.name) || "The one from Home Assistant";
    $(`value-${number}-hint`).textContent = entity ? `${entity.name || id} (${entity.domain})` : id && readables.size ? "Home Assistant has no entity with this id that can be shown here" : "";
    const limits = [$(`value-${number}-min`).value, $(`value-${number}-max`).value];
    const level = style !== "numbers" && limits.some((one) => one !== "") ? ` · ${limits.map((one) => one || "auto").join(" to ")}` : "";
    $(`value-${number}-sum`).textContent = !mine ? "as on the first page" : id ? `${label.value || label.placeholder}${level}` : "empty";
  }
  $("values-style-hint").textContent = style === "big" ? "Only value 1 is shown"
    : style === "numbers" ? "" : "A level needs a minimum and a maximum: percentages and temperatures have usual ones";
}

function describe() {
  if (!deck) return;
  if (selected && selected.kind === "window") describeWindow();
  if (selected && selected.kind === "page") describePage();
  describeParts();
  $("label").placeholder = describeDoes("", "key");
  offerAdjust("adjust", $("entity").value.trim(), chosen("does") === "entity" && chosen("style") === "gauge");
  describeKnobs();
  describeName();
  $("naming-sum").textContent = `${$("label").value || $("label").placeholder || "automatic"} · ${$("icon").value ? "chosen icon" : "automatic icon"}`;
  $("button-label").placeholder = describeDoes("button-", "button");

  const press = document.querySelector("input[name=press]:checked").value;
  const turned = entityHint("turn", "turn-hint");
  const kind = TURNABLE[$("turn").value.trim().split(".")[0]];
  const colour = offerAdjust("dial-adjust", $("turn").value.trim());
  const what = colour ? "colour temperature" : kind && kind[0];
  if (turned && kind) $("turn-hint").textContent = `${turned.name || turned.id}: turning sets the ${what}`;
  else if (turned) $("turn-hint").textContent = "A knob can only adjust lights, fans, numbers, media players, thermostats and covers";
  $("step").placeholder = colour ? "Default: 100 K" : !kind ? "Default" : kind[1] ? `Default: ${kind[1]}${kind[2]}` : "Default: the entity's own";
  $("dial-label").placeholder = turned ? turned.name : "";
  $("press-other").hidden = press !== "other";
  const other = entityHint("press-entity", "press-hint");
  const pushed = press === "other" ? other : press === "same" ? turned : null;
  holdHint("dial-", pushed, "push");
  $("dial-hold-part").hidden = press === "none";
}

/* --- the dot of a page --- */

function addDotRow(value = "") {
  const input = document.createElement("input");
  input.value = value;
  input.setAttribute("list", "readables");
  input.setAttribute("aria-label", `Entity ${$("dot-entities").children.length + 1} that lights the dot`);
  input.placeholder = "Type a name or an id";
  input.autocomplete = "off";
  input.autocapitalize = "off";
  input.spellcheck = false;
  $("dot-entities").append(input);
}

// One field for each chosen entity, and an empty one for the next.
function fillDot(ids) {
  $("dot-entities").replaceChildren();
  for (const id of [...ids, ""]) addDotRow(id);
}

function dotChosen() {
  return [...new Set([...$("dot-entities").children].map((input) => input.value.trim()).filter(Boolean))];
}

function describePage() {
  const mode = chosen("dot");
  const found = deck.pages.find((one) => one.name === selected.index);
  $("dot-part").hidden = mode !== "chosen";
  let text = "No dot on the keys that open this page.";
  if (mode === "chosen") {
    const unknown = readables.size ? dotChosen().filter((id) => !readables.has(id)) : [];
    text = unknown.length
      ? `Home Assistant has no entity ${unknown.join(", ")}`
      : "Lit while one of these is on. A cover counts while not closed, a number or sensor above zero. Empty a field to drop it.";
  } else if (mode === "auto") {
    text = "Lit while a light, switch, fan, playing media or working thermostat is on, here or in a sub-page opened from here.";
    if (found && found.dot === true) {
      const names = found.watched.map((id) => (readables.get(id) || {}).name || id);
      text += names.length ? ` It counts: ${names.join(", ")}.` : " Nothing on this page counts yet.";
    }
  }
  $("dot-hint").textContent = text;
}

$("dot-entities").addEventListener("input", () => {
  const last = $("dot-entities").lastElementChild;
  if (last.value.trim()) addDotRow();
});

// Choosing begins from what counts by itself.
document.querySelector("input[name=dot][value=chosen]").addEventListener("change", () => {
  const found = deck.pages.find((one) => one.name === selected.index);
  if (found && found.dot === true && !dotChosen().length) fillDot(found.watched);
  describePage();
});

/* --- the knobs a key takes when touched --- */

const KNOBS = [0, 1, 2];
const PARAMETERS = { brightness: "Brightness", color_temp: "Colour temperature", color: "Colour", effect: "Effect", speed: "Speed", preset: "Preset", temperature: "Temperature", mode: "Mode", fan_mode: "Fan", volume: "Volume", track: "Track, next or previous", source: "Source" };
const TUNABLE = ["light", "fan", "climate", "media_player"];
const ACTIVATE = {
  first: "Off: the touch switches it on and takes the knobs. On: the first touch takes them, the second switches it off.",
  every: "Every touch does the action and takes the knobs.",
  turning_on: "The knobs are taken when the touch switches it on. Switching it off gives them back.",
  only: "The touch takes the knobs without acting. Press one of them to do the action.",
};
// A player is not switched on by its usual action: it plays.
const ACTIVATE_PLAYER = {
  first: "Not playing: the touch plays and takes the knobs. Playing: the first touch takes them, the second pauses.",
  turning_on: "The knobs are taken when the touch starts playing. Pausing gives them back.",
};
// Next track, volume up and the like: they neither start nor pause anything.
const ACTIVATE_COMMAND = {
  first: "Not playing: the touch does the action and takes the knobs. Playing: the first touch takes them, the second does the action.",
  turning_on: "This action never starts the player, so the knobs would not be taken: choose another.",
};

function fillKnobs(binding) {
  for (const number of KNOBS) {
    const select = $(`knob-${number}`);
    select.dataset.signature = "";
    select.dataset.wanted = (binding.knobs && binding.knobs[number]) || "";
    select.replaceChildren();
  }
  $("activate").value = binding.activate || "first";
}

// Offered for lamps, fans, thermostats and players that have something to adjust, and kept where
// the file says so.
function describeKnobs() {
  const id = $("entity").value.trim();
  const entity = entities.get(id);
  const kind = id.split(".")[0];
  const written = opened && opened.entity.split(".")[0] === kind;
  const wanted = KNOBS.map((number) => $(`knob-${number}`).dataset.wanted || "");
  let offered = TUNABLE.includes(kind) ? (entity && entity.knobs) || [] : [];
  if (written) offered = [...new Set([...offered, ...Object.values(opened.knobs || {})])];
  $("knobs-part").hidden = chosen("does") !== "entity" || !offered.length;
  for (const number of KNOBS) {
    const select = $(`knob-${number}`);
    const signature = offered.join();
    if (select.dataset.signature !== signature) {
      select.dataset.signature = signature;
      choices(select.id, [["", "As on the page"], ...offered.map((one) => [one, PARAMETERS[one] || one])], wanted[number]);
    }
  }
  const taken = KNOBS.map((number) => $(`knob-${number}`).value).filter(Boolean);
  $("knobs-sum").textContent = taken.map((one) => PARAMETERS[one] || one).join(", ") || "none";
  $("activate-part").hidden = !taken.length;
  $("activate").disabled = held("");
  const words = kind !== "media_player" ? {} : $("service").value ? ACTIVATE_COMMAND : ACTIVATE_PLAYER;
  $("activate-hint").textContent = held("")
    ? "Hold 1 s is chosen: a touch only takes the knobs, holding does the action."
    : words[$("activate").value] || ACTIVATE[$("activate").value];
  $("mode-hint").hidden = !taken.includes("mode");
  $("mode-hint").textContent = `A mode that switches the thermostat on waits until its knob is ${held("") ? "held 1 s" : "pressed"}.`;
}

// A parameter is on one knob: choosing it again moves it.
for (const number of KNOBS) {
  $(`knob-${number}`).addEventListener("input", () => {
    const select = $(`knob-${number}`);
    select.dataset.wanted = select.value;
    for (const other of KNOBS) {
      const one = $(`knob-${other}`);
      if (other !== number && select.value && one.value === select.value) one.value = one.dataset.wanted = "";
    }
  });
}

function readKnobs() {
  if ($("knobs-part").hidden) return { knobs: null, activate: null };
  const knobs = Object.fromEntries(KNOBS.map((number) => [number, $(`knob-${number}`).value]).filter(([, value]) => value));
  return { knobs, activate: Object.keys(knobs).length ? $("activate").value : null };
}

// Offered for lamps that have a colour temperature; says whether it is the one chosen.
function offerAdjust(id, typed, wanted = true) {
  const entity = entities.get(typed);
  // A lamp Home Assistant does not list now keeps what was chosen for it.
  const may = entity ? entity.colorTemp : typed.startsWith("light.") && $(id).value;
  $(`${id}-part`).hidden = !(wanted && may);
  return chosenAdjust(id) === "color_temp";
}

const chosenAdjust = (id) => ($(`${id}-part`).hidden ? "" : $(id).value);

function readDoes(prefix) {
  const mode = chosen(`${prefix}does`);
  if (mode !== "entity") return { entity: "", page_to: $(`${prefix}${mode}-target`).value, hold: false };
  return {
    entity: $(`${prefix}entity`).value.trim(),
    service: $(`${prefix}service-part`).hidden ? null : $(`${prefix}service`).value,
    hold: held(prefix),
  };
}

const READ = {
  key() {
    const does = readDoes("");
    return {
      ...does,
      label: $("label").value,
      icon: iconValue("icon"),
      style: does.page_to === undefined ? chosen("style") : "",
      adjust: does.page_to === undefined ? chosenAdjust("adjust") : "",
      ...(does.page_to === undefined ? readKnobs() : {}),
      hide: partRows().filter((row) => !row.querySelector("input").checked).map((row) => row.dataset.part),
      order: partRows().map((row) => row.dataset.part),
    };
  },
  dial() {
    const press = document.querySelector("input[name=press]:checked").value;
    return {
      turn: $("turn").value.trim(),
      step: $("step").value === "" ? null : Number($("step").value),
      adjust: chosenAdjust("dial-adjust"),
      press,
      pressEntity: press === "other" ? $("press-entity").value.trim() : "",
      label: $("dial-label").value,
      icon: iconValue("dial-icon"),
      hold: press !== "none" && held("dial-"),
    };
  },
  button() {
    return { ...readDoes("button-"), label: $("button-label").value };
  },
  window() {
    const checked = [...document.querySelectorAll("input[name=view]:checked")].map((box) => box.value);
    // The order written in the file stays; a view switched on goes last.
    const kept = deck.window.views.filter((view) => checked.includes(view));
    const limit = (id) => ($(id).value === "" ? null : Number($(id).value));
    const values = VALUES.map((number) => ({
      entity: $(`value-${number}`).value.trim(),
      label: $(`value-${number}-label`).value,
      icon: iconOf($(`value-${number}`).value.trim()),
      min: limit(`value-${number}-min`),
      max: limit(`value-${number}-max`),
    }));
    return {
      views: [...kept, ...checked.filter((view) => !kept.includes(view))],
      player: $("player").value,
      preferred: $("preferred").value,
      style: chosen("values-style"),
      values: deck.page === HOME || $("own").checked ? values.filter((value) => value.entity) : null,
    };
  },
  page() {
    const mode = chosen("dot");
    return {
      title: $("page-title").value,
      sub: selected.index !== HOME && chosen("kind") === "sub",
      icon: $("page-icon").value.trim(),
      dot: mode === "chosen" ? dotChosen() : mode === "auto",
    };
  },
};

// An icon written for a value in keys.yaml stays with it: the editor has no field for it.
function iconOf(entity) {
  const found = deck.window.values.find((value) => value.entity === entity);
  return (found && found.icon) || null;
}

function iconValue(id) {
  const custom = opened && opened.customIcon && !$(id).value;
  return custom ? null : $(id).value.trim();
}

function say(text, done, form = currentForm()) {
  for (const message of document.querySelectorAll("#inspector .message")) message.textContent = "";
  const message = form && form.querySelector(".message");
  if (!message) return;
  message.textContent = text;
  message.className = done ? "message done" : "message";
}

function shownMessage() {
  const form = currentForm();
  return form ? form.querySelector(".message").textContent : "";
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
  const entity = entities.get($("entity").value.trim());
  const number = entity && ["number", "input_number"].includes(entity.domain);
  if (number && !$("service").value) return "A number is always drawn as a level.";
  const name = (entity && entity.name) || "This";
  if (level === "never") return `${name} has no level to show here.${wanted ? " The key stays as Icon." : ""}`;
  if (level === "later") return `No level right now (off or not reported): the key looks like Icon until there is one.`;
  return "Level draws the value with a bar: brightness, speed, volume, temperature or position.";
}

// What the Name field means, or that the key cannot show all of the name.
function describeName(cut = nameCut) {
  if (cut && !nameCut) $("naming").open = true;
  nameCut = cut;
  const usual = chosen("does") === "entity" ? "Empty: the name from Home Assistant, or of the action" : "Empty: the name of where it goes";
  $("label-hint").textContent = cut ? "The name is cut on the key: type a shorter label here" : usual;
  $("label-hint").classList.toggle("bad", cut);
}

function preview(delay = 350) {
  clearTimeout(previewTimer);
  previewTimer = setTimeout(async () => {
    if (!selected || selected.kind !== "key") return;
    const index = selected.index;
    const body = READ.key();
    // Text still being searched is not an icon yet: draw the default meanwhile.
    if (body.icon && !knownIcons.has(body.icon)) body.icon = "";
    if (!body.entity && !body.page_to) {
      for (const id of ["preview", "thumb-tile", "thumb-gauge", "held-preview"]) show(id, null);
      describeName(false);
      document.querySelector("input[name=style][value=gauge]").disabled = false;
      $("style-hint").textContent = "";
      return;
    }
    const asked = ++previewAsked;
    const still = () => isSelected("key", index) && asked === previewAsked;
    const ask = (more) => drawn("/api/preview", { index, page: deck.page, ...body, ...more });
    try {
      if (body.page_to) {
        const face = await ask({});
        if (still()) {
          show("preview", face.picture);
          describeName(face.cut);
        }
      } else {
        const [tile, gauge, waiting] = await Promise.all([ask({ style: "" }), ask({ style: "gauge" }), body.hold ? ask({ held: true }) : null]);
        if (!still()) return;
        const wanted = body.style === "gauge";
        show("preview", (wanted ? gauge : tile).picture);
        describeName((wanted ? gauge : tile).cut);
        show("thumb-tile", tile.picture);
        show("thumb-gauge", gauge.picture);
        show("held-preview", waiting && waiting.picture);
        // Not offered where there will never be a level; one already written can still be undone.
        document.querySelector("input[name=style][value=gauge]").disabled = gauge.level === "never" && !wanted;
        $("style-hint").textContent = levelHint(gauge.level, wanted);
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
    const view = chosen("show");
    // Limits being typed may not make sense yet.
    const body = { view, values: form.values, player: form.player, style: form.style };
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
    STYLES.forEach((style, at) => show(`thumb-${style}`, faces[at] && faces[at].picture));
  }, delay);
}

function edited(id) {
  if (selected && selected.kind === "settings") half.add(id);
  dirty = true;
  disarm();
  say("");
  describe();
  if (id === "behaviour-form") describeBehaviour();
  if (selected && selected.kind === "key") preview();
  if (selected && selected.kind === "window") previewWindow();
}

// Choosing something that can open or unlock turns the long press on.
function suggestHold(input, prefix, applies = () => true) {
  $(input).addEventListener("input", () => {
    if (!applies()) return;
    const entity = entities.get($(input).value.trim());
    if (entity && entity.risk) setHold(prefix, true);
  });
}
suggestHold("entity", "");
suggestHold("button-entity", "button-");
for (const prefix of ["", "button-"]) {
  $(`${prefix}service`).addEventListener("input", () => {
    $(`${prefix}service`).dataset.wanted = $(`${prefix}service`).value;
    const entity = entities.get($(`${prefix}entity`).value.trim());
    const picked = entity && entity.actions.find((one) => one.service === $(`${prefix}service`).value);
    if (picked && picked.risk) setHold(prefix, true);
  });
}
suggestHold("press-entity", "dial-");
suggestHold("turn", "dial-", () => document.querySelector("input[name=press]:checked").value === "same");

$("player").addEventListener("input", () => { $("player").dataset.wanted = $("player").value; });
// A step written for brightness means something else in kelvin, and the other way round.
$("dial-adjust").addEventListener("input", () => { $("step").value = ""; });


for (const id of ["key-form", "dial-form", "button-form", "window-form", "page-form", "behaviour-form", "connection-form"]) {
  $(id).addEventListener("input", (event) => {
    // Choosing which view to look at changes nothing.
    if (event.target.name === "show") previewWindow(0);
    else edited(id);
  });
}

for (const id of ["icon", "dial-icon", "page-icon"]) {
  $(id).addEventListener("input", () => {
    clearTimeout(iconTimer);
    iconTimer = setTimeout(() => searchIcons(id), 300);
  });
}

async function searchIcons(id) {
  const text = $(id).value.trim();
  const list = $(`${id}s`);
  if (text.length < 2) { list.replaceChildren(); return; }
  const found = await call("GET", `/api/icons?q=${encodeURIComponent(text)}`).catch(() => []);
  if (text !== $(id).value.trim()) return;
  for (const icon of found) knownIcons.add(icon.name);
  if (knownIcons.has(text)) preview(0);
  list.replaceChildren(...found.map((icon) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = icon.glyph;
    button.title = icon.name;
    button.setAttribute("aria-label", icon.name);
    button.addEventListener("click", () => {
      $(id).value = icon.name;
      list.replaceChildren();
      edited();
    });
    return button;
  }));
}

/* --- saving --- */

function lockButtons() {
  for (const button of document.querySelectorAll("#inspector .save, #inspector .remove, #pages .add, #pages .page-more, #page-menu button, #undo, #restore-pick")) {
    button.disabled = writing || !deck || !deck.version;
  }
  if (deck) drawArrange();
  $("brightness").disabled = writing || !deck || !deck.version;
}

async function write(request, done, form = currentForm()) {
  if (writing) return false;
  const target = selected;
  writing = true;
  tell("");
  // Nothing can be typed while saving: it would be lost when the answer fills the form again.
  form.inert = true;
  lockButtons();
  try {
    await request();
    // Another control may have been chosen meanwhile: what is typed there is not saved.
    if (target === selected) {
      half.delete(form.id);
      dirty = false;
    }
    deck = await read();
    if (target === selected) {
      select(target, true);
      say(done, true, form);
    }
    return true;
  } catch (error) {
    if (target !== selected) return false;
    say(error.message, false, form);
    if (error.status === 409) {
      // Keep what was typed: saving again applies it to the file as it is now.
      deck = await read().catch(() => deck);
      version = deck.version;
      say("keys.yaml changed meanwhile. Check your choices and press again.", false, form);
    }
    return false;
  } finally {
    writing = false;
    form.inert = false;
    if (deck) {
      lockButtons();
      draw();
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
    write(() => call("PUT", place(), { version, page: deck.page, ...READ[kind]() }), "Saved. The deck is updated.");
  });
  const remove = form.querySelector(".remove");
  remove.addEventListener("click", () => {
    if (!remove.dataset.armed) {
      remove.dataset.armed = remove.textContent;
      remove.textContent = "Press again to remove";
      return;
    }
    disarm();
    const gone = write(() => call("DELETE", `${place()}?version=${encodeURIComponent(version)}&page=${encodeURIComponent(deck.page)}`), "");
    gone.then((done) => { if (done) tell("Removed. The deck is updated.", false, deck.version); });
  });
}

$("window-form").addEventListener("submit", (event) => {
  event.preventDefault();
  write(() => call("PUT", "/api/window", { version, page: deck.page, ...READ.window() }), "Saved. The deck is updated.");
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
  if (added) {
    closeInspector();
    draw();
  }
});

$("page-form").querySelector(".remove").addEventListener("click", async (event) => {
  const remove = event.currentTarget;
  if (!remove.dataset.armed) {
    remove.dataset.armed = remove.textContent;
    remove.textContent = "Press again to remove";
    return;
  }
  disarm();
  const name = selected.index;
  const removed = await write(async () => {
    await call("DELETE", `/api/pages/${name}?version=${encodeURIComponent(version)}`);
    page = HOME;
  }, "");
  if (removed) {
    closeInspector();
    draw();
    tell("Page removed.", false, deck.version);
  }
});

function disarm() {
  for (const button of document.querySelectorAll("[data-armed]")) {
    button.textContent = button.dataset.armed;
    delete button.dataset.armed;
  }
}

$("connection-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = $("connection-form").querySelector(".save");
  const body = { url: $("url").value, token: $("token").value };
  button.textContent = "Testing…";
  const saved = await write(() => call("PUT", "/api/connection", { version: deck.version, ...body }), "Connected. Saved.");
  button.textContent = "Test and save";
  if (saved) {
    entities = new Map(); // another Home Assistant may know other entities
    follow();
  }
});

$("add-rule").addEventListener("click", () => {
  const row = addRule({ entity: "", state: "", page: deck.pages[deck.pages.length - 1].name });
  behaviourEdited();
  row.querySelector(".rule-entity").focus();
});

$("behaviour-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const body = behaviourForm();
  await write(() => call("PUT", "/api/behaviour", { version, ...body }), "Saved. The deck is updated.", $("behaviour-form"));
});

$("brightness").addEventListener("input", () => {
  $("brightness-value").textContent = `${$("brightness").value}%`;
});
$("brightness-form").addEventListener("submit", (event) => event.preventDefault());
$("brightness").addEventListener("change", async () => {
  const level = Number($("brightness").value);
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
});

/* --- the parts of a key --- */

const partRows = () => [...document.querySelectorAll("#parts .part")];

function fillParts(order, hidden) {
  const wanted = order.length ? order : PARTS;
  const note = $("parts").querySelector("small");
  for (const part of wanted) {
    const row = $("parts").querySelector(`[data-part="${part}"]`);
    row.querySelector("input").checked = !hidden.includes(part);
    $("parts").insertBefore(row, note);
  }
}

function describeParts() {
  const rows = partRows();
  const shown = rows.filter((row) => row.querySelector("input").checked);
  const names = shown.map((row) => row.querySelector(".switch span").textContent.toLowerCase());
  $("parts-sum").textContent = shown.length === rows.length && rows.every((row, at) => row.dataset.part === PARTS[at]) ? "all" : names.join(", ");
  rows.forEach((row, at) => {
    const box = row.querySelector("input");
    box.disabled = shown.length === 1 && box.checked; // something must be seen
    row.querySelector(".up").disabled = at === 0;
    row.querySelector(".down").disabled = at === rows.length - 1;
  });
}

for (const row of partRows()) {
  for (const way of ["up", "down"]) {
    row.querySelector(`.${way}`).addEventListener("click", () => {
      const other = way === "up" ? row.previousElementSibling : row.nextElementSibling;
      if (!other || !other.classList.contains("part")) return;
      row.parentElement.insertBefore(row, way === "up" ? other : other.nextElementSibling);
      edited();
      const same = row.querySelector(`.${way}`);
      (same.disabled ? row.querySelector(way === "up" ? ".down" : ".up") : same).focus();
    });
  }
}

/* --- moving, copying and pages --- */

const NAMES = { key: "key", dial: "knob", button: "button" };
const slots = { key: () => deck.keys, dial: () => deck.dials, button: () => deck.buttons };
const element = (kind, index) => (kind === "key" ? $("grid") : $(`${kind}s`)).children[index];
const placeOf = (kind, index) => (kind === "key" ? `row ${Math.floor(index / COLUMNS) + 1}, key ${(index % COLUMNS) + 1}` : `${NAMES[kind]} ${index + 1}`);

/* What happened, beside the deck; with a version, it can be taken back. */
function tell(text, bad, version) {
  $("told").textContent = text;
  $("told").classList.toggle("bad", Boolean(bad));
  undoable = version || null;
  $("undo").hidden = !undoable;
  $("told").parentElement.classList.toggle("shown", Boolean(text));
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

$("more").addEventListener("click", () => toggleMenu("menu", $("more")));
document.addEventListener("click", (event) => {
  if (!event.target.closest(".menu, [aria-haspopup]")) closeMenus();
});

// Only what the open page itself sets can be taken away from it.
function movable(kind, index) {
  const slot = slots[kind]()[index];
  return Boolean(slot.binding) && !slot.fixed && (kind === "key" || deck.page === HOME || slot.own);
}

function drawArrange() {
  const kind = selected && selected.kind;
  const on = kind in NAMES && Boolean($("grid").children.length) && Boolean(slots[kind]()[selected.index].binding);
  $("more").hidden = !on;
  if (on) {
    const locked = writing || !deck.version;
    const own = movable(kind, selected.index);
    $("copy").disabled = locked;
    $("move").disabled = locked || !own;
    $("more").disabled = locked;
    $("move-hint").textContent = own ? "Swaps if the place is taken" : "Set on the first page: move it from there";
  } else $("menu").hidden = true;
  $("moving").hidden = !moving;
  $("note").hidden = Boolean(moving);
  if (moving) {
    const verb = moving.how === "copy" ? "Copy" : "Move";
    const many = moving.how === "copy" ? " You can choose several." : "";
    $("moving").firstChild.textContent = `${verb} “${moving.name}”: choose a ${NAMES[moving.kind]}, on this or another page.${many}`;
    $("moving").querySelector("button").textContent = moving.how === "copy" ? "Done" : "Cancel";
  }
  if (!$("grid").children.length) return;
  for (const one of Object.keys(NAMES)) {
    slots[one]().forEach((slot, index) => {
      const made = element(one, index);
      made.draggable = Boolean(deck.version) && !writing && movable(one, index);
      made.classList.toggle("source", Boolean(moving) && moving.kind === one && moving.index === index && moving.page === deck.page);
      made.classList.toggle("destination", Boolean(moving) && moving.kind === one && !slot.fixed);
    });
  }
}

/* Run a change that is not a form being saved, and say how it went. */
async function arrange(request, then) {
  if (writing) return;
  writing = true;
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

$("move").addEventListener("click", () => {
  if (!mayLeave()) return;
  const { kind, index } = selected;
  startMoving("move", { kind, page: deck.page, index, name: nameOf(slots[kind]()[index].binding) });
});
$("copy").addEventListener("click", () => {
  if (!mayLeave()) return;
  copy((source) => startMoving("copy", source));
});

function stopMoving() {
  moving = null;
  draw();
}

$("moving").querySelector("button").addEventListener("click", stopMoving);

/* --- backup and diagnostics --- */

let restoring = null; // the file looked at, waiting for a yes

function forgetRestore() {
  restoring = null;
  $("restore-ask").hidden = true;
  $("restore-file").value = "";
}

async function download(url, section) {
  say("", false, section);
  try {
    const reply = await ask("GET", url);
    const link = document.createElement("a");
    link.href = URL.createObjectURL(await reply.blob());
    link.download = /filename="([^"]+)"/.exec(reply.headers.get("Content-Disposition"))[1];
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10000);
    say(`Downloaded ${link.download}`, true, section);
  } catch (error) {
    say(error.message, false, section);
  }
}

const counted = (number, word) => `${number} ${word}${number === 1 ? "" : "s"}`;

$("backup-get").addEventListener("click", () => download("/api/backup", $("backup")));
$("diagnostics-get").addEventListener("click", () => download("/api/diagnostics", $("diagnostics")));
$("restore-pick").addEventListener("click", () => {
  forgetRestore(); // the same file can be chosen again
  $("restore-file").click();
});
$("restore-cancel").addEventListener("click", () => {
  forgetRestore();
  $("restore-pick").focus();
});
$("restore-file").addEventListener("change", async () => {
  const file = $("restore-file").files[0];
  if (!file) return;
  say("", false, $("backup"));
  try {
    const found = await (await ask("POST", "/api/restore/check", file)).json();
    restoring = file;
    $("restore-name").textContent = file.name;
    const holds = [counted(found.pages, "page"), counted(found.keys, "key"), counted(found.knobs, "knob")].join(" · ");
    const missing = found.missing.length ? `. Pictures not here, copy them next to keys.yaml: ${found.missing.join(", ")}` : "";
    $("restore-found").textContent = holds + missing;
    $("restore-ask").hidden = false;
    $("restore-go").focus();
  } catch (error) {
    forgetRestore();
    say(error.message, false, $("backup"));
  }
});
$("restore-go").addEventListener("click", () => {
  if (!restoring || !mayLeave()) return;
  const file = restoring;
  const url = `/api/restore?version=${encodeURIComponent(deck.version)}`;
  arrange(() => call("POST", url, file), () => {
    half.clear();
    forgetRestore();
    select({ kind: "settings" }, true);
    tell("Restored. The deck is updated.", false, deck.version);
  });
});

$("undo").addEventListener("click", () => {
  if (!undoable || !mayLeave()) return;
  const version = undoable;
  arrange(() => call("POST", "/api/undo", { version }), () => {
    if (selected) {
      if (selected.kind === "page" && !deck.pages.some((one) => one.name === selected.index)) closeInspector();
      else select(selected, true);
    }
    tell("Undone. The deck is updated.");
  });
});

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

function dragControl(made, kind, index) {
  const takes = () => dragged && dragged.kind === kind && !(kind === "key" && deck.keys[index].fixed);
  made.addEventListener("dragstart", (event) => {
    dragged = { kind, index, page: deck.page };
    event.dataTransfer.setData("text/plain", NAMES[kind]);
    event.dataTransfer.effectAllowed = "move";
  });
  made.addEventListener("dragover", (event) => {
    if (!takes()) return;
    event.preventDefault();
    made.classList.add("target");
  });
  made.addEventListener("dragleave", () => made.classList.remove("target"));
  made.addEventListener("drop", (event) => {
    made.classList.remove("target");
    if (!takes()) return;
    event.preventDefault();
    const from = dragged;
    dragged = null;
    // Asked once the gesture is over: a question during it would break it off.
    setTimeout(() => { if (mayLeave()) moveTo(from, index); });
  });
  made.addEventListener("dragend", () => { dragged = null; clearTimeout(hoverTimer); });
}

// A page tab can be dragged to another place; a control held over it opens the page.
function dragTab(made, one) {
  made.draggable = one.name !== HOME;
  made.addEventListener("dragstart", (event) => {
    dragged = { tab: one.name };
    event.dataTransfer.setData("text/plain", one.title);
    event.dataTransfer.effectAllowed = "move";
  });
  made.addEventListener("dragenter", () => {
    if (!dragged || dragged.tab) return;
    clearTimeout(hoverTimer);
    hoverTimer = setTimeout(() => {
      if (dirty) tell("Save your changes before moving to another page.", true);
      else showPage(one.name);
    }, 600);
  });
  made.addEventListener("dragleave", (event) => {
    if (made.contains(event.relatedTarget)) return; // still over the tab
    clearTimeout(hoverTimer);
    made.classList.remove("target");
  });
  made.addEventListener("dragover", (event) => {
    if (!dragged || !dragged.tab || one.name === HOME || dragged.tab === one.name) return;
    event.preventDefault();
    made.classList.add("target");
  });
  made.addEventListener("drop", (event) => {
    if (!dragged || !dragged.tab) return;
    event.preventDefault();
    const name = dragged.tab;
    dragged = null;
    const names = deck.pages.map((other) => other.name);
    const forward = names.indexOf(name) < names.indexOf(one.name);
    const before = forward ? names[names.indexOf(one.name) + 1] ?? null : one.name;
    setTimeout(() => reorder(name, before));
  });
  made.addEventListener("dragend", () => { dragged = null; });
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

$("page-edit").addEventListener("click", () => {
  closeMenus();
  if (isSelected("page", deck.page) || !mayLeave()) return;
  select({ kind: "page", index: deck.page });
});
$("page-left").addEventListener("click", () => step(-1));
$("page-right").addEventListener("click", () => step(1));
$("page-duplicate").addEventListener("click", () => {
  closeMenus();
  if (!mayLeave()) return;
  const name = deck.page;
  arrange(async () => {
    page = (await call("POST", `/api/pages/${name}/duplicate`, { version: deck.version })).name;
  }, () => {
    closeInspector();
    tell("Page duplicated.", false, deck.version);
  });
});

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
