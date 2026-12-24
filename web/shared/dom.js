// Safe DOM construction for both UIs. Nothing here ever parses HTML: string children become
// text nodes, so data from the API can't inject markup no matter what it contains.

import { ago } from "./format.js";
import { t } from "./i18n.js";

/**
 * Create an element.
 *   h("td", { class: "num", dataset: { ago: 123 } }, "text", childNode, null)
 * `class` sets className, `dataset` sets data-* attributes, `style` takes an object, `on` takes
 * { event: handler }, any other key becomes an attribute. Null, false and "" children are
 * skipped; arrays are flattened.
 */
export function h(tag, props = {}, ...children) {
  const element = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value == null || value === false) continue;
    if (key === "class") element.className = value;
    else if (key === "dataset") {
      for (const [name, data] of Object.entries(value)) if (data != null) element.dataset[name] = data;
    } else if (key === "style") Object.assign(element.style, value);
    else if (key === "on") for (const [event, fn] of Object.entries(value)) element.addEventListener(event, fn);
    else element.setAttribute(key, String(value));
  }
  element.append(...children.flat(Infinity).filter((child) => child != null && child !== false && child !== ""));
  return element;
}

/**
 * An element showing "12s ago" that the shared ticker keeps fresh. With `key`, the text is the
 * message `key` with {ago} filled in, e.g. "Updated 12s ago".
 */
export function agoElement(tag, timeMs, className, key) {
  const time = Number(timeMs);
  const valid = Number.isFinite(time) && time > 0;
  const text = ago(valid ? time : null);
  return h(
    tag,
    { class: className, dataset: { ago: valid ? time : "", agoKey: key } },
    key && valid ? t(key, { ago: text }) : text,
  );
}

/**
 * Replace a container's children, keeping keyboard focus on the element with the same
 * data-focus-key so live updates don't throw keyboard users back to the top of the page.
 */
export function renderInto(container, children) {
  const focusKey = container.contains(document.activeElement) ? document.activeElement?.dataset?.focusKey : null;
  container.replaceChildren(...[children].flat(Infinity).filter(Boolean));
  if (focusKey) container.querySelector(`[data-focus-key="${CSS.escape(focusKey)}"]`)?.focus({ preventScroll: true });
}
