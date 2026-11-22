// Accessibility check of every view with axe-core (WCAG 2.0/2.1/2.2 A and AA rules), in light and dark mode, plus a
// few keyboard checks axe cannot make (skip link, focus after navigation, dialog focus trap, Escape). Mock server only.
//
//   npm i --no-save puppeteer-core axe-core
//   BASE=http://127.0.0.1:8023/ PROJECT=<existing project id> node scripts/ux-a11y.mjs
//
// Exit code 1 if any serious or critical axe violation or a keyboard check fails.
import fs from "node:fs";
import { createRequire } from "node:module";
import puppeteer from "puppeteer-core";

const require = createRequire(import.meta.url);
const AXE = fs.readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");
const BASE = (process.env.BASE ?? "http://127.0.0.1:8023/").replace(/\/?$/, "/");
const EXE = process.env.EDGE ?? "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const api = async (p) => (await fetch(`${BASE}api/${p}`)).json();

if (!(await api("health")).mock) {
  console.error("Refusing to run: the server is not in mock mode.");
  process.exit(2);
}
const id = process.env.PROJECT ?? (await api("projects")).at(-1)?.id;
if (!id) {
  console.error("No project to check; create one first (e.g. with scripts/ux-shots.mjs).");
  process.exit(2);
}

const browser = await puppeteer.launch({ executablePath: EXE, headless: "new", args: ["--no-sandbox"] });
const page = await browser.newPage();
await page.setViewport({ width: 1440, height: 900 });
const views = ["overview", "requirements", "design", "review", "code", "tests", "deploy", "maintenance", "changes", "blueprint", "verify", "evidence", "activity"];
const report = [];
let bad = 0;

for (const theme of ["light", "dark"]) {
  await page.goto(BASE, { waitUntil: "domcontentloaded" });
  await page.evaluate((t) => localStorage.setItem("wingman-theme", t), theme);
  for (const view of views) {
    await page.goto(`${BASE}#/p/${id}/${view}`, { waitUntil: "domcontentloaded" });
    await page.waitForSelector("main h1", { timeout: 20000 }).catch(() => {});
    await page.evaluate((t) => document.documentElement.setAttribute("data-theme", t), theme);
    await sleep(1200);
    await page.evaluate(AXE);
    const result = await page.evaluate(async () => {
      // @ts-ignore axe is injected above
      const r = await axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] } });
      return r.violations.map((v) => ({ id: v.id, impact: v.impact, nodes: v.nodes.length, sample: v.nodes[0]?.target?.join(" "),
        details: v.nodes.slice(0, 6).map((n) => { const d = n.any[0]?.data; return `${n.target.join(" ")} ${d?.fgColor ?? ""}/${d?.bgColor ?? ""} ${d?.contrastRatio ?? ""} "${(n.html ?? "").slice(0, 90)}"`; }) }));
    });
    const serious = result.filter((v) => v.impact === "serious" || v.impact === "critical");
    bad += serious.length;
    report.push({ theme, view, violations: result });
    console.log(`${theme.padEnd(5)} ${view.padEnd(12)} ${serious.length ? "FAIL" : "ok  "} ${result.map((v) => `${v.id}(${v.impact},${v.nodes})`).join(" ")}`);
  }
}

// Keyboard checks
const checks = [];
// a fresh page: a hash-only navigation in the old one counts as a view change and focuses the heading
await page.close();
const kbd = await browser.newPage();
await kbd.setViewport({ width: 1440, height: 900 });
const page2 = kbd;
await page2.goto(`${BASE}#/p/${id}/overview`, { waitUntil: "domcontentloaded" });
await page2.waitForSelector("main h1");
await sleep(500);
await page2.keyboard.press("Tab");
checks.push(["skip link is the first stop", await page2.evaluate(() => document.activeElement?.classList.contains("skip-link") ?? false)]);
await page2.keyboard.press("Enter");
await sleep(200);
checks.push(["skip link moves focus into main", await page2.evaluate(() => !!document.activeElement?.closest("main") || document.activeElement?.tagName === "MAIN")]);
await page2.click('nav a[href$="/code"], nav button[aria-label^="P4"]').catch(() => {});
await sleep(800);
checks.push(["focus lands on the new page heading", await page2.evaluate(() => document.activeElement?.tagName === "H1")]);
const opened = await page2.evaluate(() => {
  const b = [...document.querySelectorAll("button")].find((x) => /^Review \d+ issue/.test(x.textContent.trim()));
  b?.click();
  return !!b;
});
if (opened) {
  await sleep(500);
  checks.push(["drawer takes focus", await page2.evaluate(() => !!document.activeElement?.closest("[data-focus-trap]"))]);
  for (let i = 0; i < 25; i++) await page2.keyboard.press("Tab");
  checks.push(["focus stays inside the drawer", await page2.evaluate(() => !!document.activeElement?.closest("[data-focus-trap]"))]);
  await page2.keyboard.press("Escape");
  await sleep(300);
  checks.push(["Escape closes and focus returns", await page2.evaluate(() => !document.querySelector("[data-focus-trap]") && document.activeElement !== document.body)]);
}
for (const [name, ok] of checks) {
  console.log(`${ok ? "ok  " : "FAIL"} keyboard: ${name}`);
  if (!ok) bad++;
}
if (process.env.OUT) fs.writeFileSync(process.env.OUT, JSON.stringify({ report, checks }, null, 2));
await browser.close();
process.exit(bad ? 1 : 0);
