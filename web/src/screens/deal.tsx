import { crmHref } from "../nav.js";
import { useEffect, useState } from "react";
import { Button, Notice } from "../components";
import { DealDetails } from "../deals/DealDetails";
import { api, failure } from "../deals/data";
import { dealIdFrom } from "../d3/logic.js";
import { money } from "../lib/display-format.js";
import type { Deal } from "../lib/types";

export const route = { path: "/ficha" };
function DealDirectory() {
  const [deals, setDeals] = useState<Deal[]>();
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    api.board().then(board => {
      if (active) { setDeals(board.stages.flatMap(s => s.deals)); setError(""); }
    }).catch(err => { if (active) setError(failure(err)); });
    return () => { active = false; };
  }, [revision]);
  return <section className="deal-directory"><h1>Deals</h1>
    {error ? <Notice tone="risk" action={<Button onClick={() => setRevision(n => n + 1)}>Retry</Button>}>{error}</Notice> :
      !deals ? <p>Loading deals…</p> : !deals.length ? <p>No deals yet.</p> : <ul>{deals.map(d =>
        <li key={d.id}><a href={crmHref(`/ficha?id=${d.id}`)}><strong>{d.contact.name || d.contact.phone || "Unnamed contact"}</strong>
          <span>{d.title}</span><b>{money(d.value_cents, d.currency)}</b></a></li>)}</ul>}
  </section>;
}
export default function DealScreen() {
  const id = dealIdFrom(location.search);
  return id == null ? <DealDirectory /> : <DealDetails key={id} id={id} />;
}
