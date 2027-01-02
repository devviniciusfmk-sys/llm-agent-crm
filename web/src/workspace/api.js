// Client for the workspace endpoints in contracts/openapi.yaml. fake.js has the same shape.
export class ApiError extends Error {
  constructor(status, code, message) {
    super(message || code);
    this.status = status;
    this.code = code;
  }
}

export function createApi({ base = "", fetchImpl = (...a) => fetch(...a), EventSourceImpl = globalThis.EventSource } = {}) {
  let csrf = null;

  async function call(method, path, body, { token = method !== "GET" } = {}) {
    const headers = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (token) headers["X-CSRF-Token"] = csrf ?? (await session()).csrf_token;
    const res = await fetchImpl(base + path, {
      method, headers, credentials: "same-origin",
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (res.ok) return res.status === 204 ? null : res.json();
    let e = {};
    try { e = await res.json(); } catch { /* empty body */ }
    // A new sign-in changes the token: read it again on the next write.
    if (res.status === 401 || res.status === 403) csrf = null;
    throw new ApiError(res.status, e.code || `http_${res.status}`, e.message);
  }

  const keep = (s) => { csrf = s.csrf_token; return s; };
  const session = async () => keep(await call("GET", "/api/session"));

  return {
    session,
    // Login is the only write without a session, so it carries no token.
    login: async (email, password) => keep(await call("POST", "/api/login", { email, password }, { token: false })),
    logout: async () => { await call("POST", "/api/logout"); csrf = null; },
    board: () => call("GET", "/api/board"),
    dealDetail: (id) => call("GET", `/api/deals/${id}`),
    listProposals: (status = "pending") => call("GET", `/api/proposals?status=${status}`),
    approve: (id) => call("POST", `/api/proposals/${id}/approve`),
    reject: (id) => call("POST", `/api/proposals/${id}/reject`),
    undo: (eventId) => call("POST", `/api/events/${eventId}/undo`),
    createTask: (dealId, task) => call("POST", `/api/deals/${dealId}/tasks`, task),
    finishTask: (id) => call("PUT", `/api/tasks/${id}/done`),
    metrics: () => call("GET", "/api/metrics"),
    /** Calls onChange when the screen may be stale. Returns the unsubscribe function. */
    subscribe(onChange) {
      if (!EventSourceImpl) return () => {};
      const source = new EventSourceImpl(base + "/api/stream");
      let dropped = false;
      source.addEventListener("error", () => { dropped = true; });
      source.addEventListener("open", () => { if (dropped) onChange(); dropped = false; });
      for (const type of ["deal.changed", "proposal.changed"]) source.addEventListener(type, () => onChange());
      return () => source.close();
    },
  };
}
