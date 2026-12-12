// Browser check of the Architecture -> Change Studio continuation (mock-mode server, no AI cost):
// approve a design revision in Architecture, see "Update affected code", reach the tracked change directly, request
// the focused proposal, and see truthful states on Code, Maintenance and Tests. Regeneration needs a confirmation that
// starts no AI call by itself. Light and dark, 1440 / 1280 / 900 px, axe (serious/critical), keyboard focus.
//
//   WINGMAN_LLM=mock WINGMAN_WORKSPACE=<scratch> python -m uvicorn wingman.main:app --port 8020   (project with code,
//   tests and a design revision in review, e.g. after POST /design/fix)
//   BASE=http://127.0.0.1:5180/ PROJECT=<id> node scripts/workflow-reliability-check.mjs
import puppeteer from "puppeteer-core";
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const BASE = (process.env.BASE ?? "http://127.0.0.1:5180/").replace(/\/?$/, "/");
const EXE = process.env.EDGE ?? "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const OUT = process.env.OUT ?? "../.browser-checks/workflow";
const PID = process.env.PROJECT ?? "todo-e2e";
mkdirSync(OUT, { recursive: true });
if (!(await (await fetch(`${BASE}api/health`)).json()).mock) {
  console.error("Refusing to run: the server is not in mock mode.");
  process.exit(2);
}
const api = async (path) => (await fetch(`${BASE}api/projects/${PID}${path}`)).json();
const llmCalls = async () => (await api("/activity")).filter((e) => e.type === "llm").length;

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
const waitText = (re, timeout = 30000) => page.waitForFunction((s, f) => new RegExp(s, f).test(document.body.innerText), { timeout }, re.source, re.flags);
const click = (re, sel = "button") =>
  page.evaluate((s, f, q) => {
    const b = [...document.querySelectorAll(q)].find((x) => new RegExp(s, f).test(x.innerText) && !x.disabled);
    b?.click();
    return !!b;
  }, re.source, re.flags, sel);
const idle = async () => {
  for (let i = 0; i < 120; i++) {
    if (!(await api("")).busy) return;
    await sleep(500);
  }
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
    await page.screenshot({ path: `${OUT}/${label.replace(/\W+/g, "-")}-${theme}.png`, fullPage: true });
  }
  await page.evaluate(() => document.documentElement.setAttribute("data-theme", "light"));
}

// 1. Approve the revised design in Architecture (it has a blocking rule finding: an override reason is recorded).
const before = await api("");
check(before.meta.phases.design.status === "review", "precondition: a design revision is in review");
const callsBefore = await llmCalls();
await open(`${PID}/design`);
await waitText(/Approve design|Approve with override/);
check(await click(/^\s*(Approve design|Approve with override…)\s*$/), "Approve design opens the gate");
await page.waitForSelector("[role=dialog],[role=alertdialog]");
check(/opens one tracked code update in Changes/.test(await text()), "the gate says a tracked code update follows (no full regeneration)");
await page.evaluate(() => {
  const ta = document.querySelector("[role=dialog] textarea,[role=alertdialog] textarea");
  if (ta) {
    const set = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set;
    set.call(ta, "E2E check: reviewed the finding");
    ta.dispatchEvent(new Event("input", { bubbles: true }));
  }
});
check(await click(/Override and approve|Approve design v\d+/, "[role=dialog] button,[role=alertdialog] button"), "approval confirmed");
await idle();
await waitText(/Update affected code/);
const after = await api("");
check(after.meta.phases.design.status === "approved", "design approved");
check(after.alignment.code_state === "update_pending" && !!after.alignment.pending_change, `alignment: update pending (${after.alignment.pending_change?.id})`);
check((await llmCalls()) === callsBefore, "approving the design made no AI call");
check((await api("/changes")).filter((c) => c.source === "design_approval").length === 1, "exactly one continuation exists");
await axe("architecture approved");

