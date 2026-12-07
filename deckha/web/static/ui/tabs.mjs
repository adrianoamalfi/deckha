// @ts-check
import { html } from "./html.mjs";

/**
 * Tabs that follow the ARIA pattern: arrows, Home and End move between them.
 * tabs: [{ id, label }]. Show the content with a TabPanel that has the same prefix, or give
 * panel: the id of one element that holds whatever the selected tab shows.
 */
export function Tabs({ label, prefix, tabs, value, onChange, panel }) {
  const move = (event) => {
    const keys = { ArrowRight: 1, ArrowLeft: -1 };
    const at = tabs.findIndex((tab) => tab.id === value);
    let next;
    if (event.key in keys) next = (at + keys[event.key] + tabs.length) % tabs.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = tabs.length - 1;
    else return;
    event.preventDefault();
    onChange(tabs[next].id);
    document.getElementById(`${prefix}-tab-${tabs[next].id}`)?.focus();
  };
  return html`<div class="ds-tabs" role="tablist" aria-label=${label} onKeyDown=${move}>
    ${tabs.map(
      (tab) => html`<button
        type="button"
        role="tab"
        id=${`${prefix}-tab-${tab.id}`}
        aria-selected=${tab.id === value}
        aria-controls=${panel || `${prefix}-panel-${tab.id}`}
        tabindex=${tab.id === value ? 0 : -1}
        onClick=${() => onChange(tab.id)}
      >${tab.label}</button>`,
    )}
  </div>`;
}

export function TabPanel({ prefix, id, value, children }) {
  return html`<div role="tabpanel" id=${`${prefix}-panel-${id}`} aria-labelledby=${`${prefix}-tab-${id}`} hidden=${id !== value}>${children}</div>`;
}
