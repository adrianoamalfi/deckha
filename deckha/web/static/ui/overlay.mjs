// @ts-check

import { Button, IconButton } from "./button.mjs";
import { html, useEffect, useId, useRef, useState } from "./html.mjs";
import { cx } from "./util.mjs";

/**
 * A button that opens a short list of actions: arrows move, Enter chooses, Escape closes.
 * items: [{ label, onSelect, disabled, danger }]
 */
export function Menu({ label, icon = "dots-horizontal", items, class: extra }) {
  const [open, setOpen] = useState(false);
  const root = useRef(null);
  const id = useId();

  const close = (focusButton) => {
    setOpen(false);
    if (focusButton) root.current?.querySelector("button")?.focus();
  };

  useEffect(() => {
    if (!open) return undefined;
    root.current?.querySelector("[role=menuitem]:not(:disabled)")?.focus();
    const outside = (event) => {
      if (!root.current?.contains(event.target)) setOpen(false);
    };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);

  const keys = (event) => {
    const buttons = [...root.current.querySelectorAll("[role=menuitem]:not(:disabled)")];
    const at = buttons.indexOf(document.activeElement);
    const go = (to) => {
      event.preventDefault();
      buttons[(to + buttons.length) % buttons.length]?.focus();
    };
    if (event.key === "ArrowDown") go(at + 1);
    else if (event.key === "ArrowUp") go(at - 1);
    else if (event.key === "Home") go(0);
    else if (event.key === "End") go(-1);
    else if (event.key === "Escape") {
      event.preventDefault();
      close(true);
    } else if (event.key === "Tab") close(false);
  };

  return html`<div class=${cx("ds-menu-wrap", extra)} ref=${root}>
    <${IconButton} icon=${icon} label=${label} aria-haspopup="menu" aria-expanded=${open} aria-controls=${id} onClick=${() => setOpen(!open)} />
    ${
      open &&
      html`<div class="ds-menu" role="menu" id=${id} aria-label=${label} onKeyDown=${keys}>
      ${items.map(
        (
          item,
        ) => html`<button type="button" role="menuitem" class=${cx(item.danger && "ds-menu-danger")} disabled=${item.disabled}
          onClick=${() => {
            close(true);
            item.onSelect?.();
          }}>${item.label}</button>`,
      )}
    </div>`
    }
  </div>`;
}

/**
 * A window over the page, on the native dialog element: focus stays inside, Escape closes it.
 * With sheet it rises from the bottom on a phone. actions: buttons for the foot.
 */
export function Dialog({ open, title, onClose, sheet, children, actions }) {
  const box = useRef(null);
  const id = useId();
  useEffect(() => {
    const dialog = box.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);
  return html`<dialog class=${cx("ds-dialog", sheet && "ds-dialog-sheet")} ref=${box} aria-labelledby=${id} onClose=${onClose}>
    <div class="ds-dialog-head">
      <h2 id=${id}>${title}</h2>
      <${IconButton} icon="close" label="Close" onClick=${() => box.current?.close()} />
    </div>
    <div class="ds-dialog-body">${children}</div>
    ${actions && html`<div class="ds-dialog-actions">${actions}</div>`}
  </dialog>`;
}

export { Button };

/**
 * An icon button that opens a small floating note beside it: for the detail a line does not have
 * room for. It closes with Escape (focus returns to the button) or a press anywhere else.
 * icon: "information" for detail, "alert-circle" for a warning.
 */
export function Popover({ label, icon = "information", kind, children, class: extra }) {
  const [open, setOpen] = useState(false);
  const root = useRef(/** @type {HTMLSpanElement | null} */ (null));
  const id = useId();
  useEffect(() => {
    if (!open) return undefined;
    const outside = (event) => {
      if (!root.current?.contains(event.target)) setOpen(false);
    };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);
  const keys = (event) => {
    if (event.key !== "Escape" || !open) return;
    event.stopPropagation();
    setOpen(false);
    root.current?.querySelector("button")?.focus();
  };
  return html`<span class=${cx("ds-popover", kind && `ds-popover-${kind}`, extra)} ref=${root} onKeyDown=${keys}>
    <${IconButton} icon=${icon} label=${label} aria-expanded=${String(open)} aria-controls=${id} onClick=${() => setOpen(!open)} />
    ${open && html`<span class="ds-popover-panel" id=${id} role="note">${children}</span>`}
  </span>`;
}
