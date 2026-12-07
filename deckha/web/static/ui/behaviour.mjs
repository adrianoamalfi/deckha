// @ts-check
// The Screen and Pages tabs of the settings: the brightness, when the screen rests, when the deck
// goes back to its first page, the pages that show by themselves, and the knobs of a key.
// Both tabs are one form that is saved together, so one component draws both and shows one half.
import { Button } from "./button.mjs";
import { Combobox } from "./combobox.mjs";
import { RangeField, SelectField, Switch, TextField } from "./field.mjs";
import { html, useEffect, useRef, useState } from "./html.mjs";
import { Card, FieldGroup, Heading } from "./layout.mjs";

const OFF = { autocomplete: "off", autocapitalize: "off", spellcheck: false };
const MINUTES = {
  type: "number",
  min: "0.1",
  step: "any",
  inputmode: "decimal",
  placeholder: "never",
};

const text = (value) => (value == null ? "" : String(value));

/** The fields as the page shows them, from what the server says (`deck.behaviour`). */
export function startFields(behaviour, pages) {
  const { standby, homeAfter, rules, knobSeconds } = behaviour;
  const rest = standby || { after: 5, dim: 20, offAfter: 15, hours: "", entity: "", state: "on" };
  const [from = "", to = ""] = rest.hours ? rest.hours.split("-") : [];
  return {
    rest: Boolean(standby),
    after: text(rest.after),
    off: text(rest.offAfter),
    dim: text(rest.dim),
    from,
    to,
    entity: rest.entity,
    state: rest.state,
    homeAfter: text(homeAfter),
    knob: text(knobSeconds),
    rules: rules.map((rule, at) => ({ ...rule, id: at })),
    next: rules.length,
    bad: {}, // the boxes that hold something a number box cannot read
    pages,
  };
}

// What is written in a box for minutes: empty is never; anything unreadable is refused by the server.
const minutes = (fields, name) =>
  fields.bad[name] ? -1 : fields[name] === "" ? null : Number(fields[name]);

/** What is sent to the server: the body of PUT /api/behaviour. */
export function behaviourBody(fields) {
  const { from, to } = fields;
  return {
    standby: !fields.rest
      ? null
      : {
          after: minutes(fields, "after"),
          dim: Number(fields.dim),
          offAfter: minutes(fields, "off"),
          hours: from || to ? `${from}-${to}` : "",
          entity: fields.entity.trim(),
          state: fields.state,
        },
    homeAfter: minutes(fields, "homeAfter"),
    // Empty is the usual ten seconds.
    knobSeconds: fields.bad.knob ? -1 : Number(fields.knob || 10),
    rules: fields.rules.map(({ entity, state, page }) => ({ entity: entity.trim(), state, page })),
  };
}

/**
 * tab: "screen" or "pages". initial: startFields(...). hint(id) says what an entity id is.
 * onChange gets the body to save, each time something changes and once at the start; onEdit is
 * for the editor to know that a draft exists.
 */
