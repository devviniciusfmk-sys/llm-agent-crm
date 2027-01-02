import assert from "node:assert/strict";
import { chromium } from "playwright-core";

const base = new URL(process.argv[2]);
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  page.setDefaultTimeout(10000);
  page.on("pageerror", error => console.error(error));

  for (const file of ["focus.html", "mount.html", "screens.html", "shell.html"]) {
    console.log("Running " + file);
    const response = await page.goto(new URL(file, base).href);
    assert.ok(response?.ok(), file + " returned HTTP " + response?.status());
    await page.waitForFunction(() => /^(OK|FAILED) /.test(document.querySelector("#out")?.textContent));
    const output = await page.locator("#out").innerText();
    console.log(output);
    assert.match(output, /^OK [1-9]\d*\b/);
  }
} finally {
  await browser.close();
}
