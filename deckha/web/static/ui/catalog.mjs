// @ts-check
// The living catalog: every token and component of the editor, to look at and to test.
// Served only when DECKHA_CATALOG=1 (development), at /catalog.

import { AlarmCode } from "./alarm.mjs";
import { Button, IconButton } from "./button.mjs";
import { Combobox } from "./combobox.mjs";
import { CodeBlock, ExternalLink, Facts, Section as Fold, LogView } from "./content.mjs";
import { Notice, ToastHost, toast } from "./feedback.mjs";
import { ChoiceCards, RangeField, Segmented, SelectField, Switch, TextField } from "./field.mjs";
import { FormActions, FormMessage, Saving } from "./forms.mjs";
import { Badge, Chip, Gauge } from "./gauge.mjs";
import { html, render, useState } from "./html.mjs";
import { IconField } from "./iconfield.mjs";
import { Card, Confirm, FieldGroup, Heading, OrderList, Panel } from "./layout.mjs";
import { FirstKey, Recovery, SaveRecovery, Told } from "./notices.mjs";
import { Dialog, Menu, Popover } from "./overlay.mjs";
import { TabPanel, Tabs } from "./tabs.mjs";

const COLORS = [
  ["bg", "Page"],
  ["surface", "Panels"],
  ["raised", "Raised controls"],
  ["line", "Dividers"],
  ["edge", "Borders of controls"],
  ["text", "Text"],
  ["dim", "Secondary text"],
  ["accent", "Filled accent"],
  ["ink", "Text on the accent"],
  ["accent-text", "Accent as text"],
  ["error", "Error"],
  ["ok", "Fine"],
  ["warn", "Needs a look, as text"],
  ["focus", "Focus ring"],
];
const SPACES = [1, 2, 3, 4, 5, 6, 7];
const TEXTS = [
  ["xs", "Extra small"],
  ["s", "Small"],
  ["m", "Body"],
  ["l", "Large"],
  ["xl", "Title"],
];
const ICONS = [
  "close",
  "chevron-down",
  "chevron-up",
  "chevron-left",
  "chevron-right",
  "plus",
  "check",
  "alert-circle",
  "information",
  "content-copy",
  "refresh",
  "cog",
  "restart",
  "open-in-new",
  "arrow-left",
  "arrow-right",
  "delete",
  "drag",
  "dots-horizontal",
  "magnify",
  "pencil",
  "theme-light-dark",
];

function Section({ title, children }) {
  return html`<section aria-labelledby=${`s-${title}`}><h2 id=${`s-${title}`}>${title}</h2>${children}</section>`;
}

