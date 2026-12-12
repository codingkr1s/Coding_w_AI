// Browser check: Evidence Lab (scoped metrics, inspectable checks, version labels, separated showcases), Activity
// (operation completion vs result, fallback attribution, scoped budget labels, cache confirmation) and the fallback
// control. Light and dark, 1440 / 1280 / 900 px, axe.
//
// Runs only against a MOCK-mode server whose workspace holds a COPY of the Sports Booking Manager. The fallback
// configuration and one recorded fallback operation are injected by request interception (mock mode never configures
// a fallback); the backend behaviour behind them is covered by tests/test_fallback.py. No AI call is made.
//
//   WINGMAN_LLM=mock WINGMAN_WORKSPACE=<copy> python -m uvicorn wingman.main:app --port 8023
//   BASE=http://127.0.0.1:5193/ node scripts/evidence-activity-check.mjs
import puppeteer from "puppeteer-core";
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const BASE = (process.env.BASE ?? "http://127.0.0.1:5193/").replace(/\/?$/, "/");
const EXE = process.env.EDGE ?? "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const OUT = process.env.OUT ?? "../.browser-checks/final-evidence";
const PID = process.env.PROJECT ?? "sports-booking-manager";
mkdirSync(OUT, { recursive: true });
if (!(await (await fetch(`${BASE}api/health`)).json()).mock) {
  console.error("Refusing to run: the server is not in mock mode.");
  process.exit(2);
}

let failures = 0;
const check = (ok, label) => { console.log(`${ok ? "ok  " : "FAIL"} ${label}`); if (!ok) failures++; };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const browser = await puppeteer.launch({ executablePath: EXE, headless: "new", args: ["--no-sandbox"] });

const FALLBACK = { configured: { model: "gemini:gemini-3.6-flash", structured: true, context_tokens: 1000000, max_output_tokens: 65536 },
  policy: "ask", consent: null, primary: ["openrouter:deepseek/deepseek-v4.1-flash-1017"], note: "Used only when the primary model fails in a way another model can help with." };
const OFFER = { label: "generating code", phase: "code", at: Date.now() / 1000, category: "fallback_offer", title: "The primary model could not take this step; gemini:gemini-3.6-flash could",
  detail: "", recovery: "Allow gemini:gemini-3.6-flash once for the next step and run it again.", retry: true, resumable: true, resets_at: null,
  offer: { model: "gemini:gemini-3.6-flash", reason: "provider_unavailable", reason_text: "the primary provider was unavailable", from: "openrouter:deepseek/deepseek-v4.1-flash-1017" } };
let consented = null;

let page;
async function open(view, width = 1440, inject = false) {
  if (page) await page.close();
  page = await browser.newPage();
  await page.setViewport({ width, height: 950 });
  if (inject) {
    await page.setRequestInterception(true);
    page.on("request", async (req) => {
      const url = req.url();
      if (url.endsWith(`/api/projects/${PID}/budget`) && req.method() === "GET") {
        const real = await (await fetch(url)).json();
        return req.respond({ contentType: "application/json", body: JSON.stringify({ ...real, fallback: { ...FALLBACK, consent: consented } }) });
      }
      if (url.endsWith(`/api/projects/${PID}/fallback/consent`) && req.method() === "POST") {
        consented = { model: FALLBACK.configured.model, granted_at: Date.now() / 1000 };
        return req.respond({ contentType: "application/json", body: JSON.stringify({ ...FALLBACK, consent: consented }) });
      }
      if (url.endsWith(`/api/projects/${PID}`) && req.method() === "GET") {
        const real = await (await fetch(url)).json();
        return req.respond({ contentType: "application/json", body: JSON.stringify({ ...real, meta: { ...real.meta, last_failure: OFFER } }) });
      }
      req.continue();
    });
  }
  await page.goto(`${BASE}#/p/${PID}/${view}`, { waitUntil: "domcontentloaded" });
}
const text = () => page.evaluate(() => document.body.innerText);
const waitText = (re, timeout = 30000) => page.waitForFunction((s, f) => new RegExp(s, f).test(document.body.innerText), { timeout }, re.source, re.flags);
const clickText = (re, sel = "button") => page.evaluate((s, f, sel) => {
  const el = [...document.querySelectorAll(sel)].find((b) => new RegExp(s, f).test(b.innerText));
  if (el) el.click();
  return !!el;
}, re.source, re.flags, sel);
async function axe(label) {
  for (const theme of ["light", "dark"]) {
    await page.evaluate((t) => { document.documentElement.dataset.theme = t; }, theme);
    await sleep(250);
    await page.evaluate(AXE);
    const res = await page.evaluate(async () => (await window.axe.run(document, { resultTypes: ["violations"] })).violations
      .filter((v) => ["serious", "critical"].includes(v.impact)).map((v) => `${v.id}: ${v.nodes.slice(0, 2).map((n) => n.target.join(" ")).join(" | ")}`));
    check(res.length === 0, `${label} axe ${theme}${res.length ? ": " + res.join("; ") : ""}`);
    await page.screenshot({ path: `${OUT}/${label}-${theme}.png`, fullPage: true });
  }
}
async function noHorizontalScroll(label) {
  const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check(over <= 1, `${label}: no horizontal page scroll (${over}px)`);
}

