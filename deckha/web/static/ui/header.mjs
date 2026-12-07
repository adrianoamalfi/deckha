// @ts-check
// The bar at the top of the editor: the name, the status lights, the theme and the way out.
import { Button, IconButton } from "./button.mjs";
import { html, useState } from "./html.mjs";
import { StatusBar } from "./notices.mjs";

const THEMES = ["dark", "light"];

function savedTheme() {
  try {
    return localStorage.getItem("deckha-theme") === "light" ? "light" : "dark";
  } catch {
    return "dark";
  }
}

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  try {
    localStorage.setItem("deckha-theme", theme);
  } catch {
    // Storage may be off: the choice lasts until the page is closed.
  }
}

/** The button that switches the theme between dark (the default) and light. */
function ThemeToggle() {
  const [theme, setTheme] = useState(savedTheme());
  const other = THEMES[(THEMES.indexOf(theme) + 1) % THEMES.length];
  return html`<${IconButton}
    icon="theme-light-dark"
    label=${`Theme: ${theme}. Switch to ${other}`}
    onClick=${() => {
      applyTheme(other);
      setTheme(other);
    }}
  />`;
}

/** lights: see StatusBar; signedIn shows Settings and Sign out. */
export function AppHeader({ lights, signedIn, onSettings, onSignOut }) {
  return html`<strong>DeckHA</strong>
    <div id="status" role="status"><${StatusBar} lights=${lights} /></div>
    <span id="theme"><${ThemeToggle} /></span>
    <${Button} id="settings" variant="ghost" class="ds-btn-small settings" hidden=${!signedIn} onClick=${onSettings}>Settings<//>
    <${Button} id="signout" variant="ghost" class="ds-btn-small" hidden=${!signedIn} onClick=${onSignOut}>Sign out<//>`;
}

/** The Settings button under the deck, for a phone where the header one is hidden. */
export function SettingsBelow({ onClick }) {
  return html`<${Button} id="settings-below" variant="ghost" class="ds-wide settings-below" onClick=${onClick}>Settings<//>`;
}
