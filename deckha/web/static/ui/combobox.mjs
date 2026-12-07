// @ts-check

import { useEntityList } from "./entities.mjs";
import { html, useEffect, useId, useRef, useState } from "./html.mjs";
import { cx } from "./util.mjs";

const SHOWN = 50;

/**
 * The one way to pick an entity: a text field whose suggestions narrow as you type, by name, id or
 * kind. The value may also be typed freely unless strict is set; onChange hears every change.
 * options: [{ value, label, hint }], or list: the name of a shared list (see entities.mjs).
 */
export function Combobox({
  id: given,
  label,
  ariaLabel,
  hint,
  value,
  onChange,
  options,
  list,
  placeholder,
  strict,
  disabled,
  inputRef,
  empty = "No match",
  class: extra,
}) {
  const generated = useId();
  const id = given || generated;
  const shared = useEntityList(list);
  const all = options ?? shared ?? [];
  const [text, setText] = useState(value ?? "");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const box = useRef(/** @type {HTMLDivElement | null} */ (null));
  // A change made elsewhere (a form filled again) shows here too.
  useEffect(() => {
    if (value !== undefined && value !== text) setText(value);
  }, [value]);

  const needle = text.trim().toLowerCase();
  const matches = all.filter(
    (one) =>
      !needle || `${one.value} ${one.label} ${one.hint ?? ""}`.toLowerCase().includes(needle),
  );
  const found = matches.slice(0, SHOWN);
  const more = matches.length - found.length;
  const listed = open && found.length > 0; // the list is in the page only then

  useEffect(() => {
    if (listed)
      box.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
  }, [active, listed]);

  const choose = (one) => {
    setText(one.value);
    setOpen(false);
    onChange?.(one.value);
  };
  const keys = (event) => {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setOpen(true);
      setActive(Math.min(active + 1, found.length - 1));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActive(Math.max(active - 1, 0));
    } else if (event.key === "Enter" && listed && found[active]) {
      event.preventDefault();
      choose(found[active]);
    } else if (event.key === "Escape" && open) {
      event.preventDefault();
      setOpen(false);
    }
  };
  const left = (event) => {
    if (box.current?.contains(event.relatedTarget)) return;
    setOpen(false);
    if (strict && text !== value) setText(value ?? "");
  };

  return html`<div class=${cx("ds-field", "ds-combobox", extra)} ref=${box} onFocusOut=${left}>
    ${label && html`<label for=${id}>${label}</label>`}
    <div class="ds-combobox-anchor">
    <input
      id=${id}
      ref=${inputRef}
      role="combobox"
      aria-label=${label ? undefined : ariaLabel}
      aria-autocomplete="list"
      aria-expanded=${listed}
      aria-controls=${listed ? `${id}-list` : undefined}
      aria-activedescendant=${listed ? `${id}-option-${active}` : undefined}
      aria-describedby=${hint ? `${id}-hint` : undefined}
      autocomplete="off"
      autocapitalize="off"
      spellcheck=${false}
      placeholder=${placeholder}
      disabled=${disabled}
      value=${text}
      onInput=${(event) => {
        setText(event.target.value);
        setOpen(true);
        setActive(0);
        if (!strict) onChange?.(event.target.value);
      }}
      onFocus=${() => !disabled && setOpen(true)}
      onKeyDown=${keys}
    />
    ${
      listed &&
      html`<div class="ds-combobox-pop">
      <ul class="ds-combobox-list" role="listbox" id=${`${id}-list`} aria-label=${label || ariaLabel}>
        ${found.map(
          (
            one,
            index,
          ) => html`<li role="option" id=${`${id}-option-${index}`} aria-selected=${index === active}
            onPointerDown=${(event) => {
              event.preventDefault();
              choose(one);
            }}>
            <span>${one.label}</span><small>${one.value}</small>
          </li>`,
        )}
      </ul>
      ${more > 0 && html`<p class="ds-combobox-more">${more} more: keep typing to narrow the list</p>`}
    </div>`
    }
    ${open && found.length === 0 && all.length > 0 && html`<p class="ds-combobox-empty" role="status">${empty}</p>`}
    </div>
    ${hint && html`<small id=${`${id}-hint`}>${hint}</small>`}
  </div>`;
}
