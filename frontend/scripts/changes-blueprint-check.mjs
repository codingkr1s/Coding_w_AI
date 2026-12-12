// Browser check of Change Studio precision and the Living Blueprint on a COPY of the real Sports Booking Manager:
// CH-1 (comment edit) is compact with no Blueprint impact button, CH-2 (24-hour rule) shows scope buckets, grouped
// diffs and gates; the requirement path separates direct implementation from supporting/indirect links; the matrix
// filters; the version comparison reads as sentences. Light and dark, 1440 / 1280 / 900 px, axe. No AI call.
//
//   WINGMAN_LLM=mock WINGMAN_WORKSPACE=<copy> python -m uvicorn wingman.main:app --port 8031
//   npx vite --config vite.fork-c.config.ts          (proxies /api to :8031, serves on :5191)
//   BASE=http://127.0.0.1:5191/ node scripts/changes-blueprint-check.mjs
import puppeteer from "puppeteer-core";
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const BASE = (process.env.BASE ?? "http://127.0.0.1:5191/").replace(/\/?$/, "/");
const EXE = process.env.EDGE ?? "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const OUT = process.env.OUT ?? "../.browser-checks/changes-blueprint";
const PID = process.env.PID ?? "sbm-copy";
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
  await page.goto(`${BASE}#/p/${PID}/${hash}`, { waitUntil: "domcontentloaded" });
};
const text = () => page.evaluate(() => document.body.innerText);
const waitText = (re, timeout = 20000) => page.waitForFunction((s, f) => new RegExp(s, f).test(document.body.innerText), { timeout }, re.source, re.flags);
const clickText = (re, selector = "button") => page.evaluate((s, f, sel) => {
  const el = [...document.querySelectorAll(sel)].find((b) => new RegExp(s, f).test(b.textContent ?? ""));
  if (el) el.click();
  return !!el;
}, re.source, re.flags, selector);
const noHorizontalScroll = () => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
async function axe(label) {
  for (const theme of ["light", "dark"]) {
    await page.evaluate((t) => document.documentElement.setAttribute("data-theme", t), theme);
    await sleep(200);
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
async function pickChange(id) {
  await waitText(/Request a change, see what it affects/);
  await page.waitForFunction((cid) => [...document.querySelectorAll("button")].some((b) => new RegExp(`^\\s*${cid}(?!\\d)`).test(b.textContent ?? "")), { timeout: 20000 }, id);
  await clickText(new RegExp(`^\\s*${id}(?!\\d)`), "button");
  // the detail card starts with the id followed by its kind badge and the AI-call count
  await waitText(new RegExp(`New change[\\s\\S]*${id}(?!\\d)[\\s\\S]*${id}(?!\\d)\\s+\\S[\\s\\S]*\\d+ AI calls?[\\s\\S]*timeline`, "i"));
  await sleep(300);
}

for (const width of [1440, 1280, 900]) {
  // 1. CH-1: a comment edit is compact, says what ran, and does not offer the Blueprint impact view.
  await open("changes", width);
  await pickChange("CH-1");
  let t = await text();
  check(!/Show the focused impact in the Blueprint|Show impact in the Blueprint/.test(t), `${width}px CH-1: no Blueprint impact button for a comment edit`);
  check(/Only comments, formatting or annotations change/.test(t), `${width}px CH-1: impact says nothing to trace`);
  check(/Comments \/ formatting/.test(t), `${width}px CH-1: the diff is labelled as comments/formatting`);
  check(!/linked test\(s\) run after the change/.test(t), `${width}px CH-1: no "0 linked tests run" wording`);
  check(/ran after the change|not re-run/.test(t), `${width}px CH-1: test evidence says whether the tests ran after the change`);
  check(await noHorizontalScroll(), `${width}px CH-1: no horizontal page scroll`);
  if (width === 1440) await axe("ch1-comment-edit");

  // 2. CH-2: behaviour change with scope buckets, grouped diff (behaviour first), focused Blueprint link.
  await open("changes", width);
  await pickChange("CH-2");
  t = await text();
  check(/Files modified/.test(t) && /Direct dependencies/.test(t) && /Possible indirect impact/.test(t), `${width}px CH-2: scope buckets shown`);
  const modified = await page.evaluate(() => [...document.querySelectorAll("[aria-label='Scope of this change'] dd")][0]?.textContent ?? "");
  check(!/Dockerfile|dockerignore|run\.sh/.test(modified) && /services\.py/.test(modified), `${width}px CH-2: files modified are the 4 code files, not deployment files (${modified})`);
  check(/Behaviour \(\d+\)/.test(t), `${width}px CH-2: behavioural changes are grouped first`);
  check(/Metadata & traceability|Structure \(\d+\)/.test(t), `${width}px CH-2: structure/metadata grouped separately`);
  check(/Show the focused impact in the Blueprint/.test(t), `${width}px CH-2: focused Blueprint link offered`);
  check(/Gate 1: Approve the plan/.test(t) && /Gate 2: Approve the code diff/.test(t), `${width}px CH-2: both approval gates are explicit`);
  check(await noHorizontalScroll(), `${width}px CH-2: no horizontal page scroll`);
  if (width === 1440) await axe("ch2-rule-change");

  // 3. The focused Blueprint: opening the impact shows only the change, not the whole graph.
  if (width === 1440) {
    // fresh page (the axe pass above leaves the theme toggled and the page scrolled), then the real button
    await open("changes", width);
    await pickChange("CH-2");
    check(await clickText(/Show the focused impact in the Blueprint/), "blueprint: the focused impact button is clickable");
    await waitText(/Showing \d+ element/, 45000);
    await sleep(300);
    t = await text();
    const m = t.match(/Showing (\d+) element/);
    const total = await page.evaluate(async (pid) => (await (await fetch(`/api/projects/${pid}/blueprint`)).json()).nodes.length, PID);
    check(!!m && Number(m[1]) < total / 2, `blueprint: the change overlay focuses on ${m?.[1]} of ${total} nodes`);
    await axe("blueprint-focused-change");
  }

  // 4. Requirement path: REQ-1 shows its own classes, not the booking classes or deployment files.
  await open("blueprint", width);
  await waitText(/Requirement path/);
  await clickText(/Register a customer/);
  await sleep(400);
  t = await text();
  const pathText = await page.evaluate(() => document.querySelector("[aria-label^='Path of REQ-1']")?.textContent ?? "");
  check(pathText.length > 0 && !/dockerignore|Dockerfile/.test(pathText), `${width}px path REQ-1: no deployment file as implementation`);
  check(!/BookingService|BookingRepository/.test(pathText), `${width}px path REQ-1: booking classes are not its implementation`);
  check(/Supporting dependencies|Indirectly connected/.test(t), `${width}px path REQ-1: supporting/indirect tiers shown`);
  check(await noHorizontalScroll(), `${width}px blueprint path: no horizontal page scroll`);
  if (width === 1440) await axe("blueprint-requirement-path");

  // 5. Matrix filters.
  await clickText(/^\s*Matrix\s*$/);
  await waitText(/All requirements/);
  await page.waitForFunction(() => !!document.querySelector("select[id^='matrix-filter'] option[value='change:CH-2']"), { timeout: 20000 });
  const before = await page.evaluate(() => document.querySelectorAll("tbody tr").length);
  await page.select("select[id^='matrix-filter']", "change:CH-2");
  await sleep(300);
  const after = await page.evaluate(() => document.querySelectorAll("tbody tr").length);
  check(after > 0 && after < before, `${width}px matrix: "affected by CH-2" filters ${before} → ${after} rows`);
  if (width === 1440) await axe("blueprint-matrix");

  // 6. Version comparison in words; raw diff only under technical details.
  await clickText(/Compare versions/);
  await waitText(/What changed \(\d+\)/);
  t = await text();
  check(/method added: validate_cancellation_window/.test(t), `${width}px compare v4→v5: the new method is named in words`);
  check(/Technical details/.test(t), `${width}px compare: raw diff behind "Technical details"`);
  const rawVisible = await page.evaluate(() => [...document.querySelectorAll("details")].some((d) => d.open && /Raw field changes/.test(d.textContent ?? "")));
  check(!rawVisible, `${width}px compare: raw JSON closed by default`);
  if (width === 1440) await axe("blueprint-compare");
}

await browser.close();
console.log(failures ? `${failures} check(s) failed` : "all checks passed");
process.exit(failures ? 1 : 0);
