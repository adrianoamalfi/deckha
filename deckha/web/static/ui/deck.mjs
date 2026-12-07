// @ts-check
// The deck as drawn in the editor: the grid of keys with the wide window, and the rows of buttons
// and knobs. They are plain buttons so that each one can be chosen, dragged and described.
import { Button } from "./button.mjs";
import { html } from "./html.mjs";
import { cx } from "./util.mjs";

/**
 * keys: [{ index, label, pressed, filled, src, draggable, source, destination }]; wide: { pressed,
 * label, src }. choose(kind, index) selects one; drag(kind, index) gives its drag handlers.
 */
export function KeyGrid({ keys, wide, choose, drag }) {
  return html`${keys.map(
    (key) => html`<button type="button" key=${key.index}
      class=${cx("key", key.filled && "filled", key.source && "source", key.destination && "destination")}
      aria-pressed=${String(key.pressed)} aria-label=${key.label} draggable=${key.draggable}
      onClick=${() => choose("key", key.index)} ...${drag("key", key.index)}>
      ${key.src ? html`<img alt="" src=${key.src} draggable=${false} />` : "+"}
    </button>`,
  )}
    <button type="button" id="window" class="window" aria-pressed=${String(wide.pressed)}
      aria-label=${wide.label} onClick=${() => choose("window", 0)}>
      ${wide.src ? html`<img alt="" src=${wide.src} />` : "Wide window: the deck's clock"}
    </button>`;
}

/** The buttons or the knobs: kind is "button" or "dial". */
export function ControlRow({ kind, controls, choose, drag }) {
  return html`${controls.map(
    (one) => html`<button type="button" key=${one.index}
      class=${cx("control", one.empty && "empty", one.inherited && "inherited", one.source && "source", one.destination && "destination")}
      aria-pressed=${String(one.pressed)} aria-label=${one.label} title=${one.title} draggable=${one.draggable}
      onClick=${() => choose(kind, one.index)} ...${drag(kind, one.index)}>
      <i aria-hidden="true">${one.glyph}</i><span>${one.name}</span><em>${one.detail || null}</em><b hidden=${!one.held}>HOLD</b>
    </button>`,
  )}`;
}

/** The line shown while a control is being moved or copied. */
export function MovingStrip({ text, done, onStop }) {
  return html`<span>${text}</span> <${Button} variant="ghost" class="ds-btn-small" onClick=${onStop}>${done}<//>`;
}

/** What can be done with the chosen control besides editing it. */
export function KeyMenu({ locked, own, onMove, onCopy }) {
  return html`<${Button} variant="ghost" id="move" disabled=${locked || !own} onClick=${onMove}>Move to…<small id="move-hint">${own ? "Swaps if the place is taken" : "Set on the first page: move it from there"}</small><//>
    <${Button} variant="ghost" id="copy" disabled=${locked} onClick=${onCopy}>Copy to…<small>Keeps the original</small><//>`;
}
