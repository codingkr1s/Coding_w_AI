// Browser check of the workflow audit fixes (docs/WORKFLOW_AUDIT_FIXES.md) on a MOCK-mode server, no AI cost:
//   B8  an approved deployment configuration without a verified container start reads "Approved · not verified" in the
//       sidebar, the P6 headline and the next action; after a real build-and-start it reads "Approved" / verified.
//   B4  while a revised design waits for approval, the Code page leads to Architecture ("Approve revised design").
//   B7  the historical constructor defect (on a COPY of the Sports Booking Manager) leads with one application crash.
// Light and dark, 1440 / 1280 / 900 px, axe (serious/critical).
//
//   WINGMAN_LLM=mock WINGMAN_WORKSPACE=<scratch> python -m uvicorn wingman.main:app --port 8020
//   (project "todo-e2e" with code and tests, e.g. scratchpad e2e_setup.py; a copy "sports-booking-manager")
//   BASE=http://127.0.0.1:5181/ node scripts/audit-fixes-check.mjs
import puppeteer from "puppeteer-core";
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const BASE = (process.env.BASE ?? "http://127.0.0.1:5181/").replace(/\/?$/, "/");
const EXE = process.env.EDGE ?? "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const OUT = process.env.OUT ?? "../docs/ux/audit-fixes";
const TODO = process.env.TODO ?? "todo-e2e";
const SBM = process.env.SBM ?? "sports-booking-manager";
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
const api = async (pid, path, method = "GET", body) => {
  const r = await fetch(`${BASE}api/projects/${pid}${path}`, { method, headers: { "Content-Type": "application/json", Origin: BASE.replace(/\/$/, "") }, body: body ? JSON.stringify(body) : undefined });
  return r.json();
};
const idle = async (pid) => {
  for (let i = 0; i < 600; i++) {
    if (!(await api(pid, "")).busy) return;
    await sleep(500);
  }
};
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
const railLabel = () => page.evaluate(() => [...document.querySelectorAll("nav button")].map((b) => b.getAttribute("aria-label") || "").find((l) => l.startsWith("P6")) || "");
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

// --- B8: configuration approved without a container check -------------------------------------------------------
await api(TODO, "/approve", "POST", { phase: "tests" });
await idle(TODO);
await api(TODO, "/deploy/generate", "POST", {});
await idle(TODO);
await api(TODO, "/approve", "POST", { phase: "deploy" });
await idle(TODO);
for (const width of [1440, 1280, 900]) {
  await open(`${TODO}/deploy`, width);
  await waitText(/Configuration approved, deployment not verified/);
  check(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), `${width}px deployment: no horizontal scroll`);
}
check(/Approved · not verified/.test(await railLabel()), `sidebar P6 says approved but not verified (${await railLabel()})`);
check(!/Deployment verified/.test(await text()), "no 'Deployment verified' without a container start");
await axe("deploy approved unverified");
await open(`${TODO}/overview`);
await waitText(/Verify the deployment|approved but not verified/);
check(true, "the overview's next step asks to verify the deployment");
await api(TODO, "/deploy/validate", "POST", {});
await idle(TODO);
const status = (await api(TODO, "/deploy")).status;
if (status.verified) {
  await open(`${TODO}/deploy`);
  await waitText(/Deployment verified/);
  // a new validation asks for the approval again (existing behaviour); what matters: no "not verified" any more
  check(!/not verified/.test(await railLabel()), `after a real container start the sidebar no longer says "not verified" (${await railLabel()})`);
  check(!/deployment not verified/.test(await text()), "the P6 headline reports the verified deployment");
} else {
  check(status.stage === "unavailable", `container check not possible here: ${status.stage} (Docker); stays unverified`);
}

// --- B4: revised design not approved yet -------------------------------------------------------------------------
await api(TODO, "/design/fix", "POST", { group_keys: ["ai-review:L-1"] });
await idle(TODO);
const s4 = await api(TODO, "");
check(s4.alignment.design_in_review, "precondition: a revised design waits for approval");
for (const width of [1440, 900]) {
  await open(`${TODO}/code`, width);
  await waitText(/Approve revised design/);
}
const codeText = await text();
check(!/Re-run the tests and validate the deployment/.test(codeText), "the Code page does not send you to tests or deployment first");
check(/was revised and is not approved yet/.test(codeText), "it says the design waits for approval");
await axe("code design in review");
check(await click(/^\s*Approve revised design\s*$/), "Approve revised design is clickable");
await sleep(600);
check(await page.evaluate(() => /\/(design|review)$/.test(location.hash)), `it opens Architecture (${await page.evaluate(() => location.hash)})`);

// --- B7: the historical constructor defect on a copy of the Sports Booking Manager ------------------------------
const path = "reserve/__main__.py";
const original = (await api(SBM, `/code/file?path=${encodeURIComponent(path)}`)).content;
const broken = original.replace("return CliController(db_path)", "return CliController(db_path, None, None)");
check(broken !== original, "fixture: the entry point builds CliController(db_path)");
await fetch(`${BASE}api/projects/${SBM}/code/file?path=${encodeURIComponent(path)}`, { method: "PUT", headers: { "Content-Type": "application/json", Origin: BASE.replace(/\/$/, "") }, body: JSON.stringify({ content: broken }) });
await idle(SBM);
await api(SBM, "/tests/run", "POST", {});
await idle(SBM);
await open(`${SBM}/tests`);
await waitText(/One application crash explains/, 60000);
const t7 = await text();
check(/Investigate with the Tester/.test(t7), "the way forward is the Tester's diagnosis");
check(/Investigate it with the Tester before changing any test/.test(t7), "the lead says the tests are probably right");
await axe("tests one crash");
await fetch(`${BASE}api/projects/${SBM}/code/file?path=${encodeURIComponent(path)}`, { method: "PUT", headers: { "Content-Type": "application/json", Origin: BASE.replace(/\/$/, "") }, body: JSON.stringify({ content: original }) });

await browser.close();
console.log(failures ? `${failures} check(s) failed` : "all checks passed");
process.exit(failures ? 1 : 0);
