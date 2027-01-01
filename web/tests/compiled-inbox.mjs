// Serve the prepared demo locally, then run node tests/compiled-inbox.mjs http://localhost:8000/crm/
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)("playwright-core");
const url = new URL("conversations/", process.argv[2]);
const browser = await chromium.launch();
try {
  for (const width of [1440, 768, 360]) {
    const page = await browser.newPage({ viewport: { width, height: 900 } });
    await page.goto(url.href);
    assert.ok(await page.locator('script[src*="assets/"]').count(), "Expected a compiled build");
    const panels = page.locator(".inbox-thread");
    await page.locator('.inbox-row[aria-current="true"]').filter({ hasText: "Maya Brooks" }).waitFor();
    for (const name of ["Noah Walker", "Adrian Hayes", "Maya Brooks"]) {
      const back = page.locator(".inbox-back");
      if (await back.isVisible()) await back.click();
      await page.locator(".inbox-row").filter({ hasText: name }).click();
      await page.getByRole("region", { name: "Conversation with " + name, exact: true })
        .locator(".inbox-bubble").first().waitFor();
      assert.equal(await panels.count(), 1, width + "px, " + name);
      assert.equal(await panels.locator(".inbox-who strong").innerText(), name);
    }
    console.log(width + "px: one thread after each of three switches");
    await page.close();
  }
} finally {
  await browser.close();
}
