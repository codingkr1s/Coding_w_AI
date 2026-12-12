// Browser check of the refined P5 Tests workspace (scenarios 1, 2, 3, 4, 5, 6, 13).
//
// Runs only against a server in MOCK mode whose workspace holds COPIES of real projects:
//   sports-booking-manager  (75 passing tests, 60 acceptance criteria with markers)
//   sports-norun            (same, test report removed: generated, never run)
//   sports-stale            (same, services.py changed after the run)
//   library                 (the recorded jinja2 run: 56 of 60 not passing)
//
//   WINGMAN_LLM=mock WINGMAN_WORKSPACE=<copies> python -m uvicorn wingman.main:app --port 8021
//   BASE=http://127.0.0.1:5181/ node scripts/p5-testing-check.mjs
import puppeteer from "puppeteer-core";
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const BASE = (process.env.BASE ?? "http://127.0.0.1:5181/").replace(/\/?$/, "/");
const EXE = process.env.EDGE ?? "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const OUT = process.env.OUT ?? "../.browser-checks/p5-testing";
mkdirSync(OUT, { recursive: true });

const api = async (path, init) => {
  const r = await fetch(`${BASE}api/${path}`, init);
  if (!r.ok) throw new Error(`${path}: ${r.status} ${await r.text()}`);
  return r.json();
};
if (!(await api("health")).mock) {
  console.error("Refusing to run: the server is not in mock mode.");
  process.exit(2);
}
let failures = 0;
const check = (ok, label) => { console.log(`${ok ? "ok  " : "FAIL"} ${label}`); if (!ok) failures++; };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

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
    await sleep(200);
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
async function widths(label) {
  for (const w of [1440, 1280, 900]) {
    await page.setViewport({ width: w, height: 950 });
    await sleep(250);
    check(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `${label}: no horizontal scroll at ${w}px`);
  }
  await page.setViewport({ width: 1440, height: 950 });
}

// ------------------------------------------------------------ scenario 1: generated, never run
await open("sports-norun/tests");
await waitText(/Tests written, not run yet/);
let t = await text();
check(!/No test run yet/.test(t), "no 'No test run yet' after generation");
check(/10 test files · 7\d tests/.test(t) || /test files · \d+ tests/.test(t), "the stage line counts the generated files and tests");
check(/Next: run the tests\./.test(t), "next step: run the tests");
check(await page.$("[data-test-files]") !== null, "the Test files tab is shown by default before a run");
check(/acceptance criteria have a criterion marker/.test(t), "criterion markers are counted statically");
await clickText("button", /^Open$/);
await waitText(/Test module \(read-only view\)/);
await page.waitForFunction(() => /def test_/.test(document.querySelector("[role=dialog] pre code")?.textContent ?? ""), { timeout: 15000 }).catch(() => null);
check(await page.evaluate(() => /def test_/.test(document.querySelector("[role=dialog] pre code")?.textContent ?? "")), "a test file opens in the code viewer");
await page.screenshot({ path: `${OUT}/01-generated-not-run.png` });
await page.keyboard.press("Escape");
await sleep(200);
await clickText("button", /Regenerate tests/);
await waitText(/Regenerate the whole test suite\?/);
check(/files you added or edited by hand are not overwritten/.test(await text()), "regenerate explains its consequences before replacing tests");
await clickText("button", /^Cancel$/);
await widths("generated");

// ------------------------------------------------------------ scenario 2: all pass, results visible by default
await open("sports-booking-manager/tests");
await waitText(/All 75 tests passed/);
t = await text();
check(/All tests passed/.test(t), "stage: all tests passed");
const rows = await page.$$eval("[data-results-browser] li", (l) => l.length);
check(rows >= 60, `results are visible without opening an accordion (${rows} rows on the first page)`);
check(!/What failed, grouped by cause/.test(t), "no failure cards when everything passed");
await clickText("[data-results-browser] button", /^Passed/);
await sleep(150);
check((await page.$$eval("[data-results-browser] li", (l) => l.length)) >= 60, "outcome filter: passed");
await page.type("[data-results-browser] input", "cancel");
await sleep(200);
const searched = await page.$$eval("[data-results-browser] li", (l) => l.map((x) => x.innerText));
check(searched.length > 0 && searched.every((s) => /cancel/i.test(s)), `search narrows the list (${searched.length} rows)`);
await page.screenshot({ path: `${OUT}/02-results-browser.png` });
await axe("results");
await clickText("[role=tab]", /Criterion coverage/);
await waitText(/acceptance criteria\. A cell is/);
t = await text();
check(/passing 60/.test(t.replace(/\s+/g, " ")), "coverage legend: 60 criteria passing (measured, not a percentage)");
check(!/\d+%/.test((await page.$eval("[data-coverage-grid]", (e) => e.innerText))), "no merged percentage in the coverage grid");
await clickText("[data-coverage-grid] button", /^REQ-1$/);
await waitText(/Write a test for this criterion/);
check(/test_add_customer_prints_created_line/.test(await text()), "clicking a requirement shows its criterion evidence (the marked test)");
await page.screenshot({ path: `${OUT}/03-coverage.png` });
await axe("coverage");
await widths("coverage");

