import { useEffect, useRef } from "react";
import { startConversations } from "../conversations/mount.js";
import "../conversations/conversations.css";

export const route = { path: "/conversas", current: "chats" as const };

export default function ConversationsScreen() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => startConversations(ref.current!, { fake: import.meta.env.VITE_FAKE_API === "1" }), []);
  return <div ref={ref} />;
}
