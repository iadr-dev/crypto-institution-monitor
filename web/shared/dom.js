// Safe DOM construction for both UIs. Nothing here ever parses HTML: string children become
// text nodes, so data from the API can't inject markup no matter what it contains.

/**
 * Create an element.
 *   h("td", { class: "num", dataset: { ago: 123 } }, "text", childNode, null)
 * `class` sets className, `dataset` sets data-* attributes, `style` takes an object, any other key
 * becomes an attribute. Null, false and "" children are skipped; arrays are flattened.
 */
export function h(tag, props = {}, ...children) {
  const element = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value == null || value === false) continue;
    if (key === "class") element.className = value;
    else if (key === "dataset") Object.assign(element.dataset, value);
    else if (key === "style") Object.assign(element.style, value);
    else element.setAttribute(key, String(value));
  }
  element.append(...children.flat().filter((child) => child != null && child !== false && child !== ""));
  return element;
}

/** An element showing "12s ago" that the shared ticker keeps fresh. */
export function agoElement(tag, timeMs, className, label) {
  const time = Number(timeMs);
  return h(tag, { class: className, dataset: { ago: Number.isFinite(time) ? time : "" } }, label(time));
}
