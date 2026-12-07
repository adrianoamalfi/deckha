// @ts-check
// The Home Assistant tab of the settings: where it is, the token, and whether automations can
// reach the deck. The form element stays in the page (the editor saves it); this draws its fields.
import { Button } from "./button.mjs";
import { TextField } from "./field.mjs";
import { html, useRef, useState } from "./html.mjs";
import { Heading } from "./layout.mjs";

const OFF = { autocomplete: "off", autocapitalize: "off", spellcheck: false };

/**
 * values: { url, hasToken, problem }. The fields start from them, and start again when the
 * component is given a new key. onInput gets what is typed, each time it changes; the editor
 * submits the form and reads it from there.
 */
export function ConnectionFields({ values, testing, onInput }) {
  const [fields, setFields] = useState({ url: values.url, token: "" });
  const latest = useRef(fields); // two fields can change before the page draws again
  const typed = (field) => (event) => {
    latest.current = { ...latest.current, [field]: event.target.value };
    setFields(latest.current);
    onInput(latest.current);
  };
  const { url, token } = fields;
  return html`<div class="ds-form">
    <${Heading}>Home Assistant<//>
    <${TextField}
      id="url"
      label="Home Assistant address"
      type="url"
      value=${url}
      placeholder="http://homeassistant.local:8123"
      onInput=${typed("url")}
      ...${OFF}
    />
    <${TextField}
      id="token"
      label="Access token"
      type="password"
      value=${token}
      placeholder=${values.hasToken && !values.problem ? "Saved. Type a new one to replace it" : "Paste a long-lived access token"}
      hint="Never shown again. Needed again if you change the address."
      onInput=${typed("token")}
      ...${OFF}
    />
    <${Button} variant="primary" type="submit" class="save ds-wide" disabled=${testing}>${testing ? "Testing…" : "Test and save"}<//>
  </div>`;
}

/** What automations can do with the deck, and whether they can reach it now. */
export function Orders({ commands }) {
  const text =
    commands === true
      ? "Automations can reach the deck."
      : commands === false
        ? "Automations cannot reach the deck: the token's user is not an administrator. Everything else works."
        : "Known once the deck is connected to Home Assistant.";
  return html`<${Heading}>From automations<//>
    <p id="orders-state" class=${commands === false ? "bad" : ""} role="status">${text}</p>
    <small>Automations can show a notice or a page, point out a key, and wake or rest the screen. They send the event <code>deckha_command</code>; the documentation has examples.</small>`;
}
