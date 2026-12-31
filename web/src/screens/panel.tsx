import { useEffect, useRef } from "react";
import { mountPanel } from "../d3/panel.js";
import { api } from "../d3/client";
import "../d3/d3.css";

export const route = { path: "/painel" };

export default function PanelScreen() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => mountPanel(ref.current!, api).destroy, []);
  return <div ref={ref} />;
}
