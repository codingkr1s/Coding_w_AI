// Browser check of the page-aware Assistant (docs/ASSISTANT.md) on an isolated MOCK-mode server, no AI cost:
//   context   the context bar and the requirement focus follow the page (a focus ends when you leave P1)
//   evidence  answers name what they read ("Read from the project: …") and what was not available
//   safety    "approve …" approves nothing and names the control; a design change is a proposal card
//   input     an over-long draft and a failed send keep the text; Enter sends; axe in light and dark
//
//   WINGMAN_LLM=mock WINGMAN_WORKSPACE=<scratch> python -m uvicorn wingman.main:app --port 8021   (UI built into dist)
//   BASE=http://127.0.0.1:8021/ node scripts/assistant-check.mjs
import puppeteer from "puppeteer-core";
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const BASE = (process.env.BASE ?? "http://127.0.0.1:8021/").replace(/\/?$/, "/");
const EXE = process.env.EDGE ?? "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const OUT = process.env.OUT ?? "../docs/ux/assistant";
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
const api = async (path, method = "GET", body) => {
  const r = await fetch(`${BASE}api${path}`, { method, headers: { "Content-Type": "application/json", Origin: origin }, body: body ? JSON.stringify(body) : undefined });
  return r.json();
};
const idle = async (pid) => {
  for (let i = 0; i < 600; i++) {
    if (!(await api(`/projects/${pid}`)).busy) return;
    await sleep(400);
  }
};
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

const DESIGN = await project("Assistant check (design)", "design");
const CODE = await project("Assistant check (tests)", "tests");

const browser = await puppeteer.launch({ executablePath: EXE, headless: "new", args: ["--no-sandbox"] });
let page;
const open = async (hash, width = 1440) => {
  if (page) await page.close();
  page = await browser.newPage();
  await page.setViewport({ width, height: 950 });
  await page.goto(`${BASE}#/p/${hash}`, { waitUntil: "domcontentloaded" });
  await page.waitForSelector("button[aria-controls=assistant]");
};
const text = () => page.evaluate(() => document.body.innerText);
const panel = () => page.evaluate(() => document.querySelector("#assistant")?.innerText ?? "");
const waitPanel = (re, timeout = 30000) => page.waitForFunction((s, f) => new RegExp(s, f).test(document.querySelector("#assistant")?.innerText ?? ""), { timeout }, re.source, re.flags);
const click = (re, sel = "button", root = "body") =>
  page.evaluate((s, f, q, r) => {
    const b = [...document.querySelector(r).querySelectorAll(q)].find((x) => new RegExp(s, f).test(x.innerText || x.getAttribute("aria-label") || "") && !x.disabled);
    b?.click();
    return !!b;
  }, re.source, re.flags, sel, root);
const openAssistant = async () => {
  if (!(await page.$("#assistant"))) await page.click("button[aria-controls=assistant]");
  await page.waitForSelector("#assistant textarea");
};
const draft = () => page.$eval("#assistant textarea", (t) => t.value);
async function type(message) {
  await page.$eval("#assistant textarea", (t, v) => {
    const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set;
    setter.call(t, v);
    t.dispatchEvent(new Event("input", { bubbles: true }));
  }, message);
}
async function ask(message, pid) {
  const before = (await api(`/projects/${pid}/chat`)).length;
  await type(message);
  await page.focus("#assistant textarea");
  await page.keyboard.press("Enter");
  for (let i = 0; i < 200; i++) {
    const chat = await api(`/projects/${pid}/chat`);
    if (chat.length > before + 1 && !(await api(`/projects/${pid}`)).busy) return chat.slice(before);
    await sleep(300);
  }
  return [];
}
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
    await page.screenshot({ path: `${OUT}/${label.replace(/\W+/g, "-")}-${theme}.png` });
  }
  await page.evaluate(() => document.documentElement.setAttribute("data-theme", "light"));
}

// --- 1. requirement focus: grounded Analyst answer --------------------------------------------------------------
await open(`${CODE}/requirements`);
await page.waitForFunction(() => /Create task/.test(document.body.innerText));
check(await click(/Create task/, "button, [role=button], a"), "the first requirement opens");
await sleep(400);
check(await click(/Improve with AI/), "Improve with AI menu opens");
await sleep(200);
check(await click(/Ask something else/, "[role=menuitem]"), "Ask something else starts a focus on REQ-1");
await waitPanel(/Talking about[\s\S]*REQ-\d+/i);
let reply = await ask("Why is this requirement necessary?", CODE);
let last = reply.at(-1);
check(last?.agent === "analyst" && last.payload.sources?.includes("Requirement in focus"), `the Analyst answers with the requirement in its evidence (${last?.agent}: ${last?.payload?.sources})`);
await waitPanel(/Read from the project:[\s\S]*Requirement in focus/);
check(true, "the answer shows what it read");

