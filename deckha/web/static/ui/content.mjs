// @ts-check
import { html, useEffect, useRef } from "./html.mjs";
import { cx, Icon } from "./util.mjs";

/** A part of a panel that can be folded. summary is what it holds, in a few words. */
export function Section({ title, summary, open, children, class: extra }) {
  return html`<details class=${cx("ds-section", extra)} open=${open}>
    <summary>${title}${summary && html`<span>${summary}</span>`}</summary>
    <div class="ds-section-body">${children}</div>
  </details>`;
}

/** Label and value pairs: rows is [[label, value], ...]. */
export function Facts({ rows, class: extra, ...props }) {
  return html`<dl class=${cx("ds-facts", extra)} ...${props}>
    ${rows.map(([label, value]) => html`<div><dt>${label}</dt><dd>${value}</dd></div>`)}
  </dl>`;
}

/** Lines of text that scroll, kept at the bottom as lines arrive. */
export function LogView({ lines, label, empty = "Nothing kept.", ...props }) {
  const box = useRef(null);
  useEffect(() => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [lines]);
  return html`<pre class="ds-log" ref=${box} tabindex="0" aria-label=${label} ...${props}>${lines.length ? lines.join("\n") : empty}</pre>`;
}

/** Text to copy, such as a command. */
export function CodeBlock({ text, label, ...props }) {
  return html`<pre class="ds-log" tabindex="0" aria-label=${label} ...${props}>${text}</pre>`;
}

/** A link that leaves the editor: it opens in a new tab and says so. */
export function ExternalLink({ href, children, ...props }) {
  return html`<a class="ds-link" href=${href} target="_blank" rel="noopener noreferrer" ...${props}>
    <span class="ds-link-text">${children}</span><${Icon} name="open-in-new" /><span class="ds-sr">(opens in a new tab)</span>
  </a>`;
}
