// @ts-check
// The System tab of the settings: version, this computer, log, backup, diagnostics, help.
// It asks the server for what it shows; what it cannot do alone (the requests, restoring over the
// open setup) comes in through `api`.
import { Button } from "./button.mjs";
import { CodeBlock, ExternalLink, Facts, LogView } from "./content.mjs";
import { Notice } from "./feedback.mjs";
import { Segmented } from "./field.mjs";
import { Badge, Chip, Gauge, levelOf } from "./gauge.mjs";
import { html, useCallback, useEffect, useRef, useState } from "./html.mjs";
import { Confirm, Panel } from "./layout.mjs";
import { Popover } from "./overlay.mjs";

const KB = 1024;

function bytes(count) {
  if (count == null) return "—";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let size = count;
  let unit = 0;
  while (size >= KB && unit < units.length - 1) {
    size /= KB;
    unit++;
  }
  return `${size >= 100 || unit === 0 ? Math.round(size) : size.toFixed(1)} ${units[unit]}`;
}

function duration(seconds) {
  if (seconds == null) return "—";
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  return days ? `${days} d ${hours} h` : hours ? `${hours} h ${minutes} min` : `${minutes} min`;
}

/** The words of a failure, whatever was thrown. */
const reason = (error) => (error instanceof Error ? error.message : String(error));

const counted = (number, word) => `${number} ${word}${number === 1 ? "" : "s"}`;

/** Debian's long name made short: "Debian GNU/Linux 13 (trixie)" is "Debian 13 (trixie)". */
const shortOs = (name) => (name || "—").replace(" GNU/Linux", "");

/** How the update check reads as a badge; nothing until it has been asked. */
function updateBadge(update) {
  if (!update) return null;
  if (update.problem) return html`<${Badge}>Not checked<//>`;
  return update.newer
    ? html`<${Badge} kind="warn">Update available: ${update.latest.version}<//>`
    : html`<${Badge} kind="ok">Latest<//>`;
}

// Where the readings turn from fine to high to critical. The Pi 3 slows itself down from 80 °C,
// so the temperature is "high" well before that; the rest follows common practice for a small host.
export const LIMITS = {
  temperature: { from: 20, to: 100, warn: 65, bad: 80 },
  load: { warn: 0.7, bad: 1 }, // of all cores
  memory: { warn: 0.75, bad: 0.9 },
  swap: { warn: 0.3, bad: 0.6 },
  disk: { warn: 0.8, bad: 0.9 },
};

const percent = (share) => `${Math.round(share * 100)} %`;

/** One used-of-total reading as a bar. */
function usage(name, used, total, limits) {
  const share = total ? used / total : 0;
  return html`<${Gauge} label=${`${name} in use`} value=${share} level=${levelOf(share, limits.warn, limits.bad)}
    text=${`${bytes(used)} / ${bytes(total)}`}
    warning=${`${name} is ${percent(share)} full. ${share >= limits.bad ? "It is close to running out." : "Keep an eye on it."}`} />`;
}

