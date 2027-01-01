import { useRef, useState, type FormEvent } from "react";
import { Button } from "../components";
import { Icon } from "../components/identity";
import type { Deal } from "../lib/types";
import type { BoardApi } from "../board/api";

export function NewDeal({ contacts, create, onCreated }: {
  contacts: { id: number; name: string }[];
  create: NonNullable<BoardApi["createDeal"]>;
  onCreated: (deal: Deal) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (saving) return;
    const form = event.currentTarget;
    const fields = new FormData(form);
    const title = String(fields.get("title") ?? "").trim();
    if (!title) { setError("Enter a deal title."); return; }
    setSaving(true);
    setError("");
    let deal;
    try {
      deal = await create({ title, contact_id: Number(fields.get("contact")),
        value_cents: Math.round(Number(fields.get("value")) * 100) });
    } catch {
      setError("Could not create the deal. Check the details and try again.");
      return;
    } finally {
      setSaving(false);
    }
    form.reset();
    dialog.current?.close();
    onCreated(deal);
  }
  return <><Button variant="primary" onClick={() => { setError(""); dialog.current?.showModal(); }}>
    <Icon d="M12 4v16M4 12h16" size={16} />New deal</Button>
    <dialog ref={dialog} className="home-dialog" aria-labelledby="home-new-title" onCancel={(e) => { if (saving) e.preventDefault(); }}>
      <form onSubmit={submit}><h2 id="home-new-title">New deal</h2>
        <label>Contact<select required name="contact" defaultValue=""><option disabled value="">Select a contact</option>
          {contacts.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
        <label>Deal title<input name="title" required /></label><label>Deal value<input name="value" type="number" min="0" step="0.01" /></label>
        {!contacts.length && <p>No contacts available.</p>}{error && <p role="alert">{error}</p>}
        <footer><Button disabled={saving} onClick={() => dialog.current?.close()}>Cancel</Button>
          <Button type="submit" variant="primary" disabled={!contacts.length || saving}>{saving ? "Creating…" : "Create deal"}</Button></footer>
      </form></dialog></>;
}
