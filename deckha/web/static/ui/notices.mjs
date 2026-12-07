// @ts-check
// The editor's own messages: the status lights in the header, the notices above and beside the
// deck, what just happened (with Undo), and the summary of the page that is open. Each one is
// drawn inside an element that app.js keeps in the page and shows or hides.
import { Button } from "./button.mjs";
import { Facts } from "./content.mjs";
import { html } from "./html.mjs";

/** The three lights: { host, deck, ha }, each { text, kind } with kind "ok" or "bad". */
export function StatusBar({ lights }) {
  const light = (id, one) =>
    html`<span id=${id} class=${one.kind || ""} hidden=${!one.text}>${one.text}</span>`;
  return html`${light("host-status", lights.host)}${light("deck-status", lights.deck)}${light("ha-status", lights.ha)}`;
}

/** What is wrong with the connection, and the ways out of it. */
export function Recovery({ text, show, onReconnect, onRetryDeck, onRetryEntities }) {
  return html`<p id="recovery-text" role="status">${text}</p>
    <${Button} variant="ghost" id="reconnect" hidden=${!show.reconnect} onClick=${onReconnect}>Open connection settings<//>
    <${Button} variant="ghost" id="retry-deck" hidden=${!show.retryDeck} onClick=${onRetryDeck}>Check deck status<//>
    <${Button} variant="ghost" id="retry-entities" hidden=${!show.retryEntities} onClick=${onRetryEntities}>Retry entity list<//>`;
}

/** The invitation shown while nothing is set up. */
export function FirstKey({ onStart }) {
  return html`<p>Set up a key to control something in Home Assistant.</p>
    <${Button} variant="primary" id="start-key" onClick=${onStart}>Set up your first key<//>`;
}

/**
 * After a save that could not be confirmed, or one that found the file changed meanwhile.
 * changes: [name, value] pairs of what differs in the saved version.
 */
export function SaveRecovery({ text, changes, show, onRetry, onKeep, onLoad }) {
  return html`<p id="save-recovery-text" role="status">${text}</p>
    <${Facts} id="saved-changes" hidden=${!show.changes} rows=${changes} />
    <${Button} variant="ghost" id="retry-save-status" hidden=${!show.retry} onClick=${onRetry}>Check saved configuration<//>
    <${Button} variant="ghost" id="keep-draft" hidden=${!show.keep} onClick=${onKeep}>Keep editing my draft<//>
    <${Button} variant="ghost" id="load-saved" hidden=${!show.load} onClick=${onLoad}>Discard draft and load saved version<//>`;
}

/** What just happened; with a version to take back, an Undo button. */
export function Told({ text, bad, undo, busy, onUndo }) {
  return html`<p id="told" class=${bad ? "told bad" : "told"} role="status">${text}</p>
    <${Button} variant="ghost" id="undo" hidden=${!undo} disabled=${busy} onClick=${onUndo}>Undo<//>`;
}

/** The facts of the page that is open, shown while nothing in it is chosen. */
export function PageSummary({ rows, onEdit }) {
  return html`<${Facts} rows=${rows.map(([name, id, value]) => [name, html`<span id=${id}>${value}</span>`])} />
    <p class="intro">Choose a key, a knob, a button or the wide window to change it.</p>
    <div class="actions"><${Button} variant="primary" id="sum-edit" onClick=${onEdit}>Page settings<//></div>`;
}
