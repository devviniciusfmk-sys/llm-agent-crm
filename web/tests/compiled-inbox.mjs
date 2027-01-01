// Serve the prepared demo, then:
// node tests/compiled-inbox.mjs http://127.0.0.1:8000/crm/
// Uses the Chromium headless shell already on this machine. No extra package.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { setTimeout as delay } from "node:timers/promises";

const chrome = process.env.CHROME_HEADLESS
  ?? "/var/lib/openbot/.cache/ms-playwright/chromium_headless_shell-1260/chrome-headless-shell-linux64/chrome-headless-shell";
const base = process.argv[2];
if (!base) {
  console.error("Usage: node tests/compiled-inbox.mjs http://127.0.0.1:8000/crm/");
  process.exit(2);
}
const pageUrl = new URL("conversations/", base).href;

function connect(ws) {
  let seq = 0;
  const pending = new Map();
  const listeners = [];
  ws.addEventListener("message", (event) => {
    const message = JSON.parse(event.data);
    if (message.id && pending.has(message.id)) {
      const { resolve, reject } = pending.get(message.id);
      pending.delete(message.id);
      if (message.error) reject(new Error(message.error.message));
      else resolve(message.result);
    } else listeners.forEach((listen) => listen(message));
  });
  return {
    call(method, params = {}) {
      const id = ++seq;
      return new Promise((resolve, reject) => {
        pending.set(id, { resolve, reject });
        ws.send(JSON.stringify({ id, method, params }));
      });
    },
    until(method, ms = 15000) {
      return new Promise((resolve, reject) => {
        const timer = setTimeout(() => {
          stop();
          reject(new Error(`Timed out waiting for ${method}`));
        }, ms);
        const listen = (message) => {
          if (message.method !== method) return;
          stop();
          resolve(message.params);
        };
        const stop = () => {
          clearTimeout(timer);
          const index = listeners.indexOf(listen);
          if (index >= 0) listeners.splice(index, 1);
        };
        listeners.push(listen);
      });
    },
  };
}

async function json(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${response.status} ${url}`);
  return response.json();
}

async function browserEndpoint(port) {
  const started = Date.now();
  while (Date.now() - started < 10000) {
    try {
      return await json(`http://127.0.0.1:${port}/json/version`);
    } catch {
      await delay(100);
    }
  }
  throw new Error("Chromium did not open a debugging port");
}

async function evaluate(page, expression) {
  const result = await page.call("Runtime.evaluate", {
    expression, awaitPromise: true, returnByValue: true,
  });
  if (result.exceptionDetails) {
    throw new Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text || "Page script failed");
  }
  return result.result.value;
}

const dir = await mkdtemp(join(tmpdir(), "crm-inbox-"));
const port = 9400 + Math.floor(Math.random() * 400);
const child = spawn(chrome, [
  "--headless",
  "--disable-gpu",
  "--no-sandbox",
  "--disable-dev-shm-usage",
  "--no-first-run",
  `--remote-debugging-port=${port}`,
  `--user-data-dir=${dir}`,
  "about:blank",
], { stdio: "ignore" });

try {
  await browserEndpoint(port);
  const browserWs = new WebSocket((await json(`http://127.0.0.1:${port}/json/version`)).webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    browserWs.addEventListener("open", resolve);
    browserWs.addEventListener("error", () => reject(new Error("Could not connect to Chromium")));
  });
  const browser = connect(browserWs);
  const opened = await browser.call("Target.createTarget", { url: "about:blank" });
  const targets = await json(`http://127.0.0.1:${port}/json/list`);
  const target = targets.find((item) => item.id === opened.targetId) ?? targets.find((item) => item.type === "page");
  const pageWs = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    pageWs.addEventListener("open", resolve);
    pageWs.addEventListener("error", () => reject(new Error("Could not attach to the page")));
  });
  const page = connect(pageWs);
  await page.call("Page.enable");
  await page.call("Runtime.enable");

  for (const width of [1440, 768, 360]) {
    await page.call("Emulation.setDeviceMetricsOverride", {
      width, height: 900, deviceScaleFactor: 1, mobile: width < 800,
    });
    const loaded = page.until("Page.loadEventFired");
    await page.call("Page.navigate", { url: `${pageUrl}?shot=${width}` });
    await loaded;
    const compiled = await evaluate(page, `document.querySelectorAll('script[src*="assets/"]').length`);
    assert.ok(compiled > 0, "Expected a compiled build");
    await evaluate(page, `new Promise((resolve, reject) => {
      const start = Date.now();
      const tick = () => {
        const current = document.querySelector('.inbox-row[aria-current="true"]');
        if (current && current.textContent.includes("Maya Brooks")) resolve(true);
        else if (Date.now() - start > 8000) reject(new Error("Maya Brooks did not open"));
        else setTimeout(tick, 50);
      };
      tick();
    })`);
    for (const name of ["Noah Walker", "Adrian Hayes", "Maya Brooks"]) {
      const seen = await evaluate(page, `new Promise((resolve, reject) => {
        const name = ${JSON.stringify(name)};
        const width = ${width};
        const start = Date.now();
        let leftThread = false;
        const tick = () => {
          const back = document.querySelector(".inbox-back");
          const backVisible = back && back.getClientRects().length > 0;
          if (backVisible && !leftThread) { leftThread = true; back.click(); setTimeout(tick, 40); return; }
          if (backVisible) {
            if (Date.now() - start > 8000) reject(new Error(width + "px list did not return"));
            else setTimeout(tick, 40);
            return;
          }
          const row = [...document.querySelectorAll(".inbox-row")].find((el) => el.textContent.includes(name));
          if (!row) {
            if (Date.now() - start > 8000) reject(new Error("Missing row " + name));
            else setTimeout(tick, 40);
            return;
          }
          if (row.getAttribute("aria-current") !== "true") row.click();
          const threads = [...document.querySelectorAll(".inbox-thread")];
          const who = threads[0]?.querySelector(".inbox-who strong")?.textContent ?? "";
          const bubble = threads[0]?.querySelector(".inbox-bubble");
          if (threads.length === 1 && who === name && bubble) resolve({ count: threads.length, who });
          else if (Date.now() - start > 8000) reject(new Error(width + "px stuck on " + name + " (" + threads.length + ", " + who + ")"));
          else setTimeout(tick, 40);
        };
        tick();
      })`);
      assert.equal(seen.count, 1, `${width}px, ${name}`);
      assert.equal(seen.who, name);
    }
    console.log(`${width}px: one thread after each of three switches`);
  }
  browserWs.close();
  pageWs.close();
} finally {
  child.kill();
  await delay(200);
  if (child.exitCode == null) child.kill("SIGKILL");
  await rm(dir, { recursive: true, force: true });
}
