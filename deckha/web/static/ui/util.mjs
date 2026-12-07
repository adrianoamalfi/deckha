// @ts-check
// Small helpers every component uses.
import { html } from "./html.mjs";

/** Class names from strings, skipping what is empty or false. */
export const cx = (...names) => names.filter(Boolean).join(" ");

/** An icon of the editor chrome (see icons.css). Decorative: the control that holds it has a name. */
export function Icon({ name }) {
  return html`<i class=${`icon icon-${name}`} aria-hidden="true"></i>`;
}
