// @ts-check
// The page that asks for the code shown on the deck. Nothing else is reachable until it is given.
import { Button } from "./button.mjs";
import { Notice } from "./feedback.mjs";
import { TextField } from "./field.mjs";
import { html, useEffect, useRef, useState } from "./html.mjs";

/** The words of a failure, whatever was thrown. */
const reason = (error) => (error instanceof Error ? error.message : String(error));

/**
 * api: { request() gives { seconds }, pair(code) signs in or throws }. The button asking for the
 * code goes back to its first words after a few seconds, so it can be pressed again.
 */
export function SignIn({ api }) {
  const [code, setCode] = useState("");
  const [message, setMessage] = useState("");
  const [seconds, setSeconds] = useState(0); // while the code is on the deck, how long it lasts
  const field = useRef(/** @type {HTMLInputElement | null} */ (null));
  const reset = useRef(/** @type {ReturnType<typeof setTimeout> | undefined} */ (undefined));
  useEffect(() => () => clearTimeout(reset.current), []);

  const ask = async () => {
    setMessage("");
    setSeconds(-1); // asking
    try {
      const answer = await api.request();
      setSeconds(answer.seconds);
      field.current?.focus();
      reset.current = setTimeout(() => setSeconds(0), 5000);
    } catch (error) {
      setMessage(reason(error));
      setSeconds(0);
    }
  };
  const submit = async (event) => {
    event.preventDefault();
    setMessage("");
    try {
      await api.pair(code.replace(/\s/g, ""));
      setCode("");
    } catch (error) {
      setMessage(reason(error));
    }
  };

  return html`<h1>Sign in with a code from your deck</h1>
    <p>The code appears on the wide window of the deck and lasts 2 minutes.</p>
    <${Button} id="ask" variant="primary" class="ds-wide" disabled=${seconds !== 0} onClick=${ask}>
      ${seconds > 0 ? `Code on the deck for ${seconds} s` : "Show the code on the deck"}
    <//>
    <form id="code-form" class="ds-form" onSubmit=${submit}>
      <${TextField}
        id="code"
        label="6-digit code"
        inputmode="numeric"
        autocomplete="one-time-code"
        maxlength="7"
        required
        ref=${field}
        value=${code}
        onInput=${(event) => setCode(event.target.value)}
      />
      <${Button} type="submit" variant="ghost" class="ds-wide">Open the editor<//>
    </form>
    <div id="pair-message" role="alert">${message && html`<${Notice} kind="error">${message}<//>`}</div>`;
}
