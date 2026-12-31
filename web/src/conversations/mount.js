// Starts the conversations screen for the React wrapper and returns its synchronous cleanup.
import { createFakeApi } from './fakeApi.js';
import { createHttpApi } from './httpApi.js';
import { mountConversations } from './view.js';

export function startConversations(root, {
  fake = false,
  fetchImpl = (...args) => globalThis.fetch(...args),
  createApi = ({ csrfToken }) => (fake ? createFakeApi() : createHttpApi({ csrfToken })),
} = {}) {
  let screen; // a promise: mountConversations waits for the first load
  let alive = true;
  // Writes need the CSRF token of this session. Without one the screen shows its own load error.
  const session = fake ? Promise.resolve({}) : fetchImpl('/api/session', { credentials: 'same-origin' })
    .then((r) => (r.ok ? r.json() : {}))
    .catch(() => ({}));
  session.then((data) => {
    if (!alive) return;
    const api = createApi({ csrfToken: () => data.csrf_token ?? '' });
    screen = mountConversations(root, api, { simulator: true, recordedReplies: data.recorded_replies === true });
  });
  return () => {
    alive = false;
    screen?.then((mounted) => mounted.destroy());
  };
}
