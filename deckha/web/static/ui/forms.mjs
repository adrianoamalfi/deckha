// @ts-check
// The parts every form of the inspector shares: its buttons, its message, the buttons at the top
// of the panel and the line shown while saving.
import { Button, IconButton } from "./button.mjs";
import { Notice } from "./feedback.mjs";
import { html } from "./html.mjs";
import { cx } from "./util.mjs";

/**
 * The foot of a form. remove: { label, hidden } or null; remove asks twice, the second press (armed)
 * does it. save: what the main button says; saving: while it works; locked: nothing can be pressed.
 */
export function FormActions({ remove, save, wide, armed, saving, locked, onRemove }) {
  return html`${
    remove &&
    html`<${Button} variant="ghost" class="remove" hidden=${remove.hidden} disabled=${locked} onClick=${onRemove}>${armed ? "Press again to remove" : remove.label}<//>`
  }
    <${Button} type="submit" variant="primary" class=${cx("save", wide && "ds-wide")} disabled=${locked}>${saving ? "Saving…" : save}<//>`;
}

/** What a form says about the last thing done: a failure, or with done a success. */
export function FormMessage({ text, done }) {
  return html`<p class=${cx("message", "ds-message", done && "done")} role="alert">${text}</p>`;
}

/** The buttons at the top of the inspector: more actions for the chosen control, and close. */
export function HeadActions({ more, locked, onMore, onClose }) {
  return html`<${IconButton} id="more" icon="dots-horizontal" label="Move, copy and more" hidden=${!more} disabled=${locked}
      aria-haspopup="true" aria-expanded="false" aria-controls="menu" onClick=${(event) => onMore(event.currentTarget)} />
    <${Button} id="close" variant="ghost" onClick=${onClose}>Close<//>`;
}

/** The line shown while a change is being saved. */
export function Saving() {
  return html`<${Notice}>Saving configuration…<//>`;
}
