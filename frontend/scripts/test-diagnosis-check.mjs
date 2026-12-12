// Browser check of the test diagnosis: root-cause groups, preflight, environment repair, requirement states.
//
// Runs only against a server in mock mode whose workspace holds COPIES of the Library project (it builds a project
// test image and re-runs tests in Docker). Needs Docker; the image build downloads the declared packages once.
//
//   WINGMAN_LLM=mock WINGMAN_WORKSPACE=<copy> python -m uvicorn wingman.main:app --port 8021
//   BASE=http://127.0.0.1:8021/ node scripts/test-diagnosis-check.mjs
//
// Expected projects: "library" (the recorded run: 56 of 60 tests not passing), "library-synth" (one assertion, one
// failure without traceback, one skipped), "library-badpkg" (requirements.txt declares a package that does not exist).
import puppeteer from "puppeteer-core";
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const BASE = (process.env.BASE ?? "http://127.0.0.1:8021/").replace(/\/?$/, "/");
const EXE = process.env.EDGE ?? "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const OUT = process.env.OUT ?? "../.browser-checks/test-diagnosis";
mkdirSync(OUT, { recursive: true });

const api = async (path, init) => {
  const r = await fetch(`${BASE}api/${path}`, init);
  if (!r.ok) throw new Error(`${path}: ${r.status} ${await r.text()}`);
  return r.json();
};
const post = (path, body = {}) => api(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
if (!(await api("health")).mock) {
  console.error("Refusing to run: the server is not in mock mode.");
  process.exit(2);
}

let failures = 0;
const check = (ok, label) => {
  console.log(`${ok ? "ok  " : "FAIL"} ${label}`);
  if (!ok) failures++;
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function idle(id, timeout = 600000) {
  const start = Date.now();
  while (Date.now() - start < timeout) {
    if (!(await api(`projects/${id}`)).busy) return;
    await sleep(500);
  }
  throw new Error(`${id} still busy`);
}

const browser = await puppeteer.launch({ executablePath: EXE, headless: "new", args: ["--no-sandbox"] });
let page = await browser.newPage();
await page.setViewport({ width: 1440, height: 950 });
const text = () => page.evaluate(() => document.body.innerText);
const waitText = async (re, timeout = 20000) => {
  try {
    await page.waitForFunction((src, flags) => new RegExp(src, flags).test(document.body.innerText), { timeout }, re.source, re.flags);
  } catch (e) {
    await page.screenshot({ path: `${OUT}/zz-timeout.png` });
    console.log("timeout waiting for", re);
    throw e;
  }
};
const clickText = (selector, re) => page.evaluate((sel, src, flags) => {
  const el = [...document.querySelectorAll(sel)].find((x) => new RegExp(src, flags).test(x.innerText ?? x.textContent) && !x.disabled);
  if (!el) return false;
  el.click();
  return true;
}, selector, re.source, re.flags);
const open = async (hash) => {
  const viewport = page.viewport();
  await page.close();
  page = await browser.newPage();
  await page.setViewport(viewport);
  await page.goto(`${BASE}#/p/${hash}`, { waitUntil: "domcontentloaded" });
};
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
  }
  await page.evaluate(() => document.documentElement.setAttribute("data-theme", "light"));
}

// ------------------------------------------------------------ 50+ failures from one missing dependency (real run)
await open("library/tests");
await waitText(/did not pass/);
let t = await text();
check(/56 tests did not pass\. A single environment problem explains 55 of them/.test(t), "the lead names the shared cause, with measured counts");
check(/2 failure groups \(1 shared cause, 1 individual failure\)/.test(t), "two failure groups, one shared cause");
const stat = (label) => page.evaluate((l) => [...document.querySelectorAll("div")].find((d) => d.children.length >= 2 && d.children[0].textContent?.trim().toLowerCase() === l.toLowerCase())?.children[1]?.textContent?.trim(), label);
check((await stat("Passed")) === "4" && (await stat("Failed assertions")) === "1" && (await stat("Could not run")) === "55", "counts: 4 passed, 1 failed assertion, 55 could not run");
check(!/Diagnose 56 failure/.test(t), "no 'Diagnose 56 failures' button");
const order = await page.$$eval("[data-failure-group]", (els) => els.map((e) => e.getAttribute("data-failure-group")));
check(order[0] === "missing-module:jinja2" && order.length === 2, "the environment cause is listed before the assertion");
check(/Investigate with the Tester \(1 failing test\)/.test(t), "the AI diagnosis covers only the 1 test that ran and failed (not the 55 blocked ones)");
await page.screenshot({ path: `${OUT}/01-grouped-56.png` });
// requirement states live in the criterion coverage view since the P5 refinement
await clickText("[role=tab]", /Criterion coverage/);
await waitText(/acceptance criteria\. A cell is/);
const reqState = async (id) => {
  await clickText("[data-coverage-grid] button", new RegExp(`^${id}$`));
  await sleep(200);
  return page.$eval("[data-coverage-grid] [aria-live]", (e) => e.innerText);
};
check(/failing/.test(await reqState("REQ-21")) && /blocked: environment/.test(await reqState("REQ-1")), "REQ-21 failing (assertion), REQ-1 blocked: environment (not failing)");
await clickText("[role=tab]", /^Results/);
await page.evaluate(() => [...document.querySelectorAll("[data-failure-group='missing-module:jinja2'] button")].find((b) => /Details and evidence/.test(b.innerText))?.click());
await waitText(/Representative traceback/);
check(/No module named 'jinja2'/.test(await text()) && /52 in setup, 3 in call/.test(await text()), "evidence: traceback and phases are shown");
await page.evaluate(() => [...document.querySelectorAll("[data-failure-group='missing-module:jinja2'] button")].find((b) => /affected tests/.test(b.innerText))?.click());
await sleep(200);
check((await page.$$eval("[data-failure-group='missing-module:jinja2'] li", (l) => l.length)) >= 55, "drill-down lists the 55 affected tests");
await page.screenshot({ path: `${OUT}/02-group-details.png`, fullPage: true });
await axe("grouped results");
await page.setViewport({ width: 390, height: 844 });
await sleep(300);
check(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), "responsive: no horizontal scroll at 390px");
await page.screenshot({ path: `${OUT}/03-mobile.png` });
await page.setViewport({ width: 1440, height: 950 });

