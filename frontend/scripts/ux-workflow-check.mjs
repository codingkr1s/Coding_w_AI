// Browser check of the UX & workflow refinement (eight reported problems, scenarios A–L where a browser is needed).
//
// Runs only against a server in mock mode whose workspace holds COPIES of projects (the check applies one code edit
// and generates code in a new project). It never runs against a real-model server and never spends AI budget.
//
//   WINGMAN_LLM=mock WINGMAN_WORKSPACE=<copy> python -m uvicorn wingman.main:app --port 8020
//   BASE=http://127.0.0.1:8020/ node scripts/ux-workflow-check.mjs
//
// Expected projects in the workspace: "library" (approved design, code, CH-1 and CH-2 as recorded) and
// "library-review" (the same, with the design back in review and two long AI findings).
import puppeteer from "puppeteer-core";
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const BASE = (process.env.BASE ?? "http://127.0.0.1:8020/").replace(/\/?$/, "/");
const EXE = process.env.EDGE ?? "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const OUT = process.env.OUT ?? "../.browser-checks/workflow-refinement";
mkdirSync(OUT, { recursive: true });

const api = async (path, init) => {
  const r = await fetch(`${BASE}api/${path}`, init);
  if (!r.ok) throw new Error(`${path}: ${r.status} ${await r.text()}`);
  return r.json();
};
const post = (path, body = {}) => api(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });

const health = await api("health");
if (!health.mock) {
  console.error("Refusing to run: the server is not in mock mode.");
  process.exit(2);
}

let failures = 0;
const check = (ok, label) => {
  console.log(`${ok ? "ok  " : "FAIL"} ${label}`);
  if (!ok) failures++;
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function idle(id, timeout = 60000) {
  const start = Date.now();
  while (Date.now() - start < timeout) {
    if (!(await api(`projects/${id}`)).busy) return;
    await sleep(200);
  }
  throw new Error(`${id} still busy`);
}

const browser = await puppeteer.launch({ executablePath: EXE, headless: "new", args: ["--no-sandbox"] });
let page = await browser.newPage();
await page.setViewport({ width: 1440, height: 950 });
const text = () => page.evaluate(() => document.body.innerText);
const waitText = async (re, timeout = 15000) => {
  try {
    await page.waitForFunction((src, flags) => new RegExp(src, flags).test(document.body.innerText), { timeout }, re.source, re.flags);
  } catch (e) {
    await page.screenshot({ path: `${OUT}/zz-timeout.png` });
    console.log("timeout waiting for", re, "at", page.url());
    throw e;
  }
};
const clickText = (selector, re) => page.evaluate((sel, src, flags) => {
  const el = [...document.querySelectorAll(sel)].find((x) => new RegExp(src, flags).test(x.innerText ?? x.textContent));
  if (!el) return false;
  el.click();
  return true;
}, selector, re.source, re.flags);
// A fresh tab per screen: no live-update connection of an earlier screen can hold up the next one.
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
    const violations = await page.evaluate(async () => {
      // eslint-disable-next-line no-undef
      const r = await axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] } });
      return r.violations.filter((v) => v.impact === "serious" || v.impact === "critical").map((v) => `${v.id}(${v.nodes.length}): ${v.nodes[0]?.target}`);
    });
    check(violations.length === 0, `axe ${theme} ${label} ${violations.join("; ")}`);
  }
  await page.evaluate(() => document.documentElement.setAttribute("data-theme", "light"));
}

// ---------------------------------------------------------------- 1. project creation dialog
for (const [w, h] of [[1440, 950], [768, 1000], [390, 844]]) {
  await page.setViewport({ width: w, height: h });
  await page.goto("about:blank");
  await page.goto(BASE, { waitUntil: "domcontentloaded" });
  await waitText(/New project/);
  await clickText("button", /New project/);
  await waitText(/Create a new project/);
  await page.type("#np-desc", "A small library: members borrow and return books, librarians manage the catalogue.");
  const btn = await page.evaluate(() => {
    const b = [...document.querySelectorAll("button")].find((x) => /Create project/.test(x.innerText));
    if (!b) return null;
    const r = b.getBoundingClientRect();
    return { h: r.height, oneLine: b.scrollWidth <= b.clientWidth + 1 && r.height <= 44, focusInDialog: !!document.activeElement?.closest("[role=dialog]") };
  });
  check(!!btn && btn.oneLine, `1: "Create project" stays on one line at ${w}px (height ${btn?.h})`);
  check(!!btn?.focusInDialog, `1: focus is inside the dialog at ${w}px`);
  check(!/Start with the Analyst/.test(await text()), `1: no internal agent wording on the primary action at ${w}px`);
  await page.screenshot({ path: `${OUT}/01-new-project-${w}.png` });
  if (w === 1440) await axe("new project dialog");
  await page.keyboard.press("Escape");
  await sleep(200);
  check(!/Create a new project/.test(await text()), `1: Escape closes the dialog at ${w}px`);
}
await page.setViewport({ width: 1440, height: 950 });

