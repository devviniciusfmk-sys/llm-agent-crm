import { text } from "../lib/i18n.js";
import { button, h, notice } from "./ui.js";

function errorMessage(err) {
  const labels = {
    bad_credentials: ["E-mail ou senha incorretos.", "Incorrect email or password."],
    too_many_attempts: ["Muitas tentativas. Tente novamente mais tarde.", "Too many attempts. Try again later."],
    invalid_request: ["Confira os campos.", "Check the fields and try again."],
    bad_csrf: ["A sessão mudou. Tente de novo.", "Your session changed. Try again."],
  };
  return text(...(labels[err?.code] ?? ["Não foi possível continuar. Tente de novo.", "Unable to continue. Try again."]));
}

export function mountLogin(root, api, { go = (path) => location.assign(path), homePath = "/painel" } = {}) {
  let alive = true;
  let translate = () => {};
  const renderLanguage = () => translate();
  window.addEventListener("crm:languagechange", renderLanguage);

  function form(initialError) {
    let busy = false;
    let error = initialError;
    const title = h("h1");
    const emailLabel = h("span");
    const passwordLabel = h("span");
    const email = h("input", { type: "email", name: "email", autocomplete: "username", required: true, "data-key": "email" });
    const password = h("input", { type: "password", name: "password", autocomplete: "current-password", required: true, "data-key": "password" });
    const submit = h("button", { type: "submit", class: "cx-btn", "data-variant": "primary", "data-key": "enter" });
    const problem = h("div", { class: "cx-login-error" });
    translate = () => {
      title.textContent = text("Entre no seu espaço", "Sign in to your workspace");
      emailLabel.textContent = text("E-mail", "Email");
      passwordLabel.textContent = text("Senha", "Password");
      submit.textContent = busy ? text("Entrando…", "Signing in…") : text("Entrar", "Sign in");
      problem.replaceChildren(...(error ? [notice(errorMessage(error), "risk")] : []));
    };
    async function send(event) {
      event.preventDefault();
      if (busy) return;
      busy = true;
      submit.disabled = true;
      error = null;
      translate();
      try {
        await api.login(email.value, password.value);
        if (alive) go(homePath);
      } catch (err) {
        if (alive) { error = err; password.focus(); }
      } finally {
        password.value = "";
        busy = false;
        if (alive) { submit.disabled = false; translate(); }
      }
    }
    translate();
    root.replaceChildren(title, h("form", { class: "cx-login-form", onsubmit: send },
      h("label", {}, emailLabel, email), h("label", {}, passwordLabel, password), problem, submit));
  }

  function signedIn(user) {
    let error;
    let busy = false;
    const title = h("h1");
    const role = h("span");
    const link = h("a", { href: homePath, class: "cx-btn", "data-variant": "primary" });
    const problem = h("div", { class: "cx-login-error" });
    const leave = button("", { "data-key": "leave", onclick: async () => {
      if (busy) return;
      busy = true;
      leave.disabled = true;
      try {
        await api.logout();
      } catch (err) {
        if (err?.status !== 401) {
          if (alive) { error = err; translate(); }
          return;
        }
      } finally {
        busy = false;
        leave.disabled = false;
      }
      if (alive) { form(); root.querySelector("[name=email]").focus(); }
    } });
    translate = () => {
      title.textContent = text("Sua conta", "Your account");
      role.textContent = user.role === "manager" ? text("Gestor", "Manager") : text("Vendedor", "Seller");
      link.textContent = text("Ir para o início", "Go to home");
      leave.textContent = text("Sair", "Sign out");
      problem.replaceChildren(...(error ? [notice(errorMessage(error), "risk")] : []));
    };
    translate();
    root.replaceChildren(title, h("div", { class: "cx-login-user" }, h("strong", {}, user.name), role),
      problem, h("div", { class: "cx-actions" }, link, leave));
  }

  const loading = h("span", { class: "cx-skeleton", role: "status" });
  translate = () => loading.setAttribute("aria-label", text("Carregando", "Loading"));
  translate();
  root.replaceChildren(loading);
  api.session().then(
    (session) => { if (alive) session?.user ? signedIn(session.user) : form(); },
    (err) => { if (alive) form(err?.status === 401 ? undefined : err); },
  );
  return { destroy() { alive = false; window.removeEventListener("crm:languagechange", renderLanguage); } };
}