// ------------------------------------------------------------ preflight -> repair -> rerun (successful repair)
await open("library/tests");
await waitText(/Check the test environment/);
await clickText("button", /Check the test environment/);
await waitText(/Test environment: \d+ blocking problem/, 60000);
t = await text();
check(/requirements\.txt declares jinja2, but the test environment does not have it/.test(t), "preflight: jinja2 declared but not installed");
check(/python-multipart/.test(t), "preflight also finds python-multipart (the next hidden blocker)");
check(/Prepare test environment \(jinja2, python-multipart\)/.test(t), "the repair names exactly the missing packages");
await page.screenshot({ path: `${OUT}/04-preflight.png` });
await clickText("button", /Prepare test environment \(/);
await waitText(/Prepare the test environment\?/);
t = await text();
check(/install jinja2/.test(t) && /no project file changes|No project file changes/i.test(t) && /without network/.test(t), "the approval dialog lists the packages and the isolation");
await page.screenshot({ path: `${OUT}/05-repair-gate.png` });
await page.evaluate(() => [...document.querySelectorAll("[role=dialog] button")].find((b) => /Build the environment/.test(b.innerText))?.click());
await idle("library");
let pf = (await api("projects/library/tests")).preflight;
check(pf.ok && pf.environment === "project", `after the build the preflight passes in the project environment (${pf.image})`);
await post("projects/library/tests/run");
await idle("library");
const after = (await api("projects/library/tests")).analysis;
check(!after.groups.some((g) => g.key === "missing-module:jinja2"), "after the repair no test fails on jinja2");
console.log(`     after repair: ${after.headline}  ${JSON.stringify(after.summary)}`);
const appDefect = after.groups.find((g) => g.category === "application");
check(!!appDefect && appDefect.test_ids.length >= 50 && appDefect.action === "diagnose_code",
  `the next real cause surfaces as one application defect (${appDefect?.title}, ${appDefect?.test_ids.length} tests)`);
await open("library/tests");
await waitText(/distinct causes/i);
await page.screenshot({ path: `${OUT}/06-after-repair.png`, fullPage: true });
check(!/Test environment: \d+ blocking/.test(await text()), "the preflight warning is gone after the repair");

// ------------------------------------------------------------ failed repair
await open("library-badpkg/tests");
await waitText(/Check the test environment/);
await clickText("button", /Check the test environment/);
await waitText(/wingman-nonexistent-package-xyz/, 60000);
await clickText("button", /Prepare test environment \(/);
await waitText(/Prepare the test environment\?/);
await page.evaluate(() => [...document.querySelectorAll("[role=dialog] button")].find((b) => /Build the environment/.test(b.innerText))?.click());
await idle("library-badpkg");
const chat = await api("projects/library-badpkg/chat");
const last = chat.at(-1);
check(last.kind === "error" && /could not be built; nothing changed/.test(last.text), "a failed build is reported, nothing changed");
pf = (await api("projects/library-badpkg/tests")).preflight;
check(!pf.ok, "after a failed build the preflight still blocks (no false success)");
await open("library-badpkg/tests");
await waitText(/Test environment: \d+ blocking/);
await page.screenshot({ path: `${OUT}/07-failed-repair.png` });

// ------------------------------------------------------------ single assertion, missing traceback, skipped
await open("library-synth/tests");
await waitText(/did not pass/);
t = await text();
check(/2 of 60 tests did not pass/.test(t), "partial run: 2 of 60 did not pass");
check(/Failed without a traceback/.test(t) && /cannot be determined from evidence/.test(t), "a failure without traceback is 'unclear', not guessed");
check((await stat("Skipped")) === "1", "skipped tests are counted separately");
check(/Test assertions/i.test(t) && /Expectation not met/.test(t), "the single assertion is its own finding");
await page.screenshot({ path: `${OUT}/08-single-assertion.png`, fullPage: true });

// ------------------------------------------------------------ all tests passing (fresh mock project)
const project = await post("projects", { name: "Green check", description: "A simple to-do app for myself." });
const id = project.id;
await idle(id);
await post(`projects/${id}/answers`, { answers: [] });
await idle(id);
await post(`projects/${id}/approve`, { phase: "requirements" });
await idle(id);
await post(`projects/${id}/approve`, { phase: "design", override_reason: "UI check on mock data" });
await idle(id);
await post(`projects/${id}/code/generate`, { overwrite: false });
await idle(id);
await post(`projects/${id}/approve`, { phase: "code", override_reason: "UI check on mock data" });
await idle(id);
await post(`projects/${id}/tests/generate`, { overwrite: false });
await idle(id);
await post(`projects/${id}/tests/run`);
await idle(id);
await open(`${id}/tests`);
await waitText(/tests passed|did not pass|not run/);
t = await text();
check(/All \d+ tests passed/.test(t), "all green: said plainly");
check(!/Distinct causes\s*[1-9]/.test(t), "no causes listed for a green run");
await page.screenshot({ path: `${OUT}/09-all-green.png` });

await browser.close();
console.log(failures ? `\n${failures} check(s) failed` : "\nall checks passed");
process.exit(failures ? 1 : 0);
