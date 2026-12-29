import { useEffect, useRef } from "react";
import { createFakeApi } from "../conversations/fakeApi.js";
import { createHttpApi } from "../conversations/httpApi.js";
import { mountConversations } from "../conversations/view.js";
import "../conversations/conversations.css";

export const route = { path: "/conversas", current: "chats" as const };

export default function ConversationsScreen() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const fake = import.meta.env.VITE_FAKE_API === "1";
    let screen: { destroy(): void } | undefined;
    let alive = true;
    // Writes need the CSRF token of this session. Without one the screen shows its own load error.
    const token = fake ? Promise.resolve("") : fetch("/api/session", { credentials: "same-origin" })
      .then(async (r) => (r.ok ? ((await r.json()) as { csrf_token: string }).csrf_token : ""))
      .catch(() => "");
    token.then((value) => {
      if (!alive) return;
      const api = fake ? createFakeApi() : createHttpApi({ csrfToken: () => value });
      screen = mountConversations(ref.current!, api, { simulator: true });
    });
    return () => { alive = false; screen?.destroy(); };
  }, []);
  return <div ref={ref} />;
}
