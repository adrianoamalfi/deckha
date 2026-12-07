// @ts-check
// The forms of a knob and of a button, and the "what it does" part they share with a key:
// act on an entity, open a sub-page or change page, and how to press. The editor keeps the save
// and remove buttons and the note on which page it is set for; these draw the fields.

import { AlarmCode } from "./alarm.mjs";
import { Combobox } from "./combobox.mjs";
import { Section } from "./content.mjs";
import { ChoiceCards, Segmented, SelectField, Switch, TextField } from "./field.mjs";
import { html, useEffect, useRef, useState } from "./html.mjs";
import { IconField } from "./iconfield.mjs";
import { FieldGroup, OrderList } from "./layout.mjs";

/** Home Assistant's name for an entity, or why there is none. */
export function entityText(id, entity, entitiesKnown) {
  if (entity) return `${entity.name || id} (${entity.domain})`;
  if (id && entitiesKnown) return "Home Assistant has no entity with this id that can be used here";
  return "";
}

/** What the way of pressing means for the entity at hand, in a sentence. */
export function holdText(held, entity) {
  if (entity && ["number", "input_number"].includes(entity.domain)) {
    return "A number only shows its value: pressing does nothing. Turn a knob to set it.";
  }
  if (entity?.risk) return `Hold for 1 second. Required for ${entity.risk}.`;
  return held
    ? "The same action, only after 1 second of holding, so it is not run by mistake. There is no second action."
    : "Runs as soon as it is pressed.";
}

/** Tap or hold; `verb` is "press" or "push" in the legend. */
function HoldField({ legend, first, name, held, required = false, hint, onChange }) {
  if (required) return html`<small>${hint}</small>`;
  return html`<div class="ds-form">
    <${Segmented}
      legend=${legend}
      name=${name}
      value=${held ? "hold" : ""}
      options=${[["", first], ["hold", "Hold 1 s"]]}
      onChange=${(value) => onChange(value === "hold")}
    />
    <small>${hint}</small>
  </div>`;
}

/** A choice kept when it is among the options, else the first. */
const pick = (list, wanted) =>
  list.some(([value]) => value === wanted) ? wanted : (list[0]?.[0] ?? "");

/** The actions offered for the chosen entity, and the one written by hand if any. */
function serviceList(entity, written) {
  const list = [...(entity?.actions || [])];
  if (written && !list.some((one) => one.service === written)) {
    list.push({
      service: written,
      text: `As written in keys.yaml (${written})`,
      risk: entity?.risk,
    });
  }
  return list;
}

/**
 * What the "what it does" fields come to: the action list, the action and the page chosen, the
 * entity as it acts (with the risk of the action), and a name for it.
 */
export function doesInfo(fields, { entity, subs, moves, opened }) {
  const id = fields.entity.trim();
  const known = entity(id);
  const written = opened && opened.entity === id ? opened.service || "" : "";
  const list = serviceList(known, written);
  if (
    known?.domain === "alarm_control_panel" &&
    opened?.entity === id &&
    !written &&
    !list.some((one) => !one.service)
  ) {
    list.unshift({ service: "", text: "Arm away (as configured)", risk: null });
  }
  const service = list.some((one) => one.service === fields.service)
    ? fields.service
    : (list[0]?.service ?? "");
  const picked = list.find((one) => one.service === service);
  const sub = pick(subs, fields.sub);
  const move = pick(moves, fields.page);
  const target = fields.mode === "sub" ? sub : move;
  const options = fields.mode === "sub" ? subs : moves;
  let name = "";
  if (fields.mode === "entity") name = picked?.label || (known ? known.name : "") || "";
  else name = options.find(([value]) => value === target)?.[1] || "";
  return {
    id,
    known,
    list,
    service,
    picked,
    sub,
    move,
    acting: known && picked ? { ...known, risk: picked.risk } : known,
    name,
  };
}

