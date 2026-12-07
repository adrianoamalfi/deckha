// @ts-check
// The form of the wide window: which view to look at, what this page shows on arriving, the
// values (up to three) and how they are drawn, the views the window goes round, and which media
// player and weather entity it reads. The editor keeps the save button and the preview picture.

import { Combobox } from "./combobox.mjs";
import { Section } from "./content.mjs";
import { ChoiceCards, Segmented, SelectField, Switch, TextField } from "./field.mjs";
import { html, useEffect, useRef, useState } from "./html.mjs";
import { FieldGroup, Heading } from "./layout.mjs";

export const VIEWS = {
  clock: "Clock",
  playing: "Now playing",
  values: "Values",
  weather: "Weather",
};
const VIEW_HINTS = {
  clock: "The deck's own",
  playing: "Takes the window by itself when music starts",
  values: "Up to three for each page",
  weather: "Condition and temperature of a weather entity",
};
const STYLES = [
  ["numbers", "Numbers"],
  ["arcs", "Arcs"],
  ["bars", "Bars"],
  ["big", "One large (value 1)"],
];
const NUMBER = { type: "number", step: "any", inputmode: "decimal", placeholder: "automatic" };

const text = (value) => (value == null ? "" : String(value));

/** The fields as shown, from `deck.window` and whether this is not the first page. */
export function windowStart(settings, further) {
  return {
    views: settings.views,
    order: settings.views, // the order written in the file stays
    player: settings.player,
    weather: settings.weather,
    preferred: settings.preferred,
    own: settings.own,
    style: settings.style || (further ? "" : "numbers"),
    values: [0, 1, 2].map((at) => {
      const value = settings.values[at] || { entity: "", label: "" };
      return {
        entity: value.entity,
        label: value.label,
        min: text(value.min),
        max: text(value.max),
      };
    }),
  };
}

/** What is sent to the server for the window (the editor adds the icons). */
export function windowBody(fields, home) {
  const checked = Object.keys(VIEWS).filter((view) => fields.views.includes(view));
  const kept = fields.order.filter((view) => checked.includes(view));
  const limit = (value) => (value === "" ? null : Number(value));
  const values = fields.values.map((one) => ({
    entity: one.entity.trim(),
    label: one.label,
    min: limit(one.min),
    max: limit(one.max),
  }));
  return {
    views: [...kept, ...checked.filter((view) => !kept.includes(view))],
    player: fields.player,
    weather: fields.weather,
    preferred: fields.preferred,
    style: fields.style,
    values: home || fields.own ? values.filter((one) => one.entity) : null,
  };
}

/** A list of [id, name] to choose from, keeping the chosen one that Home Assistant does not list now. */
function withWanted(list, wanted) {
  const all = [["", "None"], ...list];
  return wanted && !list.some(([id]) => id === wanted) ? [...all, [wanted, wanted]] : all;
}

/**
 * initial: windowStart(...); signature changes when the file does (the fields start again from
 * `initial`). home: the first page. players, weathers: [[id, name]]. entity(id): an entity that can
 * be shown. thumbs: { numbers: url, ... } of how the values would look. show: the view looked at.
 * onChange gets the body; onShow the view to look at.
 */
