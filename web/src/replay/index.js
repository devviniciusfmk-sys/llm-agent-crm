// Static walkthrough. The page passes the recording in.
// This file does not fetch, does not collect a secret, and does not send a change.

import { getLanguage, stageName, text } from "../lib/i18n.js";
import { checkRecording } from "./check.js";
import { dealSubtitle, keyStep, present } from "./view.js";
import "./replay.css";

const HIT = "cx-replay-hit";
const stops = new WeakMap();

function listen(root, draw, onKey) {
  const previous = stops.get(root);
  if (previous) previous();
  window.addEventListener("crm:languagechange", draw);
  if (onKey) root.addEventListener("keydown", onKey);
  stops.set(root, () => {
    window.removeEventListener("crm:languagechange", draw);
    if (onKey) root.removeEventListener("keydown", onKey);
  });
}

function el(tag, className) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  return node;
}

function button(label, name, disabled, onClick) {
  const node = document.createElement("button");
  node.type = "button";
  node.className = HIT;
  node.dataset.replay = name;
  node.textContent = label;
  node.disabled = disabled;
  node.addEventListener("click", onClick);
  return node;
}

function paintRefusal(root) {
  const note = el("p", "cx-replay-refuse");
  note.setAttribute("role", "alert");
  note.textContent = text("Esta gravação não pode ser exibida.", "This recording cannot be shown.");
  root.append(note);
}

function addText(parent, value) {
  parent.append(document.createTextNode(value));
}

function proof(body, quote) {
  const block = el("blockquote", "cx-replay-proof");
  const text = body || quote || "";
  const at = quote ? text.indexOf(quote) : -1;
  if (at < 0) {
    block.textContent = text;
    return block;
  }
  addText(block, text.slice(0, at));
  const mark = document.createElement("mark");
  mark.textContent = quote;
  block.append(mark);
  addText(block, text.slice(at + quote.length));
  return block;
}

function nav(view) {
  const slot = document.getElementById("crm-nav");
  const bar = slot ?? el("div", "cx-replay-nav");
  bar.replaceChildren();
  if (!slot) bar.setAttribute("role", "navigation");
  for (const item of view.nav) {
    const tab = el("span", "cx-replay-tab");
    tab.textContent = item.label;
    if (item.current) tab.setAttribute("aria-current", "page");
    bar.append(tab);
  }
  return slot ? null : bar;
}

function board(view) {
  const wrap = el("div", "cx-replay-board");
  if (!view.stages.length) {
    const empty = el("p", "cx-replay-empty");
    empty.textContent = view.empty;
    wrap.append(empty);
    return wrap;
  }
  for (const stage of view.stages) {
    const col = el("section", "cx-replay-col");
    col.dataset.kind = stage.kind || "open";
    if (stage.key) col.dataset.stage = stage.key;
    if (stage.focus) col.dataset.focus = "true";
    const head = el("header", "cx-replay-col-head");
    const mark = el("span", "cx-replay-mark");
    mark.setAttribute("aria-hidden", "true");
    const title = document.createElement("h2");
    title.textContent = stage.name;
    const count = el("span", "cx-replay-count");
    count.textContent = String(stage.count);
    const total = el("p", "cx-replay-total");
    total.textContent = stage.total;
    head.append(mark, title, count);
    const list = document.createElement("ol");
    for (const card of stage.deals) {
      const item = document.createElement("li");
      const deal = el("article", "cx-replay-deal");
      if (card.changed) deal.dataset.changed = "true";
      if (card.pending) deal.dataset.pending = "true";
      const top = el("div", "cx-replay-deal-top");
      const who = el("h3");
      who.textContent = card.name;
      top.append(who);
      const titleLine = el("p", "cx-replay-deal-title");
      titleLine.textContent = card.title;
      const money = el("p", "cx-replay-money");
      money.textContent = card.money;
      deal.append(top, titleLine, money);
      if (card.pending) {
        const badge = el("p", "cx-replay-badge");
        badge.textContent = view.pendingLabel;
        deal.append(badge);
      }
      item.append(deal);
      list.append(item);
    }
    col.append(head, total, list);
    wrap.append(col);
  }
  return wrap;
}

function conversation(view, index, open, draw) {
  const wrap = el("div", "cx-replay-chat");
  const list = el("ol", "cx-replay-list");
  if (view.card) {
    const item = document.createElement("li");
    item.dataset.current = "true";
    const person = el("strong");
    person.textContent = view.card.name;
    const preview = el("p");
    const last = view.messages[view.messages.length - 1];
    preview.textContent = last ? last.body : view.empty;
    item.append(person, preview);
    list.append(item);
  }
  const thread = el("section", "cx-replay-thread");
  const head = el("header", "cx-replay-thread-head");
  if (view.card) {
    const person = document.createElement("h2");
    person.textContent = view.card.name;
    const sub = el("p");
    sub.textContent = dealSubtitle(view.card.title, view.card.stage);
    head.append(person, sub);
  }
  const msgs = el("div", "cx-replay-msgs");
  if (!view.messages.length) {
    const empty = el("p", "cx-replay-empty");
    empty.textContent = view.empty;
    msgs.append(empty);
  }
  for (const message of view.messages) {
    const block = el("article", "cx-replay-bubble");
    block.dataset.author = message.kind || "customer";
    if (message.changed) block.dataset.changed = "true";
    const who = el("p", "cx-replay-who");
    who.textContent = message.author;
    const body = el("p");
    body.textContent = message.body;
    block.append(who, body);
    message.sources.forEach((source, sourceIndex) => {
      const key = `${index}:${message.id}:${source.id}:${sourceIndex}`;
      const toggle = button(`${view.sourcesLabel}: ${source.title}`, `source-${key}`, false, () => {
        if (open.has(key)) open.delete(key);
        else open.add(key);
        draw();
      });
      toggle.setAttribute("aria-expanded", open.has(key) ? "true" : "false");
      block.append(toggle);
      if (open.has(key)) {
        const quote = el("blockquote", "cx-replay-quote");
        quote.textContent = source.quote;
        block.append(quote);
      }
    });
    msgs.append(block);
  }
  if (view.proposals.length) {
    const banner = el("p", "cx-replay-banner");
    const proposal = view.proposals[0];
    banner.textContent = proposal.before && proposal.after
      ? `${view.pendingLabel} · ${proposal.before} → ${proposal.after}`
      : view.pendingLabel;
    thread.append(head, msgs, banner);
  } else {
    thread.append(head, msgs);
  }
  wrap.append(list, thread);
  if (view.simulator) wrap.append(phone(view));
  return wrap;
}