// 2. The banner opens the actual tracked change (not an empty list).
const cid = after.alignment.pending_change.id;
check(await click(/Update affected code/), "Update affected code is clickable");
await waitText(new RegExp(`${cid}`));
await waitText(/Code update for an approved design/);
await waitText(/Request a focused code proposal \(1 AI call\)/);
const t = await text();
check(/approved in Architecture/.test(t), "the change shows it continues an Architecture approval");
check(/Nothing has been written/.test(t), "nothing written yet");
await axe("change continuation");

// 3. Requesting the proposal: a gate first, then exactly the Developer call; the mock returns no diff, which is shown
// truthfully (not as success), and nothing is written.
const files = (await api("/code")).files.map((f) => `${f.path}:${f.sha256}`).join();
check(await click(/Request a focused code proposal/), "request proposal opens a gate");
await page.waitForSelector("[role=dialog],[role=alertdialog]");
check(/One Developer AI call/.test(await text()), "the gate names the AI call before it happens");
check(await click(/Request a focused code proposal/, "[role=dialog] button,[role=alertdialog] button"), "proposal requested");
await idle();
await waitText(/Developer proposed no file change|Review the code diff|Code diff ready/);
check((await api("/code")).files.map((f) => `${f.path}:${f.sha256}`).join() === files, "no file was written before a diff approval");

// 4. Code page: banner, regenerate needs a confirmation with scope; cancelling makes no AI call.
for (const width of [1440, 1280, 900]) {
  await open(`${PID}/code`, width);
  await waitText(/Regenerate/);
  check(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), `${width}px code: no horizontal scroll`);
}
check(/Design v\d+ approved|code built from design/.test(await text()), "code page shows the design/code relation");
const callsBeforeDialog = await llmCalls();
check(await click(/Regenerate…/), "Regenerate opens a confirmation");
await page.waitForSelector("[role=dialog],[role=alertdialog]");
await waitText(/May be rewritten/i);
const dialog = await text();
check(/AI calls/.test(dialog) && /test files? stay as they are/.test(dialog), "the confirmation lists AI calls and the effect on tests");
check(/Recommended: update only the affected code/.test(dialog), "the focused update is recommended first");
const focused = await page.evaluate(() => document.activeElement?.closest("[role=dialog],[role=alertdialog]") !== null);
check(focused, "focus is inside the dialog");
await page.keyboard.press("Escape");
await sleep(300);
check(!(await page.$("[role=dialog],[role=alertdialog]")), "Escape closes the dialog");
check((await llmCalls()) === callsBeforeDialog, "opening and cancelling the regeneration made no AI call");
await axe("code update pending");

// 5. Maintenance: the drift result belongs to the current versions; the pending change is linked.
await open(`${PID}/maintenance`);
await waitText(/Maintenance/);
await sleep(800);
const m = await text();
check(!/Scan required/.test(m), "drift is current after the approval (no stale scan)");
check(new RegExp(cid).test(m), "maintenance links the pending change");
check(!/Code and design are in sync/.test(m), "maintenance does not claim 'in sync'");

// 6. Tests: regenerating needs a dialog that describes what happens to existing files; while the code is out of date
// (not approved) the suite cannot be regenerated at all, and the next step is the code update, not new tests.
await open(`${PID}/tests`);
await waitText(/Regenerate tests…/);
const regenDisabled = await page.evaluate(() => [...document.querySelectorAll("button")].find((b) => /Regenerate tests…/.test(b.innerText))?.disabled);
if (regenDisabled) {
  check((await api("")).meta.phases.code.status !== "approved", "regenerate tests is disabled while the code is not approved");
} else {
  check(await click(/Regenerate tests…/), "regenerate tests opens a dialog");
  await page.waitForSelector("[role=dialog],[role=alertdialog]");
  await waitText(/retired to maintenance\/retired-tests/);
  check(true, "the dialog says generated files are retired, not left as duplicates");
  await page.keyboard.press("Escape");
}
await axe("tests");

await browser.close();
console.log(failures ? `${failures} check(s) failed` : "all checks passed");
process.exit(failures ? 1 : 0);
