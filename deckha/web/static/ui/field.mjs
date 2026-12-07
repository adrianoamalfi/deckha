// @ts-check
import { html, useId } from "./html.mjs";
import { cx } from "./util.mjs";

/**
 * A label, a control, a hint and an error, tied together for screen readers.
 * The control is the child: a function that receives the attributes it must carry.
 */
export function Field({ label, hint, error, class: extra, children, id: given }) {
  const generated = useId();
  const id = given || generated;
  const attributes = {
    id,
    "aria-describedby":
      [hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(" ") || undefined,
    "aria-invalid": error ? "true" : undefined,
  };
  return html`<div class=${cx("ds-field", error && "ds-field-error", extra)}>
    <label for=${id}>${label}</label>
    ${(Array.isArray(children) ? children[0] : children)(attributes)}
    ${hint && html`<small id=${`${id}-hint`}>${hint}</small>`}
    ${error && html`<small id=${`${id}-error`} class="ds-field-message">${error}</small>`}
  </div>`;
}

export function TextField({ label, hint, error, class: extra, id, ...props }) {
  return html`<${Field} label=${label} hint=${hint} error=${error} class=${extra} id=${id}>
    ${(attributes) => html`<input ...${attributes} ...${props} />`}
  <//>`;
}

/** options: [[value, text], ...] */
export function SelectField({ label, hint, error, options, class: extra, id, ...props }) {
  return html`<${Field} label=${label} hint=${hint} error=${error} class=${extra} id=${id}>
    ${(attributes) => html`<select ...${attributes} ...${props}>
      ${options.map(([value, text]) => html`<option value=${value}>${text}</option>`)}
    </select>`}
  <//>`;
}

/** A slider with its value written beside the label. format turns the number into text. */
export function RangeField({ label, hint, value, format = String, class: extra, id, ...props }) {
  return html`<${Field} label=${html`${label} <output class="ds-field-value">${format(value)}</output>`} hint=${hint} class=${extra} id=${id}>
    ${(attributes) => html`<input type="range" value=${value} ...${attributes} ...${props} />`}
  <//>`;
}

/** An on/off setting: a checkbox with the switch role, its label and a line of explanation. */
export function Switch({ label, hint, class: extra, id: given, ...props }) {
  const generated = useId();
  const id = given || generated;
  return html`<label class=${cx("ds-switch", extra)} for=${id}>
    <span>${label}${hint && html`<small>${hint}</small>`}</span>
    <input id=${id} type="checkbox" role="switch" ...${props} />
  </label>`;
}

/** One choice out of a few, side by side. options: [[value, text], ...] */
export function Segmented({ legend, options, value, onChange, name, class: extra }) {
  const id = useId();
  return html`<fieldset class=${cx("ds-segmented", extra)}>
    <legend>${legend}</legend>
    <div class="ds-segmented-row">
      ${options.map(
        ([key, text]) => html`<label>
          <input type="radio" name=${name || id} value=${key} checked=${value === key} onChange=${() => onChange?.(key)} />
          <span>${text}</span>
        </label>`,
      )}
    </div>
  </fieldset>`;
}

/**
 * A choice of one with a picture each, for looks that are better seen than described.
 * options: [{ value, label, src, id, thumbId, disabled }]; wide pictures for a wide window.
 */
export function ChoiceCards({ name, value, options, onChange, wide, class: extra }) {
  return html`<div class=${cx("ds-cards", wide && "ds-cards-wide", extra)}>
    ${options.map(
      (one) => html`<label id=${one.id} key=${one.value}>
        <input type="radio" name=${name} value=${one.value} checked=${value === one.value} disabled=${one.disabled} onChange=${() => onChange(one.value)} />
        <span>${one.thumbId && html`<img id=${one.thumbId} alt="" src=${one.src || undefined} />`}${one.label}</span>
      </label>`,
    )}
  </div>`;
}