// ---------------------------------------------------------------- 2. requirements: By topic / All (scenario A)
await open("library/requirements");
await waitText(/By topic/);
// Rows of the list (the first level shows titles, not ids): every row ends with its number of criteria.
const listedIds = () => page.evaluate(() => [...document.querySelectorAll("ul li > button")].filter((b) => /\d+ criteri(a|on)/.test(b.innerText)).map((b) => b.innerText));
await clickText("button", /^All$/);
await sleep(300);
const allIds = await listedIds();
check(allIds.length === 25, `A: "All" lists all 25 requirements (${allIds.length})`);
await page.screenshot({ path: `${OUT}/02-requirements-all.png` });
await clickText("button", /^By topic$/);
await sleep(200);
await clickText("button", /Expand all/);
await sleep(200);
const topicRows = await page.evaluate(() => document.querySelectorAll("ul ul li button").length);
check(topicRows === 25, `A: "By topic" with every group open shows 25 (${topicRows})`);
await clickText("button", /^All$/);
await sleep(200);
check((await listedIds()).length === 25, "A: switching back to All after expanding topics still lists all 25");
await page.evaluate(() => [...document.querySelectorAll("ul li > button")].find((b) => /Return a copy by barcode/.test(b.innerText))?.click());
await waitText(/All requirements/);
check(/5 of 25/.test(await text()) && /Return a copy by barcode/.test(await text()), "A: a requirement opens from the All view (5 of 25)");

// ---------------------------------------------------------------- 4. navigation: one Architecture workspace
await open("library/design");
await waitText(/Explore design/);
const rail = await page.$$eval("nav[aria-label=Project] button", (bs) => bs.map((b) => b.getAttribute("aria-label") ?? b.innerText));
check(rail.some((l) => /^P2–P3 Architecture/.test(l)), "4: one rail entry 'P2–P3 Architecture'");
check(!rail.some((l) => /Refinement/.test(l)), "4: no separate 'Refinement' destination");
// The version label comes from the history, which loads a moment after the page.
const labelled = await page.waitForFunction(() => /Design v\d+ · (original design|revision|changed by|repaired|restored|edited)/.test(document.body.innerText), { timeout: 10000 }).then(() => true, () => false);
check(labelled, "4/C: the header says which design version and whether it is the original or a revision");
await open("library/review");
await waitText(/Request a change to the architecture/);
check(await page.evaluate(() => document.querySelector("[role=tab][aria-selected=true]")?.textContent?.includes("Review & refine")), "4: an old P3 link (#/…/review) opens 'Review & refine'");
check(/Plan this change/.test(await text()) && /contract for the code/.test(await text()), "C: approved design: a change becomes a plan (P3 semantics kept)");
await page.screenshot({ path: `${OUT}/04-architecture-review.png` });
await clickText("[role=tab]", /Revisions/);
await waitText(/original design/);
check(/v1/.test(await text()) && /original design/.test(await text()), "4: Revisions lists the versions, v1 as the original design");
await page.screenshot({ path: `${OUT}/04-architecture-revisions.png` });

