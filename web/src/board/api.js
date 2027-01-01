// Client for the board operations of contracts/openapi.yaml. fake.js has the same shape.
export class ApiError extends Error {
  constructor(status, code, message, current) {
    super(message || code);
    this.status = status;
    this.code = code;
    this.current = current; // 409: the deal as the server has it now
  }
}

export function createApi({ base = "", fetchImpl = (...a) => fetch(...a), EventSourceImpl = globalThis.EventSource } = {}) {
  let csrf = null;
  async function call(method, path, body) {
    const headers = body === undefined ? {} : { "Content-Type": "application/json" };
    if (method !== "GET") headers["X-CSRF-Token"] = csrf ?? (csrf = (await call("GET", "/api/session")).csrf_token);
    const res = await fetchImpl(base + path, {
      method, headers, credentials: "same-origin",
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (res.ok) return res.json();
    let e = {};
    try { e = await res.json(); } catch { /* empty body */ }
    // A new login changes the token: read it again on the next write.
    if (res.status === 401 || res.status === 403) csrf = null;
    throw new ApiError(res.status, e.code || "error", e.message, e.current);
  }
  return {
    board: () => call("GET", "/api/board"),
    listConversations: () => call("GET", "/api/conversations"),
    createDeal: (body) => call("POST", "/api/deals", body),
    moveDeal: (id, body) => call("POST", `/api/deals/${id}/move`, body),
    /** Calls onChange when the board may be stale. Returns the unsubscribe function. */
    subscribe(onChange) {
      if (!EventSourceImpl) return () => {};
      const source = new EventSourceImpl(base + "/api/stream");
      let opened = false;
      // The first open is covered by the first load; a later one is a reconnect.
      source.onopen = () => { if (opened) onChange(); opened = true; };
      for (const type of ["deal.changed", "proposal.changed", "message.created", "message.changed", "conversation.changed"]) source.addEventListener(type, () => onChange());
      return () => source.close();
    },
  };
}