/** What the field "Shows" says of itself: who is shown, and what pressing does then. */
function showHint(id, entity, entitiesKnown, acts) {
  if (!id) return "Empty: the key shows the entity it acts on.";
  const known = entity(id);
  if (!known && entitiesKnown) return "Home Assistant has no entity with this id";
  const action = acts
    ? "Pressing acts on the entity above."
    : "Pressing does nothing: choose an entity above to act on.";
  return `${known ? `${known.name || id} (${known.domain}). ` : ""}${action}`;
}

/** The body of a "what it does": an entity and an action, or a page to go to. */
export function doesBody(fields, info) {
  if (fields.mode !== "entity")
    return { entity: "", page_to: fields.mode === "sub" ? info.sub : info.move, hold: false };
  return {
    entity: info.id,
    service: info.list.length ? info.service : null,
    hold: Boolean(info.acting?.risk) || fields.hold,
  };
}

/** The fields of "what it does" that a key, a button and a knob's push have in common. */
export function doesStart(binding, pages) {
  const target = binding.page || "";
  const known = pages.find((one) => one.name === target);
  return {
    mode: !target ? "entity" : known?.sub ? "sub" : "page",
    entity: binding.entity,
    service: binding.service || "",
    sub: target,
    page: target,
    hold: Boolean(binding.hold),
  };
}

function DoesParts({
  prefix,
  fields,
  info,
  subs,
  moves,
  entitiesKnown,
  onEntity,
  onService,
  update,
  guide,
}) {
  return html`<${Segmented}
      legend="What it does"
      name=${`${prefix}does`}
      value=${fields.mode}
      options=${[["entity", "Entity"], ["sub", "Open sub-page"], ["page", "Change page"]]}
      onChange=${(mode) => update({ mode })}
    />
    ${
      fields.mode === "entity" &&
      html`<div id=${`${prefix}entity-part`} class="ds-form">
        <${Combobox}
          id=${`${prefix}entity`}
          label="Entity"
          list="entities"
          placeholder="Type a name or an id"
          value=${fields.entity}
          hint=${entityText(info.id, info.known, entitiesKnown) || undefined}
          onChange=${onEntity}
        />
        ${guide && html`<small id="first-key-hint">${guide}</small>`}
        ${
          info.list.length > 0 &&
          html`<${SelectField}
            id=${`${prefix}service`}
            label="Action"
            value=${info.service}
            options=${info.list.map((one) => [one.service, one.text])}
            onChange=${(event) => onService(event.target.value)}
          />`
        }
      </div>`
    }
    ${
      fields.mode === "sub" &&
      html`<${SelectField}
        id=${`${prefix}sub-target`}
        label="Sub-page"
        value=${info.sub}
        options=${subs}
        hint=${subs.length ? undefined : "There is no sub-page yet. Add one with + Page."}
        onChange=${(event) => update({ sub: event.target.value })}
      />`
    }
    ${
      fields.mode === "page" &&
      html`<${SelectField}
        id=${`${prefix}page-target`}
        label="Goes to"
        value=${info.move}
        options=${moves}
        onChange=${(event) => update({ page: event.target.value })}
      />`
    }`;
}

/** The fields of a form, kept in a ref too, so two changes before the next draw both count. */
function useFields(initial, signature) {
  const [fields, setFields] = useState(initial);
  const latest = useRef(fields);
  const seen = useRef(signature);
  const update = (change) => {
    latest.current = { ...latest.current, ...change };
    setFields(latest.current);
  };
  useEffect(() => {
    if (seen.current !== signature) {
      seen.current = signature;
      latest.current = initial;
      setFields(initial);
    }
  }, [signature, initial]);
  return [fields, update, latest];
}

/**
 * The form of a button. initial: { ...doesStart(), label }. subs, moves: [[page, title]].
 * entity(id): an entity that can be acted on. opened: the binding as in the file, if any.
 * onChange gets the body to save, each time something changes and once at the start.
 */
