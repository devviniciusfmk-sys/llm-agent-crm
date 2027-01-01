import { useEffect, useState } from "react";
import { Button } from "../components";
import type { Message } from "../lib/types";
import { api } from "./data";

export function SuggestionGuide({ conversationId }: { conversationId: number }) {
  const [step, setStep] = useState(1);
  const [messages, setMessages] = useState<Message[]>([]);
  useEffect(() => {
    let active = true;
    api.listMessages(conversationId).then(rows => { if (active) setMessages(rows); }).catch(() => {});
    return () => { active = false; };
  }, [conversationId]);
  if (!step) return null;
  const ordered = [...messages].sort((a, b) => a.id - b.id);
  const reply = ordered.find(m => m.author === "agent" && m.sources.length > 0);
  const question = reply && ordered.filter(m => m.author === "customer" && m.id < reply.id).at(-1);
  const copy = [
    "",
    "The message above prompted this suggestion. Recorded replies, no live AI.",
    question ? "Maya asked about financing." : "Maya first asked about financing.",
    reply ? "The agent answered from the financing document." : "The financing answer is in the thread above.",
    "Approve moves Maya to Proposal. Reject keeps the current stage.",
  ][step];
  return <aside className="deal-guide" aria-label="Guide to Maya’s deal">
    <p aria-live="polite"><strong>Guide · {step} of 4</strong> {copy}</p>
    {step < 4 && <Button size="sm" onClick={() => setStep(step + 1)}>Next</Button>}
    <Button size="sm" onClick={() => setStep(0)}>Dismiss</Button>
  </aside>;
}
