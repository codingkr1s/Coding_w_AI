// Browser journey for the Requirements experience. Optional tool, not part of `npm test`.
//
//   npm i --no-save puppeteer-core            (any Chromium: set EDGE=path\to\msedge.exe or chrome.exe)
//   WINGMAN_LLM=mock WINGMAN_WORKSPACE=<scratch dir> uvicorn wingman.main:app --port 8020   (in backend/)
//   BASE=http://127.0.0.1:8020/ node scripts/browser-smoke.mjs
//   SHOTS=docs/redesign/requirements node scripts/browser-smoke.mjs        (also saves screenshots)
//
// It REFUSES to run unless the server reports mock mode, so no AI call can be made. It creates its own project in
// the server's workspace and walks it from the idea to an approved and then re-opened requirements document.
import puppeteer from "puppeteer-core";

const BASE = (process.env.BASE ?? "http://127.0.0.1:8020/").replace(/\/?$/, "/");
const EXE = process.env.EDGE ?? "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const SHOTS = process.env.SHOTS;

const results = [];
const check = (name, ok, detail = "") => {
  results.push({ name, ok });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? "  (" + detail + ")" : ""}`);
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const api = async (path, init) => (await fetch(`${BASE}api/${path}`, init)).json();
const post = (path, body = {}) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

const health = await api("health");
if (!health.mock) {
  console.error("Refusing to run: the server is not in mock mode (start it with WINGMAN_LLM=mock).");
  process.exit(2);
}

const browser = await puppeteer.launch({ executablePath: EXE, headless: "new", args: ["--no-sandbox"] });
const page = await browser.newPage();
await page.setViewport({ width: 1440, height: 900 });
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
page.on("console", (m) => m.type() === "error" && errors.push(m.text().slice(0, 160)));

const text = () => page.evaluate(() => document.body.innerText);
const waitFor = async (fn, what, ms = 15000) => {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    if (await page.evaluate(fn).catch(() => false)) return true;
    await sleep(150);
  }
  console.log(`  (timed out waiting for ${what})`);
  return false;
};
const clickBtn = (src, root = "document") =>
  page.evaluate(
    (s, r) => {
      const scope = r === "document" ? document : document.querySelector(r);
      const re = new RegExp(s);
      const el = [...(scope?.querySelectorAll("button, a, [role=menuitem], [role=radio]") ?? [])].find((b) => re.test(b.textContent.trim()) && !b.disabled);
      el?.click();
      return !!el;
    },
    src,
    root,
  );
/** Click once the button exists and is enabled (the UI learns that the agents are idle through an event stream). */
const clickWhenReady = async (src, root = "document", ms = 8000) => {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    if (await clickBtn(src, root)) return true;
    await sleep(200);
  }
  console.log(`  (button not ready: ${src})`);
  return false;
};
const shot = async (name) => SHOTS && (await page.screenshot({ path: `${SHOTS}/${name}.png` }));
const open = async (hash) => {
  await page.goto("about:blank");
  await page.goto(BASE, { waitUntil: "domcontentloaded" });
  if (hash) await page.evaluate((h) => { location.hash = h; }, hash);
  await sleep(1800);
};
const meta = async (id) => (await api(`projects/${id}`)).meta;
const reqs = async (id) => api(`projects/${id}/requirements`);
const idle = async (id) => {
  for (let i = 0; i < 80; i++) {
    if (!(await api(`projects/${id}`)).busy) return;
    await sleep(200);
  }
};

// ---------------------------------------------------------------- 1. dashboard, theme
await open("");
let t = await text();
// An empty workspace shows the onboarding page instead of the project list; both are a loaded dashboard.
await page.waitForFunction(() => /Projects|From a rough idea/.test(document.body.innerText), { timeout: 15000 }).catch(() => null);
t = await text();
check("dashboard loads", /Projects|From a rough idea/.test(t));
check("light theme is the default", (await page.evaluate(() => document.documentElement.dataset.theme)) === "light");
await page.click('button[aria-label^="Switch to dark"]');
await sleep(250);
check("theme toggle switches to dark", (await page.evaluate(() => document.documentElement.dataset.theme)) === "dark");
await page.evaluate(() => localStorage.setItem("wingman-theme", "light"));

// ---------------------------------------------------------------- 2. new project -> clarification (step 2)
const created = await post("projects", { name: `Smoke ${Date.now() % 100000}`, description: "A small to-do app for one person, with due dates." });
const id = created.id;
await idle(id);
await page.evaluate(() => localStorage.removeItem("wingman-agents-open"));
await open(`#/p/${id}/requirements`);
t = await text();
check("title and four steps are shown while clarifying", /What should your application do\?/.test(t) && /Understand your idea/.test(t) && /Clarify details/.test(t) && /Review requirements/.test(t) && /Approve and continue/.test(t));
check("one question is in focus with a visible default", /Question 1 of/.test(t) && /If you skip/.test(t));
check("the agent panel is closed during clarification", !(await page.$('aside[aria-label="Assistant"]')));
await shot("01-clarify");
await page.keyboard.press("1");
await sleep(200);
await clickBtn("^Next");
await sleep(200);
check("a question can be answered with the keyboard and the flow advances", /Question 2 of/.test(await text()));
await clickBtn("Skip all questions and use every default");
await waitFor(() => /has prepared/.test(document.body.innerText), "requirements", 20000);
await idle(id);
await sleep(500);