// ---------------------------------------------------------------- 3. design review readability (scenario B)
await open("library-review/review");
await waitText(/REQ-16 requires deleting a book/);
let t = await text();
check(/REQ-16 requires deleting a book to also remove its copies, but BookRepository\.delete only removes the book row/.test(t), "B: the AI finding's title is a full clause, not cut mid-word");
check(!/BookRepository\.delete on…/.test(t), "B: no truncated '…' title");
check(/use cases? without a sequence diagram/.test(t) && /\d+ findings/.test(t), "B: repeated rule notes are grouped into one problem");
check(/uses the AI budget/.test(t), "B: the AI action says it uses the AI budget");
const header = await page.$$eval("button", (bs) => bs.map((b) => ({ t: b.innerText.trim(), primary: b.className.includes("--accent") })));
check(header.some((b) => b.primary && /Resolve design issues/.test(b.t)) && !header.some((b) => b.primary && /^Approve design/.test(b.t)), "B: with a blocking finding, resolving is the primary action");
check(/Ask the Architect/.test(t) && /Request a change to the architecture/.test(t), "C: design in review: the Architect revises it directly");
await page.screenshot({ path: `${OUT}/03-review-compact.png` });
await page.evaluate(() => [...document.querySelectorAll("[data-group^='ai-review:L1'] button")].find((b) => /Show full finding/.test(b.innerText))?.click());
await waitText(/Suggested resolution/);
t = await text();
check(/Original finding/.test(t) && /CopyRepository\.delete_by_book/.test(t) && /Affected UML elements/.test(t) && /Relevant requirements/.test(t), "B: the expanded finding shows the original text, requirement, UML elements and the resolution");
check(/not re-checked automatically/.test(t), "B: verification implications are stated");
await page.screenshot({ path: `${OUT}/03-review-expanded.png` });
await axe("design review");

// ---------------------------------------------------------------- 6. UML viewer (scenario E)
await open("library/design");
await waitText(/Explore design/);
await clickText("button", /^Classes/);
await page.waitForSelector(".diagram-canvas svg", { timeout: 20000 });
await sleep(400);
const zoom = () => page.evaluate(() => Number(document.querySelector("[aria-label$=' percent']")?.textContent?.replace("%", "")));
const z0 = await zoom();
check(z0 >= 70, `E: the 3104px class diagram opens at a readable ${z0}% (not shrunk to fit)`);
check(/Large diagram: shown at a readable size/.test(await text()), "E: the viewer says it is showing a readable part of a large diagram");
const frame = await page.evaluate(() => {
  const r = document.querySelector("[role=region][aria-label$='F to fit.']");
  return r ? { sw: r.scrollWidth, cw: r.clientWidth } : null;
});
check(!!frame && frame.sw > frame.cw, "E: the large diagram can be panned (it is wider than the frame)");
const pageScroll = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
check(pageScroll, "E: no horizontal page scroll");
await page.screenshot({ path: `${OUT}/06-uml-readable.png` });
await clickText("button", /Fit/);
await sleep(200);
const zFit = await zoom();
check(zFit < z0, `E: 'Fit' shows the whole diagram (${zFit}%)`);
await clickText("button", /^100%$/);
await sleep(200);
check((await zoom()) === 100, "E: '100%' returns to actual size");
// drag to pan
const before = await page.evaluate(() => document.querySelector("[role=region][aria-label$='F to fit.']").scrollLeft);
const box = await (await page.$("[role=region][aria-label$='F to fit.']")).boundingBox();
await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
await page.mouse.down();
await page.mouse.move(box.x + box.width / 2 - 200, box.y + box.height / 2, { steps: 5 });
await page.mouse.up();
const after = await page.evaluate(() => document.querySelector("[role=region][aria-label$='F to fit.']").scrollLeft);
check(after > before, `E: dragging pans the diagram (${before} → ${after})`);
await clickText("button", /Expand/);
await sleep(300);
const expanded = await page.evaluate(() => {
  const d = document.querySelector("[role=dialog][aria-label$='expanded']");
  const r = d?.getBoundingClientRect();
  return r ? Math.round(r.width) === window.innerWidth && Math.round(r.height) === window.innerHeight : false;
});
check(expanded, "E: Expand covers the whole screen (also the assistant)");
await page.screenshot({ path: `${OUT}/06-uml-expanded.png` });
await page.keyboard.press("Escape");
await sleep(200);
check(!(await page.$("[role=dialog][aria-label$='expanded']")), "E: Escape returns to the normal view");
await clickText("button", /^Use cases/);
await page.waitForSelector(".diagram-canvas svg", { timeout: 20000 });
await sleep(300);
check((await zoom()) === 100, "E: the tall use-case diagram opens at 100% (readable; scrolls vertically)");

