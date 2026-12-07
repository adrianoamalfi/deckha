// @ts-check
// The row of pages above the deck and the menu of the page that is open.
import { Button } from "./button.mjs";
import { html } from "./html.mjs";

/**
 * pages: [{ name, title, sub, openedFrom }]; page: the open one; ready: false while no file is
 * known. drag(page) gives the drag handlers of its tab; onMore gets the button that was pressed.
 */
export function PageTabs({ pages, page, adding, ready, moreLabel, onShow, onAdd, onMore, drag }) {
  const tab = (
    one,
  ) => html`<${Button} variant="ghost" class="ds-btn-small tab" key=${one.name} data-page=${one.name}
      aria-pressed=${String(one.name === page)} onClick=${() => onShow(one.name)} ...${drag(one)}>
      <span class="tab-name">${one.title}</span>
      ${one.sub && html`<small>${one.openedFrom.length ? `from ${one.openedFrom.join(", ")}` : "no key opens it"}</small>`}
    <//>`;
  const more = html`<${Button} variant="ghost" class="ds-btn-small page-more" key="more" aria-label=${moreLabel}
      aria-haspopup="true" aria-expanded="false" disabled=${!ready} onClick=${(event) => onMore(event.currentTarget)}>⋯<//>`;
  const list = (own) => own.flatMap((one) => (one.name === page ? [tab(one), more] : [tab(one)]));
  const rounds = pages.filter((one) => !one.sub);
  const subs = pages.filter((one) => one.sub);
  return html`${list(rounds)}
    <${Button} variant="ghost" class="ds-btn-small add" aria-pressed=${String(adding)} disabled=${!ready} onClick=${onAdd}>+ Page<//>
    ${subs.length > 0 && html`<span class="sub-label">Sub-pages:</span>`}
    ${list(subs)}`;
}

/** The ways to change the open page; the first page cannot be moved. */
export function PageMenu({ first, onEdit, onLeft, onRight, onDuplicate }) {
  return html`<${Button} variant="ghost" id="page-edit" onClick=${onEdit}>Page settings…<//>
    <${Button} variant="ghost" id="page-left" hidden=${first} onClick=${onLeft}>Move left<//>
    <${Button} variant="ghost" id="page-right" hidden=${first} onClick=${onRight}>Move right<//>
    <${Button} variant="ghost" id="page-duplicate" onClick=${onDuplicate}>Duplicate<//>`;
}
