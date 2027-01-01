// Dashboard: the five numbers of GET /api/metrics.
import { STAGES, stageName } from "../lib/i18n.js";
import { days, duration, percent } from "./logic.js";
import { h, head, screen } from "./ui.js";

const ORDER = Object.keys(STAGES);

export function mountPanel(root, api) {
  return screen(root, {
    title: () => "Home",
    api,
    load: () => api.metrics(),
    draw(state) {
      const m = state.data;
      const tile = (label, value, hint) => h("section", { class: "d3-panel" },
        h("h2", {}, label), h("p", { class: "d3-big cx-num" }, value), h("small", {}, hint));
      const byStage = (label, hint, values, format, max) => {
        const rows = Object.entries(values).sort(([a], [b]) => ORDER.indexOf(a) - ORDER.indexOf(b));
        const top = max ?? Math.max(1, ...rows.map(([, v]) => v));
        return h("section", { class: "d3-panel" }, h("h2", {}, label), h("small", {}, hint),
          h("ul", { class: "d3-bars" }, rows.map(([key, v]) => h("li", {},
            h("span", {}, stageName(key, key)),
            // The number is written beside the bar, so the bar itself is decoration.
            h("progress", { max: String(top), value: String(v), "aria-hidden": "true" }),
            h("strong", { class: "cx-num" }, format(v))))));
      };
      return [
        head("Home", h("a", { class: "cx-btn", href: "/entrar" }, "My account")),
        h("div", { class: "cx-queue" },
          byStage("Conversion by stage", "Of the deals that reached the stage, how many are Won.", m.conversion_by_stage, percent, 1),
          byStage("Idle time", "Average days without a change, by stage.", m.idle_days_by_stage, days),
          tile("First reply", duration(m.median_first_reply_seconds), "Median time across contacts."),
          tile("Accepted proposals", percent(m.proposals_accepted_rate), "Among approved and rejected."),
          tile("Replies this month", new Intl.NumberFormat("en-US").format(m.outbound_service_messages_month), "Meta charges from the 1,001st per number.")),
      ];
    },
  });
}
