import { DAY } from "./seed.js";

const round = (value, digits) => Number(value.toFixed(digits));
const mean = (values) => values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : 0;

export function metricsFor(stages, deals, events, conversations, proposals, now) {
  const conversion_by_stage = {};
  const idle_days_by_stage = {};
  const won = stages.find((stage) => stage.kind === "won")?.id;
  for (const stage of stages.filter((s) => s.kind === "open")) {
    const entered = deals.filter((deal) => deal.stage_id === stage.id || events.some((e) =>
      e.deal_id === deal.id && ["created", "move_stage"].includes(e.action) && e.after.stage_id === stage.id));
    conversion_by_stage[stage.key] = round(mean(entered.map((d) => Number(d.stage_id === won))), 4);
    const idle = deals.filter((d) => d.stage_id === stage.id).map((d) => {
      const changes = events.filter((e) => e.deal_id === d.id).map((e) => Date.parse(e.created_at));
      return (now - Math.max(Date.parse(d.stage_entered_at), ...changes)) / DAY;
    });
    idle_days_by_stage[stage.key] = round(Math.max(0, mean(idle)), 1);
  }

  const delays = [];
  let outbound = 0;
  const month = new Date(now).toISOString().slice(0, 7);
  for (const { messages } of conversations) {
    const first = messages.find((m) => m.direction === "in");
    const reply = first && messages.find((m) => m.direction === "out" && m.status !== "failed" && m.created_at >= first.created_at);
    if (reply) delays.push((Date.parse(reply.created_at) - Date.parse(first.created_at)) / 1000);
    outbound += messages.filter((m) => m.direction === "out" && ["sent", "delivered", "read"].includes(m.status)
      && m.created_at.startsWith(month)).length;
  }
  delays.sort((a, b) => a - b);
  const mid = Math.floor(delays.length / 2);
  const median = delays.length % 2 ? delays[mid] : (delays[mid - 1] + delays[mid]) / 2;
  const decided = proposals.filter((p) => p.status === "approved" || p.status === "rejected");
  return { conversion_by_stage, idle_days_by_stage,
    median_first_reply_seconds: delays.length ? round(median, 1) : null,
    proposals_accepted_rate: decided.length ? round(mean(decided.map((p) => Number(p.status === "approved"))), 4) : null,
    outbound_service_messages_month: outbound };
}
