import { demo } from "../lib/runtime";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button, Notice } from "../components";
import { Icon } from "../components/identity";
import { ContactPanel } from "../conversations/ContactPanel";
import { SimulateDialog } from "../conversations/Dialogs";
import { InboxList } from "../conversations/InboxList";
import { Thread, type RunAction } from "../conversations/Thread";
import { clock, errorLabel, inbox, paths, useSnapshot } from "../conversations/inbox";
import "../conversations/inbox.css";

export const route = { path: "/conversas", current: "chats" as const };
type Pane = "list" | "thread" | "contact";

const readChats = () => inbox.listConversations();
const readBoard = () => inbox.board();
const readSuggestions = () => inbox.listProposals("pending");

export default function ConversationsScreen() {
  const [revision, setRevision] = useState(0);
  const refresh = useCallback(() => setRevision(n => n + 1), []);
  const chats = useSnapshot(readChats, revision);
  const board = useSnapshot(readBoard, revision);
  const proposals = useSnapshot(readSuggestions, revision);
  const [chosen, setChosen] = useState(() => Number(new URLSearchParams(location.search).get("id")) || undefined);
  const chat = chosen === undefined ? chats?.data?.[0] : chats?.data?.find(c => c.id === chosen);
  const [pane, setPane] = useState<Pane>(chosen ? "thread" : "list");
  const [contactOpen, setContactOpen] = useState(true);
  const [simulating, setSimulating] = useState(false);
  const [drafts, setDrafts] = useState<Record<number, string>>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const writing = useRef(false);
  const [now, setNow] = useState(clock);

  useEffect(() => inbox.subscribe(refresh), [refresh]);
  useEffect(() => {
    if (demo) return;
    const timer = window.setInterval(() => setNow(clock()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  useEffect(() => {
    if (chat && chosen === undefined) setChosen(chat.id);
  }, [chat, chosen]);

  const run: RunAction = async work => {
    if (writing.current) return false;
    writing.current = true;
    setBusy(true);
    setError("");
    try {
      await work();
      return true;
    } catch (err) {
      setError(errorLabel(err));
      return false;
    } finally {
      writing.current = false;
      setBusy(false);
      refresh();
    }
  };

  function select(id: number) {
    setChosen(id);
    setPane("thread");
    setError("");
  }

  const detailsError = board?.error || proposals?.error;
  return <div className="inbox-screen">
    <header className="inbox-heading">
      <span className="inbox-heading-icon"><Icon d={paths.panel} size={17} /></span>
      <h1>Conversations</h1>
      <Button onClick={() => setSimulating(true)}><Icon d={paths.chat} size={16} />Simulate customer message</Button>
    </header>
    {simulating && <SimulateDialog contact={chat?.contact} close={() => setSimulating(false)} sent={id => {
      setSimulating(false);
      if (id !== undefined) select(id);
      refresh();
    }} />}
    {error && <Notice tone="risk" action={<Button size="sm" onClick={() => setError("")}>Dismiss</Button>}>{error}</Notice>}
    {chats?.error ? <Notice tone="risk" action={<Button onClick={refresh}>Retry</Button>}>{chats.error}</Notice> :
      !chats?.data ? <p className="inbox-empty" role="status">Loading conversations…</p> :
      <div className="inbox-layout" data-pane={chat ? pane : "list"} data-contact={contactOpen && !!chat}>
        <InboxList chats={chats.data} active={chat?.id} now={now} onSelect={select} />
        {chat ? <>
          <Thread key={chat.id} {...{ chat, revision, now, busy, run }} draft={drafts[chat.id] ?? ""}
            setDraft={value => setDrafts(current => ({ ...current, [chat.id]: value }))}
            onBack={() => setPane("list")} onContact={() => { setContactOpen(true); setPane("contact"); }}
            retry={refresh} />
          {contactOpen && (board?.data && proposals?.data ?
            <ContactPanel key={chat.id} {...{ chat, revision, now, busy, run }} stages={board.data.stages}
              users={board.data.users} proposals={proposals.data} retry={refresh}
              close={() => { setContactOpen(false); setPane("thread"); }} /> :
            <aside className="inbox-contact inbox-pending"><Button onClick={() => { setContactOpen(false); setPane("thread"); }}>Back to conversation</Button>
              {detailsError ? <Notice tone="risk" action={<Button onClick={refresh}>Retry</Button>}>{detailsError}</Notice> :
                <p role="status">Loading contact details…</p>}</aside>)}
        </> : <p className="inbox-empty inbox-unselected">{chats.data.length ? "Select a conversation." : "No conversations yet."}</p>}
      </div>}
  </div>;
}
