// Real client for the conversation endpoints. Cookie session, CSRF header on writes.
import { ApiError } from './fakeApi.js';

export function createHttpApi({ baseUrl = '', csrfToken, fetchImpl = globalThis.fetch, EventSourceImpl = globalThis.EventSource } = {}) {
  let sessionToken;
  async function call(method, path, body) {
    const headers = { Accept: 'application/json' };
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    if (method !== 'GET') {
      if (!csrfToken && !sessionToken) sessionToken = (await call('GET', '/api/session')).csrf_token;
      headers['X-CSRF-Token'] = csrfToken ? csrfToken() : sessionToken;
    }
    const res = await fetchImpl(`${baseUrl}${path}`, {
      method,
      headers,
      credentials: 'same-origin',
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (!res.ok) {
      let code = `http_${res.status}`;
      try {
        code = (await res.json()).code ?? code;
      } catch {
        /* body is not JSON */
      }
      if (res.status === 401 || res.status === 403) sessionToken = undefined;
      throw new ApiError(res.status, code);
    }
    return res.status === 204 ? null : res.json().catch(() => null);
  }

  return {
    listConversations: () => call('GET', '/api/conversations'),
    listMessages: (id, { before } = {}) =>
      call('GET', `/api/conversations/${id}/messages${before != null ? `?before=${before}` : ''}`),
    sendMessage: (id, { body }) => call('POST', `/api/conversations/${id}/messages`, { body }),
    setMode: (id, { mode }) => call('PUT', `/api/conversations/${id}/mode`, { mode }),
    simulateMessage: (payload) => call('POST', '/simulator/messages', payload),
    listProposals: (status = 'pending') => call('GET', `/api/proposals?status=${encodeURIComponent(status)}`),
    dealDetail: (id) => call('GET', `/api/deals/${id}`),
    approve: (id) => call('POST', `/api/proposals/${id}/approve`),
    reject: (id) => call('POST', `/api/proposals/${id}/reject`),
    createTask: (id, body) => call('POST', `/api/deals/${id}/tasks`, body),
    finishTask: (id) => call('PUT', `/api/tasks/${id}/done`),
    board: () => call('GET', '/api/board'),
    // Live events carry only ids, so the screen refetches. Returns the unsubscribe function.
    subscribe(onChange) {
      if (!EventSourceImpl) return () => {};
      const source = new EventSourceImpl(`${baseUrl}/api/stream`);
      for (const name of ['message.created', 'message.changed', 'conversation.changed', 'proposal.changed', 'deal.changed']) {
        source.addEventListener(name, () => onChange());
      }
      let dropped = false;
      source.addEventListener('error', () => { dropped = true; });
      source.addEventListener('open', () => {
        if (dropped) onChange();
        dropped = false;
      });
      return () => source.close();
    },
  };
}
