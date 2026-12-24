// 24h distance-to-liquidation sparkline for a wallet tile. No axes: the figure beside it is the
// value, the line shows how it got there. Up means safer.

import { svg } from "./dom.js";
import { num, percent } from "./format.js";
import { TRENDS, t, trendLabel } from "./i18n.js";

const WIDTH = 72;
const HEIGHT = 24;
const PAD = 3;
// The smallest vertical range drawn, in percentage points, so a fraction of a point of noise
// doesn't fill the box and read as a swing.
const MIN_SPAN_PCT = 5;
const ALERT_PCT = 10; // the server's default liquidation alert threshold

/** Point -> pixel mapping. The range never dips below 0% (liquidation). */
function scale(points, values) {
  const low = Math.min(...values);
  const high = Math.max(...values);
  const span = Math.max(high - low, MIN_SPAN_PCT);
  const floor = Math.max((low + high - span) / 2, 0);
  const start = points[0].t;
  const duration = points.at(-1).t - start || 1;
  return {
    x: (time) => (PAD + ((time - start) / duration) * (WIDTH - 2 * PAD)).toFixed(1),
    y: (pct) => (HEIGHT - PAD - ((pct - floor) / span) * (HEIGHT - 2 * PAD)).toFixed(1),
    shows: (pct) => pct > floor && pct < floor + span,
  };
}

/** SVG path data; a null point leaves a gap instead of being bridged. */
function pathData(points, { x, y }) {
  let pen = "M";
  const commands = [];
  for (const point of points) {
    if (num(point.pct) == null) {
      pen = "M";
      continue;
    }
    commands.push(`${pen}${x(point.t)} ${y(point.pct)}`);
    pen = "L";
  }
  return commands.join(" ");
}

/** The <svg> for a PositionView's liq_distance_history, or null when there is nothing to draw. */
export function sparkline(history, name) {
  const points = Array.isArray(history?.points) ? history.points.filter((p) => num(p?.t) != null) : [];
  const known = points.filter((p) => num(p.pct) != null);
  if (known.length < 2) return null;

  const to = scale(points, known.map((p) => p.pct));
  const trend = TRENDS.has(history.trend) ? history.trend : "flat";
  const last = known.at(-1);
  const label = t("spark.label", {
    name,
    from: percent(known[0].pct),
    to: percent(last.pct),
    trend: trendLabel(trend),
  });
  const alertY = to.shows(ALERT_PCT) ? to.y(ALERT_PCT) : null;

  return svg(
    "svg",
    {
      class: `spark spark-${trend}`,
      width: WIDTH,
      height: HEIGHT,
      viewBox: `0 0 ${WIDTH} ${HEIGHT}`,
      role: "img",
      "aria-label": label,
    },
    svg("title", {}, label),
    alertY == null ? null : svg("line", { class: "spark-alert", x1: PAD, x2: WIDTH - PAD, y1: alertY, y2: alertY }),
    svg("path", { class: "spark-line", d: pathData(points, to) }),
    svg("circle", { class: "spark-end", cx: to.x(last.t), cy: to.y(last.pct), r: 2.5 }),
  );
}
