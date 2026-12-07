// @ts-check

import { Button } from "./button.mjs";
import { html, useEffect, useState } from "./html.mjs";
import { cx, Icon } from "./util.mjs";

const KINDS = { info: "information", ok: "check", error: "alert-circle" };

/** A message in the page. The icon and the title say what kind it is, not only the colour. */
export function Notice({ kind = "info", title, children, class: extra }) {
  return html`<div class=${cx("ds-notice", `ds-notice-${kind}`, extra)} role=${kind === "error" ? "alert" : "status"}>
    <${Icon} name=${KINDS[kind]} />
    <div>${title && html`<strong>${title}</strong>`}${children}</div>
  </div>`;
}

let items = [];
let counter = 0;
const listeners = new Set();
const publish = () => {
  for (const listener of listeners) listener(items);
};

/**
 * Show a short message that goes away by itself; an action (such as Undo) is optional.
 * @param {string} message
 * @param {{ action?: string, onAction?: () => void, seconds?: number }} [options]
 */
export function toast(message, { action, onAction, seconds = 6 } = {}) {
  const id = ++counter;
  items = [...items, { id, message, action, onAction }];
  publish();
  setTimeout(() => dismiss(id), seconds * 1000);
  return id;
}

export function dismiss(id) {
  items = items.filter((item) => item.id !== id);
  publish();
}

/** Put it once in the page: it announces each message politely and holds the actions. */
export function ToastHost() {
  const [shown, setShown] = useState(items);
  useEffect(() => {
    listeners.add(setShown);
    return () => listeners.delete(setShown);
  }, []);
  return html`<div class="ds-toasts" role="status" aria-live="polite">
    ${shown.map(
      (item) => html`<div class="ds-toast" key=${item.id}>
        <span>${item.message}</span>
        ${
          item.action &&
          html`<${Button} variant="ghost" onClick=${() => {
            item.onAction?.();
            dismiss(item.id);
          }}>${item.action}<//>`
        }
      </div>`,
    )}
  </div>`;
}
