// Browser check of docs/TESTING_RELIABILITY_AND_REVIEW.md on an isolated MOCK-mode server (no AI cost):
//   P5   a collection error reads "Test collection failed" with the source module to open; a repair is validated on an
//        isolated copy before it can be applied; a non-improvement needs a recorded override; history and restore
//   P2-3 a stale AI review says so and "Re-run AI review" reviews the current version, also after approval
//   Assistant: a P5 question gets the collection-failure evidence
// Light and dark axe, 1440 and 900 px.
//
//   WINGMAN_LLM=mock WINGMAN_WORKSPACE=<scratch> python -m uvicorn wingman.main:app --port 8021   (UI built into dist)
//   BASE=http://127.0.0.1:8021/ node scripts/reliability-check.mjs
import puppeteer from "puppeteer-core";
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const BASE = (process.env.BASE ?? "http://127.0.0.1:8021/").replace(/\/?$/, "/");
const EXE = process.env.EDGE ?? "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const OUT = process.env.OUT ?? "../docs/ux/reliability";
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
const origin = BASE.replace(/\/$/, "");
const call = async (path, method = "GET", body) => {
  const r = await fetch(`${BASE}api${path}`, { method, headers: { "Content-Type": "application/json", Origin: origin }, body: body ? JSON.stringify(body) : undefined });
  return { status: r.status, body: await r.json().catch(() => null) };
};
const api = async (...a) => (await call(...a)).body;
const idle = async (pid) => {
  for (let i = 0; i < 900; i++) {
    if (!(await api(`/projects/${pid}`)).busy) return;
    await sleep(400);
  }
};
const putFile = async (pid, path, content) => { await call(`/projects/${pid}/code/file?path=${encodeURIComponent(path)}`, "PUT", { content }); await idle(pid); };
// New or changed TEST files go through Wingman's own test-authoring path ("Add a test"), with the file's base hash.
const putTest = async (pid, path, content) => {
  const current = await call(`/projects/${pid}/tests/file?path=${encodeURIComponent(path)}`);
  const r = await call(`/projects/${pid}/tests/draft/apply`, "POST", { path, content, base_sha: current.status === 200 ? current.body.sha : "" });
  if (r.status >= 300) throw new Error(`saving ${path}: ${r.status} ${JSON.stringify(r.body)}`);
  await idle(pid);
};
const getFile = async (pid, path) => (await api(`/projects/${pid}/code/file?path=${encodeURIComponent(path)}`)).content;

async function project(name, upTo) {
  const pid = (await api("/projects", "POST", { name, description: "A command-line task manager: add, list, complete and delete tasks, stored on disk." })).id;
  await idle(pid);
  await api(`/projects/${pid}/answers`, "POST", { answers: [] }); await idle(pid);
  await api(`/projects/${pid}/approve`, "POST", { phase: "requirements" }); await idle(pid);
  if (upTo === "design") return pid;
  await api(`/projects/${pid}/approve`, "POST", { phase: "design", override_reason: "check fixture" }); await idle(pid);
  await api(`/projects/${pid}/code/generate`, "POST", {}); await idle(pid);
  await api(`/projects/${pid}/approve`, "POST", { phase: "code", override_reason: "check fixture" }); await idle(pid);
  await api(`/projects/${pid}/tests/generate`, "POST", {}); await idle(pid);
  await api(`/projects/${pid}/tests/run`, "POST", {}); await idle(pid);
  return pid;
}

const browser = await puppeteer.launch({ executablePath: EXE, headless: "new", args: ["--no-sandbox"] });
let page;
const open = async (hash, width = 1440) => {
  if (page) await page.close();
  page = await browser.newPage();
  await page.setViewport({ width, height: 950 });
  await page.goto(`${BASE}#/p/${hash}`, { waitUntil: "domcontentloaded" });
  await page.waitForSelector("main h1", { timeout: 30000 });
};
const text = () => page.evaluate(() => document.body.innerText);
const waitText = (re, timeout = 60000) => page.waitForFunction((s, f) => new RegExp(s, f).test(document.body.innerText), { timeout }, re.source, re.flags);
const click = (re, sel = "button") =>
  page.evaluate((s, f, q) => {
    const b = [...document.querySelectorAll(q)].find((x) => new RegExp(s, f).test(x.innerText || "") && !x.disabled);
    b?.click();
    return !!b;
  }, re.source, re.flags, sel);