export function ButtonFields({
  initial,
  signature,
  subs,
  moves,
  entity,
  entitiesKnown,
  opened,
  onChange,
}) {
  const [fields, update, latest] = useFields(initial, signature);
  const deps = { entity, subs, moves, opened };
  const info = doesInfo(fields, deps);
  const report = () => {
    const now = latest.current;
    onChange({ ...doesBody(now, doesInfo(now, deps)), label: now.label });
  };
  useEffect(report);
  const change = update;
  return html`<${DoesParts}
      prefix="button-"
      fields=${fields}
      info=${info}
      subs=${subs}
      moves=${moves}
      entitiesKnown=${entitiesKnown}
      update=${change}
      onEntity=${(value) => change({ entity: value, ...(entity(value.trim())?.risk ? { hold: true } : {}) })}
      onService=${(service) => {
        const picked = entity(fields.entity.trim())?.actions.find((one) => one.service === service);
        change({ service, ...(picked?.risk ? { hold: true } : {}) });
      }}
    />
    <${TextField}
      id="button-label"
      label="Label"
      maxlength="100"
      value=${fields.label}
      placeholder=${info.name}
      hint="The button has no screen: the label only helps you here"
      onInput=${(event) => change({ label: event.target.value })}
      autocomplete="off"
    />
    ${
      fields.mode === "entity" &&
      html`<${HoldField}
        legend="How to press"
        first="Tap"
        name="button-press-how"
        held=${fields.hold}
        required=${Boolean(info.acting?.risk)}
        hint=${holdText(fields.hold, info.acting)}
        onChange=${(hold) => change({ hold })}
      />`
    }`;
}

/** The fields of a knob as shown, from its binding (or an empty one). */
export function dialStart(binding) {
  return {
    turn: binding.turn,
    step: binding.step == null ? "" : String(binding.step),
    adjust: binding.adjust || "",
    press: binding.press,
    pressEntity: binding.pressEntity,
    label: binding.label,
    icon: binding.icon,
    hold: Boolean(binding.hold),
  };
}

/**
 * The form of a knob. turnable: { domain: [parameter, step, unit] }. entity(id): an entity to act
 * on; search(text) finds icons; customIcon: an image file is set in keys.yaml.
 * onChange gets the body to save, each time something changes and once at the start.
 */
