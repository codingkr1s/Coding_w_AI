// Browser check of Run & Preview in P6 (real Docker, no AI call), against a MOCK-mode server whose workspace holds:
//   sports-booking-manager  (a copy of the real project: Python CLI with SQLite)
//   greeter                 (web fixture: ASGI page, static script and CSS, JSON form)
//   broken-greeter          (web fixture that fails at startup)
//
//   WINGMAN_LLM=mock WINGMAN_WORKSPACE=<copies> python -m uvicorn wingman.main:app --port 8026
//   BASE=http://127.0.0.1:8026/ node scripts/run-preview-check.mjs
import puppeteer from "puppeteer-core";
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const BASE = (process.env.BASE ?? "http://127.0.0.1:8026/").replace(/\/?$/, "/");
const EXE = process.env.EDGE ?? "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const OUT = process.env.OUT ?? "../docs/ux/run-preview";
mkdirSync(OUT, { recursive: true });
if (!(await (await fetch(`${BASE}api/health`)).json()).mock) {
  console.error("Refusing to run: the server is not in mock mode.");
  process.exit(2);
}

let failures = 0;
const check = (ok, label) => {
  console.log(`${ok ? "ok  " : "FAIL"} ${label}`);
  if (!ok) failures++;
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const browser = await puppeteer.launch({ executablePath: EXE, headless: "new", args: ["--no-sandbox"] });
let page;
const open = async (hash, width = 1440) => {
  if (page) await page.close();
  page = await browser.newPage();
  await page.setViewport({ width, height: 1000 });
  await page.goto(`${BASE}#/p/${hash}`, { waitUntil: "domcontentloaded" });
};
const text = () => page.evaluate(() => document.body.innerText);
const waitText = (re, timeout = 30000) => page.waitForFunction((s, f) => new RegExp(s, f).test(document.body.innerText), { timeout }, re.source, re.flags);
const click = (re, sel = "button") =>
  page.evaluate((s, f, q) => {
    const b = [...document.querySelectorAll(q)].find((x) => new RegExp(s, f).test(x.innerText) && !x.disabled);
    b?.click();
    return !!b;
  }, re.source, re.flags, sel);
const state = () => page.evaluate(() => document.querySelector("[data-testid=runtime-state]")?.textContent ?? "");
async function axe(label) {
  for (const theme of ["light", "dark"]) {
    await page.evaluate((t) => document.documentElement.setAttribute("data-theme", t), theme);
    await sleep(200);
    await page.evaluate(AXE);
    const v = await page.evaluate(async () => {
      // eslint-disable-next-line no-undef
      const r = await axe.run(document, { exclude: [["iframe"]], runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] } });
      return r.violations.filter((x) => x.impact === "serious" || x.impact === "critical").map((x) => `${x.id}(${x.nodes.length}): ${x.nodes[0]?.target}`);
    });
    check(v.length === 0, `axe ${theme} ${label} ${v.join("; ")}`);
    await page.screenshot({ path: `${OUT}/${label.replace(/\W+/g, "-")}-${theme}.png`, fullPage: true });
  }
  await page.evaluate(() => document.documentElement.setAttribute("data-theme", "light"));
}
async function command(line) {
  await page.click("#cli-input", { clickCount: 3 });
  await page.keyboard.press("Backspace");
  await page.type("#cli-input", line);
  const before = await page.evaluate(() => document.querySelectorAll("[role=log] .group").length);
  await page.keyboard.press("Enter");
  await page.waitForFunction((n) => document.querySelectorAll("[role=log] .group").length > n, { timeout: 90000 }, before);
  return page.evaluate(() => [...document.querySelectorAll("[role=log] .group")].pop().innerText);
}
const day = (offsetHours) => {
  const d = new Date(Date.now() + offsetHours * 3600 * 1000);
  const pad = (n) => String(n).padStart(2, "0");
  return { date: `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`, hour: `${pad(d.getHours())}:00` };
};

// ---- E2E A: the Sports Booking Manager CLI ----------------------------------------------------------------------
for (const width of [1440, 1280, 900]) {
  await open("sports-booking-manager/deploy", width);
  await waitText(/Launch application|Launch again|Ready for commands/);
  check(/Launch application|Launch again|Ready for commands/.test(await text()), `${width}px: Run & Preview with a launch action`);
  check(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), `${width}px: no horizontal scroll`);
}
await open("sports-booking-manager/deploy");
await waitText(/Launch application/);
await axe("cli before launch");
check(await click(/Launch application/), "click Launch application");
await page.waitForFunction(() => /Ready for commands|Failed/.test(document.querySelector("[data-testid=runtime-state]")?.textContent ?? ""), { timeout: 300000 });
check((await state()) === "Ready for commands", "CLI is ready (real container started, --help answered)");
let t = await text();
check(/court list/.test(t) && /booking create/.test(t), "suggestions come from the program's help");
let out = await command("court list");
check(/No courts found/.test(out) && /exit 0/.test(out), "court list → No courts found, exit 0");
await click(/^court add …$/);
await sleep(200);
check((await page.$eval("#cli-input", (i) => i.value)) === "court add ", "a template suggestion inserts the command");
check(/usage: .*--slot-minutes MINUTES/.test(await text()), "the usage line from the help is shown");
out = await command('court add --name "Court 1" --sport tennis --slot-minutes 60');
check(/Court created: id=1, name=Court 1/.test(out), "register a court");
out = await command('customer add --name "Ana Lopez" --phone +41791234567');
check(/Customer created/.test(out), "register a customer");
const later = day(72);
out = await command(`booking create --phone +41791234567 --court "Court 1" --date ${later.date} --time 10:00`);
check(/Booking created: id=1/.test(out), "create a future booking");
const soon = day(20);
out = await command(`booking create --phone +41791234567 --court "Court 1" --date ${soon.date} --time ${soon.hour}`);
check(/Booking created: id=2/.test(out), "create a booking 20 hours ahead");
out = await command("booking list");
check(/Court 1/.test(out) && (out.match(/active/g) ?? []).length >= 2, "list bookings: both persisted across commands");
out = await command("booking cancel --id 2");
check(/less than 24 hours/.test(out) && /exit 1/.test(out), "the 24-hour rule rejects the cancellation (exit 1)");
out = await command("booking fly");
check(/exit 2/.test(out), "an invalid command shows exit 2");
check((await state()) === "Ready for commands", "the application is still running after failing commands");
await page.focus("#cli-input");
await page.keyboard.press("ArrowUp");
check((await page.$eval("#cli-input", (i) => i.value)) === "booking fly", "ArrowUp recalls the previous command");
await axe("cli commands");

