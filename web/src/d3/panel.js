// Dashboard: the five numbers of GET /api/metrics.
import { stageName, text } from "../lib/i18n.js";
import { days, duration, percent, STAGE_PT } from "./logic.js";
import { h, head, screen } from "./ui.js";

const ORDER = Object.keys(STAGE_PT);

export function mountPanel(root, api) {
  return screen(root, {
    title: () => text("Painel", "Panel"),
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
        head(text("Painel", "Panel"), h("a", { class: "cx-btn", href: "/entrar" }, text("Minha conta", "My account"))),
        h("div", { class: "cx-queue" },
          byStage(text("Conversão por etapa", "Conversion by stage"), text("Dos negócios que passaram pela etapa, quantos estão em Ganho.", "Of the deals that reached the stage, how many are Won."), m.conversion_by_stage, percent, 1),
          byStage(text("Tempo parado", "Idle time"), text("Média de dias sem mudança, por etapa.", "Average days without a change, by stage."), m.idle_days_by_stage, days),
          tile(text("Primeira resposta", "First reply"), duration(m.median_first_reply_seconds), text("Tempo do meio entre os contatos.", "Median time across contacts.")),
          tile(text("Propostas aceitas", "Accepted proposals"), percent(m.proposals_accepted_rate), text("Entre as aprovadas e recusadas.", "Among approved and rejected.")),
          tile(text("Respostas no mês", "Replies this month"), new Intl.NumberFormat("pt-BR").format(m.outbound_service_messages_month), text("A Meta cobra a partir da 1.001ª por número.", "Meta charges from the 1,001st per number."))),
      ];
    },
  });
}