export function DialFields({
  initial,
  signature,
  turnable,
  entity,
  entitiesKnown,
  customIcon,
  search,
  onChange,
}) {
  const [fields, update, latest] = useFields(initial, signature);

  /** What the knob is set to, as the page can say it. */
  const read = (now) => {
    const id = now.turn.trim();
    const known = entity(id);
    const may = known ? known.colorTemp : id.startsWith("light.") && now.adjust !== "";
    const colour = Boolean(may) && now.adjust === "color_temp";
    return { id, known, may: Boolean(may), colour, kind: turnable[id.split(".")[0]] };
  };
  const now = read(fields);
  useEffect(() => {
    const body = latest.current;
    const asked = read(body);
    const target = body.press === "other" ? entity(body.pressEntity.trim()) : asked.known;
    onChange({
      turn: asked.id,
      step: body.step === "" ? null : Number(body.step),
      adjust: asked.may ? body.adjust : "",
      press: body.press,
      pressEntity: body.press === "other" ? body.pressEntity.trim() : "",
      label: body.label,
      // An image file set in keys.yaml stays unless an icon is chosen here.
      icon: customIcon && !body.icon ? null : body.icon.trim(),
      hold: body.press !== "none" && (Boolean(target?.risk) || body.hold),
    });
  });

  const what = now.colour ? "colour temperature" : now.kind?.[0];
  const turnHint =
    now.known && now.kind
      ? `${now.known.name || now.known.id}: turning sets the ${what}`
      : now.known
        ? "A knob can only adjust lights, fans, numbers, media players, thermostats and covers"
        : entityText(now.id, now.known, entitiesKnown) || undefined;
  const step = now.colour
    ? "Default: 100 K"
    : !now.kind
      ? "Default"
      : now.kind[1]
        ? `Default: ${now.kind[1]}${now.kind[2]}`
        : "Default: the entity's own";
  const other = entity(fields.pressEntity.trim());
  const pushed = fields.press === "other" ? other : fields.press === "same" ? now.known : null;

  return html`<${Combobox}
      id="turn"
      label="Turning adjusts"
      list="turnables"
      placeholder="A light, fan, number, player, thermostat or cover"
      value=${fields.turn}
      hint=${turnHint}
      onChange=${(turn) => {
        const risk = entity(turn.trim())?.risk;
        update({ turn, ...(fields.press === "same" && risk ? { hold: true } : {}) });
      }}
    />
    ${
      now.may &&
      html`<div id="dial-adjust-part"><${SelectField}
        id="dial-adjust"
        label="What turning changes"
        value=${fields.adjust}
        options=${[["", "Brightness"], ["color_temp", "Colour temperature"]]}
        onChange=${(event) => update({ adjust: event.target.value, step: "" })}
      /></div>`
    }
    <${TextField}
      id="step"
      label="Step for each notch"
      type="number"
      min="0.1"
      max="1000"
      step="any"
      inputmode="decimal"
      placeholder=${step}
      value=${fields.step}
      onInput=${(event) => update({ step: event.target.value })}
    />
    <${Segmented}
      legend="Pushing the knob"
      name="press"
      value=${fields.press}
      options=${[["same", "Same entity"], ["other", "Another"], ["none", "Nothing"]]}
      onChange=${(press) => update({ press })}
    />
    ${
      fields.press === "other" &&
      html`<div id="press-other"><${Combobox}
        id="press-entity"
        label="Pushing acts on"
        list="entities"
        placeholder="Type a name or an id"
        value=${fields.pressEntity}
        hint=${entityText(fields.pressEntity.trim(), other, entitiesKnown) || undefined}
        onChange=${(pressEntity) => {
          const risk = entity(pressEntity.trim())?.risk;
          update({ pressEntity, ...(risk ? { hold: true } : {}) });
        }}
      /></div>`
    }
    <${TextField}
      id="dial-label"
      label="Label"
      maxlength="100"
      value=${fields.label}
      placeholder=${now.known ? now.known.name : ""}
      hint="Shown on the wide window while turning. Empty: the name from Home Assistant"
      onInput=${(event) => update({ label: event.target.value })}
      autocomplete="off"
    />
    <${IconField}
      id="dial-icon"
      label="Icon"
      placeholder="Default. Type to search, e.g. lamp"
      hint=${customIcon && !fields.icon ? "An image file is set in keys.yaml. It stays unless you choose an icon here." : undefined}
      value=${fields.icon}
      search=${search}
      onInput=${(value) => update({ icon: value })}
    />
    ${
      fields.press !== "none" &&
      html`<div id="dial-hold-part"><${HoldField}
        legend="How to push"
        first="Push"
        name="dial-press-how"
        held=${fields.hold}
        required=${Boolean(pushed?.risk)}
        hint=${holdText(fields.hold, pushed)}
        onChange=${(hold) => update({ hold })}
      /></div>`
    }`;
}

export const PARAMETERS = {
  brightness: "Brightness",
  color_temp: "Colour temperature",
  color: "Colour",
  effect: "Effect",
  speed: "Speed",
  preset: "Preset",
  temperature: "Temperature",
  mode: "Mode",
  fan_mode: "Fan",
  volume: "Volume",
  track: "Track, next or previous",
  source: "Source",
};
const TUNABLE = ["light", "fan", "climate", "media_player"];
const ACTIVATE = {
  first:
    "Off: the touch switches it on and takes the knobs. On: the first touch takes them, the second switches it off.",
  every: "Every touch does the action and takes the knobs.",
  turning_on:
    "The knobs are taken when the touch switches it on. Switching it off gives them back.",
  only: "The touch takes the knobs without acting. Press one of them to do the action.",
};
// A player is not switched on by its usual action: it plays.
const ACTIVATE_PLAYER = {
  first:
    "Not playing: the touch plays and takes the knobs. Playing: the first touch takes them, the second pauses.",
  turning_on: "The knobs are taken when the touch starts playing. Pausing gives them back.",
};
// Next track, volume up and the like: they neither start nor pause anything.
const ACTIVATE_COMMAND = {
  first:
    "Not playing: the touch does the action and takes the knobs. Playing: the first touch takes them, the second does the action.",
  turning_on:
    "This action never starts the player, so the knobs would not be taken: choose another.",
};
export const PARTS = ["state", "icon", "label"]; // of a key, from the top as usually drawn
const PART_NAMES = { state: "State or value", icon: "Icon", label: "Label" };

