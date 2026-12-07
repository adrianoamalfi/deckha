// @ts-check
// Small things that tell a measurement at a glance: a badge, a status chip and a bar on one line.
// Colour is never the only sign: the level is also in the bar's text for screen readers, and a
// reading that is not fine opens a warning note.
import { html } from "./html.mjs";
import { Popover } from "./overlay.mjs";
import { cx } from "./util.mjs";

/** A short label in a coloured pill. kind: "neutral" | "ok" | "warn" | "bad". */
export function Badge({ kind = "neutral", children }) {
  return html`<span class=${cx("ds-badge", `ds-badge-${kind}`)}>${children}</span>`;
}

/** A state with a dot, such as "Running for 3 h". kind as for Badge. */
export function Chip({ kind = "ok", children }) {
  return html`<span class=${cx("ds-chip", `ds-chip-${kind}`)}><i aria-hidden="true"></i>${children}</span>`;
}

/** "ok", "warn" or "bad" for a value against two limits: warn from the first, bad from the second. */
export function levelOf(value, warn, bad) {
  return value >= bad ? "bad" : value >= warn ? "warn" : "ok";
}

const WORDS = { warn: "high", bad: "critical" };

/**
 * A bar from 0 to 1 and its reading, on one line. label names it for screen readers. When the
 * level is not "ok" a warning button opens the text in warning; children go after the reading
 * (a badge, an info popover).
 */
export function Gauge({ value, level, label, text, warning, children }) {
  const share = Math.max(0, Math.min(1, value));
  const word = WORDS[level];
  return html`<span class="ds-gauge" data-level=${level}>
    <span class="ds-gauge-track" role="meter" aria-label=${label} aria-valuemin="0" aria-valuemax="100"
      aria-valuenow=${Math.round(share * 100)} aria-valuetext=${word ? `${text}, ${word}` : text}>
      <span style=${{ width: `${share * 100}%` }}></span>
    </span>
    <span class="ds-gauge-text">${text}</span>
    ${word && warning && html`<${Popover} icon="alert-circle" kind=${level} label=${`${label}: ${word}. Details`}>${warning}<//>`}
    ${children}
  </span>`;
}
