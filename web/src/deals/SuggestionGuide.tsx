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
  return <aside className="deal-guide" aria-label="Guide to Maya’s deal">
    <div aria-live="polite">
      <strong>Guide · {step}/4 </strong>
      {step === 1 && <>Maya’s message prompted the suggestion above. Agent replies are recorded.</>}
      {step === 2 && (question ? <q>{question.body}</q> : "Maya asked about financing.")}
      {step === 3 && <>The agent used the financing guide.
        {reply && reply.sources.map(source => <details key={source.chunk_id}>
          <summary>{source.document_title}</summary><q>{source.quote}</q></details>)}</>}
      {step === 4 && <>Approve to move Maya to Proposal, or reject to keep her in Qualifying.</>}
    </div>
    {step < 4 && <Button size="sm" onClick={() => setStep(step + 1)}>Next</Button>}
    <Button size="sm" onClick={() => setStep(0)}>Dismiss</Button>
  </aside>;
}