const noScroll = () => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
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
    await page.screenshot({ path: `${OUT}/${label.replace(/\W+/g, "-")}-${theme}.png`, fullPage: true });
  }
  await page.evaluate(() => document.documentElement.setAttribute("data-theme", "light"));
}

const T = await project("Reliability check (tests)", "tests");
const SERVICES = "taskflow/services.py";
const original = await getFile(T, SERVICES);
check(!!original && /def delete_task\(/.test(original), "fixture: the generated services module has delete_task");

// --- 1. a collection error is reported as one, with the source module to open -------------------------------------
await putTest(T, "tests/test_extra.py", "from taskflow.services import OutputFormatter\n\n\ndef test_formatter_exists():\n    assert OutputFormatter\n");
await api(`/projects/${T}/tests/run`, "POST", {}); await idle(T);
const tests1 = await api(`/projects/${T}/tests`);
check(tests1.analysis.summary.collection_errors === 1 && tests1.analysis.summary.total > 1,
  `API: 1 module not collected, ${tests1.analysis.summary.total} tests still ran`);
for (const width of [1440, 900]) {
  await open(`${T}/tests`, width);
  await waitText(/Test collection failed/);
  check(await noScroll(), `${width}px tests: no horizontal scroll`);
}
const t1 = await text();
check(/Modules not collected/i.test(t1) && !/1 of 1 tests did not pass/.test(t1), "P5 shows 'Modules not collected', never '1 of 1 tests did not pass'");
check(/Open the source module:\s*taskflow\/services\.py/.test(t1), "the group offers the module that should provide OutputFormatter");
check(/Open the importing test:\s*tests\/test_extra\.py/.test(t1), "and, separately, the importing test");
await axe("tests collection failed");
check(await click(/Open the source module/), "Open the source module is clickable");
await sleep(800);
check(await page.evaluate(() => /\/code$/.test(location.hash)), "it opens P4");
await page.waitForFunction(() => /taskflow\/services\.py/.test(document.body.innerText), { timeout: 15000 });
check(true, "P4 shows taskflow/services.py");

// --- 2. the Assistant reads the collection failure ------------------------------------------------------------------
const chat = (await api(`/projects/${T}/chat`)).length;
await call(`/projects/${T}/chat`, "POST", { text: "Explain the current test failures?", context: { view: "tests" } });
await idle(T);
const reply = (await api(`/projects/${T}/chat`)).slice(chat).at(-1);
check(reply?.agent === "tester" && reply.payload.sources.some((s) => s.startsWith("Where to look")),
  `the Assistant's Tester reads the collection evidence (${reply?.payload?.sources})`);
await putTest(T, "tests/test_extra.py", "def test_placeholder():\n    assert True\n");

// --- 3. a repair is validated on an isolated copy before it can be applied ------------------------------------------
const broken = original.replace(/def delete_task\(self, task_id: int\) -> None:\n/, (m) => `${m}        raise RuntimeError("broken on purpose")\n`);
await putFile(T, SERVICES, broken);
await api(`/projects/${T}/tests/run`, "POST", {}); await idle(T);
await api(`/projects/${T}/tests/diagnose`, "POST", {}); await idle(T);
let proposal = (await api(`/projects/${T}/tests`)).proposal;
check(proposal?.validation?.outcome === "improvement", `the mock repair is validated: ${proposal?.validation?.outcome} (${proposal?.validation?.summary})`);
check(await getFile(T, SERVICES) === broken, "validating did not change the project");
await open(`${T}/tests`);
await waitText(/Validated improvement/);
const t3 = await text();
check(/Apply validated repair/.test(t3) && /With the candidate/.test(t3), "P5 shows the validation result side by side and the apply button");
check(/Changes application code only/.test(t3), "the card says the repair changes code, not tests");
await axe("tests repair validated");

// a file edited after the proposal: applying is refused, and re-validation is not comparable
await putFile(T, SERVICES, broken + "\n# edited after the proposal\n");
const refused = await call(`/projects/${T}/proposal/apply`, "POST", {});
check(refused.status === 409 && /changed after this repair was proposed/.test(refused.body.detail), `apply on changed files is refused (${refused.status})`);
await putFile(T, SERVICES, broken);
await api(`/projects/${T}/tests/run`, "POST", {}); await idle(T);
await api(`/projects/${T}/tests/diagnose`, "POST", {}); await idle(T);
await open(`${T}/tests`);
await waitText(/Validated improvement/);
check(await click(/^\s*Apply validated repair\s*$/), "Apply validated repair is clickable");
for (let i = 0; i < 50 && !(await api(`/projects/${T}/tests`)).proposal?.applied; i++) await sleep(400);   // the job starts async
await idle(T);
proposal = (await api(`/projects/${T}/tests`)).proposal;
check(proposal.applied && proposal.status === "applied", "the validated repair was applied");
check(await getFile(T, SERVICES) === original, "the project now has the repaired file");
await open(`${T}/tests`);
await waitText(/Repair history/);
await page.evaluate(() => [...document.querySelectorAll("details summary")].find((s) => /Repair history/.test(s.innerText))?.click());
await waitText(/Restore the files before it/);
check(/Validated improvement/.test(await text()), "history shows the validation outcome");
await axe("tests repair history");
check(await click(/Restore the files before it/), "Restore is offered for the applied repair");
await idle(T);
check(await getFile(T, SERVICES) === broken, "restore put the files before the repair back");

// --- 4. a non-improvement can only be applied with a recorded override ----------------------------------------------
await api(`/projects/${T}/tests/run`, "POST", {}); await idle(T);
await api(`/projects/${T}/tests/diagnose`, "POST", {}); await idle(T);
await putTest(T, "tests/test_extra.py", "def test_placeholder():\n    assert True\n\n\ndef test_more():\n    assert True\n");   // the baseline is no longer current
await api(`/projects/${T}/proposal/validate`, "POST", {}); await idle(T);
proposal = (await api(`/projects/${T}/tests`)).proposal;
check(proposal.validation.outcome === "not_comparable", `re-validation without a current baseline: ${proposal.validation.outcome}`);
await open(`${T}/tests`);
await waitText(/Evidence not comparable/);
check(!/Apply validated repair/.test(await text()), "no normal apply for a candidate that is not a validated improvement");
check(await click(/Apply anyway/), "the override is a separate, explicit step");
await page.waitForSelector("#repair-override");
await page.type("#repair-override", "Checked by hand: the fix only restores delete_task.");
check(await click(/^\s*Apply with override\s*$/), "Apply with override");
await idle(T);
const history = await api(`/projects/${T}/repairs`);
check(history[0].override_reason && history[0].status === "applied", "history records the override");

// --- 5. architecture: a stale AI review, re-run on the current version --------------------------------------------
const D = await project("Reliability check (design)", "design");
const design = await api(`/projects/${D}/design`);
const aiGroup = design.quality.groups.find((g) => g.key.startsWith("ai-review:"));
check(!!aiGroup, `fixture: an AI finding exists (${aiGroup?.key})`);
await api(`/projects/${D}/design/fix`, "POST", { group_keys: [aiGroup.key] }); await idle(D);
const after = await api(`/projects/${D}/design`);
check(after.review.ai_design_version < after.version, `the AI review is now for an older version (v${after.review.ai_design_version} < v${after.version})`);
await open(`${D}/review`);
await waitText(/The design has changed since the last AI review/);
check(/AI review based on design v\d+; current design v\d+/.test(await text()), "the panel names both versions");
check(/1 AI call · uses the budget/.test(await text()), "the button says it costs an AI call");
await axe("review stale");
check(await click(/Re-run AI review/), "Re-run AI review is visible and clickable");
await idle(D);
await waitText(/AI review based on the current design/);
const rerun = await api(`/projects/${D}/design`);
check(rerun.review.ai_design_version === rerun.version, "the new review is for the current design version");
await axe("review current");

// after approval: the re-review changes nothing but the review
await api(`/projects/${D}/approve`, "POST", { phase: "design", override_reason: "check fixture" }); await idle(D);
const before = (await api(`/projects/${D}`)).meta;
await open(`${D}/review`);
await waitText(/Re-run AI review/);
check(await click(/Re-run AI review/), "Re-run AI review after approval");
await idle(D);
const meta = (await api(`/projects/${D}`)).meta;
check(meta.versions.design === before.versions.design && meta.phases.design.status === "approved" && (await api(`/projects/${D}/changes`)).length === 0,
  "after approval the re-review left design, approval and the Change Studio unchanged");

await browser.close();
console.log(failures ? `${failures} check(s) failed` : "all checks passed");
process.exit(failures ? 1 : 0);