/** The fields of a key as shown, from its binding (or an empty one). */
export function keyStart(binding, pages) {
  return {
    ...doesStart(binding, pages),
    style: binding.style,
    show: binding.show || "",
    adjust: binding.adjust || "",
    knobs: [0, 1, 2].map((number) => binding.knobs?.[number] || ""),
    activate: binding.activate || "first",
    label: binding.label,
    icon: binding.icon,
    order: binding.order?.length ? binding.order : PARTS,
    hidden: binding.hide || [],
  };
}

/**
 * Knobs that can be offered for the entity: for lamps, fans, thermostats and players that have
 * something to adjust, and kept where the file says so.
 */
function offeredKnobs(id, entity, opened) {
  const kind = id.split(".")[0];
  const written = opened && opened.entity.split(".")[0] === kind;
  let offered = TUNABLE.includes(kind) ? entity?.knobs || [] : [];
  if (written) offered = [...new Set([...offered, ...Object.values(opened.knobs || {})])];
  return offered;
}

/**
 * What the form of a key comes to: what it does, the knobs it takes, the level colour option,
 * and the body to save.
 */
export function keyInfo(fields, { entity, subs, moves, opened, customIcon }) {
  const does = doesInfo(fields, { entity, subs, moves, opened });
  const entityMode = fields.mode === "entity";
  const offered = entityMode ? offeredKnobs(does.id, does.known, opened) : [];
  const knobs = fields.knobs.map((value) => (offered.includes(value) ? value : ""));
  const taken = knobs.filter(Boolean);
  // A lamp Home Assistant does not list now keeps what was chosen for it.
  const may = does.known
    ? does.known.colorTemp
    : does.id.startsWith("light.") && fields.adjust !== "";
  // A key that shows another entity draws that reading: it has no level of its own.
  const showing = entityMode && Boolean(fields.show.trim());
  const style = entityMode && !showing ? fields.style : "";
  const adjusting = style === "gauge" && Boolean(may);
  const body = {
    ...doesBody(fields, does),
    label: fields.label,
    show: entityMode ? fields.show.trim() : "",
    icon: customIcon && !fields.icon ? null : fields.icon.trim(),
    style,
    adjust: entityMode && adjusting ? fields.adjust : "",
    ...(entityMode
      ? {
          knobs: offered.length
            ? Object.fromEntries(knobs.map((value, at) => [at, value]).filter(([, value]) => value))
            : null,
          activate: !offered.length ? null : taken.length ? fields.activate : null,
        }
      : {}),
    hide: fields.order.filter((part) => fields.hidden.includes(part)),
    order: fields.order,
  };
  return { does, entityMode, offered, knobs, taken, adjusting, body };
}

/**
 * The form of a key. initial: keyStart(...). view: what the last preview said (thumbs: {tile,
 * gauge, held} urls, cut: the name is cut, styleHint, gaugeDisabled). guide: the hint of the first
 * key. onChange gets the body to save, drawn each time the form is.
 */