// ---------------------------------------------------------------- 3. review step: overview, groups
t = await text();
const n = (await reqs(id)).document.requirements.length;
check("review state explains itself in one sentence", new RegExp(`has prepared ${n} requirements?`).test(t) && /approve when you're ready/.test(t));
check("agent panel stays closed while reviewing", !(await page.$('aside[aria-label="Assistant"]')));
check("exactly one primary action in the header", (await page.$$eval("header button", (bs) => bs.filter((b) => /Approve requirements/.test(b.textContent)).length)) === 1);
check("no REQ ids on the first level", !/REQ-\d+/.test(await page.$eval("main", (m) => m.innerText)));
await shot("02-overview");
await clickBtn("^All$");
await sleep(200);
await clickBtn("^(Expand all)$").catch(() => {});
const rows = await page.$$eval("main ul ul li button, main ul > li > ul button", (b) => b.length);
check("every requirement is reachable from the list", rows >= n, `${rows} rows for ${n} requirements`);
await clickBtn("^By topic$");

const callsReview = (await meta(id)).cost.calls;
await open(`#/p/${id}/design`);
await open(`#/p/${id}/requirements`);
await page.setViewport({ width: 1440, height: 900 });
check("navigating around makes no AI call", (await meta(id)).cost.calls === callsReview, `calls ${callsReview}`);

// ---------------------------------------------------------------- 4. detail, manual edit
await clickBtn("Expand all");
await sleep(200);
await page.evaluate(() => (document.querySelector("main ul ul li button") ?? document.querySelector("main li li button"))?.click());
await sleep(400);
t = await text();
check("opening a requirement shows criteria, edit manually and improve with AI", /How we will know it works/i.test(t) && /Edit manually/.test(t) && /Improve with AI/.test(t));
check("technical details are collapsed until asked for", !/Document version/.test(t));
await clickBtn("Technical details");
await sleep(200);
check("technical details show id, source and version on request", /Document version/.test(await text()) && /Where it came from/.test(await text()));
await shot("03-detail");
const callsEdit = (await meta(id)).cost.calls;
await clickBtn("Edit manually");
await sleep(300);
check("manual edit opens an inline form", !!(await page.$("#rq-title")));
await page.focus("#rq-title");
await page.keyboard.down("Control");
await page.keyboard.press("a");
await page.keyboard.up("Control");
await page.keyboard.type("Renamed by hand");
await clickBtn("^Save$");
await sleep(900);
check("manual edit is saved without any AI call", /Renamed by hand/.test(await text()) && (await meta(id)).cost.calls === callsEdit);

// ---------------------------------------------------------------- 5. improve with AI (context + proposal)
const v0 = (await reqs(id)).version;
await clickBtn("Improve with AI");
await sleep(250);
t = await text();
check("the AI menu says what each choice returns", /Nothing changes\./.test(t) && /proposal to accept or reject/.test(t));
await shot("04-ai-menu");
await clickBtn("Suggest a clearer version");
await waitFor(() => /Accept change/.test(document.body.innerText), "suggestion", 15000);
await idle(id);
check("improve with AI opens the assistant on that requirement", !!(await page.$('aside[aria-label="Assistant"]')) && /Talking about/i.test(await text()));
check("the suggestion is only a proposal: version unchanged", (await reqs(id)).version === v0);
check("the model received the real requirement", (await api(`projects/${id}/chat`)).some((m) => m.role === "developer" && m.payload?.context?.requirement_id));
await shot("05-suggestion");
await clickBtn("Accept change", "main");
await sleep(900);
check("accepting applies the change as a new version", (await reqs(id)).version === v0 + 1);

await clickWhenReady("Explain this requirement", 'aside[aria-label="Assistant"]');
await waitFor(() => /\(mock\)/.test(document.querySelector("aside")?.innerText ?? ""), "explanation", 15000);
await idle(id);
check("explain answers in the panel and changes nothing", (await reqs(id)).version === v0 + 1);

// reject path
await clickWhenReady("Suggest a clearer version", 'aside[aria-label="Assistant"]');
await waitFor(() => /Reject/.test(document.body.innerText), "second suggestion", 15000);
await idle(id);
await clickBtn("^Reject", "main");
await sleep(700);
check("rejecting changes nothing", (await reqs(id)).version === v0 + 1 && (await reqs(id)).suggestions.at(-1).status === "rejected");
await page.click('button[aria-label^="Hide the agent panel"]').catch(() => {});

// ---------------------------------------------------------------- 6. AI review
await clickBtn("All requirements");
await sleep(300);
await clickBtn("Review");
await sleep(300);
t = await text();
check("an unreviewed document is shown as not reviewed", /Not reviewed yet/.test(t) && !/No issues found/.test(t));
const callsPreReview = (await meta(id)).cost.calls;
await shot("06-review-before");
await clickBtn("Review requirements with AI");
await waitFor(() => /open finding/.test(document.body.innerText), "review result", 20000);
await idle(id);
check("the AI review reports findings with an explanation", /open finding/.test(await text()) && /Proposed change/.test(await text()));
await shot("07-review-findings");
const vR = (await reqs(id)).version;
await clickBtn("Apply this change");
await sleep(900);
check("applying a finding creates a new version", (await reqs(id)).version === vR + 1);
check("the review is marked as older than the document", /changed after this review/.test(await text()) || (await reqs(id)).ai_review.requirements_version < (await reqs(id)).version);
void callsPreReview;

// ---------------------------------------------------------------- 7. approve
await clickBtn("^Approve requirements$");
await sleep(400);
t = await text();
check("the approval dialog shows counts, assumptions and what happens next", /Approve \d+ requirements\?/.test(t) && /What happens next/.test(t) && /Architect/.test(t));
await shot("08-approve-dialog");
await page.keyboard.press("Escape");
await sleep(250);
check("Escape closes the dialog without approving", (await meta(id)).phases.requirements.status !== "approved");
await clickBtn("^Approve requirements$");
await sleep(300);
await clickBtn("Approve and continue");
await waitFor(() => /Approved as version/.test(document.body.innerText), "approved state", 20000);
await idle(id);
await sleep(600);
check("approval shows a clear success state with the way forward", /Approved as version/.test(await text()) && /Continue to Design/.test(await text()));
check("the design phase started", ["review", "approved", "active"].includes((await meta(id)).phases.design.status));
await shot("09-approved");

// ---------------------------------------------------------------- 8. change after approval
await clickBtn("Expand all");
await page.evaluate(() => (document.querySelector("main ul ul li button") ?? document.querySelector("main li li button"))?.click());
await sleep(400);
await clickBtn("Edit manually");
await sleep(300);
check("editing approved requirements asks first and explains the consequence", !!(await page.$('[role="alertdialog"]')) && /out of date/.test(await text()));
await shot("10-reopen");
await clickBtn("^Cancel$", '[role="alertdialog"]');
await sleep(250);
check("cancelling leaves everything approved", (await meta(id)).phases.requirements.status === "approved");
await clickBtn("Edit manually");
await sleep(250);
await clickBtn("Edit anyway");
await sleep(300);
await page.focus("#rq-title");
await page.keyboard.down("Control");
await page.keyboard.press("a");
await page.keyboard.up("Control");
await page.keyboard.type("Changed after approval");
await clickBtn("^Save$");
await sleep(1000);
const after = await meta(id);
check("a change after approval reopens the review", after.phases.requirements.status === "review");
check("the design is marked out of date", after.phases.design.status === "stale");
await clickBtn("All requirements");
await sleep(300);
t = await text();
check("the page says the approval was reopened", /changed requirements that were approved/.test(t) || /earlier version/.test(t));
await shot("11-reopened");

// ---------------------------------------------------------------- 9. existing project, blueprint, responsive
await page.evaluate(() => localStorage.setItem("wingman-theme", "dark"));
await open(`#/p/${id}/requirements`);
check("dark theme works on the new page", (await page.evaluate(() => document.documentElement.dataset.theme)) === "dark");
await shot("12-dark");
await page.evaluate(() => localStorage.setItem("wingman-theme", "light"));
await open(`#/p/${id}/blueprint`);
// The blueprint is loaded on demand and its data can take a few seconds: wait for it instead of a fixed pause.
const blueprint = await page.waitForFunction(() => document.querySelectorAll("button[aria-pressed]").length > 3, { timeout: 15000 }).then(() => true, () => false);
check("the Living Blueprint still renders", blueprint);

await page.setViewport({ width: 390, height: 844 });
await open(`#/p/${id}/requirements`);
check("no horizontal scroll on a phone (overview)", await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
await shot("13-mobile");
await clickBtn("Expand all");
await page.evaluate(() => (document.querySelector("main ul ul li button") ?? document.querySelector("main li li button"))?.click());
await sleep(400);
check("no horizontal scroll on a phone (detail)", await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
await shot("14-mobile-detail");

check("no console or page errors", errors.length === 0, errors.slice(0, 2).join(" | "));
await browser.close();
const failed = results.filter((r) => !r.ok).length;
console.log(`\n${results.length - failed}/${results.length} checks passed`);
process.exit(failed ? 1 : 0);
