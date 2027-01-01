import { useEffect, useState } from "react";
import { DEMO_NOW, getDemoApi } from "../demo/api.js";
import type { Contact } from "../lib/types";
import { createHttpApi, type InboxApi } from "./httpApi.js";

const demo = import.meta.env.VITE_FAKE_API === "1";
export const inbox: InboxApi = demo ? getDemoApi() : createHttpApi();
export const clock = () => demo ? DEMO_NOW : Date.now();

export function displayPhone(phone: string | null) {
  if (!phone) return "";
  return phone.replace(/^\+?1(\d{3})(\d{3})(\d{4})$/, "+1 $1 $2-$3");
}
export const contactLabel = (c: Contact) => c.name.trim() || displayPhone(c.phone) || "Unnamed contact";

const dateFormat = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "America/Chicago" });
export function dayLabel(iso: string, now: number, full = false) {
  const date = dateFormat.format(new Date(iso));
  const short = date.split(",")[0]!;
  if (date === dateFormat.format(now)) return full ? `Today, ${short}` : "Today";
  if (date === dateFormat.format(now - 86400000)) return "Yesterday";
  if (date === dateFormat.format(now + 86400000)) return "Tomorrow";
  return date.endsWith(dateFormat.format(now).slice(-4)) ? short : date;
}

export function errorLabel(error: unknown) {
  const { code, status } = (error ?? {}) as { code?: string; status?: number };
  switch (code) {
    case "window_closed": return "The 24-hour reply window is closed. A new customer message will reopen it.";
    case "opted_out": return "This contact opted out of messages.";
    case "agent_mode": return "Take over the conversation before sending a reply.";
    case "not_assignee": return "Another team member is handling this conversation.";
  }
  switch (status) {
    case 401: return "Your session has ended. Sign in to continue.";
    case 403: return "Your account does not have permission for this action.";
    case 404: return "This item is unavailable.";
    case 409: return "This item has changed. Check its current state.";
    case 422: return "Check the information you entered and try again.";
    default: return "Could not reach the inbox. Try again.";
  }
}

// Keep the last snapshot during a live refresh, but never show a previous contact's data.
export function useSnapshot<T>(read: () => Promise<T>, revision: number) {
  const [result, setResult] = useState<{ read: typeof read; data?: T; error?: string }>();
  useEffect(() => {
    let active = true;
    read().then(data => {
      if (active) setResult({ read, data });
    }).catch(error => {
      if (active) setResult({ read, error: errorLabel(error) });
    });
    return () => { active = false; };
  }, [read, revision]);
  return result?.read === read ? result : undefined;
}

export const paths = {
  panel: "M3 4h18v16H3zM9 4v16",
  search: "M15.5 15.5 21 21M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0Z",
  chat: "M4 16a8.5 8.5 0 1 1 4 3.7L3 21Z",
  agent: "m10 3 2.1 6.3L18 12l-5.9 2.1L10 21l-2.3-6.9L2 12l5.7-2.7ZM19 2l.8 2.4L22 5.4l-2.2.9L19 9l-.9-2.7-2.2-.9 2.2-1Z",
  person: "M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM4 21v-2a8 6 0 0 1 16 0v2",
  file: "M6 3h8l5 5v13H6zM14 3v6h5M9 13h7m-7 4h5",
  arrow: "M4 12h16m-6-6 6 6-6 6",
  back: "M20 12H4m6-6-6 6 6 6",
  sliders: "M3 7h4m4 0h10M7 5h4v4H7zM3 17h11m4 0h3m-7-2h4v4h-4z",
  calendar: "M3 5h18v16H3zM3 10h18M8 3v4m8-4v4",
  reply: "M9 5 3 11l6 6M4 11h8a8 8 0 0 1 8 8",
  check: "m4 12 5 5L20 6",
  chevron: "m6 9 6 6 6-6",
} as const;