export function BehaviourFields({ tab, initial, hint, onChange, onEdit }) {
  const [fields, setFields] = useState(initial);
  const latest = useRef(fields);
  const added = useRef(false);
  const adder = useRef(null);
  const last = useRef(null);

  const update = (change) => {
    latest.current = { ...latest.current, ...change };
    setFields(latest.current);
    onChange(behaviourBody(latest.current));
  };
  useEffect(() => {
    onChange(behaviourBody(latest.current));
  }, [onChange]);
  useEffect(() => {
    if (added.current) last.current?.focus();
    added.current = false;
  }, [fields.rules.length]);

  /** A text or number box: its value, and whether a number box holds something unreadable. */
  const typed = (name) => (event) => {
    const input = event.target;
    update({
      [name]: input.value,
      bad: { ...latest.current.bad, [name]: input.validity.badInput },
    });
  };
  const rule = (at, change) =>
    update({
      rules: latest.current.rules.map((one, index) => (index === at ? { ...one, ...change } : one)),
    });
  const addRule = () => {
    const { pages, rules, next } = latest.current;
    added.current = true;
    update({
      rules: [...rules, { id: next, entity: "", state: "", page: pages[pages.length - 1].name }],
      next: next + 1,
    });
    onEdit();
  };
  const removeRule = (at) => {
    update({ rules: latest.current.rules.filter((_, index) => index !== at) });
    adder.current?.focus();
    onEdit();
  };
  const quiet = fields.entity.trim();

  return html`<div class="ds-tabpart" id="screen-part" hidden=${tab !== "screen"}>
      <${Heading}>Screen rest<//>
      <${Switch}
        id="rest"
        label="Rest the screen"
        hint="Dim it, and later switch it off"
        checked=${fields.rest}
        onChange=${(event) => update({ rest: event.target.checked })}
      />
      ${
        fields.rest &&
        html`<div id="rest-part" class="ds-form">
          <div class="ds-row">
            <${TextField} id="rest-after" label="Dim after" value=${fields.after} onInput=${typed("after")} ...${MINUTES} />
            <${TextField} id="rest-off" label="then off after" value=${fields.off} onInput=${typed("off")} ...${MINUTES} />
          </div>
          <small>Minutes without a touch. The second time counts from the dimming.</small>
          <${RangeField}
            id="rest-dim"
            label="Brightness while dimmed"
            min="0"
            max="100"
            value=${fields.dim}
            format=${(value) => `${value}%`}
            hint="At 0 the screen goes dark, and the first touch only wakes it."
            onInput=${typed("dim")}
          />
          <div class="ds-row">
            <${TextField} id="quiet-from" label="Quiet from" type="time" value=${fields.from} onInput=${typed("from")} />
            <${TextField} id="quiet-to" label="to" type="time" value=${fields.to} onInput=${typed("to")} />
          </div>
          <small>Optional. In quiet hours the screen rests straight away; a touch wakes it for a minute.</small>
          <${Combobox}
            id="quiet-entity"
            label="Quiet also while this entity"
            list="readables"
            placeholder="Optional, e.g. a night mode"
            value=${fields.entity}
            hint=${hint(quiet) || undefined}
            onChange=${(entity) => update({ entity, bad: { ...latest.current.bad, entity: false } })}
          />
          ${quiet && html`<${TextField} id="quiet-state" label="is in the state" value=${fields.state} onInput=${typed("state")} ...${OFF} />`}
        </div>`
      }
    </div>

    <div class="ds-tabpart" id="pages-part" hidden=${tab !== "pages"}>
      <${Heading}>Pages by themselves<//>
      <${TextField}
        id="home-after"
        label="Back to the first page after"
        value=${fields.homeAfter}
        hint="Minutes without a touch. A sub-page already goes back after 30 seconds."
        onInput=${typed("homeAfter")}
        ...${MINUTES}
      />
      <${FieldGroup} legend="Automatic pages">
        <div id="rules" class="ds-form">
          ${fields.rules.map(
            (one, at) => html`<${Card} label=${`Rule ${at + 1}`} key=${one.id}>
              <${Combobox}
                label="When"
                list="readables"
                placeholder="Type a name or an id"
                value=${one.entity}
                hint=${hint(one.entity.trim()) || undefined}
                inputRef=${at === fields.rules.length - 1 ? last : undefined}
                onChange=${(entity) => rule(at, { entity })}
              />
              <div class="ds-row">
                <${TextField} label="is" placeholder="e.g. playing" value=${one.state} onInput=${(event) => rule(at, { state: event.target.value })} ...${OFF} />
                <${SelectField}
                  label="show"
                  value=${one.page}
                  options=${fields.pages.map((page) => [page.name, page.title])}
                  onChange=${(event) => rule(at, { page: event.target.value })}
                />
              </div>
              <${Button} variant="ghost" onClick=${() => removeRule(at)}>Remove rule<//>
            <//>`,
          )}
        </div>
        <${Button} id="add-rule" variant="ghost" class="ds-wide" ref=${adder} onClick=${addRule}>+ Add a rule<//>
        <small>While an entity is in a state, the deck shows a page, then goes back. The first rule that holds wins. A page waits until the deck has not been touched for 10 seconds.</small>
      <//>
      <${Heading}>Knobs of a key<//>
      <${TextField}
        id="knob-seconds"
        label="Back to the page's knobs after"
        type="number"
        min="3"
        max="600"
        step="any"
        inputmode="decimal"
        placeholder="10"
        value=${fields.knob}
        hint="Seconds without a touch, after a key has taken the knobs."
        onInput=${typed("knob")}
      />
    </div>`;
}

/**
 * The deck's brightness: a slider that saves when it is let go. value is the saved level (or
 * null), locked says a save is going on.
 */
export function Brightness({ value, locked, onCommit }) {
  const [level, setLevel] = useState(value ?? 100);
  const dragging = useRef(false);
  useEffect(() => {
    if (!dragging.current) setLevel(value ?? 100);
  }, [value]);
  return html`<${RangeField}
    id="brightness"
    label="Brightness"
    min="0"
    max="100"
    value=${level}
    format=${(shown) => (value === null && !dragging.current ? "not set" : `${shown}%`)}
    disabled=${locked}
    onInput=${(event) => {
      dragging.current = true;
      setLevel(Number(event.target.value));
    }}
    onChange=${(event) => {
      dragging.current = false;
      onCommit(Number(event.target.value));
    }}
  />`;
}
