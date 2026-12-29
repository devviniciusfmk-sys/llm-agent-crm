// Sign in and sign out. The password lives only in the field until it is sent.
import { errorText } from "./logic.js";
import { button, h, head, notice } from "./ui.js";

export function mountLogin(root, api, { go = (path) => location.assign(path) } = {}) {
  let alive = true;
  let busy = false;
  let email = "";

  function form(alert = "") {
    const password = h("input", { type: "password", name: "password", autocomplete: "current-password", required: true });
    const user = h("input", { type: "email", name: "email", autocomplete: "username", required: true, value: email, oninput: (e) => { email = e.target.value; } });
    const submit = h("button", { type: "submit", class: "cx-btn", "data-variant": "primary" }, "Entrar");
    const problem = h("div", {}, alert && notice(alert, "risk"));
    const send = async (e) => {
      e.preventDefault();
      if (busy) return;
      busy = true;
      submit.disabled = true;
      try {
        await api.login(user.value, password.value);
        if (alive) go("/");
      } catch (err) {
        if (alive) {
          problem.replaceChildren(notice(errorText(err), "risk"));
          password.value = "";
          password.focus();
        }
      }
      busy = false;
      submit.disabled = false;
    };
    root.replaceChildren(head("Entrar"),
      h("form", { class: "d3-panel d3-form d3-login", onsubmit: send },
        h("label", {}, "E-mail", user), h("label", {}, "Senha", password), problem, submit));
  }

  function signedIn(user, alert = "") {
    const role = user.role === "manager" ? "gestor" : "vendedor";
    root.replaceChildren(head("Sua conta"),
      h("section", { class: "d3-panel d3-login" },
        h("p", {}, `${user.name} · ${role}`),
        alert && notice(alert, "risk"),
        h("div", { class: "cx-actions" },
          h("a", { class: "cx-btn", "data-variant": "primary", href: "/" }, "Ir para o quadro"),
          button("Sair", { onclick: async () => {
            try { await api.logout(); if (alive) { form(); root.querySelector("[name=email]").focus(); } }
            catch (err) { if (alive) (err?.status === 401 ? form() : signedIn(user, errorText(err))); }
          } }))));
  }

  root.replaceChildren(head("Entrar"), h("span", { class: "cx-skeleton", role: "status", "aria-label": "Carregando" }));
  api.session().then(
    (s) => { if (alive) signedIn(s.user); },
    (err) => { if (alive) form(err?.status === 401 ? "" : errorText(err)); },
  );
  return { destroy: () => { alive = false; } };
}
