import { crmHref, navigate } from "../nav.js";
import { button, h, notice } from "./ui.js";

function errorMessage(err) {
  const labels = {
    bad_credentials: "Incorrect email or password.",
    too_many_attempts: "Too many attempts. Try again later.",
    invalid_request: "Check the fields and try again.",
    bad_csrf: "Your session changed. Try again.",
  };
  return labels[err?.code] ?? "Unable to continue. Try again.";
}

export function mountLogin(root, api, { go = (path) => navigate(path), homePath = "/painel" } = {}) {
  let alive = true;

  function form(initialError) {
    let busy = false;
    let error = initialError;
    const title = h("h1", {}, "Sign in to your workspace");
    const emailLabel = h("span", {}, "Email");
    const passwordLabel = h("span", {}, "Password");
    const email = h("input", { type: "email", name: "email", autocomplete: "username", required: true, "data-key": "email" });
    const password = h("input", { type: "password", name: "password", autocomplete: "current-password", required: true, "data-key": "password" });
    const submit = h("button", { type: "submit", class: "cx-btn", "data-variant": "primary", "data-key": "enter" });
    const problem = h("div", { class: "cx-login-error" });
    function updateForm() {
      submit.textContent = busy ? "Signing in…" : "Sign in";
      problem.replaceChildren(...(error ? [notice(errorMessage(error), "risk")] : []));
    }
    async function send(event) {
      event.preventDefault();
      if (busy) return;
      busy = true;
      submit.disabled = true;
      error = null;
      updateForm();
      try {
        await api.login(email.value, password.value);
        if (alive) go(homePath);
      } catch (err) {
        if (alive) { error = err; password.focus(); }
      } finally {
        password.value = "";
        busy = false;
        if (alive) { submit.disabled = false; updateForm(); }
      }
    }
    updateForm();
    root.replaceChildren(title, h("form", { class: "cx-login-form", onsubmit: send },
      h("label", {}, emailLabel, email), h("label", {}, passwordLabel, password), problem, submit));
  }

  function signedIn(user) {
    let busy = false;
    const title = h("h1", {}, "Your account");
    const role = h("span", {}, user.role === "manager" ? "Manager" : "Seller");
    const link = h("a", { href: crmHref(homePath), class: "cx-btn", "data-variant": "primary" }, "Go to home");
    const problem = h("div", { class: "cx-login-error" });
    const leave = button("Sign out", { "data-key": "leave", onclick: async () => {
      if (busy) return;
      busy = true;
      leave.disabled = true;
      try {
        await api.logout();
      } catch (err) {
        if (err?.status !== 401) {
          if (alive) problem.replaceChildren(notice(errorMessage(err), "risk"));
          return;
        }
      } finally {
        busy = false;
        leave.disabled = false;
      }
      if (alive) { form(); root.querySelector("[name=email]").focus(); }
    } });
    root.replaceChildren(title, h("div", { class: "cx-login-user" }, h("strong", {}, user.name), role),
      problem, h("div", { class: "cx-actions" }, link, leave));
  }

  const loading = h("span", { class: "cx-skeleton", role: "status", "aria-label": "Loading" });
  root.replaceChildren(loading);
  api.session().then(
    (session) => { if (alive) session?.user ? signedIn(session.user) : form(); },
    (err) => { if (alive) form(err?.status === 401 ? undefined : err); },
  );
  return { destroy() { alive = false; } };
}
