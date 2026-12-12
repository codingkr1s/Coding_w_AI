// Browser check of the engineering-intelligence integration: a classified job failure as the next action, and agent
// tool calls in Activity (who chose the tool, refused calls). Light and dark, 1440 / 1280 / 900 px, axe.
//
// Runs only against a mock-mode server whose workspace holds a COPY of the Library project with a recorded failure
// and tool events ("library-failed", see the session's prep script). No AI call is made.
//
//   WINGMAN_LLM=mock WINGMAN_WORKSPACE=<copy> python -m uvicorn wingman.main:app --port 8022
//   BASE=http://127.0.0.1:8022/ node scripts/engineering-check.mjs
import puppeteer from "puppeteer-core";
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const BASE = (process.env.BASE ?? "http://127.0.0.1:8022/").replace(/\/?$/, "/");
const EXE = process.env.EDGE ?? "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const OUT = process.env.OUT ?? "../.browser-checks/engineering";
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
  await page.setViewport({ width, height: 950 });
  await page.goto(`${BASE}#/p/${hash}`, { waitUntil: "domcontentloaded" });
};
const text = () => page.evaluate(() => document.body.innerText);
const waitText = (re, timeout = 20000) => page.waitForFunction((s, f) => new RegExp(s, f).test(document.body.innerText), { timeout }, re.source, re.flags);
async function axe(label) {
  for (const theme of ["light", "dark"]) {
    await page.evaluate((t) => document.documentElement.setAttribute("data-theme", t), theme);
    await sleep(150);
    await page.evaluate(AXE);
    const v = await page.evaluate(async () => {
      // eslint-disable-next-line no-undef
      const r = await axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] } });
      return r.violations.filter((x) => x.impact === "serious" || x.impact === "critical").map((x) => `${x.id}(${x.nodes.length}): ${x.nodes[0]?.target}`);
    });
    check(v.length === 0, `axe ${theme} ${label} ${v.join("; ")}`);
    await page.screenshot({ path: `${OUT}/${label.replace(/\W+/g, "-")}-${theme}.png` });
  }
  await page.evaluate(() => document.documentElement.setAttribute("data-theme", "light"));
}

// 1. The Overview leads with the classified failure and its recovery (not "Something went wrong").
for (const width of [1440, 1280, 900]) {
  await open("library-failed/overview", width);
  await waitText(/budget for this project is reached/);
  const t = await text();
  check(/Raise the limit under Activity & budget/.test(t), `overview ${width}px: the recovery is stated`);
  check(!/Something went wrong/.test(t), `overview ${width}px: no generic error text`);
  check(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), `overview ${width}px: no horizontal scroll`);
  if (width === 1440) await axe("overview failure");
}

// 2. Activity: the Tester's tool calls, who chose them, and the refused call.
await open("library-failed/activity");
await waitText(/diagnosing failures/);
await page.evaluate(() => [...document.querySelectorAll("button")].find((b) => /diagnosing failures/.test(b.innerText))?.click());
await waitText(/chosen by the agent/);
const t = await text();
check((t.match(/chosen by the agent/g) ?? []).length === 3, "activity: three tool calls marked as chosen by the agent");
check(/test_failures/.test(t) && /read_file/.test(t) && /rejected/.test(t), "activity: tool names and the refused call are shown");
check(/budget/.test(t), "activity: the operation shows that it stopped on the budget");
await axe("activity tools");

await browser.close();
console.log(failures ? `\n${failures} check(s) failed` : "\nall checks passed");
process.exit(failures ? 1 : 0);
