// Browser journey for Wingman 2.0: Change Studio (requirement change, restore, bug report), Living Blueprint,
// Verification (incl. mutation testing), Evidence Lab and the Activity inspector. Optional tool, not part of `npm test`.
//
//   npm i --no-save puppeteer-core            (any Chromium: set EDGE=path\to\msedge.exe or chrome.exe)
//   WINGMAN_LLM=mock WINGMAN_WORKSPACE=<scratch dir> uvicorn wingman.main:app --port 8020   (in backend/, after `npm run build`)
//   BASE=http://127.0.0.1:8020/ WORKSPACE=<same scratch dir> node scripts/wingman2-smoke.mjs
//   SHOTS=.browser-checks/wingman2 ... node scripts/wingman2-smoke.mjs        (also saves screenshots)
//
// It REFUSES to run unless the server reports mock mode, so no paid AI call can be made. It builds a project up to
// green tests through the API, then performs every Wingman 2.0 interaction through the UI.
import fs from "node:fs";
import path from "node:path";
import puppeteer from "puppeteer-core";

const BASE = (process.env.BASE ?? "http://127.0.0.1:8020/").replace(/\/?$/, "/");
const EXE = process.env.EDGE ?? "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const SHOTS = process.env.SHOTS;
const WORKSPACE = process.env.WORKSPACE;

const results = [];
const check = (name, ok, detail = "") => {
  results.push({ name, ok: !!ok });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? "  (" + detail + ")" : ""}`);
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const api = async (p, init) => {
  const r = await fetch(`${BASE}api/${p}`, init);
  return r.json();
};
const post = (p, body = {}) => api(p, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

const health = await api("health");
if (!health.mock) {
  console.error("Refusing to run: the server is not in mock mode (start it with WINGMAN_LLM=mock).");
  process.exit(2);
}
if (!WORKSPACE) {
  console.error("Set WORKSPACE to the server's WINGMAN_WORKSPACE (the bug scenario edits a generated file there).");
  process.exit(2);
}

async function idle(id, ms = 180000) {
  const end = Date.now() + ms;
  await sleep(300);
  while (Date.now() < end) {
    const p = await api(`projects/${id}`);
    if (!p.busy) return p;
    await sleep(400);
  }
  throw new Error("timed out waiting for the agents");
}

// ---------------------------------------------------------------- set-up through the API (mock answers)
const project = await post("projects", { name: "Task manager", description: "A command-line task manager for one person: add, list, complete and delete tasks; empty titles are rejected; tasks persist." });
const id = project.id;
await idle(id);
await post(`projects/${id}/answers`, { answers: [] });
await idle(id);
for (const step of [
  () => post(`projects/${id}/approve`, { phase: "requirements" }),
  () => post(`projects/${id}/approve`, { phase: "design", override_reason: "smoke test" }),
  () => post(`projects/${id}/code/generate`, {}),
  () => post(`projects/${id}/approve`, { phase: "code" }),
  () => post(`projects/${id}/tests/generate`, {}),
  () => post(`projects/${id}/tests/run`),
]) {
  await step();
  await idle(id);
}
const tests = await api(`projects/${id}/tests`);
check("set-up: tests ran green", tests.report?.ok, `${tests.counts?.passed} passed, runner ${tests.report?.runner}`);

// ---------------------------------------------------------------- browser
const browser = await puppeteer.launch({ executablePath: EXE, headless: "new", args: ["--no-sandbox"] });
const page = await browser.newPage();
await page.setViewport({ width: 1440, height: 940 });
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
page.on("console", (m) => m.type() === "error" && !/Failed to load resource/.test(m.text()) && errors.push(m.text().slice(0, 200)));

const text = () => page.evaluate(() => document.body.innerText);
const waitText = async (re, what, ms = 60000) => {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    if (re.test(await text())) return true;
    await sleep(250);
  }
  console.log(`  (timed out waiting for ${what})`);
  return false;
};
const click = (src, scope = "document") =>
  page.evaluate(
    (s, sc) => {
      const root = sc === "document" ? document : document.querySelector(sc);
      const re = new RegExp(s);
      const el = [...(root?.querySelectorAll("button, a, [role=radio], summary") ?? [])].find((b) => re.test(b.textContent.trim()) && !b.disabled);
      el?.click();
      return !!el;
    },
    src,
    scope,
  );
const clickWhenReady = async (src, scope = "document", ms = 60000) => {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    if (await click(src, scope)) return true;
    await sleep(250);
  }
  console.log(`  (no enabled button /${src}/)`);
  return false;
};
const shot = async (name) => {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`) });
};
const go = async (view) => {
  await page.goto(`${BASE}#/p/${id}/${view}`, { waitUntil: "domcontentloaded" });
  await page.waitForSelector("main", { timeout: 20000 });
  await sleep(400);
};

