import { useEffect, useRef } from "react";
import { mountApprovals } from "../d3/approvals.js";
import { api } from "../d3/client";
import "../d3/d3.css";
import "../d3/agent.css";

export const route = { path: "/aprovacoes", current: "approvals" as const };

export default function ApprovalsScreen() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => mountApprovals(ref.current!, api).destroy, []);
  return <div className="agent-workspace" ref={ref} />;
}