// ------------------------------------------------------------ scenario 4: a test added by hand
await clickText("button", /Write a test for this criterion/);
await waitText(/Add a test/);
check(/pytest\.fail\("Not written yet/.test(await page.$eval("textarea", (e) => e.value)), "the template fails until written (never fake evidence)");
await page.$eval("textarea", (e) => { e.value = ""; });
await page.click("textarea");
await page.keyboard.type('import pytest\n\n\n@pytest.mark.requirement("REQ-1")\n@pytest.mark.criterion("REQ-1", 1)\ndef test_manual_check():\n    assert True\n');
await clickText("button", /Check and show the diff/);
await waitText(/valid/);
t = await text();
check(/\+def test_manual_check/.test(t) && /new file/.test(t), "the exact diff is shown before anything is written");
await page.screenshot({ path: `${OUT}/04-manual-test.png` });
await clickText("button", /Apply this diff/);
await waitText(/It is not evidence until it runs/);
check(/Results out of date|Run the tests/.test(await text()), "after applying, the earlier results are marked out of date");
const inv = await api("projects/sports-booking-manager/tests/inventory");
check(inv.files.some((f) => f.origin === "developer-edit"), "the new file is recorded as added by the developer");
await page.screenshot({ path: `${OUT}/05-manual-applied.png` });

// ------------------------------------------------------------ stale evidence explained
await open("sports-stale/tests");
await waitText(/Re-run it/);
t = await text();
check(/reserve\/services\.py/.test(t) && /Results out of date/.test(t), "stale: says which file changed since the run");
await clickText("[role=tab]", /Criterion coverage/);
await waitText(/acceptance criteria\. A cell is/);
check(/out of date \d+/.test((await text()).replace(/\s+/g, " ")), "stale run: criteria are 'out of date', not 'no evidence'");

// ------------------------------------------------------------ scenario 3: many failures, honest grouping
await open("library/tests");
await waitText(/did not pass/);
t = await text();
check(/2 failure groups \(1 shared cause, 1 individual failure\)/.test(t), "failure groups are not called root causes");
check(/confirmed/.test(t) && /likely/.test(t), "certainty wording: confirmed / likely");
await page.screenshot({ path: `${OUT}/06-failure-groups.png` });
await axe("failure-groups");

// ------------------------------------------------------------ scenario 5/13: targeted AI tests through Changes
await clickText("[role=tab]", /Criterion coverage/);
await waitText(/acceptance criteria\. A cell is/);
const reqState = async (id) => {
  await clickText("[data-coverage-grid] button", new RegExp(`^${id}$`));
  await sleep(200);
  return page.$eval("[data-coverage-grid] [aria-live]", (e) => e.innerText);
};
check(/failing/.test(await reqState("REQ-21")) && /blocked: environment/.test(await reqState("REQ-1")), "REQ-21 failing (assertion), REQ-1 blocked: environment (not failing)");
check(/blocked \d+/.test((await text()).replace(/\s+/g, " ")), "criteria behind the missing dependency are 'blocked', not 'failing'");
const reqWithGap = await page.$$eval("[data-coverage-grid] tr", (trs) => {
  const tr = trs.find((r) => r.querySelector("button[aria-label*='no linked test']"));
  return tr?.querySelector("button")?.innerText ?? null;
});
if (reqWithGap) {
  await clickText("[data-coverage-grid] button", new RegExp(`^${reqWithGap}$`));
  await waitText(/Write a test for this criterion/);
  await page.click("[data-coverage-grid] input[aria-label^='Select']");
  await clickText("button", /Ask the Tester for tests \(1\)/);
  await waitText(/Ask the Tester for tests for 1 criterion\?/);
  check(/Nothing is written until you approve/.test(await text()), "the AI request says what happens and that nothing is written before approval");
  await clickText("button", /^Ask the Tester$/);
  await sleep(1500);
  check(/#\/p\/library\/changes/.test(page.url()), "the request opens the reviewed change in Changes");
} else {
  check(false, "the library copy has a criterion without a test");
}

// ------------------------------------------------------------ scenario 6: while a run is in progress
const deadline = Date.now() + 120000;
while ((await api("projects/library")).busy && Date.now() < deadline) await sleep(500);
await open("library/tests");
await waitText(/did not pass/);
await fetch(`${BASE}api/projects/library/tests/run`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ force: true }) });
try {
  await waitText(/Running the tests now/, 15000);
  t = await text();
  check(/shown as history until this run finishes/.test(t), "during a run, the previous results are labelled as history");
  check(/Failure groups of the previous run/.test(t), "previous failure groups are not presented as current");
  await page.screenshot({ path: `${OUT}/07-running.png` });
} catch {
  check(false, "the running state was visible");
}
while ((await api("projects/library")).busy && Date.now() < Date.now() + 1) { if (Date.now() > deadline + 300000) break; await sleep(1000); }

await browser.close();
console.log(failures ? `${failures} check(s) failed` : "all checks passed");
process.exit(failures ? 1 : 0);
