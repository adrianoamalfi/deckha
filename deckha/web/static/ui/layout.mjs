// @ts-check
// How a panel is put together: headings, groups of fields, cards, confirmations and lists that
// can be put in order.
import { Button, IconButton } from "./button.mjs";
import { html, useEffect, useRef } from "./html.mjs";
import { cx } from "./util.mjs";

/** The title of a part of a panel. */
export function Heading({ children, class: extra, ...props }) {
  return html`<h3 class=${cx("ds-heading", extra)} ...${props}>${children}</h3>`;
}

/** A titled part of a long panel, set apart from the next by a line. */
export function Panel({ title, children, class: extra, ...props }) {
  return html`<section class=${cx("ds-panel", extra)} ...${props}>
    <${Heading}>${title}<//>
    ${children}
  </section>`;
}

/** Fields that answer one question, named by its legend. */
export function FieldGroup({ legend, children, class: extra, ...props }) {
  return html`<fieldset class=${cx("ds-form", "ds-group", extra)} ...${props}>
    <legend>${legend}</legend>
    ${children}
  </fieldset>`;
}

/** One item of a list the person adds to and takes from. label names it for screen readers. */
export function Card({ label, children, class: extra }) {
  return html`<div class=${cx("ds-form", "ds-card", extra)} role="group" aria-label=${label}>${children}</div>`;
}

/**
 * Asks before doing something, in the place where it was asked for. The main button takes the
 * focus. labelledby names the question; confirm and cancel: { id, label, onClick }.
 */
export function Confirm({ id, labelledby, confirm, cancel, children }) {
  const main = useRef(null);
  useEffect(() => {
    main.current?.focus();
  }, []);
  return html`<div id=${id} class="ds-ask" role="group" aria-labelledby=${labelledby}>
    ${children}
    <div class="ds-actions">
      <${Button} id=${confirm.id} variant="primary" ref=${main} onClick=${confirm.onClick}>${confirm.label}<//>
      <${Button} id=${cancel.id} variant="ghost" onClick=${cancel.onClick}>${cancel.label || "Cancel"}<//>
    </div>
  </div>`;
}

/**
 * Items moved up and down with two buttons each. items: [{ key, name, content }];
 * onMove(position, step) with step -1 or 1.
 */
export function OrderList({ items, onMove }) {
  return html`${items.map(
    (item, at) => html`<div class="part ds-part" data-part=${item.key} key=${item.key}>
      ${item.content}
      <${IconButton} icon="chevron-up" label=${`Move ${item.name} up`} class="up" disabled=${at === 0} onClick=${() => onMove(at, -1)} />
      <${IconButton} icon="chevron-down" label=${`Move ${item.name} down`} class="down" disabled=${at === items.length - 1} onClick=${() => onMove(at, 1)} />
    </div>`,
  )}`;
}