// --- 2. leaving P1 ends the focus; the Tests page brings the test evidence ----------------------------------------
await page.evaluate((h) => { location.hash = h; }, `#/p/${CODE}/tests`);
await sleep(800);
check(!/Talking about/i.test(await panel()), "on P5 the requirement focus is gone (not silently reused)");
check(/P5 Tests/.test(await panel()), "the panel names the page in context");
reply = await ask("What should I look at first here?", CODE);
last = reply.at(-1);
const developerContext = reply[0]?.payload?.context ?? {};
check(developerContext.view === "tests" && !developerContext.requirement_id, `the message carries the page, no stale requirement (${JSON.stringify(developerContext)})`);
check(last?.agent === "tester" && last.payload.sources?.includes("Latest test run"), `the Tester answers from the recorded test run (${last?.agent})`);

// --- 3. code: the open file is in context and is read --------------------------------------------------------------
await page.evaluate((h) => { location.hash = h; }, `#/p/${CODE}/code`);
await page.waitForFunction(() => /In context:[\s\S]*\.py/.test(document.querySelector("#assistant")?.innerText ?? ""), { timeout: 20000 });
const file = await page.evaluate(() => [...document.querySelectorAll("#assistant [aria-label='In context'] span.font-mono")].map((s) => s.textContent)[0]);
check(!!file, `the open source file is shown in context (${file})`);
reply = await ask("How does this work?", CODE);
last = reply.at(-1);
check(last?.agent === "engineer" && (last.payload.sources ?? []).some((s) => s.includes(file)), `the Developer reads ${file} (${last?.payload?.sources})`);
await axe("assistant code answer");

// --- 4. approvals approve nothing -----------------------------------------------------------------------------------
await open(`${DESIGN}/design`);
await openAssistant();
reply = await ask("approve CH-3", DESIGN);
check(/CH-3\*\* does not exist/.test(reply.at(-1)?.text ?? ""), "approve CH-3 says that CH-3 does not exist");
reply = await ask("approve", DESIGN);
check((await api(`/projects/${DESIGN}`)).meta.phases.design.status === "review", "the design is still waiting for review (nothing approved)");
await waitPanel(/Approve design/);
check(await click(/^\s*Open Design\s*$/, "button", "#assistant"), "the reply offers the exact page to approve on");
await sleep(400);
check(await page.evaluate(() => /\/design$/.test(location.hash)), "it opens Architecture");

// --- 5. a design change is a proposal card -------------------------------------------------------------------------
const version = (await api(`/projects/${DESIGN}`)).meta.versions.design;
reply = await ask("Add a priority to tasks", DESIGN);
check(reply.at(-1)?.kind === "design_proposal", "the design change comes back as a proposal");
check((await api(`/projects/${DESIGN}`)).meta.versions.design === version, "the design is unchanged before a decision");
await waitPanel(/Accept and apply/);
await axe("assistant design proposal");
check(await click(/^\s*Reject\s*$/, "button", "#assistant"), "Reject is available");
await waitPanel(/Rejected: nothing was changed/);
check((await api(`/projects/${DESIGN}`)).meta.versions.design === version, "rejecting writes nothing");

// --- 6. input reliability ---------------------------------------------------------------------------------------------
const long = "x".repeat(8001);
await type(long);
await page.focus("#assistant textarea");
await page.keyboard.press("Enter");
await waitPanel(/limit is 8000/);
check((await draft()).length === 8001, "an over-long draft is refused before sending and kept");
await type("Why does TaskFlow store tasks on disk?");
await page.setRequestInterception(true);
const abort = (r) => (r.url().endsWith("/chat") && r.method() === "POST" ? r.abort() : r.continue());
page.on("request", abort);
await page.focus("#assistant textarea");
await page.keyboard.press("Enter");
await waitPanel(/Not sent\. Your text is kept/);
check((await draft()) === "Why does TaskFlow store tasks on disk?", "a failed send keeps the draft");
page.off("request", abort);
await page.setRequestInterception(false);

// --- 7. narrow width: overlay, no horizontal scroll ---------------------------------------------------------------------
await open(`${CODE}/tests`, 900);
await openAssistant();
check(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), "900px: no horizontal scroll with the assistant open");
await axe("assistant overlay 900");

await browser.close();
console.log(failures ? `${failures} check(s) failed` : "all checks passed");
process.exit(failures ? 1 : 0);
