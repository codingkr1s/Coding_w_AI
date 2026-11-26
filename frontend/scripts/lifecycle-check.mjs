// Quality audit (docs/quality-audit): the whole lifecycle on an isolated MOCK-mode server, verified in the UI AND in the
// persisted state, plus the three change origins, rejection/restore, double submission and refresh during work.
//   A  idea -> clarification -> requirements -> approval -> design -> code -> tests -> deployment -> runtime -> maintenance
//   D  Change Studio: requirement -> design -> code; design -> code; code -> design (drift); reject; restore; stale plan
//   G  a second request while busy is refused with an understandable message; a reload while busy shows the work
//
//   WINGMAN_LLM=mock WINGMAN_WORKSPACE=<empty scratch> python -m uvicorn wingman.main:app --port 8031   (UI built)
//   BASE=http://127.0.0.1:8031/ node scripts/lifecycle-check.mjs
import puppeteer from "puppeteer-core";
import { mkdirSync } from "node:fs";

const BASE = (process.env.BASE ?? "http://127.0.0.1:8031/").replace(/\/?$/, "/");
const EXE = process.env.EDGE ?? "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const OUT = process.env.OUT ?? "../docs/ux/lifecycle";
mkdirSync(OUT, { recursive: true });
if (!(await (await fetch(`${BASE}api/health`)).json()).mock) {
  console.error("Refusing to run: the server is not in mock mode.");
  process.exit(2);
}

let failures = 0;
const results = [];
const check = (ok, label) => {
  console.log(`${ok ? "ok  " : "FAIL"} ${label}`);
  results.push({ ok, label });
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
  if (start) for (let i = 0; i < 15 && !(await state(pid)).busy; i++) await sleep(150);   // jobs start async
  for (let i = 0; i < 1500; i++) {
    if (!(await state(pid)).busy) return;
    await sleep(400);
  }
  throw new Error("timeout waiting for the job");
};
const phases = async (pid) => Object.fromEntries(Object.entries((await state(pid)).meta.phases).map(([k, v]) => [k, v.status]));