/** The rows of "This computer", from what /api/system says; update is what /api/update said. */
export function hostRows(host, update) {
  const t = LIMITS.temperature;
  const cores = host.cpus || 1;
  const rows = [
    [
      "DeckHA",
      html`<span class="ds-stack"><span class="ds-line"><${Badge}>${host.service.version}<//>${updateBadge(update)}</span>
        <${Chip}>Running for ${duration(host.service.running)}<//></span>`,
    ],
    ["Computer", host.model],
    [
      "System",
      html`<span class="ds-line ds-line-text"><span>${shortOs(host.os)}</span>
        <${Popover} label="Exact system version">
          <span>${host.os}</span><span>Kernel ${host.kernel}</span>
        <//></span>`,
    ],
    ["Python", host.python],
    ["Up for", host.uptime == null ? "—" : html`<${Chip}>${duration(host.uptime)}<//>`],
  ];
  if (host.load) {
    const share = host.load[0] / cores;
    const over = (value) => percent(value / cores);
    rows.push([
      "Processor",
      html`<${Gauge} label="Processor in use" value=${share} level=${levelOf(share, LIMITS.load.warn, LIMITS.load.bad)}
        text=${percent(share)} warning=${`The processor is ${percent(share)} busy.`}>
        <${Badge}>${counted(cores, "core")}<//>
        <${Popover} label="Processor use over time">
          <span>Last minute: ${over(host.load[0])}</span><span>Last 5 minutes: ${over(host.load[1])}</span><span>Last 15 minutes: ${over(host.load[2])}</span>
        <//>
      <//>`,
    ]);
  } else rows.push(["Processor", "—"]);
  if (host.temperature == null) rows.push(["Temperature", "—"]);
  else {
    rows.push([
      "Temperature",
      html`<${Gauge} label="Temperature" value=${(host.temperature - t.from) / (t.to - t.from)}
        level=${levelOf(host.temperature, t.warn, t.bad)} text=${`${host.temperature.toFixed(0)} °C`}
        warning=${`The processor is warm. The Pi slows itself down from ${t.bad} °C.`} />`,
    ]);
  }
  if (host.underVoltage != null)
    rows.push([
      "Power supply",
      host.underVoltage
        ? html`<${Badge} kind="warn">Under-voltage<//>`
        : html`<${Badge} kind="ok">Fine<//>`,
    ]);
  const memory = host.memory;
  if (memory) {
    rows.push([
      "Memory",
      usage("Memory", memory.total - memory.available, memory.total, LIMITS.memory),
    ]);
    if (memory.swapTotal)
      rows.push([
        "Swap",
        usage("Swap", memory.swapTotal - memory.swapFree, memory.swapTotal, LIMITS.swap),
      ]);
  }
  for (const disk of host.disks)
    rows.push([
      `Disk ${disk.path}`,
      usage(`Disk ${disk.path}`, disk.total - disk.free, disk.total, LIMITS.disk),
    ]);
  rows.push(["Name", host.hostname]);
  for (const link of host.network.interfaces) {
    rows.push([
      link.name + (link.up ? "" : " (down)"),
      `${link.address}${link.prefix == null ? "" : `/${link.prefix}`}`,
    ]);
  }
  rows.push(["Gateway", host.network.gateway || "—"], ["DNS", host.network.dns.join(", ") || "—"]);
  return rows;
}

/** What a section tells the person after an action: nothing, a failure or a done. */
function Message({ message }) {
  if (!message) return null;
  return html`<${Notice} kind=${message.done ? "ok" : "error"}>${message.text}<//>`;
}

/** @returns {[any, (text: string, done?: boolean) => void]} */
function useMessage() {
  const [message, set] = useState(null);
  const say = useCallback((text, done = false) => set(text ? { text, done } : null), []);
  return [message, say];
}

