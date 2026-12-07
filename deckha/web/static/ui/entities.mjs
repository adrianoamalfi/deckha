// @ts-check
// The entities Home Assistant offers, shared by every picker in the editor. app.js sets them when
// they are loaded; a picker shows the list it names and follows it when it changes.
import { useEffect, useState } from "./html.mjs";

/** @typedef {{ value: string, label: string, hint?: string }} EntityOption */

/** @type {Record<string, EntityOption[]>} */
let lists = {};
const listeners = new Set();

/** Replace the lists by name: { entities, turnables, readables }. */
export function setEntityLists(next) {
  lists = { ...lists, ...next };
  for (const listener of listeners) listener(lists);
}

/** The options of one list, or none while it is not loaded. */
export function useEntityList(name) {
  const [shown, setShown] = useState(name ? lists[name] : undefined);
  useEffect(() => {
    const follow = (all) => setShown(name ? all[name] : undefined);
    listeners.add(follow);
    follow(lists);
    return () => {
      listeners.delete(follow);
    };
  }, [name]);
  return shown;
}
