import { crmHref } from "../nav.js";
import { demo } from "../lib/runtime";
import { useEffect, useRef, useState, type CSSProperties, type FormEvent, type ReactNode } from "react";
import { Button } from "../components";
import { Avatar, Icon } from "../components/identity";
import { dealValue, homeApi, homeClock, readHome, type HomeData } from "../d3/panel.js";
import { stageName } from "../lib/i18n.js";
import "../d3/home.css";

export const route = { path: "/painel", current: "home" as const };
const api = homeApi(demo);
// Same zone as the sample clock. The shared formatter is unchanged.
const zone = "America/Chicago";
const calendar = new Intl.DateTimeFormat("en-US", {
  timeZone: zone, weekday: "long", month: "long", day: "numeric",
});
const day = new Intl.DateTimeFormat("en-US", { timeZone: zone, dateStyle: "medium" });
const clock = new Intl.DateTimeFormat("en-US", {
  timeZone: zone, hour: "numeric", minute: "2-digit", hour12: true,
});
const stamp = new Intl.DateTimeFormat("en-US", {
  timeZone: zone, month: "2-digit", day: "2-digit", hour: "numeric", minute: "2-digit", hour12: true,
});
const timeShort = (iso: string) => clock.format(new Date(iso));
const dateTime = (iso: string) => stamp.format(new Date(iso));
const icons = {
  home: "M3 4h18v16H3zM10 4v16", date: "M3 5h18v16H3zM7 3v4m10-4v4M3 10h18",
  plus: "M12 4v16M4 12h16", arrow: "M4 12h15m-6-6 6 6-6 6", next: "m9 6 6 6-6 6",
  wallet: "M20 7H4V4h14v3M3 7h18v14H3zM21 12h-6v5h6",
  won: "M7 3h10v5c0 4-2 6-5 6S7 12 7 8zM7 5H3v2c0 3 2 5 5 5m9-7h4v2c0 3-2 5-5 5m-4 2v5m-5 2h10",
  clock: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 6v6l4 2",
  suggestion: "m10 3 2.4 6.5L19 12l-6.6 2.5L10 21l-2.4-6.5L1 12l6.6-2.5ZM19 2v5m-2.5-2.5h5",
  reply: "M4 19 3 22l5-2a9 9 0 1 0-4-4M8 9h8m-8 4h5",
  overdue: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 7v6m0 3v.1",
  filter: "M2 7h5m5 0h10M7 5h5v4H7zM2 17h11m5 0h4m-9-2h5v4h-5z",
};
function Glyph({ name, size = 16 }: { name: keyof typeof icons; size?: number }) {
  return <Icon d={icons[name]} size={size} />;
}
function ActionLink({ href, children }: { href: string; children: ReactNode }) {
  return <a className="home-link" href={crmHref(href)}>{children}<Glyph name="arrow" /></a>;
}
function Summary({ data }: { data: HomeData }) {
  function stat(icon: keyof typeof icons, title: string, value: ReactNode, note: ReactNode) {
    return <div><dt><Glyph name={icon} />{title}</dt><dd>{value}</dd><dd className="home-note">{note}</dd></div>;
  }
  return <dl className="home-stats home-card" aria-label="Pipeline summary">
    {stat("wallet", "Open pipeline", dealValue(data.openDeals), `${data.openDeals.length} open ${data.openDeals.length === 1 ? "deal" : "deals"}`)}
    {stat("won", "Won revenue", dealValue(data.won), `${data.won.length} ${data.won.length === 1 ? "deal" : "deals"} won`)}
    {stat("clock", "Median first reply", data.firstReply, "Across conversations")}
    {stat("suggestion", "Pending suggestions", data.pending.length, <ActionLink href="/aprovacoes">Review suggestions</ActionLink>)}
  </dl>;
}
function Pipeline({ data }: { data: HomeData }) {
  const columns = Math.min(12, data.open.reduce((max, stage) => Math.max(max, stage.deals.length), 1));
  return <section className="home-card home-pipeline" style={{ "--home-columns": columns } as CSSProperties}>
    <header><h2>Pipeline by stage</h2><ActionLink href="/pipeline">View pipeline</ActionLink></header>
    <table><caption className="cx-sr">Open deals and value by stage</caption>
      <thead><tr><th scope="col">Stage</th><th scope="col">Open deals <small>1 deal</small></th><th scope="col">Deal value</th></tr></thead>
      <tbody>{data.open.map((s) => <tr key={s.id} data-stage={s.key}>
        <th scope="row">{stageName(s.key, s.name)}</th><td><div className="home-count">
          <div className="home-blocks" aria-hidden="true">{s.deals.map((d) => <i key={d.id} />)}</div><b>{s.deals.length}</b>
        </div></td><td>{dealValue(s.deals)}</td></tr>)}</tbody>
    </table>
  </section>;
}
function Activity({ data }: { data: HomeData }) {
  return <section className="home-card home-activity"><header><h2>Recent agent activity</h2>
    <ActionLink href="/aprovacoes?view=history">View history</ActionLink></header>
    <ul>{data.activity.map((entry) => <li key={entry.key}><a href={crmHref(entry.href)}>
      <span aria-hidden="true"><Avatar name={entry.name} /></span><strong>{entry.name}</strong>
      <span className="home-preview"><Glyph name={entry.kind} /><span title={entry.text}>{entry.text}</span></span>
      <time dateTime={entry.at} title={dateTime(entry.at)}>{timeShort(entry.at)}</time>
    </a></li>)}</ul>{!data.activity.length && <p className="home-empty">No agent activity yet.</p>}
  </section>;
}
function AttentionRow({ name, detail, href, action }: { name: string; detail: string; href: string; action: ReactNode }) {
  return <li><a href={crmHref(href)} className="home-person"><span aria-hidden="true"><Avatar name={name} /></span>
    <span><strong>{name}</strong><small>{detail}</small></span><span className="home-action">{action}<Glyph name="next" size={13} /></span></a></li>;
}
function Attention({ data, now }: { data: HomeData; now: number }) {
  const [filter, setFilter] = useState("all");
  const windows = data.windows.filter(({ until }) => Date.parse(until) > now && Date.parse(until) <= now + 3600000);
  const tasks = data.tasks.filter((t) => Date.parse(t.due_at) < now);
  const show = (group: string) => filter === "all" || filter === group;
  return <section className="home-card home-attention"><header><h2>Needs you today <span>{windows.length + tasks.length + data.pending.length}</span></h2>
    <label className="home-filter" title="Filter attention items"><Glyph name="filter" /><select aria-label="Filter attention items"
      value={filter} onChange={(e) => setFilter(e.target.value)}>
      <option value="all">All items</option><option value="windows">WhatsApp windows</option>
      <option value="tasks">Overdue tasks</option><option value="suggestions">Agent suggestions</option></select></label></header>
    {show("windows") && windows.map((w) => <article className="home-window" key={w.id}>
      <h3><Glyph name="reply" />WhatsApp window closing <span>{Math.ceil((Date.parse(w.until) - now) / 60000)} min left</span></h3>
      <div className="home-person"><span aria-hidden="true"><Avatar name={w.name} /></span><span><strong>{w.name}</strong>
        <small>Reply before {timeShort(w.until)}</small></span><a className="cx-btn" data-variant="primary"
          aria-label={`Reply to ${w.name}`} href={crmHref(`/conversas?id=${w.id}`)}>Reply <Glyph name="arrow" /></a></div>
    </article>)}
    {filter === "windows" && !windows.length && <p className="home-empty">No reply windows closing soon.</p>}
    {show("tasks") && <section className="home-tasks"><h3><Glyph name="overdue" />Overdue tasks <span>{tasks.length}</span></h3>
      <ul>{tasks.map((t) => {
        const due = Date.parse(t.due_at);
        const date = day.format(due);
        const label = date === day.format(now) ? timeShort(t.due_at) : date === day.format(now - 86400000) ? "Yesterday" : date;
        return <AttentionRow key={t.id} name={t.name} href={`/ficha?id=${t.deal_id}&tab=tasks`}
          detail={t.title} action={<time dateTime={t.due_at} title={dateTime(t.due_at)}>{label}</time>} />;
      })}</ul>{!tasks.length && <p className="home-empty">No overdue tasks.</p>}</section>}
    {show("suggestions") && <section><h3><Glyph name="suggestion" />Agent suggestions <span>{data.pending.length}</span></h3>
      <ul>{data.pending.map((p) => <AttentionRow key={p.id} name={p.name} detail={p.change} href={`/aprovacoes?id=${p.id}`} action="Review" />)}</ul>
      {!data.pending.length && <p className="home-empty">No suggestions waiting.</p>}</section>}
  </section>;
}