function Version({ api, found, setFound }) {
  const [busy, setBusy] = useState(false);
  const [message, say] = useMessage();
  const steps = useRef(null);

  const load = useCallback(
    async (force) => {
      setBusy(true);
      say("");
      try {
        const answer = await api.call("GET", `/api/update${force ? "?force=1" : ""}`);
        setFound(answer);
        // Pressing the button gets an answer even when there is nothing new.
        if (force && !answer.problem && !answer.newer)
          say(`No newer release. DeckHA ${answer.current} is up to date.`, true);
      } catch (error) {
        say(reason(error));
      } finally {
        setBusy(false);
      }
    },
    [api, say, setFound],
  );
  useEffect(() => {
    load(false);
  }, [load]);

  const latest = found?.latest;
  const state = busy
    ? "Looking for a newer release…"
    : !found
      ? ""
      : found.problem
        ? `You have ${found.current}. ${found.problem}.`
        : found.newer
          ? `You have ${found.current}. Version ${latest.version} is available.`
          : `You have ${found.current}, the latest release.`;
  const command = found?.newer
    ? `cd deckha && git fetch --depth 1 origin tag ${latest.tag} && git checkout ${latest.tag} && sudo ./install.sh`
    : "";

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(command);
      say(
        "Copied. Paste it in a terminal on the Raspberry Pi, in the folder you installed from.",
        true,
      );
    } catch {
      // The clipboard needs a secure page, and the editor is on plain http.
      if (steps.current) getSelection()?.selectAllChildren(steps.current);
      say("Selected. Copy it, then paste it in a terminal on the Raspberry Pi.", true);
    }
  };

  return html`<${Panel} id="version" title="Version">
    <p id="version-state" role="status">${state}</p>
    <small id="version-sub">${latest?.prerelease ? "The latest release is marked alpha." : ""}</small>
    <div id="version-new" class="ds-panel-body" hidden=${!found?.newer}>
      <small>To update, run this on the Raspberry Pi, in the folder you installed from. It asks for your password once.</small>
      <div ref=${steps}><${CodeBlock} id="version-steps" label="Update command" text=${command} /></div>
      <div class="ds-actions">
        <${Button} id="version-copy" variant="ghost" onClick=${copy}>Copy the command<//>
        <${ExternalLink} id="version-notes" href=${latest?.url || "https://github.com/adrianoamalfi/deckha/releases"}>Release notes<//>
      </div>
    </div>
    <${Button} id="version-check" variant="ghost" class="ds-wide" disabled=${busy} onClick=${() => load(true)}>${busy ? "Checking…" : "Check for updates"}<//>
    <small>Asks GitHub for the latest release when you press this or open this tab, and nothing else. Nothing is installed by itself.</small>
    <${Message} message=${message} />
  <//>`;
}

function Host({ api, update }) {
  const [host, setHost] = useState(null);
  const [asking, setAsking] = useState(false);
  const [message, say] = useMessage();
  const restart = useRef(null);

  const load = useCallback(async () => {
    try {
      setHost(await api.call("GET", "/api/system"));
      say("");
    } catch (error) {
      say(reason(error));
    }
  }, [api, say]);
  useEffect(() => {
    load();
  }, [load]);

  const canRestart = Boolean(host?.service.canRestart);
  const confirm = async () => {
    setAsking(false);
    try {
      await api.call("POST", "/api/restart");
      say("Restarting. Sign in again with the code on the deck when it is back.", true);
    } catch (error) {
      say(reason(error));
    }
  };

  return html`<${Panel} id="host" title="This computer">
    <${Facts} id="host-facts" rows=${host ? hostRows(host, update) : []} />
    <div class="ds-actions">
      <${Button} id="host-refresh" variant="ghost" onClick=${load}>Refresh<//>
      <${Button} id="restart" variant="ghost" ref=${restart} hidden=${!canRestart} onClick=${() => setAsking(true)}>Restart DeckHA…<//>
    </div>
    ${
      asking &&
      html`<${Confirm}
        id="restart-ask"
        labelledby="restart-text"
        confirm=${{ id: "restart-go", label: "Restart", onClick: confirm }}
        cancel=${{
          id: "restart-cancel",
          onClick: () => {
            setAsking(false);
            queueMicrotask(() => document.getElementById("restart")?.focus());
          },
        }}
      >
        <small id="restart-text">DeckHA stops and the system starts it again in a few seconds. The deck shows its own profile meanwhile, and you sign in again with a code from the deck.</small>
      <//>`
    }
    <small id="restart-note">${host && !canRestart ? "DeckHA is not run by the system service here, so it cannot restart itself." : ""}</small>
    <${Message} message=${message} />
  <//>`;
}

function Log({ api }) {
  const [lines, setLines] = useState([]);
  const [level, setLevel] = useState("all");
  const [message, say] = useMessage();

  const load = useCallback(async () => {
    try {
      setLines((await api.call("GET", "/api/log?lines=300")).lines);
      say("");
    } catch (error) {
      say(reason(error));
    }
  }, [api, say]);
  useEffect(() => {
    load();
  }, [load]);

  const only = level === "problems";
  const shown = only ? lines.filter((line) => /\[(WARNING|ERROR|CRITICAL)\]/.test(line)) : lines;
  return html`<${Panel} id="log" title="Log">
    <small>The latest lines DeckHA wrote since it started.</small>
    <${Segmented}
      legend="Which lines"
      name="log-level"
      value=${level}
      onChange=${setLevel}
      options=${[["all", "All"], ["problems", "Warnings and errors"]]}
    />
    <${LogView} id="log-lines" lines=${shown} label="Log lines" empty=${only ? "No warnings or errors." : "Nothing kept."} />
    <${Button} id="log-refresh" variant="ghost" class="ds-wide" onClick=${load}>Refresh<//>
    <${Message} message=${message} />
  <//>`;
}