export function KeyFields({
  initial,
  signature,
  subs,
  moves,
  entity,
  readable,
  entitiesKnown,
  opened,
  customIcon,
  search,
  view,
  guide,
  alarm,
  onChange,
}) {
  const [fields, update] = useFields(initial, signature);
  const [forced, setForced] = useState(false);
  const info = keyInfo(fields, { entity, subs, moves, opened, customIcon });
  const { does, entityMode, offered, knobs, taken, adjusting } = info;
  onChange(info.body);
  if (view.cut && !forced) setForced(true); // a cut name opens the label and icon

  const kind = does.id.split(".")[0];
  const held = fields.hold;
  const words = kind !== "media_player" ? {} : does.service ? ACTIVATE_COMMAND : ACTIVATE_PLAYER;
  const choose = (number, value) => {
    // A parameter is on one knob: choosing it again moves it.
    update({
      knobs: fields.knobs.map((one, at) =>
        at === number ? value : value && one === value ? "" : one,
      ),
    });
  };
  const move = (at, way) => {
    const part = fields.order[at];
    const order = [...fields.order];
    [order[at], order[at + way]] = [order[at + way], order[at]];
    update({ order });
    // The button that moved keeps the focus, or its neighbour when it can go no further.
    setTimeout(() => {
      const row = document.querySelector(`#parts [data-part="${part}"]`);
      /** @type {HTMLButtonElement | null | undefined} */
      const same = row?.querySelector(way < 0 ? ".up" : ".down");
      /** @type {HTMLButtonElement | null | undefined} */
      const other = row?.querySelector(way < 0 ? ".down" : ".up");
      (same && !same.disabled ? same : other)?.focus();
    }, 0);
  };
  const shown = fields.order.filter((part) => !fields.hidden.includes(part));
  const partsSummary =
    shown.length === PARTS.length && fields.order.every((part, at) => part === PARTS[at])
      ? "all"
      : shown.map((part) => PART_NAMES[part].toLowerCase()).join(", ");
  const level = fields.show.trim()
    ? "While another entity is shown, the key draws its reading."
    : view.styleHint;

  return html`<${DoesParts}
      prefix=""
      fields=${fields}
      info=${does}
      subs=${subs}
      moves=${moves}
      entitiesKnown=${entitiesKnown}
      guide=${guide}
      update=${update}
      onEntity=${(value) => update({ entity: value, ...(entity(value.trim())?.risk ? { hold: true } : {}) })}
      onService=${(service) => {
        const picked = entity(fields.entity.trim())?.actions.find((one) => one.service === service);
        update({ service, ...(picked?.risk ? { hold: true } : {}) });
      }}
    />
    ${
      entityMode &&
      html`<${Combobox}
        id="key-show"
        label="Shows (optional)"
        list="readables"
        placeholder="A sensor, a door, a person…"
        value=${fields.show}
        hint=${showHint(fields.show.trim(), readable, entitiesKnown, does.id)}
        onChange=${(show) => update({ show })}
      />`
    }
    ${
      // A key that only shows has nothing to press: no way of pressing, no look to choose.
      entityMode &&
      (Boolean(does.id) || !fields.show.trim()) &&
      html`<div id="entity-extras" class="ds-form">
        ${
          does.known?.code &&
          html`<${AlarmCode}
            key=${does.known.id}
            entity=${does.known}
            onSave=${(code) => alarm.save(does.known.id, code)}
            onClear=${() => alarm.clear(does.known.id)}
          />`
        }
        <${HoldField}
          legend="How to press"
          first="Tap"
          name="press-how"
          held=${held}
          required=${Boolean(does.acting?.risk)}
          hint=${holdText(held, does.acting)}
          onChange=${(hold) => update({ hold })}
        />
        <img id="held-preview" class="held" alt="The key while it is held" src=${view.thumbs.held || undefined} hidden=${!view.thumbs.held} />
        <${FieldGroup} legend="Look">
          <${ChoiceCards}
            name="style"
            value=${fields.show.trim() ? "" : fields.style}
            onChange=${(style) => update({ style })}
            options=${[
              { value: "", label: "Icon", src: view.thumbs.tile, thumbId: "thumb-tile" },
              {
                value: "gauge",
                label: "Level",
                src: view.thumbs.gauge,
                thumbId: "thumb-gauge",
                disabled: view.gaugeDisabled || Boolean(fields.show.trim()),
              },
            ]}
          />
          <small id="style-hint">${level}</small>
          ${
            adjusting &&
            html`<div id="adjust-part"><${SelectField}
              id="adjust"
              label="The level shows"
              value=${fields.adjust}
              options=${[["", "Brightness"], ["color_temp", "Colour temperature"]]}
              onChange=${(event) => update({ adjust: event.target.value })}
            /></div>`
          }
        <//>
        ${
          offered.length > 0 &&
          html`<${Section} title="Knobs after a touch" summary=${taken.map((one) => PARAMETERS[one] || one).join(", ") || "none"}>
            <div id="knobs-part" class="ds-form">
              ${[0, 1, 2].map(
                (number) => html`<${SelectField}
                  key=${number}
                  id=${`knob-${number}`}
                  label=${`Knob ${number + 1}`}
                  value=${knobs[number]}
                  options=${[["", "As on the page"], ...offered.map((one) => [one, PARAMETERS[one] || one])]}
                  onChange=${(event) => choose(number, event.target.value)}
                />`,
              )}
              ${taken.includes("mode") && html`<small id="mode-hint">A mode that switches the thermostat on waits until its knob is ${held ? "held 1 s" : "pressed"}.</small>`}
              ${
                taken.length > 0 &&
                html`<div id="activate-part"><${SelectField}
                  id="activate"
                  label="A touch of the key"
                  value=${fields.activate}
                  disabled=${held}
                  hint=${held ? "Hold 1 s is chosen: a touch only takes the knobs, holding does the action." : words[fields.activate] || ACTIVATE[fields.activate]}
                  options=${[
                    ["first", "Switches on, or takes the knobs first"],
                    ["every", "Acts and takes the knobs, every time"],
                    ["turning_on", "Takes the knobs only when switching on"],
                    ["only", "Only takes the knobs"],
                  ]}
                  onChange=${(event) => update({ activate: event.target.value })}
                /></div>`
              }
            </div>
          <//>`
        }
      </div>`
    }
    <${Section}
      title="Label and icon"
      open=${forced || undefined}
      summary=${`${fields.label || does.name || "automatic"} · ${fields.icon ? "chosen icon" : "automatic icon"}`}
    >
      <div id="naming" class="ds-form">
        <${TextField}
          id="label"
          label="Label"
          maxlength="100"
          value=${fields.label}
          placeholder=${does.name}
          class=${view.cut ? "ds-field-error" : undefined}
          hint=${
            view.cut
              ? "The name is cut on the key: type a shorter label here"
              : entityMode
                ? "Empty: the name from Home Assistant, or of the action"
                : "Empty: the name of where it goes"
          }
          onInput=${(event) => update({ label: event.target.value })}
          autocomplete="off"
        />
        <${IconField}
          id="icon"
          label="Icon"
          placeholder="Default. Type to search, e.g. lamp"
          hint=${customIcon && !fields.icon ? "An image file is set in keys.yaml. It stays unless you choose an icon here." : undefined}
          value=${fields.icon}
          search=${search}
          onInput=${(value) => update({ icon: value })}
        />
      </div>
    <//>
    <${Section} title="Parts shown and their order" summary=${partsSummary}>
      <${FieldGroup} id="parts" legend="On the key, from the top">
        <${OrderList}
          onMove=${move}
          items=${fields.order.map((part) => ({
            key: part,
            name: PART_NAMES[part].toLowerCase(),
            content: html`<${Switch}
              label=${PART_NAMES[part]}
              checked=${!fields.hidden.includes(part)}
              disabled=${shown.length === 1 && shown[0] === part}
              onChange=${(event) => update({ hidden: event.target.checked ? fields.hidden.filter((one) => one !== part) : [...fields.hidden, part] })}
            />`,
          }))}
        />
        <small>Warnings such as OFFLINE or ERROR are always shown.</small>
      <//>
    <//>`;
}
