// Static walkthrough. The page passes the recording in.
// This file does not fetch, does not collect a secret, and does not send a change.

import { getLanguage, stageName, text } from "../lib/i18n.js";
import { checkRecording } from "./check.js";
import { keyStep, present } from "./view.js";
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
  const note = document.createElement("p");
  note.className = "cx-replay-refuse";
  note.setAttribute("role", "alert");
  note.textContent = text("Esta gravação não pode ser exibida.", "This recording cannot be shown.");
  root.append(note);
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

    // The shell already shows these two marks. Repeat them only when this root is mounted alone.
    if (!document.getElementById("fiction") || !document.getElementById("recorded")) {
      const notes = document.createElement("div");
      notes.className = "cx-replay-notes";
      for (const copy of [view.fiction, view.recorded]) {
        const pill = document.createElement("span");
        pill.className = "cx-replay-note";
        pill.textContent = copy;
        notes.append(pill);
      }
      root.append(notes);
    }

    const live = document.createElement("p");
    live.className = "cx-replay-live";
    live.setAttribute("role", "status");
    live.setAttribute("aria-live", "polite");
    live.textContent = `${view.position} · ${view.title}`;
    root.append(live);

    const bar = document.createElement("div");
    bar.className = "cx-replay-bar";
    bar.append(
      button(view.controls.prev.label, "prev", view.controls.prev.disabled, () => go(index - 1)),
      button(view.controls.next.label, "next", view.controls.next.disabled, () => go(index + 1)),
      button(view.controls.restart.label, "restart", false, () => go(0)),
    );
    root.append(bar);

    if (view.card) {
      const card = document.createElement("article");
      card.className = "cx-replay-card";
      const heading = document.createElement("h2");
      heading.textContent = view.card.name;
      const title = document.createElement("p");
      title.textContent = view.card.title;
      const money = document.createElement("p");
      money.textContent = view.card.money;
      const stage = document.createElement("p");
      stage.textContent = view.card.stage;
      card.append(heading, title, money, stage);
      if (view.card.phone) {
        const phone = document.createElement("p");
        phone.textContent = view.card.phone;
        card.append(phone);
      }
      root.append(card);
    }

    if (!view.messages.length) {
      const empty = document.createElement("p");
      empty.textContent = view.empty;
      root.append(empty);
    }

    for (const message of view.messages) {
      const block = document.createElement("article");
      block.className = "cx-replay-msg";
      block.dataset.author = message.recorded ? "agent" : "customer";
      const who = document.createElement("p");
      who.textContent = message.recorded ? `${message.author} · ${view.recorded}` : message.author;
      const body = document.createElement("p");
      body.textContent = message.body;
      block.append(who, body);
      message.sources.forEach((source, sourceIndex) => {
        const key = `${index}:${message.id}:${source.id}:${sourceIndex}`;
        const toggle = button(`${view.source}: ${source.title}`, `source-${key}`, false, () => {
          if (open.has(key)) open.delete(key);
          else open.add(key);
          draw();
        });
        toggle.setAttribute("aria-expanded", open.has(key) ? "true" : "false");
        block.append(toggle);
        if (open.has(key)) {
          const quote = document.createElement("blockquote");
          quote.className = "cx-replay-quote";
          quote.textContent = source.quote;
          block.append(quote);
        }
      });
      root.append(block);
    }

    for (const proposal of view.proposals) {
      const block = document.createElement("article");
      block.className = "cx-replay-msg";
      const action = document.createElement("p");
      action.textContent = proposal.action;
      block.append(action);
      if (proposal.quote) {
        const caption = document.createElement("p");
        caption.textContent = view.excerpt;
        const quote = document.createElement("blockquote");
        quote.className = "cx-replay-quote";
        quote.textContent = proposal.quote;
        block.append(caption, quote);
      }
      root.append(block);
    }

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
