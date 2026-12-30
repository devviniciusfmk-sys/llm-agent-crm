// Run: node --experimental-strip-types --test web/tests/initials.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { initials as fromView } from "../src/conversations/view.js";
import { initials as fromFormat } from "../src/lib/format.ts";

const cases = [
  ["Ana (DEMO)", "A"],
  ["Marina Souza (demo)", "MS"],
  ["Élida Prado", "ÉP"],
  ["E\u0301lida Prado", "ÉP"], // decomposed accent
  ["ana  maria de souza", "AM"],
  ["Ana(DEMO)", "A"],
  ["Ana (cliente antiga) Souza", "AS"],
  ["Ana - Souza", "AS"],
  ["", ""],
  ["   ", ""],
  ["+55 51 99999-0001", ""],
  ["5551990000001", ""],
  ["(DEMO)", ""],
  ["(DEMO", ""],
];

for (const [label, initials] of [["lib/format.ts", fromFormat], ["conversations/view.js", fromView]]) {
  test(`initials in ${label}`, () => {
    for (const [name, expected] of cases) assert.equal(initials(name), expected, JSON.stringify(name));
  });
}
