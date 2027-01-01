import { crmHref } from "../nav.js";
// Small DOM helpers and the load / error / signed-out cycle shared by the D3 screens.
import { text } from "../lib/i18n.js";
import { errorText } from "./logic.js";

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [name, value] of Object.entries(attrs)) {
    if (value == null || value === false) continue;
    if (name.startsWith("on")) el.addEventListener(name.slice(2), value);
    else el.setAttribute(name, value === true ? "" : value);
  }
  el.append(...children.flat().filter((c) => c != null && c !== false && c !== ""));
  return el;
}

export const button = (label, props = {}) => h("button", { type: "button", class: "cx-btn", ...props }, label);

export const badge = (text, tone) => h("span", { class: "cx-badge", "data-tone": tone }, text);

export const head = (title, ...actions) =>
  h("div", { class: "cx-head" }, h("h1", { tabindex: "-1", "data-key": "title" }, title, h("span", { class: "cx-demo" }, "DEMO")), ...actions);

export const notice = (text, tone, action) =>
  h("div", { class: "cx-notice", "data-tone": tone, role: tone === "risk" ? "alert" : "status" }, h("span", {}, text), action);

/**
 * load(state) returns the data; draw(state, actions) returns the nodes.
 * act(key, work, done) runs one write at a time, then reloads, also after a refusal.
 */
export function screen(root, { title, api, load, draw }) {
  const state = { status: "loading", data: null, busy: null, alert: "", message: "" };
  let seq = 0;
  let alive = true;

  const sel = (key) => `[data-key="${typeof CSS !== "undefined" && CSS.escape ? CSS.escape(key) : key}"]`;

  function snapshot() {
    const active = root.contains(document.activeElement) ? document.activeElement : null;
    const values = [...root.querySelectorAll("input, textarea")].filter((el) => el.dataset.key).map((el) => [el.dataset.key, el.value]);
    return { key: active?.dataset.key, start: active?.selectionStart, end: active?.selectionEnd, values };
  }

  function restore(snap) {
    for (const [key, value] of snap.values) {
      const el = root.querySelector(sel(key));
      if (el && "value" in el) el.value = value;
    }
    if (!snap.key) return;
    const next = root.querySelector(`${sel(snap.key)}:not(:disabled)`) ?? root.querySelector('[data-key="title"]');
    next?.focus({ preventScroll: true });
    if (snap.start != null && next?.setSelectionRange) {
      try { next.setSelectionRange(snap.start, snap.end ?? snap.start); } catch { /* not a text field */ }
    }
  }

  function render() {
    if (!alive) return;
    const snap = snapshot();
    const heading = typeof title === "function" ? title() : title;
    let body;
    if (state.status === "loading") {
      body = [head(heading), h("span", { class: "cx-skeleton", role: "status", "aria-label": text("Carregando", "Loading") })];
    } else if (state.status === "signed-out") {
      body = [head(heading), notice(text("Sua sessão terminou.", "Your session ended."), "warn", h("a", { class: "cx-btn", href: crmHref("/sign-in") }, text("Entrar", "Sign in")))];
    } else if (state.status === "error") {
      body = [head(heading), notice(state.alert, "risk", button(text("Tentar de novo", "Try again"), { onclick: retry }))];
    } else {
      body = [
        ...draw(state, actions),
        state.alert && notice(state.alert, "risk"),
        h("p", { class: "cx-sr", role: "status" }, state.message),
      ];
    }
    root.replaceChildren(...body.filter(Boolean));
    restore(snap);
    if (state.alert) root.querySelector('[role="alert"]')?.scrollIntoView({ block: "nearest" });
  }

  async function refresh() {
    const mine = ++seq;
    try {
      const data = await load(state);
      if (mine !== seq) return; // a newer load wins
      state.data = data;
      if (state.loadFailed) state.alert = "";
      state.loadFailed = false;
      state.status = "ready";
    } catch (err) {
      if (mine !== seq) return;
      if (err?.status === 401) state.status = "signed-out";
      else {
        state.alert = errorText(err);
        state.loadFailed = true;
        if (state.status !== "ready") state.status = "error";
      }
    }
    render();
  }

  function retry() {
    state.status = "loading";
    state.alert = "";
    render();
    return refresh();
  }

  async function act(key, work, done) {
    if (state.busy) return;
    const from = document.activeElement?.dataset.key; // its button is disabled while we wait
    state.busy = key;
    state.alert = state.message = "";
    render();
    try {
      await work();
      state.message = done;
    } catch (err) {
      if (err?.status === 401) state.status = "signed-out";
      else state.alert = errorText(err);
    }
    state.busy = null;
    if (state.status === "signed-out") render();
    else await refresh();
    // Give the keyboard back to the same control, unless the person has moved on.
    const here = document.activeElement;
    if (from && (here === document.body || here?.dataset.key === "title")) root.querySelector(`[data-key="${from}"]`)?.focus();
  }

  const actions = { act, render, refresh, retry };
  const unsubscribe = api.subscribe?.(() => { if (!state.busy) refresh(); });
  const onLang = () => render();
  window.addEventListener("crm:languagechange", onLang);
  render();
  refresh();
  return { state, ...actions, destroy: () => { alive = false; unsubscribe?.(); window.removeEventListener("crm:languagechange", onLang); } };
}
