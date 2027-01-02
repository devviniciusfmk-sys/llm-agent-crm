// Run: node --experimental-strip-types --test web/tests/initials.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { initials as fromView } from "../src/conversations/view.js";
import { initials as fromFormat } from "../src/lib/format.ts";

const cases = [
  ["Avery (DEMO)", "A"],
  ["Morgan Smith (demo)", "MS"],
  ["\u00c9milie Palmer", "\u00c9P"],
  ["E\u0301milie Palmer", "\u00c9P"], // decomposed accent
  ["avery  mae de smith", "AM"],
  ["Avery(DEMO)", "A"],
  ["Avery (former customer) Smith", "AS"],
  ["Avery - Smith", "AS"],
  ["", ""],
  ["   ", ""],
  ["+1 608 555-0101", ""],
  ["16085550101", ""],
  ["(DEMO)", ""],
  ["(DEMO", ""],
];

for (const [label, initials] of [["lib/format.ts", fromFormat], ["conversations/view.js", fromView]]) {
  test(`initials in ${label}`, () => {
    for (const [name, expected] of cases) assert.equal(initials(name), expected, JSON.stringify(name));
  });
}
