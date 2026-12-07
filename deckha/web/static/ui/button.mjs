// @ts-check
import { html } from "./html.mjs";
import { cx, Icon } from "./util.mjs";

/**
 * A button. variant: "default" | "primary" | "ghost" | "danger". A button that only shows an
 * icon is an IconButton, which must have a label.
 */
export function Button({ variant = "default", icon, class: extra, children, ...props }) {
  return html`<button type="button" class=${cx("ds-btn", `ds-btn-${variant}`, extra)} ...${props}>
    ${icon && html`<${Icon} name=${icon} />`}${children}
  </button>`;
}

/** A square button with an icon and an accessible name (also its tooltip). */
export function IconButton({ icon, label, class: extra, ...props }) {
  return html`<button type="button" class=${cx("ds-btn", "ds-btn-ghost", "ds-btn-icon", extra)} aria-label=${label} title=${label} ...${props}>
    <${Icon} name=${icon} />
  </button>`;
}
