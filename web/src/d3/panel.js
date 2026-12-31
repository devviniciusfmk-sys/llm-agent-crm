// Dashboard: the five numbers of GET /api/metrics.
import { days, duration, percent, STAGE_PT } from "./logic.js";
import { h, head, screen } from "./ui.js";

const ORDER = Object.keys(STAGE_PT);

export function mountPanel(root, api) {
  return screen(root, {
    title: "Painel",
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
            h("span", {}, STAGE_PT[key] ?? key),
            // The number is written beside the bar, so the bar itself is decoration.
            h("progress", { max: String(top), value: String(v), "aria-hidden": "true" }),
            h("strong", { class: "cx-num" }, format(v))))));
      };
      return [
        head("Painel", h("a", { class: "cx-btn", href: "/entrar" }, "Minha conta")),
        h("div", { class: "cx-queue" },
          byStage("Conversão por etapa", "Dos negócios que passaram pela etapa, quantos estão em Ganho.", m.conversion_by_stage, percent, 1),
          byStage("Tempo parado", "Média de dias sem mudança, por etapa.", m.idle_days_by_stage, days),
          tile("Primeira resposta", duration(m.median_first_reply_seconds), "Tempo do meio entre os contatos."),
          tile("Propostas aceitas", percent(m.proposals_accepted_rate), "Entre as aprovadas e recusadas."),
          tile("Respostas no mês", new Intl.NumberFormat("pt-BR").format(m.outbound_service_messages_month), "A Meta cobra a partir da 1.001ª por número.")),
      ];
    },
  });
}