function NewDeal({ contacts, onCreated }: { contacts: HomeData["contacts"]; onCreated: (id: number) => void }) {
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
      deal = await api.createDeal({ title, contact_id: Number(fields.get("contact")),
        value_cents: Math.round(Number(fields.get("value")) * 100) });
    } catch {
      setError("Could not create the deal. Check the details and try again.");
      return;
    } finally {
      setSaving(false);
    }
    form.reset();
    dialog.current?.close();
    onCreated(deal.id);
  }
  return <><Button variant="primary" onClick={() => { setError(""); dialog.current?.showModal(); }}>
    <Glyph name="plus" />New deal</Button>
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

export default function PanelScreen() {
  const [data, setData] = useState<HomeData | null>(null);
  const [error, setError] = useState<"session" | "load" | null>(null);
  const [request, setRequest] = useState(0);
  const [created, setCreated] = useState<number>();
  const [now, setNow] = useState(() => homeClock(demo));
  const shown = useRef(false);
  useEffect(() => {
    let active = true;
    let revision = 0;
    async function refresh() {
      const mine = ++revision;
      try {
        const next = await readHome(api);
        if (active && mine === revision) { shown.current = true; setData(next); setError(null); }
      } catch (err) {
        if (!active || mine !== revision) return;
        if ((err as { status?: number }).status === 401) {
          shown.current = false;
          setData(null);
          setError("session");
          return;
        }
        if (shown.current) setError(null);
        else { setData(null); setError("load"); }
      }
    }
    void refresh();
    const unsubscribe = api.subscribe(refresh);
    const timer = demo ? undefined : window.setInterval(() => setNow(homeClock(false)), 30000);
    return () => { active = false; unsubscribe(); window.clearInterval(timer); };
  }, [request]);
  return <div className="home-screen">
    <header className="home-top"><Glyph name="home" /><h1>Home</h1><span><Glyph name="date" />{calendar.format(now)}</span>
      {data && <NewDeal contacts={data.contacts} onCreated={(id) => { setCreated(id); setRequest((v) => v + 1); }} />}</header>
    <div className="home-content">{error ? <p role="alert" className="cx-notice">{error === "session"
      ? <>Your session ended. <a href={crmHref("/entrar")}>Sign in</a></>
      : <>Could not load Home. <Button onClick={() => setRequest((v) => v + 1)}>Try again</Button></>}</p>
      : data ? <>
        {created && <p role="status" className="cx-notice">Deal created. <a href={crmHref(`/ficha?id=${created}`)}>Open deal</a></p>}
        <Summary data={data} /><div className="home-grid"><Pipeline data={data} /><Attention data={data} now={now} /><Activity data={data} /></div>
      </> : <div role="status" aria-label="Loading Home" className="cx-skeleton" />}</div>
  </div>;
}