// ---------------------------------------------------------------- 5. assistant (scenario D)
await open("library/design");
await waitText(/Explore design/);
await clickText("button", /Assistant/);
await waitText(/Ask a question or describe a change|Show status updates|status update/);
t = await text();
check(!/This view \(/.test(t) && !/Full history \(/.test(t), "D: no competing 'This view' / 'Full history' tabs");
check(!/Why this architecture\?/.test(t) && !/Alternative for persistence\?/.test(t), "D: no generic suggested questions");
const count = () => page.evaluate(() => document.querySelectorAll("[role=log] > *").length);
const n1 = await count();
await page.evaluate(() => [...document.querySelectorAll("nav[aria-label=Project] button")].find((b) => /^P4 Code/.test(b.getAttribute("aria-label") ?? ""))?.click());
await sleep(500);
const n2 = await count();
await page.evaluate(() => [...document.querySelectorAll("nav[aria-label=Project] button")].find((b) => /Verification/.test(b.getAttribute("aria-label") ?? b.innerText))?.click());
await sleep(500);
const n3 = await count();
check(n1 === n2 && n2 === n3 && n1 > 0, `D: the same conversation in Design, Code and Verification (${n1}/${n2}/${n3})`);
await page.evaluate(() => document.querySelector("[aria-label='Assistant options']")?.click());
await waitText(/Show status updates/);
check(true, "D: status updates are an option in the assistant menu");
await page.keyboard.press("Escape");
await page.screenshot({ path: `${OUT}/05-assistant.png` });
await open("library/design");
await waitText(/Explore design/);
await clickText("button", /^Classes/);
await page.waitForSelector(".diagram-canvas svg a", { timeout: 20000 });
await (await page.$(".diagram-canvas svg a")).click();
await sleep(300);
await clickText("button", /Assistant/);
await sleep(400);
check(/Explain (class|component|actor)? ?\w+/.test(await text()), "D: selecting an element offers 'Explain …' (no AI call until clicked)");

// ---------------------------------------------------------------- 8. Change Studio: CH-1 / CH-2 as recorded (history kept)
await open("library/changes");
await waitText(/CH-1/);
await clickText("nav[aria-label=Changes] button", /CH-1/);
await waitText(/Applied: design v6/);
t = await text();
check(/Applied · not tested/.test(t), "F/CH-1: list and detail say 'Applied · not tested', not just 'Completed'");
check(/No code file was changed/.test(t) && /Behavioural tests were not run/.test(t), "CH-1: the evidence says the file was not changed and nothing was tested");
await page.screenshot({ path: `${OUT}/08-ch1-evidence.png` });
await clickText("nav[aria-label=Changes] button", /CH-2/);
await waitText(/There are no generated tests yet\. Nothing was changed/);
t = await text();
const ch2Buttons = await page.$$eval("button", (bs) => bs.map((b) => b.innerText.trim()));
check(!ch2Buttons.includes("Try again") && !ch2Buttons.some((b) => /without cached answers/.test(b)), "G: no retry buttons for a missing prerequisite");
check(ch2Buttons.includes("Open Testing") && ch2Buttons.includes("Choose another kind of change") && ch2Buttons.includes("Dismiss"), "G: specific next steps are offered");
check(/Blocked/.test(t), "CH-2 is shown as blocked");
await page.screenshot({ path: `${OUT}/08-ch2-blocked.png` });
await axe("change studio (blocked)");

// Same request, re-routed as a code edit: deterministic diff from the real file, approval, applied, verified on disk.
await clickText("button", /Choose another kind of change/);
await waitText(/How should Wingman handle this request/);
await clickText("button", /Edit code/);
await waitText(/Review the edit below/, 30000);
t = await text();
check(/\+\{# this is a test #\}/.test(t), "G/H: the diff adds '{# this is a test #}' as line 2 of the real login.html");
check(/Prepared without AI/.test(t), "G: a comment with given text is prepared without an AI call");
check(/Asked to close verification gaps/.test(t) && /Changed the kind of change/.test(t), "I: CH-2's history is kept; the re-routing is a new step");
await page.screenshot({ path: `${OUT}/08-ch2-edit-diff.png` });
await clickText("button", /^Apply the edit/);
await waitText(/Apply the edit to/);
await page.screenshot({ path: `${OUT}/08-edit-gate.png` });
await page.evaluate(() => [...document.querySelectorAll("[role=dialog] button")].find((b) => /^Apply the edit/.test(b.innerText))?.click());
await waitText(/File edit applied|Verification failed|verification found problems/, 120000);
t = await text();
check(/The changed lines were verified on disk|not the approved text/.test(t), "L: after applying, the file content is checked on disk");
check(!/Applied and verified: the tests pass/.test(t), "L: no claim of behavioural verification without passing tests");
const copyFile = await api("projects/library/code/file?path=" + encodeURIComponent("library_management_system/templates/login.html")).catch(() => null);
check(!copyFile || /\{# this is a test #\}/.test(copyFile.content), "G: the copy's login.html now holds the comment");
await page.screenshot({ path: `${OUT}/08-edit-applied.png` });

// ---------------------------------------------------------------- 8. new change form: intent first
await open("library/changes");
await waitText(/New change/);
await clickText("button", /New change/);
await waitText(/What would you like to change/);
const typeRequest = async (value) => {
  await page.$eval("#change-text", (el) => { el.value = ""; });
  await page.click("#change-text", { clickCount: 3 });
  await page.keyboard.press("Backspace");
  await page.type("#change-text", value);
  await sleep(700);
  return text();
};
t = await typeRequest("Add a comment saying 'this is a test'.");
check(/Suggested action\s*Edit code/.test(t) && !/Suggested action\s*Test improvement/.test(t), "H: 'Add a comment saying this is a test' is suggested as Edit code");
t = await typeRequest("Add a comment at the top of logon.html saying hi");
check(/logon\.html was not found/.test(t) && /login\.html/.test(t), "I: a missing file is explained and similar files are offered");
check(await page.evaluate(() => [...document.querySelectorAll("button")].find((b) => /Prepare the edit/.test(b.innerText))?.disabled), "I: nothing can be submitted for a file that does not exist");
await page.screenshot({ path: `${OUT}/08-missing-file.png` });
t = await typeRequest("Add tests covering missing acceptance criteria.");
check(/Suggested action\s*Test improvement/.test(t), "J: a real test request is suggested as Test improvement");
t = await typeRequest("Users should be able to reserve a book that is on loan.");
check(/Feature or requirement/.test(t), "a behaviour change is suggested as a feature/requirement");
await page.setViewport({ width: 390, height: 844 });
await sleep(300);
check(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), "responsive: no horizontal scroll in the Change Studio at 390px");
await page.screenshot({ path: `${OUT}/08-new-change-390.png`, fullPage: true });
await page.setViewport({ width: 1440, height: 950 });

// ---------------------------------------------------------------- 7. code generation status (scenario F)
const project = await post("projects", { name: "Gen check", description: "A simple to-do app for myself." });
const id = project.id;
await idle(id);
await post(`projects/${id}/answers`, { answers: [] });
await idle(id);
await post(`projects/${id}/approve`, { phase: "requirements" });
await idle(id);
await post(`projects/${id}/approve`, { phase: "design", override_reason: "UI check on mock data" });
await idle(id);
await open(`${id}/code`);
await waitText(/Ready to generate application|Generate code/);
check(/Ready to generate/.test(await text()), "F: before generation: 'Ready to generate'");
await clickText("button", /Generate code/);
await waitText(/Generating your application/, 8000);
t = await text();
check(/Generating your application/.test(t) && !/Ready to generate/.test(t), "F: during generation the main panel says 'Generating your application'");
check(!(await page.$$eval("button", (bs) => bs.some((b) => /^Generate code/.test(b.innerText.trim())))), "F: the Generate button is not offered while generating");
await page.screenshot({ path: `${OUT}/07-generating.png` });
await page.reload({ waitUntil: "domcontentloaded" });
// Sample the screen while it loads and settles: it may say "loading", "generating" or "done", never "Ready to generate".
let wrong = false;
let settled = false;
for (let i = 0; i < 40 && !settled; i++) {
  const now = await text();
  if (/Ready to generate/.test(now)) wrong = true;
  settled = /Generating your application/.test(now) || /Approve code|Review \d+ issue|source files/.test(now);
  await sleep(100);
}
check(settled && !wrong, "F: after a reload the state is still truthful (generating, or done; never 'Ready to generate')");
await waitText(/source files/, 60000);
t = await text();
check(!/Ready to generate/.test(t) && /Approve code|Review \d+ issue/.test(t), "F: after completion: review actions instead of the Generate button");
await page.screenshot({ path: `${OUT}/07-code-ready.png` });

await browser.close();
console.log(failures ? `\n${failures} check(s) failed` : "\nall checks passed");
process.exit(failures ? 1 : 0);
