// @ts-check
// The one place the editor gets its component tools from: Preact, its hooks and htm (a template
// tag that reads like JSX and needs no build). Components import from here, never from vendor/.

import { useCallback, useEffect, useId, useMemo, useRef, useState } from "../vendor/hooks.mjs";
import htm from "../vendor/htm.mjs";
import { Fragment, h, options, render } from "../vendor/preact.mjs";

// The editor reads what a form says right after drawing it (to preview, to save), so effects run
// as soon as the page is drawn, not a frame later.
options.requestAnimationFrame = (callback) => callback();

/** @type {(strings: TemplateStringsArray, ...values: any[]) => any} */
export const html = htm.bind(h);
export { Fragment, h, render, useCallback, useEffect, useId, useMemo, useRef, useState };