const browser = await puppeteer.launch({ executablePath: EXE, headless: "new", args: ["--no-sandbox"] });
const errors = [];
let page;
const open = async (hash, width = 1440) => {
  if (page) await page.close();
  page = await browser.newPage();
  page.on("pageerror", (e) => errors.push(`${hash}: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) errors.push(`${hash}: ${m.text()}`); });
  await page.setViewport({ width, height: 950 });
  await page.goto(`${BASE}#/p/${hash}`, { waitUntil: "domcontentloaded" });
  await page.waitForSelector("main h1", { timeout: 30000 });
};
const text = () => page.evaluate(() => document.body.innerText);
const waitText = (re, timeout = 60000) => page.waitForFunction((s, f) => new RegExp(s, f).test(document.body.innerText), { timeout }, re.source, re.flags);
const click = (re, sel = "button") =>
  page.evaluate((s, f, q) => {
    const b = [...document.querySelectorAll(q)].find((x) => new RegExp(s, f).test(x.innerText || x.getAttribute("aria-label") || "") && !x.disabled);
    b?.click();
    return !!b;
  }, re.source, re.flags, sel);

// --- A. the normal lifecycle, through the UI where a user would click ----------------------------------------------
await page?.close();
page = await browser.newPage();
await page.setViewport({ width: 1440, height: 950 });
await page.goto(BASE, { waitUntil: "domcontentloaded" });
const created = (await call("/projects", "POST", { name: "Lifecycle QA", description: "A command-line task manager: add, list, complete and delete tasks, stored on disk." })).body;
const P = created.id;
await idle(P);
let s = await state(P);
check(s.pending_questions === true, "A1 clarification questions are waiting after creating the project");
await open(`${P}/requirements`);
await waitText(/Answer|question/i);
check((await api(`/projects/${P}/chat`)).some((m) => m.kind === "questions"), "A1 the questions are in the conversation");
const skipped = await call(`/projects/${P}/answers`, "POST", { answers: [] });
check(skipped.status === 202, "A2 answers (all defaults) are accepted");
await idle(P);
const again = await call(`/projects/${P}/answers`, "POST", { answers: [] });
check(again.status === 409, `A2 answering again when nothing is open is refused (${again.status})`);
check((await phases(P)).requirements === "review" && (await state(P)).meta.versions.requirements === 1, "A3 requirements v1 drafted and waiting for review");
await open(`${P}/requirements`);
await waitText(/Approve requirements|Approve/);
check(await click(/^\s*Approve requirements\s*$/) || await click(/^\s*Approve\s*$/), "A4 the approve button is clickable");
await waitText(/Approve and continue/, 10000);
check(await click(/Approve and continue/), "A4 the approval dialog explains the step and confirms it");
await idle(P);
let ph = await phases(P);
check(ph.requirements === "approved" && (await state(P)).meta.versions.design >= 1, `A4 approval starts the design (${ph.requirements}, design v${(await state(P)).meta.versions.design})`);
check(ph.design === "review", `A5 the design waits for review (${ph.design})`);
await open(`${P}/design`);
await waitText(/Architecture|Design/);
const designApprove = await call(`/projects/${P}/approve`, "POST", { phase: "design", override_reason: "QA fixture: mock design" });
check(designApprove.status === 202, "A6 design approval (with a recorded override if findings block)");
await idle(P);
check((await phases(P)).design === "approved", "A6 design approved");
await call(`/projects/${P}/code/generate`, "POST", {}); await idle(P);
s = await state(P);
check(s.meta.versions.code >= 1 && s.meta.phases.code.status === "review", `A7 code generated (v${s.meta.versions.code}, ${s.meta.phases.code.status})`);
await open(`${P}/code`);
await waitText(/taskflow\//);
check(true, "A7 the Code page lists the generated files");
await call(`/projects/${P}/approve`, "POST", { phase: "code", override_reason: "QA fixture" }); await idle(P);
await call(`/projects/${P}/tests/generate`, "POST", {}); await idle(P);
await call(`/projects/${P}/tests/run`, "POST", {}); await idle(P);
const tests = await api(`/projects/${P}/tests`);
check(tests.report && tests.analysis.summary.total > 0, `A8 tests ran: ${tests.analysis?.summary.passed}/${tests.analysis?.summary.total} passed (${tests.report?.runner})`);
await open(`${P}/tests`);
await waitText(/passed|Passed/);
const shown = await text();
check(new RegExp(String(tests.analysis.summary.passed)).test(shown), "A8 the Tests page shows the same pass count as the backend");
if (tests.report.ok) {
  await call(`/projects/${P}/approve`, "POST", { phase: "tests" }); await idle(P);
} else {
  await call(`/projects/${P}/approve`, "POST", { phase: "tests", override_reason: "QA fixture" }); await idle(P);
}
check((await phases(P)).tests === "approved", "A9 tests approved");
await call(`/projects/${P}/deploy/generate`, "POST", {}); await idle(P);
let dep = await api(`/projects/${P}/deploy`);
check(dep.report?.files?.length > 0, `A10 deployment files generated: ${dep.report?.files?.join(", ")}`);
await call(`/projects/${P}/deploy/validate`, "POST", {}); await idle(P);
dep = await api(`/projects/${P}/deploy`);
check(["verified", "failed", "unavailable"].includes(dep.status.stage), `A11 deployment validated: ${dep.status.stage} (${dep.status.label})`);
await open(`${P}/deploy`);
await waitText(new RegExp(dep.status.stage === "verified" ? "Deployment verified" : "not verified|failed|Docker", "i"));
check(true, "A11 P6 shows the same deployment state as the backend");
await call(`/projects/${P}/approve`, "POST", { phase: "deploy" }); await idle(P, false);
check((await phases(P)).deploy === "approved", "A12 deployment configuration approved");
const launch = await call(`/projects/${P}/runtime/launch`, "POST", {});
check(launch.status === 202, `A13 Run & Preview launch accepted (${launch.status})`);
let rt;
for (let i = 0; i < 300; i++) {
  rt = await api(`/projects/${P}/runtime`);
  if (rt.session && ["running", "failed", "stopped"].includes(rt.session.state)) break;
  await sleep(1000);
}
check(rt?.session?.state === "running", `A13 the application runs in the sandbox (${rt?.session?.state}${rt?.session?.error ? ": " + rt.session.error : ""})`);
await open(`${P}/preview`);
await waitText(/Run & Preview/);
check(new RegExp(rt?.session?.state === "running" ? "running|Running|Stop" : "fail|error", "i").test(await text()), "A13 Run & Preview shows the session state");
if (rt?.session) await call(`/projects/${P}/runtime/${rt.session.session_id}/stop`, "POST", {});
await call(`/projects/${P}/maintenance/scan`, "POST", {}); await idle(P);
const maint = await api(`/projects/${P}/maintenance`);
check(maint.drift !== null, `A14 maintenance drift scan recorded (${maint.drift?.items?.length ?? "?"} items)`);

// --- D. Change Studio: the three origins, rejection, restore -----------------------------------------------------------
const plan = async (id) => api(`/projects/${P}/changes/${id}`);
const waitPlan = async (id) => {
  for (let i = 0; i < 600; i++) {
    const p = await plan(id);
    if (!["draft", "analyzing", "applying", "verifying"].includes(p.status) && !(await state(P)).busy) return p;
    await sleep(500);
  }
  return plan(id);
};
// D1 requirement -> design -> code
const reqVersion = (await state(P)).meta.versions.requirements;
const ch1 = (await call(`/projects/${P}/changes`, "POST", { kind: "requirement", text: "Tasks can have an optional due date that is shown in the list." })).body;
let p1 = await waitPlan(ch1.id);
check(p1.status === "awaiting_approval" && (await state(P)).meta.versions.requirements === reqVersion,
  `D1 requirement change analysed, nothing applied yet (${p1.status})`);
await call(`/projects/${P}/changes/${ch1.id}/approve`, "POST", {});
p1 = await waitPlan(ch1.id);
check(["awaiting_code_approval", "completed", "verification_failed"].includes(p1.status) && (await state(P)).meta.versions.requirements === reqVersion + 1,
  `D1 gate 1 wrote the requirements (${p1.status})`);
if (p1.status === "awaiting_code_approval") {
  await call(`/projects/${P}/changes/${ch1.id}/approve-code`, "POST", {});
  p1 = await waitPlan(ch1.id);
}
check(["completed", "verification_failed"].includes(p1.status) && p1.verification, `D1 verified after the code gate (${p1.status})`);
await open(`${P}/changes`);
await waitText(new RegExp(ch1.id));
check(new RegExp(p1.status === "completed" ? "Completed|completed" : "verification", "i").test(await text()), "D1 the Change Studio shows the plan's state");
// D2 design -> code, then rejected at gate 1
const designV = (await state(P)).meta.versions.design;
const ch2 = (await call(`/projects/${P}/changes`, "POST", { kind: "design", text: "Introduce a TaskRepository interface between the service and the storage." })).body;
let p2 = await waitPlan(ch2.id);
check(p2.status === "awaiting_approval", `D2 design change analysed (${p2.status})`);
const rej = await call(`/projects/${P}/changes/${ch2.id}/reject`, "POST", {});
check(rej.body?.status === "rejected" && (await state(P)).meta.versions.design === designV, "D2 rejecting writes nothing");
const approveRejected = await call(`/projects/${P}/changes/${ch2.id}/approve`, "POST", {});
await sleep(800);
p2 = await plan(ch2.id);
check(p2.status === "rejected" && (await state(P)).meta.versions.design === designV,
  `D2 a rejected plan cannot be applied later (${approveRejected.status}, still ${p2.status})`);
// D3 code -> design: a hand edit, then a code change plan resolved code_to_design
const file = "taskflow/services.py";
const src = (await api(`/projects/${P}/code/file?path=${encodeURIComponent(file)}`)).content;
const edited = src.replace(/\n(\s+)def delete_task\(/, "\n$1def count_tasks(self) -> int:\n$1    return 0\n\n$1def delete_task(");
check(edited !== src, "D3 fixture: a method is added by hand");
await call(`/projects/${P}/code/file?path=${encodeURIComponent(file)}`, "PUT", { content: edited }); await idle(P, false);
const ch3 = (await call(`/projects/${P}/changes`, "POST", { kind: "code", text: "Reconcile my hand edits with the design." })).body;
let p3 = await waitPlan(ch3.id);
check(p3.status === "awaiting_approval" && (p3.resolution_options ?? []).includes("code_to_design"), `D3 code change offers code -> design (${p3.status}: ${p3.resolution_options})`);
const dv = (await state(P)).meta.versions.design;
const approvedDesign = (await state(P)).meta.approved_versions.design;
await call(`/projects/${P}/changes/${ch3.id}/approve`, "POST", { resolution: "code_to_design" });
p3 = await waitPlan(ch3.id);
const design = await api(`/projects/${P}/design`);
check((await state(P)).meta.versions.design === dv + 1 && JSON.stringify(design.model).includes("count_tasks"),
  `D3 the design took over the hand-written method (${p3.status})`);
// Code -> Design never approves: the design waits for review, the code waits for the design, and the UI says so
let st = await state(P);
check(st.meta.approved_versions.design === approvedDesign && st.meta.phases.design.status === "review"
  && st.meta.phases.code.status !== "approved" && st.alignment.code_state === "design_from_code",
  `D3 nothing was approved automatically (design ${st.meta.phases.design.status}, code ${st.meta.phases.code.status}, ${st.alignment.code_state})`);
await open(`${P}/code`);
await waitText(/taken from the code and is not approved yet/);
check(await click(/Review and approve the design/), "D3 the Code page leads to the design approval");
await sleep(600);
check(await page.evaluate(() => /\/design$/.test(location.hash)), "D3 it opens Architecture");
await call(`/projects/${P}/approve`, "POST", { phase: "code" }); await idle(P, false);
check((await state(P)).meta.phases.code.status !== "approved", "D3 the code cannot be approved before the design");
await call(`/projects/${P}/approve`, "POST", { phase: "design", override_reason: "QA: reviewed" }); await idle(P, false);
await call(`/projects/${P}/approve`, "POST", { phase: "code" }); await idle(P, false);
st = await state(P);
check(st.meta.phases.design.status === "approved" && st.meta.phases.code.status === "approved" && st.alignment.code_state === "current",
  `D3 after both explicit approvals the code is current (${st.alignment.code_state})`);
// D4 restoring CH-1 after CH-3 changed the design again must NOT undo CH-3's design (newer work): refused, unchanged
check(p1.restorable === true, `D4 ${ch1.id} is restorable in principle (${p1.status})`);
const designBefore = (await state(P)).meta.versions.design;
const refused = await call(`/projects/${P}/changes/${ch1.id}/restore`, "POST", {});
await sleep(500);
check(refused.status === 409 && /design/.test(refused.body?.detail ?? "") && (await state(P)).meta.versions.design === designBefore
  && (await plan(ch1.id)).status === p1.status,
  `D4 restore refuses to undo the later design change (${refused.status}: ${refused.body?.detail?.slice(0, 90)})`);
// D5 restoring the newest change (CH-3) is allowed and returns the design to before it
const p3r = await plan(ch3.id);
if (p3r.restorable) {
  await call(`/projects/${P}/changes/${ch3.id}/restore`, "POST", {});
  await idle(P);
  const d5 = await api(`/projects/${P}/design`);
  check((await plan(ch3.id)).status === "restored" && !JSON.stringify(d5.model).includes("count_tasks"),
    `D5 restoring the newest change removes what it wrote (${(await plan(ch3.id)).status})`);
} else {
  check(false, `D5 ${ch3.id} should be restorable (status ${p3r.status})`);
}

// --- E. traceability pages render consistently ----------------------------------------------------------------------
for (const view of ["blueprint", "verify", "evidence", "activity"]) {
  await open(`${P}/${view}`);
  await sleep(2500);
  check(!/Something went wrong|Unexpected Application Error/.test(await text()), `E ${view} renders`);
}
const verification = await api(`/projects/${P}/verification`);
const evidence = await api(`/projects/${P}/evidence`);
check(evidence.requirements.total === verification.requirements.length, `E evidence and verification count the same requirements (${evidence.requirements.total} / ${verification.requirements.length})`);
const meta = (await state(P)).meta;
check(evidence.llm.calls === meta.cost.calls, `E evidence reports the recorded AI calls (${evidence.llm.calls} / ${meta.cost.calls})`);

// --- G. double submission and reload while busy ---------------------------------------------------------------------
const first = call(`/projects/${P}/tests/run`, "POST", {});
await sleep(150);
const second = await call(`/projects/${P}/tests/run`, "POST", {});
check((await first).status === 202 && second.status === 409 && /still working/i.test(second.body?.detail ?? ""),
  `G a second run while the first is busy is refused (${second.status}: ${second.body?.detail})`);
await open(`${P}/tests`);
const busyShown = await page.evaluate(() => /Running|working|Working/.test(document.body.innerText));
check(busyShown || !(await state(P)).busy, "G a reload during the run shows that the agents are working");
await idle(P, false);

check(errors.length === 0, `no page errors or console errors (${errors.slice(0, 3).join(" | ")})`);
await browser.close();
console.log(failures ? `${failures} of ${results.length} check(s) failed` : `all ${results.length} checks passed`);
process.exit(failures ? 1 : 0);