// 1. Change Studio: a requirement change, analysed, approved, verified, restored
await go("changes");
check("studio: empty state offers the change form", await waitText(/What would you like to change\?/, "change form"));
await page.type("#change-text", "Tasks get a priority (low, medium, high); higher priority first.");
check("studio: request classified as a requirement change", await waitText(/Suggested action\s*Feature or requirement/, "intent guess"));
await shot("01-studio-new");
check("studio: analyse starts", await clickWhenReady("^Analyse the change"));
check("studio: plan ready, nothing applied", await waitText(/The plan is ready for your review\. Nothing has been applied yet\./, "plan ready"));
check("studio: impact summarised in one sentence", /This change affects/.test(await text()));
await clickWhenReady("^Show the affected artefacts");
await sleep(300);
const t1 = await text();
check("studio: impact groups shown", /Changed by this proposal/.test(t1) && /Possibly affected/.test(t1));
check("studio: requirement diff shows REQ-11", /REQ-11/.test(t1) && /added/.test(t1));
check("studio: design diff lists Priority", /Priority/.test(t1));
check("studio: timeline names the agents and tools", /Analyst/.test(t1) && /Architect/.test(t1) && /tool · trace/.test(t1));
await shot("02-studio-plan");
check("studio: approve opens a dialog", await clickWhenReady("^Approve requirement and design changes"));
check("studio: dialog explains the consequences", await waitText(/what changes/i, "gate dialog"));
await shot("03-studio-approve-dialog");
await clickWhenReady("^Approve requirement and design changes", "[role=dialog]");
check("studio: verification result shown", await waitText(/Verification failed|Verified|Applied|File edit applied|Review the proposed code diff/, "verification", 120000));
const t2 = await text();
check("studio: structure and behaviour reported separately", /Structure \(design ↔ code\)/.test(t2) && /Behaviour/.test(t2));
await shot("04-studio-verified");
check("studio: restore offered", await clickWhenReady("^Restore the previous state"));
await clickWhenReady("^Restore the previous state", "[role=dialog]");
check("studio: restored", await waitText(/The state before this change was restored/, "restored", 90000));

// 2. Bug report: a deliberate defect, reproduced by the tests, diagnosed, fixed after approval, verified
const services = path.join(WORKSPACE, id, "app", "taskflow", "services.py");
const good = fs.readFileSync(services, "utf8");
// generated files use the platform's line endings (CRLF on Windows)
const broken = good.replace(/if not title:\r?\n\s+raise ValueError\("The title must not be empty\."\)/, "pass");
check("bug: deliberate defect injected", broken !== good);
fs.writeFileSync(services, broken);
await clickWhenReady("New change");
await page.type("#change-text", "A task with an empty title is accepted, but it must be rejected.");
check("bug: request recognised as a bug report", await waitText(/Suggested action\s*Bug fix/, "bug guess"));
await clickWhenReady("^Analyse the change");
check("bug: code diff proposed, nothing written", await waitText(/Review the proposed code diff\. No file is written until you approve\./, "bug diff", 120000));
const t3 = await text();
check("bug: diff restores the validation", /ValueError/.test(t3) && /taskflow\/services\.py/.test(t3));
check("bug: file untouched before approval", fs.readFileSync(services, "utf8").includes("pass"));
await shot("05-bug-diff");
await clickWhenReady("^Apply 1 file change and verify");
await clickWhenReady("^Apply 1 file change and verify", "[role=dialog]");
check("bug: completed and verified", await waitText(/Applied and verified/, "bug verified", 120000));
check("bug: fix written", fs.readFileSync(services, "utf8") === good);
await shot("06-bug-verified");

