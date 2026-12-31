// Sign in and sign out. The password lives only in the field until it is sent.
import { text } from "../lib/i18n.js";
import { errorText } from "./logic.js";
import { button, h, head, notice } from "./ui.js";

export function mountLogin(root, api, { go = (path) => location.assign(path) } = {}) {
  let alive = true;
  let busy = false;
  let email = "";
  let passwordDraft = "";
  let mode = "loading";
  let alert = "";
  let signedUser = null;

  function form(message = "") {
    mode = "form";
    alert = message;
    const password = h("input", {
      type: "password", name: "password", autocomplete: "current-password", required: true,
      "data-key": "password", value: passwordDraft, oninput: (e) => { passwordDraft = e.target.value; },
    });
    const user = h("input", {
      type: "email", name: "email", autocomplete: "username", required: true, value: email,
      "data-key": "email", oninput: (e) => { email = e.target.value; },
    });
    const submit = h("button", { type: "submit", class: "cx-btn", "data-variant": "primary", "data-key": "enter" }, text("Entrar", "Sign in"));
    const problem = h("div", {}, message && notice(message, "risk"));
    const send = async (e) => {
      e.preventDefault();
      if (busy) return;
      busy = true;
      submit.disabled = true;
      try {
        await api.login(user.value, password.value);
        passwordDraft = "";
        if (alive) go("/");
      } catch (err) {
        if (alive) {
          alert = errorText(err);
          passwordDraft = "";
          form(alert);
          root.querySelector("[name=password]")?.focus();
        }
      }
      busy = false;
      if (alive && mode === "form") {
        const again = root.querySelector("[data-key=enter]");
        if (again) again.disabled = false;
      }
    };
    root.replaceChildren(head(text("Entrar", "Sign in")),
      h("form", { class: "d3-panel d3-form d3-login", onsubmit: send },
        h("label", {}, text("E-mail", "Email"), user), h("label", {}, text("Senha", "Password"), password), problem, submit));
  }

  function signedIn(user, message = "") {
    mode = "in";
    signedUser = user;
    alert = message;
    const role = user.role === "manager" ? text("gestor", "manager") : text("vendedor", "seller");
    root.replaceChildren(head(text("Sua conta", "Your account")),
      h("section", { class: "d3-panel d3-login" },
        h("p", {}, `${user.name} · ${role}`),
        message && notice(message, "risk"),
        h("div", { class: "cx-actions" },
          h("a", { class: "cx-btn", "data-variant": "primary", href: "/" }, text("Ir para o quadro", "Go to the board")),
          button(text("Sair", "Sign out"), { "data-key": "leave", onclick: async () => {
            try { await api.logout(); if (alive) { email = ""; passwordDraft = ""; form(); root.querySelector("[name=email]").focus(); } }
            catch (err) { if (alive) (err?.status === 401 ? form() : signedIn(user, errorText(err))); }
          } }))));
  }

  function redraw() {
    if (!alive || mode === "loading") return;
    if (mode === "in" && signedUser) signedIn(signedUser, alert);
    else form(alert);
  }

  const onLang = () => redraw();
  window.addEventListener("crm:languagechange", onLang);
  root.replaceChildren(head(text("Entrar", "Sign in")), h("span", { class: "cx-skeleton", role: "status", "aria-label": text("Carregando", "Loading") }));
  api.session().then(
    (s) => { if (alive) signedIn(s.user); },
    (err) => { if (alive) form(err?.status === 401 ? "" : errorText(err)); },
  );
  return { destroy: () => { alive = false; window.removeEventListener("crm:languagechange", onLang); } };
}
