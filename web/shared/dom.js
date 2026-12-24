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
const PROP_SETTERS = {
  class: (element, value) => {
    element.className = value;
  },
  dataset: (element, value) => {
    for (const [name, data] of Object.entries(value)) {
      if (data != null) element.dataset[name] = data;
    }
  },
  style: (element, value) => Object.assign(element.style, value),
  on: (element, value) => {
    for (const [event, handler] of Object.entries(value)) element.addEventListener(event, handler);
  },
};

const isRenderable = (child) => child != null && child !== false && child !== "";

export function h(tag, props = {}, ...children) {
  const element = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value == null || value === false) continue;
    const setter = PROP_SETTERS[key];
    if (setter) setter(element, value);
    else element.setAttribute(key, String(value));
  }
  element.append(...children.flat(Infinity).filter(isRenderable));
  return element;
}

const SVG_NS = "http://www.w3.org/2000/svg";

/** Like h(), for SVG: every key is set as an attribute, `class` included. */
export function svg(tag, attrs = {}, ...children) {
  const element = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value != null && value !== false) element.setAttribute(key, String(value));
  }
  element.append(...children.flat(Infinity).filter(isRenderable));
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
