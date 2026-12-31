// Board state without React or DOM: loading, optimistic move, rollback, 409 and live refetch.
import { applyMove, cardDeal, explain, findDeal, isNoop, localizeStages, neighbours, replaceDeal } from "./logic.js";

export function createBoardStore(api, { stageNames = {} } = {}) {
  let state = { status: "loading", stages: [], users: [], pending: new Set(), alert: "", announce: "" };
  const listeners = new Set();
  let loadSeq = 0;
  let stale = false; // a change arrived while a move was in flight

  const set = (patch) => {
    state = { ...state, ...patch };
    listeners.forEach((f) => f());
  };

  async function refresh() {
    // Refetching now would overwrite the optimistic card; do it when the moves end.
    if (state.pending.size) { stale = true; return; }
    const seq = ++loadSeq;
    try {
      const data = await api.board();
      if (seq !== loadSeq) return; // a newer load wins
      if (state.pending.size) { stale = true; return; }
      set({ status: "ready", stages: localizeStages(data.stages, stageNames).map((s) => ({ ...s, deals: s.deals.map(cardDeal) })), users: data.users });
    } catch (err) {
      if (seq !== loadSeq) return;
      if (err?.status === 401) set({ status: "signed-out" });
      else if (state.status !== "ready") set({ status: "error" });
      else set({ alert: "Não foi possível atualizar o quadro." });
    }
  }

  async function move(dealId, stageId, index) {
    if (state.pending.has(dealId) || isNoop(state.stages, dealId, stageId, index)) return;
    const found = findDeal(state.stages, dealId);
    const target = state.stages.find((s) => s.id === stageId);
    if (!found || !target) return;
    const origin = { stageId: found.stage.id, index: found.index };
    const body = { stage_id: stageId, version: found.deal.version, ...neighbours(state.stages, dealId, stageId, index) };
    loadSeq++; // drop any load already on the way
    set({ alert: "", pending: new Set(state.pending).add(dealId), stages: applyMove(state.stages, dealId, stageId, index) });
    let failure = null;
    try {
      const deal = cardDeal(await api.moveDeal(dealId, body));
      set({ stages: replaceDeal(state.stages, deal), announce: `${deal.title} movido para ${target.name}.` });
    } catch (err) {
      failure = explain(err);
      // Roll back only this card, so other moves in flight are kept.
      let stages = applyMove(state.stages, dealId, origin.stageId, origin.index);
      stages = replaceDeal(stages, found.deal);
      set({ stages, alert: failure.text, announce: failure.text });
    }
    const pending = new Set(state.pending);
    pending.delete(dealId);
    set({ pending });
    if ((failure?.refresh || stale) && !pending.size) {
      stale = false;
      await refresh();
    } else if (failure?.refresh) stale = true;
  }

  return {
    getState: () => state,
    subscribe(f) { listeners.add(f); return () => listeners.delete(f); },
    refresh,
    retry() { set({ status: "loading", alert: "" }); return refresh(); },
    say(text) { set({ announce: text }); },
    applyNames(names) { set({ stages: localizeStages(state.stages, names) }); },
    move,
  };
}
