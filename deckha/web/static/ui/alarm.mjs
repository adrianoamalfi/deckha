// @ts-check
// The code of an alarm panel, set from the editor and never shown back: the page only learns
// whether there is one. It is kept on the Raspberry Pi in a file of its own, outside the keys file.

import { Button } from "./button.mjs";
import { SelectField, TextField } from "./field.mjs";
import { html, useState } from "./html.mjs";
import { Panel } from "./layout.mjs";

/**
 * entity: the entry of /api/entities for the panel, with the status of its stored code.
 * onSave(code) and onClear() send it to the editor's server and say when they are done.
 */
export function AlarmCode({ entity, onSave, onClear, id = "alarm-code" }) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [message, setMessage] = useState("");
  const state = entity.code;
  if (!state) return null;

  const run = async (job, done) => {
    setBusy(true);
    setProblem("");
    setMessage("");
    try {
      await job();
      setCode("");
      setMessage(done);
    } catch (error) {
      setProblem(String(/** @type {Error} */ (error)?.message || "The code was not saved"));
    } finally {
      setBusy(false);
    }
  };
  const hint = state.set
    ? "A code is kept on the Raspberry Pi. Type another to replace it."
    : state.needed
      ? "This panel asks for a code to disarm. Without one here, disarming from the deck is refused."
      : "This panel does not ask for a code.";
  const save = () => run(() => onSave(code), "Code saved.");
  // The field stands inside the form of the key: what is typed here is no change to the key, and
  // Enter saves the code, not the key.
  const onKeyDown = (event) => {
    if (event.key !== "Enter") return;
    event.preventDefault();
    if (code && !busy && !state.error) save();
  };
  return html`<div id=${id} class="ds-form">
    <${TextField}
      id=${`${id}-input`}
      label="Alarm code"
      type="password"
      inputmode=${state.format === "number" ? "numeric" : "text"}
      autocomplete="off"
      maxlength="32"
      value=${code}
      hint=${hint}
      error=${problem || state.error || undefined}
      disabled=${busy || Boolean(state.error)}
      onKeyDown=${onKeyDown}
      onInput=${(event) => {
        event.stopPropagation();
        setCode(event.target.value);
      }}
    />
    <div class="ds-actions">
      <${Button} id=${`${id}-save`} variant="ghost" disabled=${busy || !code || Boolean(state.error)} onClick=${save}>Save code<//>
      ${
        state.set &&
        html`<${Button} id=${`${id}-clear`} variant="ghost" disabled=${busy} onClick=${() => run(onClear, "Code removed.")}>Remove code<//>`
      }
    </div>
    <small role="status">${message}</small>
  </div>`;
}

export function AlarmSettings({ panels, api }) {
  const [picked, setPicked] = useState("");
  const panel =
    panels.find((item) => item.id === picked) || (panels.length === 1 ? panels[0] : null);
  return html`<${Panel} title="Alarm codes">
    ${
      panels.length > 1 &&
      html`<${SelectField}
      id="alarm-panel"
      label="Alarm panel"
      options=${[["", "Choose a panel"], ...panels.map((item) => [item.id, item.name || item.id])]}
      value=${panel?.id || ""}
      onChange=${(event) => setPicked(event.target.value)}
    />`
    }
    ${
      panel &&
      html`<${AlarmCode}
      id="settings-alarm-code"
      key=${panel.id}
      entity=${panel}
      onSave=${(code) => api.save(panel.id, code)}
      onClear=${() => api.clear(panel.id)}
    />`
    }
  <//>`;
}
