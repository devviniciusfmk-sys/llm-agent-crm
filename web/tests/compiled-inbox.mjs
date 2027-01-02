// Serve the prepared demo locally, then run node tests/compiled-inbox.mjs http://localhost:8000/crm/
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)("playwright-core");
const url = new URL("conversations/", process.argv[2]);

async function checkComposer(page, width, height, { scroll = false } = {}) {
  await page.setViewportSize({ width, height });
  const composer = page.locator(".inbox-composer");
  const takeOver = composer.getByRole("button", { name: "Take over conversation" });
  if (await takeOver.isVisible()) await takeOver.click();
  await composer.getByRole("textbox", { name: "Your reply" }).waitFor();
  if (scroll) await composer.evaluate(node => node.scrollIntoView({ block: "end" }));

  const layout = await composer.evaluate((node, mobile) => {
    const nav = document.querySelector(".cx-nav").getBoundingClientRect();
    const limit = mobile ? nav.top : window.innerHeight;
    const uncovered = control => {
      if (!control) return false;
      const { left, right, top, bottom, height } = control.getBoundingClientRect();
      const points = [
        [left + 5, top + 5], [right - 5, top + 5],
        [left + 5, bottom - 5], [right - 5, bottom - 5],
        [(left + right) / 2, (top + bottom) / 2],
      ];
      return height >= 44 && left >= 0 && right <= window.innerWidth && top >= 0 && bottom <= limit
        && points.every(([x, y]) => control.contains(document.elementFromPoint(x, y)));
    };
    return {
      field: uncovered(node.querySelector("textarea")),
      send: uncovered(node.querySelector('button[type="submit"]')),
      composer: node.getBoundingClientRect().bottom <= limit,
      menu: !mobile || Math.round(nav.bottom) === window.innerHeight,
    };
  }, width <= 760);
  assert.deepEqual(layout, { field: true, send: true, composer: true, menu: true }, `${width}x${height} reply layout`);
  console.log(`${width}x${height}: reply field and send button are fully reachable`);
}

async function checkDecisions(browser) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  await page.goto(new URL("agent/", process.argv[2]).href);
  const queue = page.locator(".workspace-queue-list .workspace-pick");
  const empty = page.getByText("Nothing to approve right now.", { exact: true });
  await queue.nth(2).waitFor();
  const names = await queue.locator("strong").allTextContents();
  assert.equal(names.length, 3);
  // Explicit selection used to leave the previous proposal id behind after a decision.
  await queue.nth(1).click();
  for (const [index, action, remaining] of [[1, "Approve", 2], [2, "Reject", 1], [0, "Reject", 0]]) {
    const detail = page.getByRole("article", { name: "Proposal for " + names[index], exact: true });
    await detail.waitFor();
    assert.equal(await queue.and(page.locator('[aria-current="true"]')).locator("strong").innerText(), names[index]);
    assert.equal(await empty.count(), 0);
    await detail.getByRole("button", { name: action, exact: true }).click();
    await detail.waitFor({ state: "detached" });
    assert.equal(await queue.count(), remaining);
  }
  await empty.waitFor();
  console.log("Agent: next pending proposal opens after approval and rejection, then the empty state");
  await page.close();
}

const browser = await chromium.launch();
try {
  for (const width of [1440, 768, 360]) {
    const page = await browser.newPage({ viewport: { width, height: 900 } });
    await page.goto(url.href);
    assert.ok(await page.locator('script[src*="assets/"]').count(), "Expected a compiled build");
    const panels = page.locator(".inbox-thread");
    await page.locator('.inbox-row[aria-current="true"]').filter({ hasText: "Maya Brooks" }).waitFor();
    if (width === 1440) {
      const log = panels.getByRole("log", { name: "Messages" });
      const opening = log.locator(".inbox-bubble").first();
      await opening.waitFor();
      await page.evaluate(() => document.fonts.ready.then(() => null));
      assert.match(await opening.innerText(), /Hi! I checked my last few bills\. We spend about \$600 a month on electricity\./);
      assert.equal(await opening.locator("time").getAttribute("datetime"), "2027-01-12T15:54:00.000Z");
      assert.match(await log.innerText(), /72 monthly payments/);
      const fits = await log.evaluate((node) => {
        const { top, bottom } = node.getBoundingClientRect();
        const opening = node.querySelector(".inbox-bubble").getBoundingClientRect();
        const latest = node.querySelector(".inbox-bubble:last-child").getBoundingClientRect();
        return opening.top >= top && latest.bottom <= Math.min(bottom, window.innerHeight);
      });
      assert.equal(fits, true, "Maya’s opening and latest messages fit at 1440x900");
    }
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
    if (width === 1440) {
      await checkComposer(page, 1440, 900);
      await checkComposer(page, 1280, 740);
    } else if (width === 360) {
      await checkComposer(page, 360, 740);
      await checkComposer(page, 360, 420, { scroll: true });
      await page.getByRole("textbox", { name: "Your reply" }).fill("Thanks, Maya!");
      await checkComposer(page, 360, 420);
      await checkComposer(page, 390, 480);
    }
    await page.close();
  }
  await checkDecisions(browser);
} finally {
  await browser.close();
}