function Backup({ api }) {
  const [file, setFile] = useState(null);
  const [found, setFound] = useState(null);
  const [message, say] = useMessage();
  const picker = useRef(null);

  const forget = () => {
    setFile(null);
    setFound(null);
    if (picker.current) picker.current.value = "";
  };

  const choose = async (event) => {
    const chosen = event.target.files[0];
    if (!chosen) return;
    say("");
    try {
      setFound(await api.check(chosen));
      setFile(chosen);
    } catch (error) {
      forget();
      say(reason(error));
    }
  };
  const holds = found
    ? [counted(found.pages, "page"), counted(found.keys, "key"), counted(found.knobs, "knob")].join(
        " · ",
      )
    : "";
  const missing = found?.missing.length
    ? `. Pictures not here, copy them next to keys.yaml: ${found.missing.join(", ")}`
    : "";

  return html`<${Panel} id="backup" title="Backup">
    <small>A copy of your pages, keys and knobs. The Home Assistant address and token are never in it.</small>
    <div class="ds-actions">
      <${Button} id="backup-get" variant="ghost" onClick=${() => api.download("/api/backup", say)}>Download backup<//>
      <${Button}
        id="restore-pick"
        variant="ghost"
        onClick=${() => {
          forget(); // the same file can be chosen again
          picker.current?.click();
        }}
      >Restore from a file…<//>
    </div>
    <input type="file" id="restore-file" ref=${picker} accept=".yaml,.yml" hidden onChange=${choose} />
    ${
      found &&
      html`<${Confirm}
        id="restore-ask"
        labelledby="restore-name"
        confirm=${{ id: "restore-go", label: "Restore", onClick: () => api.restore(file, forget) }}
        cancel=${{
          id: "restore-cancel",
          onClick: () => {
            forget();
            document.getElementById("restore-pick")?.focus();
          },
        }}
      >
        <strong id="restore-name">${file.name}</strong>
        <small id="restore-found">${holds + missing}</small>
        <small>Replaces the current setup. The connection to Home Assistant stays as it is. Undo brings it back.</small>
      <//>`
    }
    <${Message} message=${message} />
  <//>`;
}

function Diagnostics({ api }) {
  const [message, say] = useMessage();
  return html`<${Panel} id="diagnostics" title="Diagnostics">
    <small>A text file to attach to a problem report: versions, deck, Home Assistant, power supply, setup and recent log. No token and no address; names are replaced. Read it before sharing it.</small>
    <${Button} id="diagnostics-get" variant="ghost" class="ds-wide" onClick=${() => api.download("/api/diagnostics", say)}>Download diagnostics<//>
    <${Message} message=${message} />
  <//>`;
}

function Help() {
  return html`<${Panel} id="about" title="Help and feedback">
    <small>DeckHA is open source on GitHub. If something is not working, or you have an idea, open an issue and attach the diagnostics file.</small>
    <${ExternalLink} href="https://github.com/adrianoamalfi/deckha/issues/new/choose">Open an issue<//>
    <${ExternalLink} href="https://github.com/adrianoamalfi/deckha">DeckHA on GitHub<//>
  <//>`;
}

/**
 * The whole tab. It is mounted when the tab opens, so each time it reads the server again.
 * api: { call, check(file), download(url, say), restore(file, done) }.
 */
export function SystemSettings({ api }) {
  const [found, setFound] = useState(null);
  return html`<${Version} api=${api} found=${found} setFound=${setFound} /><${Host} api=${api} update=${found} /><${Log} api=${api} /><${Backup} api=${api} /><${Diagnostics} api=${api} /><${Help} />`;
}
