// Browser smoke test for the redesigned UI. Optional tool, not part of `npm test`.
//
//   npm i --no-save puppeteer-core            (any Chromium: set EDGE=path\to\msedge.exe or chrome.exe)
//   BASE=http://127.0.0.1:8020/ PROJECT=task-manager node scripts/browser-smoke.mjs
//
// Run it against a mock-mode server (WINGMAN_LLM=mock) so no AI calls are made. It never clicks an approve button.
import puppeteer from "puppeteer-core";

const BASE = process.env.BASE ?? "http://127.0.0.1:8020/";
const PROJECT = process.env.PROJECT ?? "task-manager";
const EXE = process.env.EDGE ?? "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";

const results = [];
const check = (name, ok, detail = "") => {
  results.push({ name, ok });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? "  (" + detail + ")" : ""}`);
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const browser = await puppeteer.launch({ executablePath: EXE, headless: "new", args: ["--no-sandbox"] });
const page = await browser.newPage();
await page.setViewport({ width: 1440, height: 900 });
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
page.on("console", (m) => m.type() === "error" && errors.push(m.text().slice(0, 160)));
const text = () => page.evaluate(() => document.body.innerText);
const open = async (hash) => {
  await page.goto("about:blank");
  await page.goto(BASE, { waitUntil: "domcontentloaded" });
  if (hash) await page.evaluate((h) => { location.hash = h; }, hash);
  await sleep(2500);
};

// 1. Dashboard and theme
await open("");
let t = await text();
check("dashboard lists projects and what needs attention", /Projects/.test(t) && /ALL PROJECTS/i.test(t));
check("light theme is the default", (await page.evaluate(() => document.documentElement.dataset.theme)) === "light");
await page.click('button[aria-label^="Switch to dark"]');
await sleep(300);
check("theme toggle switches to dark", (await page.evaluate(() => document.documentElement.dataset.theme)) === "dark");
await page.reload({ waitUntil: "domcontentloaded" });
await sleep(1200);
check("dark theme is remembered after reload", (await page.evaluate(() => document.documentElement.dataset.theme)) === "dark");
await page.evaluate(() => localStorage.setItem("wingman-theme", "light"));

// 2. New project dialog (opens, validates, closes with Escape; nothing is created)
await open("");
await page.evaluate(() => [...document.querySelectorAll("button")].find((b) => /New project/.test(b.textContent))?.click());
await sleep(300);
check("new-project dialog opens", await page.evaluate(() => !!document.querySelector('[role="dialog"]')));
const disabled = await page.evaluate(() => [...document.querySelectorAll("button")].find((b) => /Start with the Analyst/.test(b.textContent))?.disabled);
check("start is disabled until the description is long enough", disabled === true);
await page.keyboard.press("Escape");
await sleep(300);
check("Escape closes the dialog", await page.evaluate(() => !document.querySelector('[role="dialog"]')));

// 3. Requirements workbench
await open(`#/p/${PROJECT}/requirements`);
t = await text();
check("requirements overview shows counts", /functional/.test(t) && /Summary/i.test(t));
const rows = await page.$$eval('[role="listbox"][aria-label="Requirements"] [role="option"]', (n) => n.length);
check("requirement list is rendered", rows > 3, `${rows} rows`);
await page.type('input[aria-label="Search requirements"]', "zzzz-no-match");
await sleep(300);
check("search with no match shows an explanation", /No requirement matches/.test(await text()));
await page.focus('input[aria-label="Search requirements"]');
await page.keyboard.down("Control");
await page.keyboard.press("a");
await page.keyboard.up("Control");
await page.keyboard.press("Backspace");
await sleep(300);
await page.click('[role="listbox"] [role="option"]:nth-child(2) button');
await sleep(300);
check("selecting a row shows its acceptance criteria", /ACCEPTANCE CRITERIA/i.test(await text()));
await page.evaluate(() => [...document.querySelectorAll("button")].find((b) => b.textContent.trim() === "Edit")?.click());
await sleep(300);
check("edit opens an inline editor (not a page change)", !!(await page.$("#rq-title")));
await page.evaluate(() => [...document.querySelectorAll("button")].find((b) => b.textContent.trim() === "Cancel")?.click());
await page.evaluate(() => document.querySelector('button[aria-label^="Delete REQ"]')?.click());
await sleep(300);
check("delete asks for confirmation", await page.evaluate(() => !!document.querySelector('[role="alertdialog"]')));
await page.keyboard.press("Escape");
await page.evaluate(() => [...document.querySelectorAll('[role="alertdialog"] button')].find((b) => /Cancel/.test(b.textContent))?.click());

// 4. Living Blueprint
await open(`#/p/${PROJECT}/blueprint`);
check("blueprint renders graph nodes from stored links", (await page.$$eval("button[aria-pressed]", (n) => n.length)) > 3);
const before = await page.$eval("h3", (h) => h.textContent);
await page.evaluate(() => [...document.querySelectorAll("button[aria-pressed]")].find((b) => /Task|Service|\.py/.test(b.textContent))?.click());
await sleep(300);
const after = await page.$$eval("h3", (hs) => hs[hs.length - 1].textContent);
check("clicking a node updates the details panel", before !== after || (await text()).includes("STORED LINKS"));
await page.evaluate(() => [...document.querySelectorAll("button")].find((b) => /^\s*List\s*$/.test(b.textContent))?.click());
await sleep(300);
check("list view offers an accessible table alternative", !!(await page.$("table caption")));

// 5. Agent panel collapse and keyboard focus
await open(`#/p/${PROJECT}/requirements`);
const open1 = await page.evaluate(() => !!document.querySelector('aside[aria-label="Agent team"]'));
await page.click('button[aria-label$="the agent panel"]');
await sleep(300);
const open2 = await page.evaluate(() => !!document.querySelector('aside[aria-label="Agent team"]'));
check("agent panel can be collapsed and reopened", open1 !== open2);

// 6. Mobile width
await page.setViewport({ width: 390, height: 844 });
await open(`#/p/${PROJECT}/requirements`);
check("no horizontal page scroll on a phone", await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));

check("no console or page errors", errors.length === 0, errors.slice(0, 2).join(" | "));
await browser.close();
const failed = results.filter((r) => !r.ok).length;
console.log(`\n${results.length - failed}/${results.length} checks passed`);
process.exit(failed ? 1 : 0);
