import { useEffect, useRef } from "react";
import { mountDeal } from "../d3/deal.js";
import { dealIdFrom } from "../d3/logic.js";
import { api } from "../d3/client";
import "../d3/d3.css";

export const route = { path: "/ficha" };

export default function DealScreen() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => mountDeal(ref.current!, api, {
    id: dealIdFrom(location.search),
    tab: new URLSearchParams(location.search).get("tab"),
  }).destroy, []);
  return <div ref={ref} />;
}
