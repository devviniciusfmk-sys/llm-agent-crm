// Approval queue: the agent suggests, a person decides, and an approval can be undone.
import { contactName } from "../conversations/logic.js";
import { approvalEvent, describeSide, lookup } from "./logic.js";
import { badge, button, h, head, screen } from "./ui.js";

const TABS = [["pending", "Pendentes"], ["approved", "Aprovadas"], ["rejected", "Recusadas"], ["expired", "Expiradas"]];
const EMPTY = {
  pending: "Nada para aprovar agora.", approved: "Nenhuma proposta aprovada.",
  rejected: "Nenhuma proposta recusada.", expired: "Nenhuma proposta expirada.",
};

function proof({ quote, body }) {
  const i = body.indexOf(quote);
  return h("blockquote", { class: "cx-proof" },
    i < 0 ? body : [body.slice(0, i), h("mark", {}, quote), body.slice(i + quote.length)],
    h("footer", {}, "Trecho da mensagem do cliente"));
}

export function mountApprovals(root, api) {
  let tab = "pending";
  return screen(root, {
    title: "Aprovações",
    api,
    async load() {
      const status = tab;
      const [proposals, board] = await Promise.all([api.listProposals(status), api.board()]);
      const history = {};
      if (status === "approved") {
        const ids = [...new Set(proposals.map((p) => p.deal.id))];
        // An archived card answers 404: it just has nothing to undo. Any other failure must show.
        const details = await Promise.all(ids.map((id) => api.dealDetail(id).catch((err) => {
          if (err?.status !== 404) throw err;
          return { events: [] };
        })));
        ids.forEach((id, i) => { history[id] = details[i].events; });
      }
      return { status, proposals, names: lookup(board), history };
    },
    draw(state, { act, render, refresh }) {
      const { status, proposals, names, history } = state.data;
      const busy = state.busy !== null;
      const tabs = h("div", { class: "cx-actions d3-tabs", role: "group", "aria-label": "Situação" },
        TABS.map(([id, label]) => button(label, {
          "data-key": `tab-${id}`, "aria-pressed": String(tab === id), disabled: busy,
          "data-variant": tab === id ? "primary" : null,
          onclick: () => { tab = id; render(); refresh(); },
        })));

      const card = (p) => {
        const name = contactName(p.deal.contact);
        const { event, undone } = status === "approved" ? approvalEvent(history[p.deal.id] ?? [], p.id) : {};
        const label = undone ? badge("Desfeita")
          : p.status === "pending" ? badge("Agente sugere", "agent")
          : p.status === "approved" ? badge("Aprovada", "ok")
          : p.status === "rejected" ? badge("Recusada", "risk")
          : badge("Expirada: o negócio mudou");
        const decide = (verb, done) => () => act(`${verb}-${p.id}`, () => api[verb](p.id), done);
        return h("article", { class: "cx-proposal", "data-status": p.status, "aria-label": `Proposta para ${name}` },
          h("h2", {}, name, " ", label),
          h("a", { class: "d3-link", href: `/ficha?id=${p.deal.id}` }, `Abrir ficha: ${p.deal.title}`),
          h("div", { class: "cx-diff" },
            h("div", {}, describeSide(p.before, names, p.deal.currency)),
            h("span", { "aria-label": "passa para" }, "→"),
            h("div", {}, describeSide(p.after, names, p.deal.currency))),
          proof(p.evidence),
          p.status === "pending" && h("div", { class: "cx-actions" },
            button("Aprovar", { "data-key": `approve-${p.id}`, "data-variant": "primary", disabled: busy, onclick: decide("approve", `Proposta de ${name} aprovada.`) }),
            button("Recusar", { "data-key": `reject-${p.id}`, "data-variant": "danger", disabled: busy, onclick: decide("reject", `Proposta de ${name} recusada.`) })),
          event?.can_undo && h("div", { class: "cx-actions" },
            button("Desfazer", { "data-key": `undo-${p.id}`, disabled: busy, onclick: () => act(`undo-${p.id}`, () => api.undo(event.id), `Mudança de ${name} desfeita.`) })));
      };

      return [
        head("Aprovações"),
        tabs,
        status !== tab
          ? !state.alert && h("span", { class: "cx-skeleton", role: "status", "aria-label": "Carregando" })
          : proposals.length
          ? h("div", { class: "cx-queue" }, proposals.map(card))
          : h("p", { class: "cx-empty" }, EMPTY[status]),
      ];
    },
  });
}
