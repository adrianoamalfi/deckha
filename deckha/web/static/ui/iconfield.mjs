// @ts-check
// An icon chosen by typing a word and picking from what matches.
import { TextField } from "./field.mjs";
import { html, useEffect, useRef, useState } from "./html.mjs";

/**
 * value: the icon's name. search(text) gives [{ name, glyph }]. onInput gets the new text and is
 * called again with the name when one of the results is picked.
 */
export function IconField({ label, hint, value, placeholder, search, onInput, id }) {
  const [found, setFound] = useState([]);
  const asked = useRef(0);
  const typed = useRef(false); // a saved icon is not searched for when the form opens
  useEffect(() => {
    const text = value.trim();
    const turn = ++asked.current;
    if (!typed.current || text.length < 2) {
      setFound([]);
      return undefined;
    }
    const timer = setTimeout(async () => {
      const list = await search(text).catch(() => []);
      if (turn === asked.current) setFound(list);
    }, 300);
    return () => clearTimeout(timer);
  }, [value, search]);
  return html`<div class="ds-form">
    <${TextField}
      id=${id}
      label=${label}
      placeholder=${placeholder}
      value=${value}
      hint=${hint}
      autocomplete="off"
      autocapitalize="off"
      spellcheck=${false}
      onInput=${(event) => {
        typed.current = true;
        onInput(event.target.value);
      }}
    />
    <div class="ds-icons" hidden=${!found.length}>
      ${found.map(
        (icon) => html`<button
          type="button"
          class="ds-icon-pick"
          title=${icon.name}
          aria-label=${icon.name}
          onClick=${(event) => {
            setFound([]);
            onInput(icon.name, true);
            // The form around hears that something was chosen, as if it had been typed.
            event.currentTarget.dispatchEvent(new Event("input", { bubbles: true }));
          }}
        ><i class="icon" aria-hidden="true">${icon.glyph}</i></button>`,
      )}
    </div>
  </div>`;
}