// 3. Living Blueprint
await go("blueprint");
check("blueprint: requirement path is the default", await waitText(/What implements it\?/, "path mode") && /How is it tested\?/.test(await text()));
await shot("07a-blueprint-path");
await clickWhenReady("^Full graph");
check("blueprint: graph rendered", await page.waitForSelector(".react-flow__node-artifact", { timeout: 20000 }).then(() => true).catch(() => false));
const nodeCount = await page.$$eval(".react-flow__node-artifact", (n) => n.length);
check("blueprint: real nodes", nodeCount >= 10, `${nodeCount} nodes`);
check("blueprint: statuses have text, not only colour", /Verified|Approved/.test(await text()));
await page.click(".react-flow__node-artifact");
check("blueprint: details explain the status", await waitText(/Why “/, "details"));
await page.select('select[aria-label="Highlight"]', "selection");
await sleep(400);
await shot("07-blueprint");
await page.select('select[aria-label="Focus on a requirement"]', "REQ-2");
await sleep(600);
const focused = await page.$$eval(".react-flow__node-artifact", (n) => n.length);
check("blueprint: focus narrows the graph", focused < nodeCount, `${focused} of ${nodeCount}`);
await clickWhenReady("Compare versions");
check("blueprint: version comparison", await page.waitForSelector('select[aria-label="From version"]', { timeout: 15000 }).then(() => true).catch(() => false));
await sleep(800);
check("blueprint: comparison lists differences", /added \(\d+\)/i.test(await text()));

// 4. Verification: requirement evidence and bounded mutation testing
await go("verify");
check("verification: summary first", await waitText(/test quality \(deterministic analysis\)/i, "summary"));
const vtext = await text();
check("verification: one honest headline", /All executed tests pass|No test has run|Some executed tests fail/.test(vtext));
check("verification: properties kept apart", /Acceptance criteria with a passing test/.test(vtext) && /Injected defects detected/.test(vtext) && /Deployment validated/.test(vtext));
check("verification: test-quality analysis shown", /test quality \(deterministic analysis\)/i.test(vtext));
await clickWhenReady("^Requirements [(]");
check("verification: requirement table", await waitText(/requirement-level evidence/i, "table"));
await clickWhenReady("^Test strength");
await page.select("select", "5").catch(() => {});
check("verification: mutation testing starts", await clickWhenReady("^Run mutation testing"));
check("verification: mutation result", await waitText(/attempted mutants were detected by a failing test|No mutant could be executed/, "mutation", 240000));
await shot("08-verification");

// 5. Evidence Lab and Activity inspector
await go("evidence");
check("evidence: mock answers are labelled", await waitText(/Mock answers: proves mechanics/, "mode badge"));
check("evidence: nothing fabricated", /Not measured|Validated|Not validated/.test(await text()));
await shot("09-evidence");
await go("activity");
check("activity: operations grouped", await waitText(/agent operations/i, "inspector") && /analysing change CH-1/.test(await text()));
check("activity: budget panel", /ai budget/i.test(await text()));
await shot("10-activity");

// 6. Dark mode and a narrow window
await page.evaluate(() => document.documentElement.setAttribute("data-theme", "dark"));
await go("changes");
await shot("11-studio-dark");
await page.setViewport({ width: 900, height: 900 });
await go("blueprint");
const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
check("narrow window: no horizontal page scroll", overflow <= 1, `${overflow}px`);

check("no uncaught errors in the browser", errors.length === 0, errors.slice(0, 3).join(" | "));
await browser.close();

const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
process.exit(failed.length ? 1 : 0);
