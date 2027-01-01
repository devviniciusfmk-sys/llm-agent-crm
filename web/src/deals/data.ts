import { useCallback, useEffect, useRef, useState } from "react";
import { createApi as boardClient } from "../board/api.js";
import { createHttpApi } from "../conversations/httpApi.js";
import { createApi as dealClient } from "../d3/api.js";
import { DEMO_NOW, getDemoApi, type DemoApi } from "../demo/api.js";

type DetailApi = Pick<DemoApi, "board" | "dealDetail" | "listProposals" | "listMessages" | "subscribe" |
  "moveDeal" | "approve" | "reject" | "undo" | "createTask" | "finishTask">;

function serverApi(): DetailApi {
  const detail = dealClient();
  const board = boardClient();
  const chat = createHttpApi() as Pick<DemoApi, "listMessages" | "subscribe">;
  return {
    ...board, dealDetail: id => detail.dealDetail(id), listProposals: status => detail.listProposals(status),
    approve: id => detail.approve(id), reject: id => detail.reject(id), undo: id => detail.undo(id),
    createTask: (id, body) => detail.createTask(id, body), finishTask: id => detail.finishTask(id),
    listMessages: chat.listMessages, subscribe: chat.subscribe,
  };
}

const demo = import.meta.env.VITE_FAKE_API === "1";
export const api: DetailApi = demo ? getDemoApi() : serverApi();
export const clock = () => demo ? DEMO_NOW : Date.now();

export function failure(err: unknown) {
  switch ((err as { status?: number } | null)?.status) {
    case 401: return "Your session ended. Sign in to continue.";
    case 403: return "Your account cannot make this change.";
    case 404: return "This item is unavailable.";
    case 409: return "This item changed. Check its current state.";
    case 422: return "Check the information you entered.";
    default: return "Could not load the requested information. Try again.";
  }
}

async function readDeal(id: number) {
  const [detail, board, pending, approved] = await Promise.all([
    api.dealDetail(id), api.board(), api.listProposals("pending"), api.listProposals("approved"),
  ]);
  return { ...detail, board, pending: pending.filter(p => p.deal.id === id), approved: approved.filter(p => p.deal.id === id) };
}

// The parent keys the view by deal ID. A late refresh must never replace a newer response.
export function useDeal(id: number) {
  const [data, setData] = useState<Awaited<ReturnType<typeof readDeal>>>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  const sequence = useRef(0);
  const refresh = useCallback(async () => {
    const current = ++sequence.current;
    try {
      const result = await readDeal(id);
      if (sequence.current === current) { setData(result); setError(""); }
    } catch (err) {
      if (sequence.current === current) { setData(undefined); setError(failure(err)); }
    }
  }, [id]);
  useEffect(() => {
    void refresh();
    const unsubscribe = api.subscribe(refresh);
    return () => { ++sequence.current; unsubscribe(); };
  }, [refresh]);
  async function act(work: () => Promise<unknown>) {
    if (lock.current) return false;
    lock.current = true;
    setBusy(true);
    let message = "";
    try { await work(); } catch (err) { message = failure(err); }
    await refresh();
    if (message) setError(message);
    lock.current = false;
    setBusy(false);
    return !message;
  }
  return { data, error, busy, act, refresh };
}
export type Action = ReturnType<typeof useDeal>["act"];
