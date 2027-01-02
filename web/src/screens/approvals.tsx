import { useEffect, useRef } from "react";
import { mountApprovals } from "../workspace/approvals.js";
import { api } from "../workspace/client";
import "../workspace/workspace.css";
import "../workspace/agent.css";

export const route = { path: "/agent", current: "approvals" as const };

export default function ApprovalsScreen() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => mountApprovals(ref.current!, api).destroy, []);
  return <div className="agent-workspace" ref={ref} />;
}