function phone(view) {
  const aside = el("aside", "cx-replay-sim");
  aside.setAttribute("aria-label", view.simulatorLabel);
  const title = document.createElement("h2");
  title.textContent = view.simulatorLabel;
  const who = el("p", "cx-replay-sim-who");
  who.textContent = view.simulator.name;
  const number = el("p", "cx-replay-sim-phone");
  number.textContent = view.simulator.phone;
  aside.append(title, who, number);
  for (const tap of view.simulator.taps) {
    const row = el("p", "cx-replay-tap");
    row.textContent = tap;
    aside.append(row);
  }
  return aside;
}

function approval(view) {
  const wrap = el("div", "cx-replay-approve");
  const queue = el("ol", "cx-replay-queue");
  const proposal = view.proposals[0];
  if (proposal) {
    const item = document.createElement("li");
    item.dataset.current = "true";
    const person = el("strong");
    person.textContent = proposal.name || view.card?.name || "";
    const title = el("p");
    title.textContent = proposal.title;
    item.append(person, title);
    queue.append(item);
  }
  const decision = el("article", "cx-replay-decision");
  const head = document.createElement("h2");
  head.textContent = proposal?.name || view.card?.name || view.title;
  decision.append(head);
  if (proposal?.title || view.card?.title) {
    const sub = el("p", "cx-replay-deal-title");
    sub.textContent = proposal?.title || view.card.title;
    decision.append(sub);
  }
  if (proposal?.before || proposal?.after) {
    const diff = el("div", "cx-replay-diff");
    const before = el("div");
    before.textContent = proposal.before;
    const arrow = el("span", "cx-replay-arrow");
    arrow.textContent = "→";
    const after = el("div");
    after.textContent = proposal.after;
    diff.append(before, arrow, after);
    decision.append(diff);
  }
  if (proposal) decision.append(proof(proposal.body, proposal.quote));
  const result = el("p", "cx-replay-result");
  result.textContent = proposal?.status === "approved" ? view.approvedLabel : view.waitingLabel;
  decision.append(result);
  wrap.append(queue, decision);
  return wrap;
}

export function mountReplay(root, recording) {
  if (!root) return;
  root.replaceChildren();
  root.classList.add("cx-replay");
  const verdict = checkRecording(recording);
  if (!verdict.ok) {
    const drawNo = () => {
      root.replaceChildren();
      paintRefusal(root);
    };
    listen(root, drawNo);
    drawNo();
    return;
  }

  let index = 0;
  const open = new Set();

  function draw() {
    const lang = getLanguage();
    const view = present(recording, index, lang, stageName);
    const focused = root.contains(document.activeElement)
      ? document.activeElement?.dataset?.replay
      : null;
    root.replaceChildren();
    root.classList.toggle("cx-replay-docked", Boolean(document.getElementById("crm-nav")));

    if (!document.getElementById("fiction") || !document.getElementById("recorded")) {
      const notes = el("div", "cx-replay-notes");
      for (const copy of [view.fiction, view.recorded]) {
        const pill = el("span", "cx-replay-note");
        pill.textContent = copy;
        notes.append(pill);
      }
      root.append(notes);
    }

    const live = el("p", "cx-replay-live");
    live.setAttribute("role", "status");
    live.setAttribute("aria-live", "polite");
    live.textContent = `${view.position} · ${view.title} · ${view.change}`;
    root.append(live);
    const tabs = nav(view);
    if (tabs) root.append(tabs);

    const stage = el("div", "cx-replay-stage");
    stage.dataset.screen = view.screen;
    if (view.screen === "conversation") stage.append(conversation(view, index, open, draw));
    else if (view.screen === "approval") stage.append(approval(view));
    else stage.append(board(view));
    root.append(stage);

    const bar = el("div", "cx-replay-bar");
    bar.append(
      button(view.controls.prev.label, "prev", view.controls.prev.disabled, () => go(index - 1)),
      button(view.controls.next.label, "next", view.controls.next.disabled, () => go(index + 1)),
      button(view.controls.restart.label, "restart", false, () => go(0)),
    );
    root.append(bar);

    if (focused) root.querySelector(`[data-replay="${CSS.escape(focused)}"]`)?.focus();
  }

  function go(next) {
    index = Math.max(0, Math.min(recording.steps.length - 1, next));
    draw();
  }

  function onKey(event) {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    if (!["ArrowRight", "ArrowLeft", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    go(keyStep(event.key, index, recording.steps.length));
  }

  listen(root, draw, onKey);
  draw();
}
