// Browser check of the grouped design review: blocking state, grouped root causes, override dialog, safe repair.
//
// Needs a server in mock mode whose workspace holds a COPY of a project with a broken design (the check applies a
// repair, which writes a new design version). It never runs against a real-model server.
//
//   WINGMAN_LLM=mock WINGMAN_WORKSPACE=<copy> python -m uvicorn wingman.main:app --port 8020
//   BASE=http://127.0.0.1:8020/ PROJECT=librarymanager node scripts/design-review-check.mjs
import puppeteer from "puppeteer-core";
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");

const BASE = (process.env.BASE ?? "http://127.0.0.1:8020/").replace(/\/?$/, "/");
const ID = process.env.PROJECT ?? "librarymanager";
const EXE = process.env.EDGE ?? "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const OUT = process.env.OUT ?? "../.browser-checks/design-review";
mkdirSync(OUT, { recursive: true });

const health = await (await fetch(`${BASE}api/health`)).json();
if (!health.mock) {
  console.error("Refusing to run: the server is not in mock mode.");
  process.exit(2);
}

let failures = 0;
const check = (ok, label) => {
  console.log(`${ok ? "ok  " : "FAIL"} ${label}`);
  if (!ok) failures++;
};

const browser = await puppeteer.launch({ executablePath: EXE, headless: "new", args: ["--no-sandbox"] });
const page = await browser.newPage();
await page.setViewport({ width: 1440, height: 1000 });
const text = () => page.evaluate(() => document.body.innerText);
const buttons = () => page.$$eval("button", (bs) => bs.map((b) => ({ t: b.innerText.trim(), primary: b.className.includes("--accent") })));
const waitText = (re, timeout = 15000) => page.waitForFunction((src) => new RegExp(src).test(document.body.innerText), { timeout }, re.source);

await page.goto(`${BASE}#/p/${ID}/overview`, { waitUntil: "domcontentloaded" });
await waitText(/Resolve design issues|Review design/);
check(/blocking issues? from \d+ root cause/.test(await text()) && /Resolve design issues/.test(await text()), "Overview: the next step is resolving the design issues");

await page.goto("about:blank");
await page.goto(`${BASE}#/p/${ID}/design`, { waitUntil: "domcontentloaded" });
await waitText(/Resolve design issues|Approve design/);
let b = await buttons();
check(b.some((x) => x.primary && x.t.includes("Resolve design issues")), "primary action is 'Resolve design issues'");
check(!b.some((x) => x.primary && /^Approve design/.test(x.t)), "'Approve design' is not a primary action while blocked");
check(b.some((x) => !x.primary && x.t.includes("Approve with override")), "override is offered as a secondary action");
check(/Approval is blocked/.test(await text()), "the blocked state is explained");
await page.screenshot({ path: `${OUT}/01-blocked-header.png` });

await page.evaluate(() => [...document.querySelectorAll("button")].find((x) => x.innerText.includes("Resolve design issues")).click());
await waitText(/Undefined actor/);
const groups = await page.$$eval("[data-group]", (els) => els.map((e) => e.getAttribute("data-group")));
const actorCards = groups.filter((g) => g.startsWith("undefined-actor:"));
check(actorCards.length === 1, `one card per undefined actor (${actorCards.length})`);
const t = await text();
check(/\d+ findings? grouped into \d+ problems?/.test(t), "the grouping is stated");
check(/Safe repair · no AI call/.test(t), "a safe repair is offered");
check(!/names the actor '.+', which is not defined/.test(t.split("Show full finding")[0]), "raw repeated messages are not shown up front");
await page.screenshot({ path: `${OUT}/02-grouped-review.png`, fullPage: true });

// Accessibility of the grouped review (both themes), before anything is expanded or applied.
for (const theme of ["light", "dark"]) {
  await page.evaluate((th) => document.documentElement.setAttribute("data-theme", th), theme);
  await new Promise((r) => setTimeout(r, 400));
  await page.evaluate(AXE);
  const violations = await page.evaluate(async () => {
    // @ts-ignore injected above
    const r = await axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] } });
    return r.violations.filter((v) => v.impact === "serious" || v.impact === "critical").map((v) => `${v.id}(${v.nodes.length}): ${v.nodes[0]?.target?.join(" ")}`);
  });
  check(violations.length === 0, `axe ${theme}: no serious violations ${violations.join("; ")}`);
}
await page.evaluate(() => document.documentElement.setAttribute("data-theme", "light"));

// Expand affected elements of the actor group.
await page.evaluate(() => document.querySelector("[data-group^='undefined-actor'] details summary").click());
check(await page.$eval("[data-group^='undefined-actor'] details", (d) => d.open), "affected elements expand");

// Override dialog: needs a reason and names root causes with counts.
await page.evaluate(() => [...document.querySelectorAll("button")].find((x) => x.innerText.includes("Approve with override")).click());
await waitText(/Override and approve/);
const dialog = await page.$eval("[role=dialog], [role=alertdialog]", (d) => d.innerText);
check(/blocking issues?/.test(dialog) && /root cause/.test(dialog), "override dialog shows root causes");
check(/contract for the code/.test(dialog), "override dialog explains the risk");
const disabled = await page.evaluate(() => [...document.querySelectorAll("button")].find((x) => x.innerText.includes("Override and approve")).disabled);
check(disabled, "override needs a reason");
await page.screenshot({ path: `${OUT}/03-override-dialog.png` });
await page.keyboard.press("Escape");

// Apply the safe repair and see the result.
await page.evaluate(() => [...document.querySelectorAll("button")].find((x) => x.innerText.includes("Apply safe repair")).click());
await waitText(/Last fix: Applied/, 20000);
await waitText(/Approve design/);
b = await buttons();
check(b.some((x) => x.primary && /Approve design/.test(x.t)), "after the repair, normal approval is the primary action");
check(!/Undefined actor/.test(await text()), "the actor group is gone");
await page.screenshot({ path: `${OUT}/04-after-repair.png`, fullPage: true });

await browser.close();
console.log(failures ? `${failures} check(s) failed` : "all checks passed");
process.exit(failures ? 1 : 0);
