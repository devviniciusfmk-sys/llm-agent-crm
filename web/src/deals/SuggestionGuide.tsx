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
    <header><strong>Guide · {step} of 4</strong><Button size="sm" onClick={() => setStep(0)}>Dismiss</Button></header>
    <div aria-live="polite">
      {step === 1 && <p>The highlighted WhatsApp message prompted this suggestion. Agent replies in this demo are recorded.</p>}
      {step === 2 && <><p>Maya first asked about financing.</p>{question && <q>{question.body}</q>}</>}
      {step === 3 && <><p>The agent answered from the financing document.</p>
        {reply && <><q>{reply.body}</q>{reply.sources.map(source => <details key={source.chunk_id}>
          <summary>{source.document_title}</summary><q>{source.quote}</q></details>)}</>}</>}
      {step === 4 && <p>Choose Approve to move Maya to Proposal, or Reject to keep the current stage. You can find the decision on the Agent screen.</p>}
    </div>
    {step < 4 && <Button size="sm" onClick={() => setStep(step + 1)}>Next</Button>}
  </aside>;
}
