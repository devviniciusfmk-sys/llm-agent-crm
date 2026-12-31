// Static /crm/ entry. The player itself is mountReplay from D1.
// This file only checks the recording and mounts it. No free text, no credentials, no remote host.

import { checkRecording } from "./check.js";
import { getLanguage, initLanguage, setLanguage, text } from "../src/lib/i18n.js";

initLanguage();

const note = document.querySelector("#note");
const recorded = document.querySelector("#recorded");
const fiction = document.querySelector("#fiction");
const root = document.querySelector("#replay");
let last = null;

function paint() {
  document.documentElement.lang = getLanguage() === "en" ? "en" : "pt-BR";
  if (fiction) fiction.textContent = text("Dados fictícios", "Fictional data");
  if (recorded) recorded.textContent = text("Resposta gravada, sem IA", "Recorded reply, no AI");
  if (last && note) note.textContent = text(last[0], last[1]);
  for (const button of document.querySelectorAll("[data-lang]")) {
    button.setAttribute("aria-pressed", String(button.dataset.lang === getLanguage()));
  }
}

function say(pt, en) {
  last = [pt, en];
  if (note) note.textContent = text(pt, en);
}

async function start() {
  paint();
  let recording;
  try {
    const response = await fetch(new URL("./recording.json", import.meta.url));
    if (!response.ok) throw new Error("missing");
    recording = await response.json();
  } catch {
    say("A gravação ainda não está neste pacote.", "The recording is not in this package yet.");
    return;
  }
  const verdict = checkRecording(recording);
  if (!verdict.ok) {
    say("Esta gravação não pode ser exibida.", "This recording cannot be shown.");
    return;
  }
  if (recorded) recorded.hidden = false;
  try {
    const player = await import("../src/replay/index.js");
    if (typeof player.mountReplay !== "function") throw new Error("export");
    player.mountReplay(root, recording);
  } catch {
    say("O passeio ainda não está neste pacote.", "The walkthrough is not in this package yet.");
  }
}

for (const button of document.querySelectorAll("[data-lang]")) {
  button.addEventListener("click", () => setLanguage(button.dataset.lang));
}

window.addEventListener("crm:languagechange", paint);
start();