// refresh: the same session, no duplicate
await open("sports-booking-manager/deploy", 1280);
await waitText(/Ready for commands/);
check(/booking cancel --id 2/.test(await text()), "after a browser refresh the session and its output are still there");
check(await click(/^\s*Stop\s*$/), "stop");
await waitText(/Launch again/);
check((await state()) === "Stopped", "stopped");
check(await click(/Reset preview data/), "open reset");
await waitText(/Reset the preview data\?/);
check(/Source code, requirements, design, tests/.test(await text()), "reset explains what stays");
await axe("cli reset dialog");
await click(/^Reset preview data$/, "[role=alertdialog] button, [role=dialog] button");
await waitText(/The preview data was reset/);
check(await click(/Launch again/), "launch again");
await page.waitForFunction(() => /Ready for commands/.test(document.querySelector("[data-testid=runtime-state]")?.textContent ?? ""), { timeout: 120000 });
out = await command("court list");
check(/No courts found/.test(out), "after reset the preview database is empty");
await click(/^\s*Stop\s*$/);
await waitText(/Launch again/);

// ---- E2E B: a real web application -----------------------------------------------------------------------------
await open("greeter/deploy");
await waitText(/Launch application/);
check(/Web app/.test(await text()), "web fixture shown as Web app");
await click(/Launch application/);
await page.waitForFunction(() => /^Running$|Failed/.test(document.querySelector("[data-testid=runtime-state]")?.textContent ?? ""), { timeout: 300000 });
check((await state()) === "Running", "web app running (real HTTP readiness)");
const frameEl = await page.waitForSelector("iframe");
const src = await frameEl.evaluate((f) => f.src);
check(/^http:\/\/127\.0\.0\.1:\d+\/$/.test(src), `embedded from its own origin (${src})`);
check((await frameEl.evaluate((f) => f.getAttribute("sandbox"))).includes("allow-scripts"), "iframe is sandboxed");
let frame = await frameEl.contentFrame();
await frame.waitForFunction(() => document.body?.dataset.ready === "yes", { timeout: 20000 });
check(true, "page rendered and its static script ran");
check(await frame.evaluate(() => getComputedStyle(document.querySelector("h1")).color === "rgb(67, 56, 202)"), "static CSS loaded");
await frame.type("#name", "Ana");
await frame.click("button[type=submit]");
await frame.waitForFunction(() => /Hello, Ana!/.test(document.getElementById("out").textContent), { timeout: 10000 });
check(true, "form submitted to the real server, answer shown");
const crossOrigin = await frame.evaluate(() => { try { return !!window.parent.document.body; } catch { return false; } });
check(!crossOrigin, "the previewed page cannot read Wingman's page (different origin)");
const forged = await frame.evaluate(async (base) => {
  try {
    const r = await fetch(`${base}api/projects/greeter/runtime/launch`, { method: "POST", headers: { "content-type": "text/plain" }, body: "{}" });
    return r.status;
  } catch { return "blocked"; }
}, BASE);
check(forged === 403 || forged === "blocked", `the previewed page cannot call Wingman's API (${forged})`);
await click(/^\s*Refresh\s*$/);
frame = await (await page.waitForSelector("iframe")).contentFrame();
await frame.waitForFunction(() => document.body?.dataset.ready === "yes", { timeout: 20000 });
await frame.type("#name", "Ben");
await frame.click("button[type=submit]");
await frame.waitForFunction(() => /Hello, Ben! \(#2\)/.test(document.getElementById("out").textContent), { timeout: 10000 });
check(true, "after refresh the same server keeps its state (#2)");
check(await click(/^\s*Logs\s*$/), "open logs");
await waitText(/POST \/api\/greet/);
check(true, "runtime logs show the real requests");
await axe("web running");
check(await click(/^\s*Stop\s*$/), "stop the web app");
await waitText(/Launch again/);
const after = await fetch(src).then(() => "reachable").catch(() => "unreachable");
check(after === "unreachable", "the preview URL is gone after stop");

// ---- E2E C: startup failure ------------------------------------------------------------------------------------
await open("broken-greeter/deploy");
await waitText(/Launch application/);
await click(/Launch application/);
await page.waitForFunction(() => /Failed|Running/.test(document.querySelector("[data-testid=runtime-state]")?.textContent ?? ""), { timeout: 300000 });
t = await text();
check((await state()) === "Failed to run", "startup failure is reported, not success");
check(/GREETER_SECRET/.test(t) && /failed at startup/.test(t), "the real error output is shown");
check(/Run deployment checks/.test(t), "a recovery path is offered");
await axe("web failed");

await browser.close();
console.log(failures ? `\n${failures} check(s) failed` : "\nall checks passed");
process.exit(failures ? 1 : 0);
