// @ts-check
// The parts of the editor's page that are already built from components. The rest of the page
// (app.js) calls these to put them in place; each one moves here as its family is migrated.

import { AlarmSettings } from "./alarm.mjs";
import { BehaviourFields, Brightness } from "./behaviour.mjs";

export { startFields } from "./behaviour.mjs";

import { ButtonFields, DialFields, KeyFields } from "./controls.mjs";
import { ControlRow, KeyGrid, KeyMenu, MovingStrip } from "./deck.mjs";
import { Notice } from "./feedback.mjs";
import { FormActions, FormMessage, HeadActions, Saving } from "./forms.mjs";
import { AppHeader, SettingsBelow } from "./header.mjs";
import { ConnectionFields, Orders } from "./homeassistant.mjs";
import { html, render } from "./html.mjs";
import { FirstKey, PageSummary, Recovery, SaveRecovery, Told } from "./notices.mjs";
import { PageFields } from "./page.mjs";
import { PageMenu, PageTabs } from "./pages.mjs";
import { SignIn } from "./signin.mjs";
import { WindowFields } from "./window.mjs";

export { dialStart, doesStart, keyStart } from "./controls.mjs";
export { setEntityLists } from "./entities.mjs";
export { windowStart } from "./window.mjs";

import { SystemSettings } from "./system.mjs";
import { Tabs } from "./tabs.mjs";

/**
 * The tabs of the settings. Returns a function that shows which one is selected; panel is the
 * id of the element that holds the selected tab's content.
 */
export function mountSettingsTabs(element, tabs, onChange, panel) {
  return (value) => {
    render(
      html`<${Tabs} label="Settings" prefix="settings" panel=${panel} tabs=${tabs} value=${value} onChange=${onChange} />`,
      element,
    );
  };
}

/** The System tab, read afresh each time it opens. Pass api = null to take it away. */
export function mountSystem(element, api) {
  render(api ? html`<${SystemSettings} api=${api} />` : null, element);
}

/** The fields of the Home Assistant form; props are those of ConnectionFields, plus a key. */
export function mountConnection(element, props) {
  render(html`<${ConnectionFields} key=${props.key} ...${props} />`, element);
}

export function mountAlarmSettings(element, panels, api) {
  render(panels.length ? html`<${AlarmSettings} panels=${panels} api=${api} />` : null, element);
}

/** The note on what automations can do. */
export function mountOrders(element, commands) {
  render(html`<${Orders} commands=${commands} />`, element);
}

/** The Screen and Pages fields (one form); props are those of BehaviourFields, plus a key. */
export function mountBehaviour(element, props) {
  render(html`<${BehaviourFields} key=${props.key} ...${props} />`, element);
}

/** The bar at the top; props are those of AppHeader. */
export function mountHeader(element, props) {
  render(html`<${AppHeader} ...${props} />`, element);
}

export function mountSettingsBelow(element, props) {
  render(html`<${SettingsBelow} ...${props} />`, element);
}

/** The foot of a form; props are those of FormActions. */
export function mountActions(element, props) {
  render(html`<${FormActions} ...${props} />`, element);
}

export function mountMessage(element, props) {
  render(html`<${FormMessage} ...${props} />`, element);
}

/** The buttons at the top of the inspector. */
export function mountHeadActions(element, props) {
  render(html`<${HeadActions} ...${props} />`, element);
}

export function mountSaving(element) {
  render(html`<${Saving} />`, element);
}

/** A message that stops saving; text empty takes it away. */
export function mountBanner(element, text) {
  render(text ? html`<${Notice} kind="error" title="Saving is paused">${text}<//>` : null, element);
}

/** The notice about the connection; props are those of Recovery. */
export function mountRecovery(element, props) {
  render(html`<${Recovery} ...${props} />`, element);
}

export function mountFirstKey(element, props) {
  render(html`<${FirstKey} ...${props} />`, element);
}

/** The notice after a save that was not confirmed or met a changed file. */
export function mountSaveRecovery(element, props) {
  render(html`<${SaveRecovery} ...${props} />`, element);
}

/** What just happened, with Undo. */
export function mountTold(element, props) {
  render(html`<${Told} ...${props} />`, element);
}

/** The facts of the page that is open. */
export function mountSummary(element, props) {
  render(html`<${PageSummary} ...${props} />`, element);
}

/** The deck: keys with the wide window, then the buttons and the knobs. */
export function mountDeck(grid, buttons, dials, props) {
  const { keys, wide, buttons: shownButtons, dials: shownDials, choose, drag } = props;
  render(html`<${KeyGrid} keys=${keys} wide=${wide} choose=${choose} drag=${drag} />`, grid);
  render(
    html`<${ControlRow} kind="button" controls=${shownButtons} choose=${choose} drag=${drag} />`,
    buttons,
  );
  render(
    html`<${ControlRow} kind="dial" controls=${shownDials} choose=${choose} drag=${drag} />`,
    dials,
  );
}

export function mountKeyMenu(element, props) {
  render(html`<${KeyMenu} ...${props} />`, element);
}

export function mountMoving(element, props) {
  render(html`<${MovingStrip} ...${props} />`, element);
}

/** The row of pages; props are those of PageTabs. */
export function mountPages(element, props) {
  render(html`<${PageTabs} ...${props} />`, element);
}

/** The menu of the open page. */
export function mountPageMenu(element, props) {
  render(html`<${PageMenu} ...${props} />`, element);
}

/** The brightness slider. */
export function mountBrightness(element, props) {
  render(html`<${Brightness} ...${props} />`, element);
}

/** The fields of a page; props are those of PageFields, plus a key. */
export function mountPage(element, props) {
  render(html`<${PageFields} key=${props.key} ...${props} />`, element);
}

/** The fields of the wide window; props are those of WindowFields, plus a key. */
export function mountWindow(element, props) {
  render(html`<${WindowFields} key=${props.key} ...${props} />`, element);
}

/** The fields of a button; props are those of ButtonFields, plus a key. */
export function mountButton(element, props) {
  render(html`<${ButtonFields} key=${props.key} ...${props} />`, element);
}

/** The fields of a knob; props are those of DialFields, plus a key. */
export function mountDial(element, props) {
  render(html`<${DialFields} key=${props.key} ...${props} />`, element);
}

/** The fields of a key; props are those of KeyFields, plus a key. */
export function mountKey(element, props) {
  render(html`<${KeyFields} key=${props.key} ...${props} />`, element);
}

/** The sign-in page, drawn in its own element. */
export function mountSignIn(element, api) {
  render(html`<${SignIn} api=${api} />`, element);
}
