import { useEffect, useRef, useState, type ReactNode } from "react";
import { Button } from "../components";
import type { Contact } from "../lib/types";
import { contactLabel, errorLabel, inbox } from "./inbox";

function Dialog({ title, close, children, busy }: { title: string; close: () => void; children: ReactNode; busy: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return <dialog className="inbox-dialog" ref={ref} aria-labelledby="inbox-dialog-title"
    onCancel={e => { e.preventDefault(); if (!busy) close(); }}>
    <header><h2 id="inbox-dialog-title">{title}</h2>
      <button className="inbox-icon" type="button" onClick={close} disabled={busy} aria-label="Close dialog">×</button></header>
    {children}
  </dialog>;
}

export function SimulateDialog({ contact, close, sent }: {
  contact?: Contact; close: () => void; sent: (id?: number) => void;
}) {
  const [phone, setPhone] = useState(contact?.phone ?? "");
  const [body, setBody] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  return <Dialog title="Simulate customer message" close={close} busy={busy}>
    <form onSubmit={async e => {
      e.preventDefault();
      if (busy || !phone.trim() || !body.trim()) return;
      setBusy(true);
      setError("");
      try {
        const receipt = await inbox.simulateMessage({ phone: phone.trim(), body: body.trim() });
        sent(receipt?.conversation_id);
      } catch (err) {
        setError((err as {status?: number})?.status === 404 ? "The simulator is unavailable for this contact or workspace." : errorLabel(err));
        setBusy(false);
      }
    }}>
      <label>Customer phone<input required type="tel" autoFocus value={phone} onChange={e => setPhone(e.target.value)} /></label>
      {contact && contact.phone === phone && <small>{contactLabel(contact)}</small>}
      <label>Customer message<textarea required rows={4} maxLength={4096} value={body} onChange={e => setBody(e.target.value)} /></label>
      {error && <p role="alert">{error}</p>}
      <footer><Button onClick={close} disabled={busy}>Cancel</Button>
        <Button variant="primary" type="submit" disabled={busy || !body.trim() || !phone.trim()}>Send as customer</Button></footer>
    </form>
  </Dialog>;
}

export function TaskDialog({ dealId, close, saved }: { dealId: number; close: () => void; saved: () => void }) {
  const [title, setTitle] = useState("");
  const [due, setDue] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  return <Dialog title="Add task" close={close} busy={busy}>
    <form onSubmit={async e => {
      e.preventDefault();
      if (busy || !title.trim() || !due) return;
      setBusy(true);
      try {
        await inbox.createTask(dealId, { title: title.trim(), due_at: new Date(due).toISOString() });
        saved();
      } catch (err) { setError(errorLabel(err)); setBusy(false); }
    }}>
      <label>Task name<input required autoFocus value={title} onChange={e => setTitle(e.target.value)} /></label>
      <label>Due date and time ({Intl.DateTimeFormat().resolvedOptions().timeZone})<input type="datetime-local" required value={due} onChange={e => setDue(e.target.value)} /></label>
      {error && <p role="alert">{error}</p>}
      <footer><Button onClick={close} disabled={busy}>Cancel</Button>
        <Button variant="primary" type="submit" disabled={busy || !title.trim() || !due}>Add task</Button></footer>
    </form>
  </Dialog>;
}
