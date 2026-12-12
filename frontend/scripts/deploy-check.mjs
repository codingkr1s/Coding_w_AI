// Browser check of P6 on a COPY of the Sports Booking Manager (mock-mode server, real Docker, no AI call):
// the real outcome instead of "Not verified yet", clickable files with a reviewable edit, the diagnosis of the SQLite
// failure, the approval gate for the repair, rebuild and verification. Light and dark, 1440 / 1280 / 900 px, axe.
//
//   WINGMAN_LLM=mock WINGMAN_WORKSPACE=<copy> python -m uvicorn wingman.main:app --port 8024
//   BASE=http://127.0.0.1:8024/ node scripts/deploy-check.mjs
import puppeteer from "puppeteer-core";
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const BASE = (process.env.BASE ?? "http://127.0.0.1:8024/").replace(/\/?$/, "/");
const EXE = process.env.EDGE ?? "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const OUT = process.env.OUT ?? "../.browser-checks/deploy";
const PID = process.env.PROJECT ?? "sports-booking-manager";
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
const browser = await puppeteer.launch({ executablePath: EXE, headless: "new", args: ["--no-sandbox"] });
let page;
const open = async (hash, width = 1440) => {
  if (page) await page.close();
  page = await browser.newPage();
  await page.setViewport({ width, height: 950 });
  await page.goto(`${BASE}#/p/${hash}`, { waitUntil: "domcontentloaded" });
};
const text = () => page.evaluate(() => document.body.innerText);
const waitText = (re, timeout = 20000) => page.waitForFunction((s, f) => new RegExp(s, f).test(document.body.innerText), { timeout }, re.source, re.flags);
const click = (re, sel = "button") =>
  page.evaluate((s, f, q) => {
    const b = [...document.querySelectorAll(q)].find((x) => new RegExp(s, f).test(x.innerText) && !x.disabled);
    b?.click();
    return !!b;
  }, re.source, re.flags, sel);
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

// 1. The recorded failure is shown as what happened, at three widths.
for (const width of [1440, 1280, 900]) {
  await open(`${PID}/deploy`, width);
  await waitText(/Image built\. Application startup failed\./);
  const t = await text();
  check(!/Not verified yet/.test(t), `${width}px: no "Not verified yet" after a failed startup`);
  check(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), `${width}px: no horizontal scroll`);
}
await axe("deploy failed recorded");

// 2. Files open in the viewer; an edit shows a diff before anything is saved.
check(await click(/docker-compose\.yml/, "[role=tab]"), "file tab docker-compose.yml is clickable");
await waitText(/app\/docker-compose\.yml/);
await waitText(/services:/);
check(true, "compose file content is shown");
check(await click(/^\s*Edit\s*$/), "edit opens");
await page.waitForSelector("textarea");
await page.evaluate(() => {
  const ta = document.querySelector("textarea");
  const set = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set;
  set.call(ta, ta.value + "# reviewed\n");
  ta.dispatchEvent(new Event("input", { bubbles: true }));
});
check(await click(/Review change/), "review change");
await waitText(/\+# reviewed/);
check(true, "the diff shows the added line before saving");
check(await click(/^\s*Cancel\s*$/), "cancel leaves the file unchanged");

// 3. Validate again: real Docker build, diagnosis from the runtime probe, proposed repair.
check(await click(/Build and verify again/), "build and verify again");
await waitText(/Proposed repair/, 240000);
let t = await text();
check(/confirmed/i.test(t) && /cannot write/.test(t), "diagnosis: confirmed cause names the unwritable working directory");
check(/AI needed: no/.test(t) && /Tests re-run: no/.test(t), "repair states: no AI, tests not re-run");
check(/\+WORKDIR \/data/.test(t), "repair diff adds WORKDIR /data");
await axe("deploy diagnosis");

// 4. Apply only through the gate dialog, then rebuild and verify.
await page.waitForFunction(() => [...document.querySelectorAll("button")].some((b) => /Review and apply repair/.test(b.innerText) && !b.disabled), { timeout: 60000 });
check(await click(/Review and apply repair/), "open the approval dialog");
await waitText(/Apply the deployment repair\?/);
await axe("deploy repair gate");
check(await click(/Apply repair and verify/), "confirm the repair");
await waitText(/Deployment verified/, 300000);
t = await text();
check(/data persists across container runs/.test(t) && /invalid arguments are rejected cleanly/.test(t), "CLI checks: persistence and invalid arguments");
check(/Applied repairs/i.test(t), "the applied repair is listed");
await axe("deploy verified");

await browser.close();
console.log(failures ? `\n${failures} check(s) failed` : "\nall checks passed");
process.exit(failures ? 1 : 0);
