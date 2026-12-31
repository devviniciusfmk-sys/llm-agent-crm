// Turns one recorded step into the words the screen shows.
// Names, money, stage keys and quotes come from the recording. Nothing is copied from a picture.

import { STEP_IDS } from "./check.js";

const COPY = {
  fiction: ["Dados fictícios", "Fictional data"],
  recorded: ["Resposta gravada, sem IA", "Recorded reply, no AI"],
  prev: ["Anterior", "Previous"],
  next: ["Próximo", "Next"],
  restart: ["Reiniciar", "Restart"],
  empty: ["Sem conversa ainda.", "No conversation yet."],
  noName: ["Sem nome", "No name"],
  customer: ["Cliente", "Customer"],
  agent: ["Agente", "Agent"],
  user: ["Pessoa", "Person"],
  excerpt: ["Trecho citado", "Cited excerpt"],
  source: ["Fonte", "Source"],
  move_stage: ["Mudar etapa", "Move stage"],
  set_value: ["Mudar valor", "Change value"],
  set_owner: ["Mudar responsável", "Change owner"],
  initial: ["Início", "Start"],
  ready_message: ["Mensagem", "Message"],
  sourced_reply: ["Resposta com fonte", "Sourced reply"],
  suggestion: ["Sugestão", "Suggestion"],
  approval: ["Aprovação", "Approval"],
  stage_changed: ["Etapa alterada", "Stage changed"],
  undo: ["Desfazer", "Undo"],
  restartStep: ["Reinício", "Restart"],
};

function line(key, lang) {
  const pair = COPY[key];
  return lang === "en" ? pair[1] : pair[0];
}

export function formatMoney(cents, currency, lang) {
  const value = Number(cents) / 100;
  try {
    return new Intl.NumberFormat(lang === "en" ? "en" : "pt-BR", {
      style: "currency",
      currency: currency || "BRL",
    }).format(value);
  } catch {
    return `${cents} ${currency || ""}`.trim();
  }
}

export function keyStep(key, index, total) {
  if (key === "ArrowRight") return Math.min(total - 1, index + 1);
  if (key === "ArrowLeft") return Math.max(0, index - 1);
  if (key === "Home") return 0;
  if (key === "End") return Math.max(0, total - 1);
  return index;
}

function authorLabel(author, lang) {
  if (author === "customer" || author === "agent" || author === "user") return line(author, lang);
  return String(author ?? "");
}

/**
 * @param {object} recording a recording checkRecording already accepted
 * @param {number} index
 * @param {"pt"|"en"} lang
 * @param {(key: string, fallback?: string) => string} stageName
 */
export function present(recording, index, lang, stageName) {
  const step = recording.steps[index];
  const state = step?.state ?? {};
  const deal = state.deal?.deal ?? null;
  const stages = state.board?.stages ?? [];
  const stage = deal ? stages.find((item) => item.id === deal.stage_id) : null;
  const name = deal?.contact?.name?.trim() || "";
  return {
    position: lang === "en" ? `${index + 1} of ${STEP_IDS.length}` : `${index + 1} de ${STEP_IDS.length}`,
    title: line(step.id === "restart" ? "restartStep" : step.id, lang),
    fiction: line("fiction", lang),
    recorded: line("recorded", lang),
    empty: line("empty", lang),
    excerpt: line("excerpt", lang),
    source: line("source", lang),
    controls: {
      prev: { label: line("prev", lang), disabled: index === 0 },
      next: { label: line("next", lang), disabled: index === STEP_IDS.length - 1 },
      restart: { label: line("restart", lang), disabled: false },
    },
    card: deal ? {
      name: name || line("noName", lang),
      phone: deal.contact?.phone ?? "",
      title: deal.title ?? "",
      money: formatMoney(deal.value_cents, deal.currency, lang),
      stage: stageName(stage?.key ?? "", stage?.name ?? ""),
    } : null,
    messages: (state.messages ?? []).map((message) => ({
      id: message.id,
      author: authorLabel(message.author, lang),
      recorded: message.author === "agent",
      body: message.body ?? "",
      sources: (message.sources ?? []).map((source) => ({
        id: source.chunk_id,
        title: source.document_title ?? "",
        quote: source.quote ?? "",
      })),
    })),
    proposals: (state.proposals ?? []).map((proposal) => ({
      id: proposal.id,
      action: COPY[proposal.action] ? line(proposal.action, lang) : String(proposal.action ?? ""),
      quote: proposal.evidence?.quote ?? "",
    })),
  };
}
