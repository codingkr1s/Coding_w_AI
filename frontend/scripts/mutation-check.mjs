// Mutation testing outcomes in the browser (isolated MOCK-mode server; the sandbox runs for real):
//   M1 a real run: every mutant has one of the outcome categories and its evidence; the counts add up
//   M2 the Test strength tab shows score, killed, survived, timeouts, errors, inconclusive, sampled / sites, and a
//      per-mutant status with an explanation; nothing is labelled "caught (timeout)" or "counts as caught"
//   M3 an OLDER stored report (timeout stored as "counts as caught", an import failure stored as "killed") is shown
//      honestly: timeout / error, never detected, score from killed / (killed + survived) only
//
//   WINGMAN_LLM=mock WINGMAN_WORKSPACE=<empty scratch> python -m uvicorn wingman.main:app --port 8031   (UI built)
//   BASE=http://127.0.0.1:8031/ WS=<that scratch dir> node scripts/mutation-check.mjs
import puppeteer from "puppeteer-core";
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { join } from "node:path";
import { createRequire } from "node:module";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");

const BASE = (process.env.BASE ?? "http://127.0.0.1:8031/").replace(/\/?$/, "/");
const EXE = process.env.EDGE ?? "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const WS = process.env.WS;
if (!(await (await fetch(`${BASE}api/health`)).json()).mock) {
  console.error("Refusing to run: the server is not in mock mode.");
  process.exit(2);
}
if (!WS) {
  console.error("WS (the server's scratch workspace) is required for M3.");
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
const state = (pid) => api(`/projects/${pid}`);
const idle = async (pid, start = true) => {
  if (start) for (let i = 0; i < 15 && !(await state(pid)).busy; i++) await sleep(150);
  for (let i = 0; i < 2000; i++) {
    if (!(await state(pid)).busy) return;
    await sleep(400);
  }
  throw new Error("timeout waiting for the job");
};

// --- fixture: a project with a green test run (mock LLM, real sandbox) -------------------------------------------
const P = (await call("/projects", "POST", { name: "Mutation QA", description: "A command-line task manager: add, list, complete and delete tasks, stored on disk." })).body.id;
await idle(P);
await call(`/projects/${P}/answers`, "POST", { answers: [] }); await idle(P);
await call(`/projects/${P}/approve`, "POST", { phase: "requirements" }); await idle(P);
await call(`/projects/${P}/approve`, "POST", { phase: "design", override_reason: "QA fixture: mock design" }); await idle(P);
await call(`/projects/${P}/code/generate`, "POST", {}); await idle(P);
await call(`/projects/${P}/approve`, "POST", { phase: "code", override_reason: "QA fixture" }); await idle(P);
await call(`/projects/${P}/tests/generate`, "POST", {}); await idle(P);
await call(`/projects/${P}/tests/run`, "POST", {}); await idle(P);
const tests = await api(`/projects/${P}/tests`);
check(tests?.report?.ok === true, `fixture: green test run (${tests?.report?.runner})`);

// --- M1 a real run -----------------------------------------------------------------------------------------------
const started = await call(`/projects/${P}/verification/mutation`, "POST", { limit: 5 });
check(started.status === 202, `M1 mutation run accepted (${started.status})`);
await idle(P);
let v = await api(`/projects/${P}/verification`);
let m = v.mutation;
const OUTCOMES = ["killed", "survived", "timeout", "error", "inconclusive", "invalid"];
check(m && m.complete === true && m.mutants.length === 5 && m.sampled === 5, `M1 complete run with 5 sampled mutants (${m?.mutants?.length})`);
check(m.mutants.every((x) => OUTCOMES.includes(x.outcome) && x.evidence && x.detail), "M1 every mutant has an outcome category, evidence and an explanation");
check(m.killed + m.survived + m.equivalent + m.timeouts + m.errors + m.inconclusive + m.invalid === m.mutants.length, "M1 the categories add up to the mutants");
check(m.evaluated === m.killed + m.survived && m.attempted === m.mutants.length - m.invalid, "M1 evaluated and attempted follow their definitions");
check(m.score === (m.evaluated ? Math.round((m.killed / m.evaluated) * 1000) / 1000 : null), `M1 score = killed / (killed + survived) (${m.score})`);
check(m.mutants.filter((x) => x.outcome === "killed").every((x) => x.killed_by.length > 0), "M1 every killed mutant names the failing test");
console.log(`     real run: ${m.headline}`);

// --- M2 the UI -------------------------------------------------------------------------------------------------
const browser = await puppeteer.launch({ executablePath: EXE, headless: "new", args: ["--no-sandbox"] });
const errors = [];
const page = await browser.newPage();
page.on("pageerror", (e) => errors.push(e.message));
page.on("console", (x) => { if (x.type() === "error" && !/Failed to load resource/.test(x.text())) errors.push(x.text()); });
await page.setViewport({ width: 1440, height: 950 });
const strength = async () => {
  await page.goto(`${BASE}#/p/${P}/verify`, { waitUntil: "domcontentloaded" });
  await page.reload({ waitUntil: "domcontentloaded" });   // M3 changes files directly (no server event): load fresh
  await page.waitForSelector("#vtab-strength", { timeout: 30000 });
  await page.click("#vtab-strength");
  await page.waitForSelector("[data-testid=mutation-score]", { timeout: 30000 });
  return page.evaluate(() => ({
    text: document.body.innerText,
    score: document.querySelector("[data-testid=mutation-score]")?.innerText ?? "",
    counts: document.querySelector("[data-testid=mutation-counts]")?.innerText ?? "",
    headline: document.querySelector("[data-testid=mutation-headline]")?.innerText ?? "",
  }));
};
let ui = await strength();
for (const label of ["Mutation score", "Killed by tests", "Survived", "Timeouts", "Execution errors", "Inconclusive", "Sampled / sites"]) {
  check(ui.text.toLowerCase().includes(label.toLowerCase()), `M2 shows "${label}"`);   // (CSS may upper-case labels)
}
check(!/caught \(timeout\)|counts as caught/i.test(ui.text), "M2 nothing is labelled as caught by a timeout");
check(ui.text.includes("not overall correctness"), "M2 the sample is not presented as proof of correctness");
check(ui.score.includes(m.score == null ? "unavailable" : `${Math.round(m.score * 100)} %`), `M2 the score tile matches the API (${ui.score.replace(/\n/g, " ")})`);
check(ui.headline.startsWith(`${m.killed} of ${m.attempted} attempted mutants were detected`), "M2 the headline counts only detections");
await page.screenshot({ path: join(process.env.OUT ?? ".", "mutation-real.png"), fullPage: false }).catch(() => undefined);

// --- M3 an older stored report ------------------------------------------------------------------------------------
const dir = join(WS, P);
const metaPath = join(dir, "wingman.json");
const meta = JSON.parse(readFileSync(metaPath, "utf-8"));
const current = JSON.parse(readFileSync(join(dir, "tests", "mutation.json"), "utf-8"));
const legacy = { ...current, sampled: undefined, complete: undefined, interrupted: undefined };
delete legacy.sampled; delete legacy.complete; delete legacy.interrupted;
const strip = (x) => { const y = { ...x }; delete y.evidence; delete y.exit_code; delete y.tests_run; return y; };
legacy.mutants = [
  strip({ ...current.mutants[0], id: "M1", outcome: "timeout", detail: "killed after 60s (counts as caught)", killed_by: [] }),
  strip({ ...current.mutants[1], id: "M2", outcome: "killed", detail: "the tests could not even import the mutated code", killed_by: [] }),
  strip({ ...current.mutants[2], id: "M3", outcome: "killed", detail: "", killed_by: ["tests/test_x.py::test_y"] }),
];
const version = (meta.versions.mutation ?? 0) + 1;
const text = JSON.stringify(legacy, null, 2);
mkdirSync(join(dir, ".wingman", "history", "mutation"), { recursive: true });
writeFileSync(join(dir, ".wingman", "history", "mutation", `${String(version).padStart(4, "0")}.json`), text);
writeFileSync(join(dir, "tests", "mutation.json"), text);
meta.versions.mutation = version;
writeFileSync(metaPath, JSON.stringify(meta, null, 2));
v = await api(`/projects/${P}/verification`);
m = v.mutation;
check(m.mutants.map((x) => x.outcome).join(",") === "timeout,error,killed", `M3 the API reinterprets the older report (${m.mutants.map((x) => x.outcome)})`);
check(m.killed === 1 && m.timeouts === 1 && m.errors === 1 && m.score === 1, "M3 only the real detection counts (1 killed, 1 timeout, 1 error)");
ui = await strength();
check(!/caught \(timeout\)|counts as caught/i.test(ui.text), "M3 the older timeout is not shown as caught");
check(/Execution exceeded its time limit\. Test detection could not be confirmed/.test(ui.text), "M3 the timeout explanation is honest");
check(ui.headline.includes("1 of 3 attempted mutants were detected") && ui.headline.includes("1 timed out, 1 errored (not counted as detected)"),
  `M3 the headline separates unresolved results (${ui.headline.slice(0, 160)})`);
await page.screenshot({ path: join(process.env.OUT ?? ".", "mutation-legacy.png"), fullPage: false }).catch(() => undefined);

// --- M4 accessibility of the Test strength tab (axe, WCAG A/AA, light and dark) ----------------------------------
for (const theme of ["light", "dark"]) {
  await page.evaluate((t) => localStorage.setItem("wingman-theme", t), theme);
  await strength();
  await page.evaluate((t) => document.documentElement.setAttribute("data-theme", t), theme);
  await page.evaluate(AXE);
  const found = await page.evaluate(async () => {
    // @ts-ignore axe is injected above
    const r = await axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] } });
    return r.violations.filter((v) => v.impact === "serious" || v.impact === "critical").map((v) => `${v.id}(${v.nodes.length})`);
  });
  check(found.length === 0, `M4 axe ${theme}: no serious or critical violation on the Test strength tab (${found.join(" ")})`);
}

check(errors.length === 0, `no page errors or console errors (${errors.slice(0, 3).join(" | ")})`);
await browser.close();
console.log(failures ? `${failures} check(s) failed` : "all checks passed");
process.exit(failures ? 1 : 0);
