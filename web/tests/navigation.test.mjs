import test from "node:test";
import assert from "node:assert/strict";
import { appUrl, normalizeLocation } from "../src/nav.js";

test("legacy bookmarks and links keep the CRM base, query and fragment", (t) => {
  const saved = { location: globalThis.location, history: globalThis.history };
  t.after(() => Object.assign(globalThis, saved));
  for (const base of ["", "/crm"]) {
    for (const [from, to] of [
      ["/painel", "/home"], ["/conversas", "/conversations"], ["/aprovacoes", "/agent"],
      ["/ficha", "/deal"], ["/entrar", "/sign-in"],
    ]) {
      const suffix = "?id=10&tab=tasks#note";
      globalThis.location = new URL("https://example.test" + base + from + "/" + suffix);
      let replaced;
      globalThis.history = { replaceState: (_, __, path) => { replaced = path; } };
      normalizeLocation();
      assert.equal(replaced, base + to + suffix);
      assert.equal(appUrl(from + suffix), replaced);
    }
    assert.equal(appUrl("/deal"), base + "/pipeline");
    assert.equal(appUrl("/ficha"), base + "/pipeline");
    assert.equal(appUrl("/"), base + "/");
    assert.equal(appUrl("/projects/"), null);
  }
});