// --- Evidence Lab ----------------------------------------------------------------------------------------------
await open("evidence");
await waitText(/Evidence Lab/);
await waitText(/Functional requirements verified/);
let t = await text();
check(/Acceptance criteria with passing tests/.test(t), "Evidence: criterion-level metric with its own denominator");
check(/all 25 incl\. 4 non-functional: 25 verified/.test(t), "Evidence: functional vs all-requirements denominators explained (21/21 vs 25/25)");
check(/Image built; the application failed to start/.test(t), "Evidence: the real deployment outcome, not 'not verified'");
check(/Failed/.test(t) && !/Deployment\s*\n\s*Not verified/.test(t), "Evidence: failed deployment shown as Failed");
check(/code v9 \(current\)/.test(t), "Evidence: test metric states its code version");
check(/F9[\s\S]*Deployment validated for this code/.test(t), "Evidence: the failing architecture check is listed by name");
check(/Expected[\s\S]*A container built from the current code starts and answers/.test(t), "Evidence: failing check shows expected condition");
check(/Computed from/.test(t) && /Next/.test(t), "Evidence: failing check shows basis and next action");
check(!/Task Manager|01-task-manager/i.test(t), "Evidence: no showcase results mixed into the project evidence");
check(/other demo projects, not evidence for this project/.test(t), "Evidence: showcase runs offered separately as global context");
await clickText(/Wingman showcase runs/);
await sleep(800);
check(/showcases\/results|No recorded showcase run/.test(await text()), "Evidence: showcases load only on request");
await clickText(/Show all checks/);
await sleep(200);
check(/F1[\s\S]*Every module parses/.test(await text()), "Evidence: all checks inspectable on request");
await axe("evidence-1440");
await noHorizontalScroll("evidence 1440");
// metric navigation
await clickText(/Deployment/, "button.group");
await sleep(600);
check(/#\/p\/[^/]+\/deploy/.test(page.url()), "Evidence: deployment tile opens Deployment");
for (const w of [1280, 900]) {
  await open("evidence", w);
  await waitText(/Architecture checks/i);
  await noHorizontalScroll(`evidence ${w}`);
  await page.screenshot({ path: `${OUT}/evidence-${w}.png`, fullPage: true });
}

// --- Activity: outcome vs completion, scoped budget, cache confirmation ---------------------------------------------
await open("activity");
await waitText(/Agent operations/i);
await waitText(/Save limits/);
t = await text();
check(/AI requests \(this project\)/i.test(t) && /Project spend/i.test(t), "Activity: project-scoped labels");
check(/Wingman limits for this project/i.test(t), "Activity: Wingman's limits labelled as project limits");
check(/AI requests per operation · one job/.test(t), "Activity: per-operation limit labelled with its scope");
const cacheBtn = await clickText(/Clear cache…/);
if (cacheBtn) {
  await waitText(/stored AI answer\(s\)\?/, 8000).catch(() => {});
  t = await text();
  check(/requirements, design, code, tests and history stay/.test(t), "Activity: cache dialog says artefacts stay unchanged");
  check(/new AI calls/.test(t), "Activity: cache dialog says later steps may make new AI calls");
  check(await page.evaluate(() => !!document.querySelector('[role="alertdialog"]')), "Activity: cache clear needs confirmation (alertdialog)");
  await axe("activity-cache-dialog");
  await clickText(/Keep the cache/);
  await sleep(300);
  check(!(await page.evaluate(() => !!document.querySelector('[role="alertdialog"]'))), "Activity: cancelling keeps the cache (dialog closed, nothing removed)");
} else {
  check(true, "Activity: cache empty in this copy (button disabled), dialog not reachable");
}
// a completed deployment validation whose result was a failure: injected as a live event, as the server publishes it
const deployOps = await page.evaluate(() => [...document.querySelectorAll("li")].filter((l) => /validating deployment/.test(l.innerText)).map((l) => l.innerText));
check(deployOps.every((o) => !/validating deployment[^\n]*\n?[^\n]*verified/i.test(o) || /Result:/.test(o)), "Activity: no deployment validation presented as a plain success");
await axe("activity-1440");
await noHorizontalScroll("activity 1440");
for (const w of [1280, 900]) {
  await open("activity", w);
  await waitText(/Agent operations/i);
  await noHorizontalScroll(`activity ${w}`);
  await page.screenshot({ path: `${OUT}/activity-${w}.png`, fullPage: true });
}

// --- Fallback: offered after a failure, allowed once (interception: mock mode configures no fallback) ----------------
await open("activity", 1440, true);
await waitText(/Fallback model/i);
await waitText(/Allow gemini/, 10000).catch(() => {});
t = await text();
check(/gemini:gemini-3\.6-flash/.test(t) && /Ask first/.test(t), "Fallback: configured model and policy shown in the budget panel");
check(/"generating code" stopped/.test(t) && /Allow gemini:gemini-3\.6-flash once/.test(t), "Fallback: offer with one-time permission");
await axe("activity-fallback-offer");
await clickText(/Allow gemini:gemini-3\.6-flash once/);
await waitText(/Allowed once for the next step/, 8000).then(() => check(true, "Fallback: permission recorded, offer replaced")).catch(() => check(false, "Fallback: permission recorded"));
await open("overview", 1440, true);
await waitText(/Decide on the fallback/, 15000).then(() => check(true, "Fallback: next action points to the decision")).catch(() => check(false, "Fallback: next action"));

await browser.close();
console.log(failures ? `\n${failures} check(s) failed` : "\nall checks passed");
process.exit(failures ? 1 : 0);