export function WindowFields({
  initial,
  signature,
  home,
  players,
  weathers,
  entity,
  entitiesKnown,
  thumbs,
  show,
  onChange,
  onShow,
}) {
  const [fields, setFields] = useState(initial);
  const latest = useRef(fields);
  const seen = useRef(signature);
  const update = (change) => {
    latest.current = { ...latest.current, ...change };
    setFields(latest.current);
    onChange(windowBody(latest.current, home));
  };
  useEffect(() => {
    if (seen.current !== signature) {
      seen.current = signature;
      latest.current = initial;
      setFields(initial);
    }
    onChange(windowBody(latest.current, home));
  }, [signature, initial, home, onChange]);

  const mine = home || fields.own;
  const setValue = (at, change) =>
    update({
      values: latest.current.values.map((one, index) =>
        index === at ? { ...one, ...change } : one,
      ),
    });
  const on = (view) => fields.views.includes(view);
  const toggle = (view, checked) =>
    update({
      views: checked ? [...fields.views, view] : fields.views.filter((one) => one !== view),
    });

  return html`<${Segmented}
      legend="View to preview"
      class="shows"
      name="show"
      value=${show}
      options=${Object.entries(VIEWS)}
      onChange=${onShow}
    />
    <small>Which view to preview. On the deck, pressing the window goes round the views switched on.</small>

    <${Heading} id="this-page">This page<//>
    <${SelectField}
      id="preferred"
      label="On arriving here, show"
      value=${fields.preferred}
      options=${[["", "No preference"], ...Object.entries(VIEWS)]}
      onChange=${(event) => update({ preferred: event.target.value })}
    />
    ${
      !home &&
      html`<${Switch}
        id="own"
        label="Own values"
        hint="Off: those of the first page"
        checked=${fields.own}
        onChange=${(event) => update({ own: event.target.checked })}
      />`
    }
    <div id="values" class="ds-form">
      ${fields.values.map((one, at) => {
        const id = one.entity.trim();
        const known = entity(id);
        const placeholder = known?.name || "The one from Home Assistant";
        const limits = [one.min, one.max];
        const level =
          fields.style !== "numbers" && limits.some((limit) => limit !== "")
            ? ` · ${limits.map((limit) => limit || "auto").join(" to ")}`
            : "";
        const number = at + 1;
        return html`<${Section}
          key=${number}
          title=${`Value ${number}`}
          summary=${!mine ? "as on the first page" : id ? `${one.label || placeholder}${level}` : "empty"}
        >
          <${Combobox}
            id=${`value-${number}`}
            label="Entity"
            list="readables"
            placeholder="A sensor, weather, thermostat…"
            value=${one.entity}
            disabled=${!mine}
            hint=${
              known
                ? `${known.name || id} (${known.domain})`
                : id && entitiesKnown
                  ? "Home Assistant has no entity with this id that can be shown here"
                  : undefined
            }
            onChange=${(entity) => setValue(at, { entity })}
          />
          ${
            id &&
            html`<div id=${`value-${number}-more`} class="ds-form">
              <${TextField}
                id=${`value-${number}-label`}
                label="Name on the window"
                maxlength="100"
                value=${one.label}
                placeholder=${placeholder}
                disabled=${!mine}
                onInput=${(event) => setValue(at, { label: event.target.value })}
                autocomplete="off"
              />
              ${
                fields.style !== "numbers" &&
                html`<div class="ds-row">
                  <${TextField} id=${`value-${number}-min`} label="Level from" value=${one.min} disabled=${!mine} onInput=${(event) => setValue(at, { min: event.target.value })} ...${NUMBER} />
                  <${TextField} id=${`value-${number}-max`} label="to" value=${one.max} disabled=${!mine} onInput=${(event) => setValue(at, { max: event.target.value })} ...${NUMBER} />
                </div>`
              }
            </div>`
          }
        <//>`;
      })}
    </div>

    <${FieldGroup} legend="Values drawn as">
      <${ChoiceCards}
        wide
        name="values-style"
        value=${fields.style}
        onChange=${(style) => update({ style })}
        options=${[
          ...(home ? [] : [{ value: "", label: "As on the first page", id: "style-same" }]),
          ...STYLES.map(([style, name]) => ({
            value: style,
            label: name,
            id: `style-${style}`,
            src: thumbs[style],
            thumbId: `thumb-${style}`,
          })),
        ]}
      />
      <small id="values-style-hint">${
        fields.style === "big"
          ? "Only value 1 is shown"
          : fields.style === "numbers"
            ? ""
            : "A level needs a minimum and a maximum: percentages and temperatures have usual ones"
      }</small>
    <//>

    <${Heading}>All pages<//>
    <${FieldGroup} legend="Views the window goes round">
      ${Object.entries(VIEWS).map(
        ([view, name]) =>
          html`<${Switch} key=${view} name="view" value=${view} label=${name} hint=${VIEW_HINTS[view]} checked=${on(view)} onChange=${(event) => toggle(view, event.target.checked)} />`,
      )}
    <//>

    <${SelectField}
      id="player"
      label="Media player"
      value=${fields.player}
      hint=${on("playing") && !fields.player ? "Choose one, or there is never a track to show" : "Whose track is shown"}
      options=${withWanted(players, fields.player)}
      onChange=${(event) => update({ player: event.target.value })}
    />
    <${SelectField}
      id="weather"
      label="Weather"
      value=${fields.weather}
      hint=${on("weather") && !fields.weather ? "Choose one, or there is never any weather to show" : "Whose weather is shown"}
      options=${withWanted(weathers, fields.weather)}
      onChange=${(event) => update({ weather: event.target.value })}
    />
    <small>A knob, the sign-in code and notices take the window for a moment.</small>`;
}
