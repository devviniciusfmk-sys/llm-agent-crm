// Small DOM helpers and the load / error / signed-out cycle shared by the D3 screens.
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

  function render() {
    if (!alive) return;
    const active = root.contains(document.activeElement) ? document.activeElement : null;
    const key = active?.dataset.key;
    const caret = active?.selectionStart;
    let body;
    if (state.status === "loading") {
      body = [head(title), h("span", { class: "cx-skeleton", role: "status", "aria-label": "Carregando" })];
    } else if (state.status === "signed-out") {
      body = [head(title), notice("Sua sessão terminou.", "warn", h("a", { class: "cx-btn", href: "/entrar" }, "Entrar"))];
    } else if (state.status === "error") {
      body = [head(title), notice(state.alert, "risk", button("Tentar de novo", { onclick: retry }))];
    } else {
      body = [
        ...draw(state, actions),
        state.alert && notice(state.alert, "risk"),
        h("p", { class: "cx-sr", role: "status" }, state.message),
      ];
    }
    root.replaceChildren(...body.filter(Boolean));
    if (key) {
      // The control may be gone after a decision: the title keeps keyboard users on the screen.
      const next = root.querySelector(`[data-key="${key}"]:not(:disabled)`) ?? root.querySelector('[data-key="title"]');
      next?.focus({ preventScroll: true });
      if (caret != null && next?.setSelectionRange && next.type === "text") next.setSelectionRange(caret, caret);
    }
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
  render();
  refresh();
  return { state, ...actions, destroy: () => { alive = false; unsubscribe?.(); } };
}