function Theme() {
  const [theme, setTheme] = useState("system");
  const choose = (value) => {
    setTheme(value);
    if (value === "system") document.documentElement.removeAttribute("data-theme");
    else document.documentElement.dataset.theme = value;
  };
  return html`<div class="row" role="group" aria-label="Theme">
    ${["system", "light", "dark"].map((value) => html`<${Button} aria-pressed=${String(theme === value)} variant=${theme === value ? "primary" : "default"} onClick=${() => choose(value)}>${value}<//>`)}
  </div>`;
}

const ENTITIES = [
  { value: "light.desk", label: "Desk lamp" },
  { value: "light.sofa", label: "Sofa" },
  { value: "switch.fan", label: "Fan" },
  { value: "weather.home", label: "Home weather" },
];

function Demo() {
  const [kind, setKind] = useState("auto");
  const [on, setOn] = useState(true);
  const [level, setLevel] = useState(40);
  return html`<div class="demo">
    <${TextField} label="Name" value="Desk lamp" hint="Shown on the key." />
    <${TextField} label="Name with an error" value="" error="Give it a name." />
    <${SelectField} label="Kind" options=${[["light", "Light"], ["switch", "Switch"]]} />
    <${RangeField} label="Brightness" value=${level} format=${(n) => `${n}%`} onInput=${(event) => setLevel(+event.target.value)} />
    <${Switch} label="Rest the screen" hint="Dim it, and later switch it off" checked=${on} onChange=${(event) => setOn(event.target.checked)} />
    <${Segmented} legend="Dot" value=${kind} onChange=${setKind} options=${[["auto", "Automatic"], ["chosen", "Chosen"], ["off", "Off"]]} />
  </div>`;
}

function TabsDemo() {
  const [tab, setTab] = useState("screen");
  const tabs = [
    { id: "screen", label: "Screen" },
    { id: "pages", label: "Pages" },
    { id: "home", label: "Home Assistant" },
    { id: "system", label: "System" },
  ];
  return html`<div>
    <${Tabs} label="Settings" prefix="demo" tabs=${tabs} value=${tab} onChange=${setTab} />
    ${tabs.map((one) => html`<${TabPanel} prefix="demo" id=${one.id} value=${tab}><p>${one.label} settings.</p><//>`)}
  </div>`;
}

function OverlayDemo() {
  const [open, setOpen] = useState(false);
  const [sheet, setSheet] = useState(false);
  return html`<div class="row">
    <${Menu} label="More actions" items=${[{ label: "Move" }, { label: "Copy" }, { label: "Remove", danger: true }]} />
    <${Button} onClick=${() => {
      setSheet(false);
      setOpen(true);
    }}>Open a dialog<//>
    <${Button} onClick=${() => {
      setSheet(true);
      setOpen(true);
    }}>Open a sheet<//>
    <${Dialog} open=${open} sheet=${sheet} title="Remove the key?" onClose=${() => setOpen(false)}
      actions=${html`<${Button} onClick=${() => setOpen(false)}>Cancel<//><${Button} variant="primary" onClick=${() => setOpen(false)}>Remove<//>`}>
      <p>The key goes back to empty. Undo brings it back.</p>
    <//>
  </div>`;
}

function ComboDemo() {
  const [value, setValue] = useState("");
  return html`<div class="demo">
    <${Combobox} label="Entity" options=${ENTITIES} value=${value} onChange=${setValue} placeholder="Type a name or an id" hint="Light, switch or weather." />
    <p>Chosen: <code id="combo-value">${value || "nothing"}</code></p>
  </div>`;
}

function AlarmDemo() {
  const [set, setSet] = useState(false);
  const entity = { id: "alarm_control_panel.house", code: { needed: true, format: "number", set } };
  return html`<div class="demo">
    <${AlarmCode} entity=${entity} onSave=${async () => setSet(true)} onClear=${async () => setSet(false)} />
  </div>`;
}

const GLYPHS = [
  { name: "lamp", glyph: "\u{F06B5}" },
  { name: "fan", glyph: "\u{F0210}" },
];

function LayoutDemo() {
  const [order, setOrder] = useState(["state", "icon", "name"]);
  const [asking, setAsking] = useState(false);
  const [look, setLook] = useState("");
  const [icon, setIcon] = useState("");
  const move = (at, step) => {
    const next = [...order];
    [next[at], next[at + step]] = [next[at + step], next[at]];
    setOrder(next);
  };
  return html`<div class="demo">
    <${Panel} title="A panel">
      <small>A titled part of a long panel, such as one of the System tab.</small>
      <${CodeBlock} label="Command" text="sudo ./install.sh" />
      <${ExternalLink} href="https://github.com/adrianoamalfi/deckha">DeckHA on GitHub<//>
      <${Button} variant="ghost" onClick=${() => setAsking(true)}>Restart…<//>
      ${
        asking &&
        html`<${Confirm} labelledby="demo-ask" confirm=${{ label: "Restart", onClick: () => setAsking(false) }} cancel=${{ onClick: () => setAsking(false) }}>
          <small id="demo-ask">It stops and starts again in a few seconds.</small>
        <//>`
      }
    <//>
    <${Heading}>A heading inside a form<//>
    <${FieldGroup} legend="Look">
      <${ChoiceCards} name="demo-look" value=${look} onChange=${setLook} options=${[{ value: "", label: "Icon" }, { value: "gauge", label: "Level" }]} />
    <//>
    <${Card} label="Rule 1">
      <${TextField} label="When" value="media_player.sofa" />
      <${Button} variant="ghost">Remove rule<//>
    <//>
    <${FieldGroup} legend="In order">
      <${OrderList} onMove=${move} items=${order.map((key) => ({ key, name: key, content: html`<${Switch} label=${key} checked=${true} />` }))} />
    <//>
    <${IconField} label="Icon" placeholder="Type to search" value=${icon} search=${async () => GLYPHS} onInput=${setIcon} />
  </div>`;
}

function SavingDemo() {
  return html`<div class="demo">
    <div class="ds-box"><${Recovery} text="Check that Home Assistant is running." show=${{ reconnect: true }} /></div>
    <div class="ds-box"><${FirstKey} /></div>
    <div class="ds-box"><${SaveRecovery} text="The file changed meanwhile." changes=${[["Entity", "light.sofa"]]} show=${{ changes: true, keep: true, load: true }} /></div>
    <div><${Told} text="Key saved." undo=${true} /></div>
    <${Saving} />
    <${FormMessage} text="Choose an entity." />
    <${FormMessage} text="Saved." done=${true} />
    <div class="row"><${FormActions} remove=${{ label: "Remove" }} save="Save to deck" /></div>
    <div class="ds-menu-panel"><${Button} variant="ghost">Move to…<//><${Button} variant="ghost">Copy to…<//></div>
  </div>`;
}

function Catalog() {
  return html`<main class="catalog">
    <header><h1>DeckHA components</h1><${Theme} /></header>
    <${Section} title="Colour">
      <div class="swatches">
        ${COLORS.map(([name, use]) => html`<div class="swatch"><span style=${{ background: `var(--color-${name})` }}></span><div><code>--color-${name}</code>${use}</div></div>`)}
      </div>
    <//>
    <${Section} title="Type">
      ${TEXTS.map(([name, label]) => html`<p style=${{ fontSize: `var(--text-${name})` }}>${label}: Turn on the desk lamp</p>`)}
      <small>Secondary text looks like this.</small>
    <//>
    <${Section} title="Space">
      ${SPACES.map((n) => html`<div class="row"><code>--space-${n}</code><div class="space-bar" style=${{ width: `var(--space-${n})` }}></div></div>`)}
    <//>
    <${Section} title="Icons">
      <div class="icons-grid">${ICONS.map((name) => html`<div><i class=${`icon icon-${name}`} aria-hidden="true"></i>${name}</div>`)}</div>
    <//>
    <${Section} title="Buttons">
      <div class="row">
        <${Button}>Default<//>
        <${Button} variant="primary">Primary<//>
        <${Button} variant="ghost" icon="refresh">Ghost with icon<//>
        <${Button} variant="danger" icon="delete">Danger<//>
        <${Button} disabled>Disabled<//>
        <${IconButton} icon="cog" label="Settings" />
      </div>
    <//>
    <${Section} title="Fields">
      <${Demo} />
    <//>
    <${Section} title="Panels, groups and lists">
      <${LayoutDemo} />
    <//>
    <${Section} title="Saving and recovering">
      <${SavingDemo} />
    <//>
    <${Section} title="Alarm code">
      <${AlarmDemo} />
    <//>
    <${Section} title="Readings">
      <div class="demo">
        <div class="row"><${Badge}>0.3.0<//><${Badge} kind="ok">Latest<//><${Badge} kind="warn">Update available: 0.4.0<//><${Badge} kind="bad">Failed<//></div>
        <div class="row"><${Chip}>Running for 3 h<//><${Chip} kind="warn">Slow<//><${Chip} kind="bad">Stopped<//></div>
        <${Facts} rows=${[
          [
            "Memory",
            html`<${Gauge} label="Memory, fine" value=${0.24} level="ok" text="217 MB / 904 MB" />`,
          ],
          [
            "Swap",
            html`<${Gauge} label="Swap, high" value=${0.4} level="warn" text="360 MB / 903 MB" warning="Swap is 40 % full. Keep an eye on it." />`,
          ],
          [
            "Disk /",
            html`<${Gauge} label="Disk, critical" value=${0.93} level="bad" text="109 GB / 117 GB" warning="Disk / is 93 % full. It is close to running out." />`,
          ],
          [
            "Processor",
            html`<${Gauge} label="Processor in use" value=${0.09} level="ok" text="9 %"><${Badge}>4 cores<//><${Popover} label="Processor use over time"><span>Last minute: 9 %</span><span>Last 5 minutes: 18 %</span><//><//>`,
          ],
          [
            "System",
            html`<span class="ds-line">Debian 13 (trixie) <${Popover} label="Exact system version"><span>Debian GNU/Linux 13 (trixie)</span><span>Kernel 6.12.47 aarch64</span><//></span>`,
          ],
        ]} />
      </div>
    <//>
    <${Section} title="Tabs">
      <${TabsDemo} />
    <//>
    <${Section} title="Messages">
      <${Notice} kind="info" title="Weather">The view shows when an entity is chosen.<//>
      <${Notice} kind="ok">Configuration saved.<//>
      <${Notice} kind="error" title="Saving is paused">Fix keys.yaml on the DeckHA host.<//>
      <div class="row"><${Button} onClick=${() => toast("Key saved", { action: "Undo", onAction: () => toast("Undone") })}>Show a toast<//></div>
    <//>
    <${Section} title="Menu and dialog">
      <${OverlayDemo} />
    <//>
    <${Section} title="Entity picker">
      <${ComboDemo} />
    <//>
    <${Section} title="Content">
      <${Fold} title="Screen rest" summary="after 5 min" open=${true}>
        <${Facts} rows=${[["Dim after", "5 min"], ["Off after", "never"]]} />
      <//>
      <${Fold} title="Log"><${LogView} label="Log lines" lines=${["12:00:01 [INFO] DeckHA bridge running", "12:00:04 [WARNING] Home Assistant offline"]} /><//>
      <${LogView} label="Empty log" lines=${[]} />
    <//>
  </main>`;
}

render(html`<${Catalog} /><${ToastHost} />`, document.getElementById("catalog"));
