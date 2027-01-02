import { demo } from "../lib/runtime";
import { useCallback, useEffect, useRef, useState } from "react";
import { createApi as boardClient } from "../board/api.js";
import { createHttpApi } from "../conversations/httpApi.js";
import { createApi as dealClient } from "../workspace/api.js";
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

type DealData = Awaited<ReturnType<DetailApi["dealDetail"]>> & {
  board: Awaited<ReturnType<DetailApi["board"]>>;
  pending: Awaited<ReturnType<DetailApi["listProposals"]>>;
  approved: Awaited<ReturnType<DetailApi["listProposals"]>>;
};

function unavailable(error: unknown) {
  const status = (error as { status?: number } | null)?.status;
  return status === 401 || status === 403 || status === 404;
}

// The parent keys the view by deal ID. A late refresh must never replace a newer response.
export function useDeal(id: number) {
  const [data, setData] = useState<DealData>();
  const [stale, setStale] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  const sequence = useRef(0);
  const refresh = useCallback(async () => {
    const current = ++sequence.current;
    const [detail, board, pending, approved] = await Promise.allSettled([
      api.dealDetail(id), api.board(), api.listProposals("pending"), api.listProposals("approved"),
    ]);
    if (sequence.current !== current) return;
    if (detail.status === "rejected") {
      if (unavailable(detail.reason)) setData(undefined);
      setStale(true);
      setError(failure(detail.reason));
      return;
    }
    const missing: string[] = [];
    if (board.status === "rejected") missing.push("Pipeline stages and owners");
    if (pending.status === "rejected") missing.push("Pending suggestions");
    if (approved.status === "rejected") missing.push("Approved suggestion history");
    setData({
      ...detail.value,
      board: board.status === "fulfilled" ? board.value : { stages: [], users: [] },
      pending: pending.status === "fulfilled" ? pending.value.filter(p => p.deal.id === id) : [],
      approved: approved.status === "fulfilled" ? approved.value.filter(p => p.deal.id === id) : [],
    });
    setStale(false);
    setError(missing.length ? `Unavailable: ${missing.join(", ")}.` : "");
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
  return { data, error, busy: busy || stale, act, refresh };
}
export type Action = ReturnType<typeof useDeal>["act"];
