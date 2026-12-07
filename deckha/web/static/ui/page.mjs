// @ts-check
// The form of a page: its name, whether it is a sub-page, its icon, and the dot on the keys that
// open it. The editor keeps the buttons (save, remove); this draws the fields.

import { Combobox } from "./combobox.mjs";
import { Segmented, TextField } from "./field.mjs";
import { html, useEffect, useRef, useState } from "./html.mjs";
import { IconField } from "./iconfield.mjs";

/** The fields as shown, from a page of `deck.pages` (or nothing, for a new page). */
export function pageStart(found) {
  const dot = found ? found.dot : true;
  return {
    title: found ? found.named : "",
    sub: Boolean(found?.sub),
    icon: found ? found.icon : "",
    mode: dot === true ? "auto" : dot === false ? "off" : "chosen",
    chosen: Array.isArray(dot) ? dot : [],
  };
}

/** What is sent to the server for a page. */
export function pageBody(fields, home) {
  const chosen = [...new Set(fields.chosen.map((id) => id.trim()).filter(Boolean))];
  return {
    title: fields.title,
    sub: !home && fields.sub,
    icon: fields.icon.trim(),
    dot: fields.mode === "chosen" ? chosen : fields.mode === "auto",
  };
}

/** What the dot means for the way it is set, in a sentence. */
export function dotHint(fields, found, entity, entitiesKnown) {
  if (fields.mode === "off") return "No dot on the keys that open this page.";
  if (fields.mode === "chosen") {
    const unknown = entitiesKnown
      ? fields.chosen.map((id) => id.trim()).filter((id) => id && !entity(id))
      : [];
    return unknown.length
      ? `Home Assistant has no entity ${unknown.join(", ")}`
      : "Lit while one of these is on. A cover counts while not closed, a number or sensor above zero. Empty a field to drop it.";
  }
  let text =
    "Lit while a light, switch, fan, playing media or working thermostat is on, here or in a sub-page opened from here.";
  if (found && found.dot === true) {
    const names = found.watched.map((id) => entity(id)?.name || id);
    text += names.length ? ` It counts: ${names.join(", ")}.` : " Nothing on this page counts yet.";
  }
  return text;
}

/**
 * home: it is the first page. found is the page in the file, if it exists (a new page has none). entity(id) knows an entity of Home Assistant; search(text) finds icons.
 * onChange gets the body to save, each time something changes and once at the start.
 */
export function PageFields({ home, found, entity, entitiesKnown, search, onChange }) {
  const [fields, setFields] = useState(() => pageStart(found));
  const latest = useRef(fields);
  const update = (change) => {
    latest.current = { ...latest.current, ...change };
    setFields(latest.current);
    onChange(pageBody(latest.current, home));
  };
  useEffect(() => {
    onChange(pageBody(latest.current, home));
  }, [onChange, home]);

  const rows = [...fields.chosen, ""];
  const setRow = (at, value) => {
    const next = [...fields.chosen];
    next[at] = value;
    update({ chosen: next });
  };
  // Choosing begins from what counts by itself.
  const mode = (value) => {
    const change = { mode: value };
    if (value === "chosen" && found?.dot === true && !fields.chosen.some((id) => id.trim()))
      change.chosen = found.watched;
    update(change);
  };

  return html`<div class="ds-form">
    <${TextField}
      id="page-title"
      label="Name"
      maxlength="100"
      autocomplete="off"
      value=${fields.title}
      placeholder=${home ? "Home" : found ? found.name : "For example Media"}
      hint=${home ? "The first page. Empty: Home" : undefined}
      onInput=${(event) => update({ title: event.target.value })}
    />
    ${
      !home &&
      html`<div id="page-kind"><${Segmented}
        legend="Kind"
        name="kind"
        value=${fields.sub ? "sub" : ""}
        options=${[["", "Page"], ["sub", "Sub-page"]]}
        onChange=${(value) => update({ sub: value === "sub" })}
      /><small>Next and previous go round the pages. A sub-page is opened by a key, and its first key goes back.</small></div>`
    }
    <${IconField}
      id="page-icon"
      label="Icon"
      placeholder="Default. Type to search, e.g. lamp"
      hint="On the keys that open this page. A key with its own icon keeps it."
      value=${fields.icon}
      search=${search}
      onInput=${(value) => update({ icon: value })}
    />
    <div class="ds-form">
      <${Segmented}
        legend="Dot on the keys that open it"
        name="dot"
        value=${fields.mode}
        options=${[["auto", "Automatic"], ["chosen", "Chosen"], ["off", "Off"]]}
        onChange=${mode}
      />
      ${
        fields.mode === "chosen" &&
        html`<div id="dot-entities" class="ds-form">
          ${rows.map(
            (id, at) => html`<${Combobox}
              key=${at}
              list="readables"
              value=${id}
              placeholder="Type a name or an id"
              ariaLabel=${`Entity ${at + 1} that lights the dot`}
              onChange=${(entity) => setRow(at, entity)}
            />`,
          )}
        </div>`
      }
      <small id="dot-hint">${dotHint(fields, found, entity, entitiesKnown)}</small>
    </div>
  </div>`;
}
