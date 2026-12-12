// Browser check of the Run & Preview workspace (#/p/<id>/preview, real Docker, no AI call), against a MOCK-mode
// server whose workspace holds COPIES:
//   sports-booking-manager  (a copy of the real project: Python CLI with SQLite)
//   greeter                 (web fixture: ASGI page, static script and CSS, JSON form)
//   broken-greeter          (web fixture that fails at startup)
// Covers navigation (sidebar entry below P6, not a phase; direct URL; refresh; back/forward; project switch; the P6
// link), session preservation across views (same session, no second container), restart, outdated code, and the CLI,
// web and failure scenarios. WS=<workspace dir> lets the check edit a copied source file for the outdated case.
//
//   WINGMAN_LLM=mock WINGMAN_WORKSPACE=<copies> python -m uvicorn wingman.main:app --port 8026
//   BASE=http://127.0.0.1:8026/ node scripts/run-preview-check.mjs
import puppeteer from "puppeteer-core";
import { appendFileSync, mkdirSync, readFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const BASE = (process.env.BASE ?? "http://127.0.0.1:8026/").replace(/\/?$/, "/");
const EXE = process.env.EDGE ?? "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const OUT = process.env.OUT ?? "../.browser-checks/run-preview";
const WS = process.env.WS;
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
  await page.setViewport({ width, height: 1000 });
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
const state = () => page.evaluate(() => document.querySelector("[data-testid=runtime-state]")?.textContent ?? "");
async function axe(label) {
  for (const theme of ["light", "dark"]) {
    await page.evaluate((t) => document.documentElement.setAttribute("data-theme", t), theme);
    await sleep(200);
    await page.evaluate(AXE);
    const v = await page.evaluate(async () => {
      // eslint-disable-next-line no-undef
      const r = await axe.run(document, { exclude: [["iframe"]], runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] } });
      return r.violations.filter((x) => x.impact === "serious" || x.impact === "critical").map((x) => `${x.id}(${x.nodes.length}): ${x.nodes[0]?.target}`);
    });
    check(v.length === 0, `axe ${theme} ${label} ${v.join("; ")}`);
    await page.screenshot({ path: `${OUT}/${label.replace(/\W+/g, "-")}-${theme}.png`, fullPage: true });
  }
  await page.evaluate(() => document.documentElement.setAttribute("data-theme", "light"));
}
async function command(line) {
  await page.click("#cli-input", { clickCount: 3 });
  await page.keyboard.press("Backspace");
  await page.type("#cli-input", line);
  const before = await page.evaluate(() => document.querySelectorAll("[role=log] .group").length);
  await page.keyboard.press("Enter");
  await page.waitForFunction((n) => document.querySelectorAll("[role=log] .group").length > n, { timeout: 90000 }, before);
  return page.evaluate(() => [...document.querySelectorAll("[role=log] .group")].pop().innerText);
}
const day = (offsetHours) => {
  const d = new Date(Date.now() + offsetHours * 3600 * 1000);
  const pad = (n) => String(n).padStart(2, "0");
  return { date: `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`, hour: `${pad(d.getHours())}:00` };
};

let t = "";
const api = (path) => fetch(`${BASE}api/projects/${path}`).then((r) => r.json());
const sid = async (pid) => (await api(`${pid}/runtime`)).session?.session_id ?? null;
const launches = async (pid) => (await api(`${pid}/runtime`)).events.filter((e) => e.action === "launch_requested").length;
const containers = () => execFileSync("docker", ["ps", "-q", "--filter", "label=wingman.preview"], { encoding: "utf8" }).split(/\s+/).filter(Boolean).length;
const hash = () => page.evaluate(() => location.hash);
const h1 = () => page.evaluate(() => document.querySelector("main h1")?.textContent ?? "");
const railLabels = () => page.evaluate(() => [...document.querySelectorAll("nav[aria-label=Project] button")].map((b) => b.getAttribute("aria-label") || b.innerText.trim()));
const railClick = async (prefix) => {
  await page.evaluate((p) => [...document.querySelectorAll("nav[aria-label=Project] button")].find((b) => (b.getAttribute("aria-label") || b.innerText).startsWith(p))?.click(), prefix);
};
const waitHash = (suffix) => page.waitForFunction((s) => location.hash.endsWith(s), { timeout: 10000 }, suffix);
const waitState = (re, timeout = 300000) => page.waitForFunction((s, f) => new RegExp(s, f).test(document.querySelector("[data-testid=runtime-state]")?.textContent ?? ""), { timeout }, re.source, re.flags);
const PID = "sports-booking-manager";

// ---- 1. Navigation: its own entry below P6, not a phase -------------------------------------------------------
await open(`${PID}/overview`);
await page.waitForSelector("nav[aria-label=Project]");
let rail = await railLabels();
const iDeploy = rail.findIndex((l) => /^P6 Deployment/.test(l));
const iPreview = rail.findIndex((l) => /^Run & Preview/.test(l));
const iMaint = rail.findIndex((l) => /^P7 Maintenance/.test(l));
check(iDeploy >= 0 && iPreview === iDeploy + 1 && iMaint === iPreview + 1, `sidebar order: ${rail.slice(iDeploy, iDeploy + 3).join(" | ")}`);
check(rail[iPreview] === "Run & Preview", `no session yet: a neutral entry, no approval status (${rail[iPreview]})`);
check(!/\bP8\b/.test(await text()), "Run & Preview is not presented as P8");
check(await page.evaluate(() => !!document.querySelector('nav[aria-label=Project] button[aria-label="Run & Preview"] svg')), "the entry has its own icon");
await railClick("Run & Preview");
await waitHash(`/p/${PID}/preview`);
await waitText(/Launch application/);
check((await h1()) === "Run & Preview", "the sidebar entry opens the dedicated route #/p/<id>/preview");
check(/Launch and interact with the application generated by Wingman/.test(await text()), "page header with description");
t = await text();
check(/Application\s*Sports Booking Manager/i.test(t) && /Command-line app/.test(t) && /Deployment\s*verified/i.test(t), "context: application, type, deployment readiness");
await axe("preview page before launch");

// P6 is about deployment again: no embedded console, a link instead
await railClick("P6 Deployment");
await waitHash("/deploy");
await waitText(/Open Run & Preview/);
check(await page.evaluate(() => !document.querySelector("#cli-input") && !document.querySelector("[data-testid=runtime-state]") && !document.querySelector("iframe")), "P6 no longer embeds the console or the preview");
check(/deployment is verified/.test(await page.evaluate(() => document.querySelector("[data-testid=preview-link-text]")?.textContent ?? "")), "P6 explains the link from the verified deployment");
check(await click(/Open Run & Preview/), "P6: Open Run & Preview");
await waitHash("/preview");
check((await h1()) === "Run & Preview", "the P6 action opens the workspace");

// direct URL at three widths
for (const width of [1440, 1280, 900]) {
  await open(`${PID}/preview`, width);
  await waitText(/Launch application|Launch again|Ready for commands/);
  check((await h1()) === "Run & Preview", `${width}px: direct URL opens the workspace`);
  check(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), `${width}px: no horizontal scroll`);
}

// ---- 2. CLI: the Sports Booking Manager ------------------------------------------------------------------------
await open(`${PID}/preview`);
await waitText(/Launch application/);
const launchesBefore = await launches(PID);
check(await click(/Launch application/), "click Launch application");
await waitState(/Ready for commands|Failed/);
check((await state()) === "Ready for commands", "CLI is ready (real container started, --help answered)");
t = await text();
check(/court list/.test(t) && /booking create/.test(t), "suggestions come from the program's help");
let out = await command("court list");
check(/No courts found/.test(out) && /exit 0/.test(out), "court list → No courts found, exit 0");
await click(/^court add …$/);
await sleep(200);
check((await page.$eval("#cli-input", (i) => i.value)) === "court add ", "a template suggestion inserts the command");
// the metavar is whatever the program prints (MINUTES in the v11 CLI, SLOT_MINUTES since v12)
check(/usage: .*--slot-minutes (MINUTES|SLOT_MINUTES)/.test(await text()), "the usage line from the help is shown");
out = await command('court add --name "Court 1" --sport tennis --slot-minutes 60');
check(/Court created: id=1, name=Court 1/.test(out), "register a court");
out = await command('customer add --name "Ana Lopez" --phone +41791234567');
check(/Customer created/.test(out), "register a customer");
const later = day(72);
out = await command(`booking create --phone +41791234567 --court "Court 1" --date ${later.date} --time 10:00`);
check(/Booking created: id=1/.test(out), "create a future booking");
const soon = day(20);
out = await command(`booking create --phone +41791234567 --court "Court 1" --date ${soon.date} --time ${soon.hour}`);
check(/Booking created: id=2/.test(out), "create a booking 20 hours ahead");
out = await command("booking list");
check(/Court 1/.test(out) && (out.match(/active/g) ?? []).length >= 2, "list bookings: both persisted across commands");
out = await command("booking cancel --id 2");
check(/less than 24 hours/.test(out) && /exit 1/.test(out), "the 24-hour rule rejects the cancellation (exit 1)");
out = await command("booking fly");
check(/exit 2/.test(out), "an invalid command shows exit 2");
check((await state()) === "Ready for commands", "the application is still running after failing commands");
await page.focus("#cli-input");
await page.keyboard.press("ArrowUp");
check((await page.$eval("#cli-input", (i) => i.value)) === "booking fly", "ArrowUp recalls the previous command");
const box = await page.evaluate(() => {
  const r = document.querySelector("[role=log]").getBoundingClientRect();
  return { w: r.width, h: r.height };
});
check(box.w >= 800 && box.h >= 400, `the command runner is the main content (${Math.round(box.w)}×${Math.round(box.h)} px at 1440)`);
await axe("preview cli commands");
for (const width of [1280, 900]) {
  await page.setViewport({ width, height: 1000 });
  await sleep(300);
  const usable = await page.evaluate(() => {
    const i = document.querySelector("#cli-input").getBoundingClientRect();
    const run = [...document.querySelectorAll("form button")].find((b) => b.innerText.trim() === "Run").getBoundingClientRect();
    return i.width > 150 && run.right <= window.innerWidth && document.documentElement.scrollWidth <= window.innerWidth;
  });
  check(usable, `${width}px: command input and Run button usable, no horizontal scroll`);
}
await page.setViewport({ width: 1440, height: 1000 });

// ---- 3. The session survives navigation -------------------------------------------------------------------------
const sid1 = await sid(PID);
rail = await railLabels();
check(rail.some((l) => l === "Run & Preview, preview running"), "the sidebar shows the running preview");
await railClick("Living Blueprint");
await waitHash("/blueprint");
rail = await railLabels();
check(rail.some((l) => l === "Run & Preview, preview running"), "on another page the sidebar still shows it running");
await railClick("Run & Preview");
await waitHash("/preview");
await waitState(/Ready for commands/, 15000);
t = await text();
check(/booking fly/.test(t) && /Court created: id=1/.test(t), "back on the page: the same output history");
check((await sid(PID)) === sid1, "back on the page: the same session (no new one)");
check((await launches(PID)) === launchesBefore + 1, "navigating created no second launch");
await page.goBack();
await waitHash("/blueprint");
check(true, "browser back → Living Blueprint");
await page.goForward();
await waitHash("/preview");
await waitState(/Ready for commands/, 15000);
check(/booking fly/.test(await text()), "browser forward → the same session and output");
// project switch: another project's workspace, then back
await page.evaluate(() => { location.hash = "#/p/greeter/preview"; });
await waitText(/Web app/);
await waitText(/Launch application/);
t = await text();
check(/Application\s*Greeter/i.test(t) && (await state()) === "Not running", "project switch: the other project's own runtime state");
await page.evaluate((p) => { location.hash = `#/p/${p}/preview`; }, PID);
await waitState(/Ready for commands/, 15000);
check((await sid(PID)) === sid1 && /booking fly/.test(await text()), "switching back: the same session");
// refresh
await open(`${PID}/preview`, 1280);
await waitState(/Ready for commands/, 15000);
check(/booking cancel --id 2/.test(await text()) && (await sid(PID)) === sid1, "after a browser refresh the session and its output are still there");

// restart keeps the data
await open(`${PID}/preview`);
await waitState(/Ready for commands/, 15000);
check(await click(/^\s*Restart\s*$/), "restart");
await page.waitForFunction((old) => fetch(`api/projects/sports-booking-manager/runtime`).then((r) => r.json()).then((s) => s.session?.session_id !== old && s.session?.state === "running"), { timeout: 120000, polling: 1000 }, sid1);
await waitState(/Ready for commands/, 30000);
out = await command("court list");
check(/Court 1/.test(out), "after restart: a new session, the same preview data");

// outdated code
if (WS) {
  const mainFile = `${WS}/${PID}/app/reserve/__main__.py`;
  appendFileSync(mainFile, "\n# changed while the preview runs (run-preview-check)\n");
  await page.waitForFunction(() => /This preview is running an older version/.test(document.body.innerText), { timeout: 40000 });
  check(/Rebuild and relaunch to use the latest changes/.test(await text()), "a code change marks the preview outdated, with the honest message");
  check((await state()).startsWith("Outdated"), `state: ${await state()}`);
  rail = await railLabels();
  check(rail.some((l) => l === "Run & Preview, preview outdated"), "the sidebar shows Outdated");
  await axe("preview outdated");
  check(await click(/Rebuild and relaunch/), "rebuild and relaunch");
  await page.waitForFunction(() => !/older version/.test(document.body.innerText) && /Ready for commands/.test(document.querySelector("[data-testid=runtime-state]")?.textContent ?? ""), { timeout: 300000 });
  check(true, "relaunched on the latest code");
} else {
  check(false, "WS not set: outdated check skipped");
}

// the assistant knows the page; opening it costs nothing
const callsBefore = (await api(PID)).meta.cost.calls;
await click(/Assistant/);
await waitText(/How do I use this application\?/);
check(await page.evaluate(() => /Run & Preview/.test(document.querySelector("#assistant")?.innerText ?? "")), "the assistant shows the Run & Preview context and its suggestions");
check((await api(PID)).meta.cost.calls === callsBefore, "opening the page and the assistant made no AI call");
await click(/Why did the last command fail\?/);
await page.waitForFunction(() => /Mock answer/.test(document.querySelector("#assistant")?.innerText ?? "") && /Exit code \*?\*?2|Exit code 2/.test(document.querySelector("#assistant")?.innerText ?? ""), { timeout: 30000 });
check(true, "a question there is answered by DevOps with the runtime state (mock answer, no real AI)");
await click(/Close the assistant/, "button[aria-label]");
await page.evaluate(() => document.querySelector('button[aria-label="Close the assistant"]')?.click());

// stop and reset
check(await click(/^\s*Stop\s*$/), "stop");
await waitText(/Launch again/);
check((await state()) === "Stopped", "stopped");
rail = await railLabels();
check(rail.some((l) => l === "Run & Preview"), "stopped: the sidebar entry is neutral again");
check(await click(/Reset preview data/), "open reset");
await waitText(/Reset the preview data\?/);
check(/Source code, requirements, design, tests/.test(await text()), "reset explains what stays");
await axe("preview reset dialog");
await click(/^Reset preview data$/, "[role=alertdialog] button, [role=dialog] button");
await waitText(/The preview data was reset/);
check(await click(/Launch again/), "launch again");
await waitState(/Ready for commands/, 300000);
out = await command("court list");
check(/No courts found/.test(out), "after reset the preview database is empty");
await click(/^\s*Stop\s*$/);
await waitText(/Launch again/);

// ---- 4. A real web application ---------------------------------------------------------------------------------
await open("greeter/preview");
await waitText(/Launch application/);
check(/Web app/.test(await text()), "web fixture shown as Web app");
await click(/Launch application/);
await waitState(/^Running$|Failed/);
check((await state()) === "Running", "web app running (real HTTP readiness)");
const frameEl = await page.waitForSelector("iframe");
const src = await frameEl.evaluate((f) => f.src);
check(/^http:\/\/127\.0\.0\.1:\d+\/$/.test(src), `embedded from its own origin (${src})`);
check((await frameEl.evaluate((f) => f.getAttribute("sandbox"))).includes("allow-scripts"), "iframe is sandboxed");
check(await page.evaluate((u) => [...document.querySelectorAll("a")].some((a) => /Open in browser/.test(a.innerText) && a.href === u && a.target === "_blank" && /noopener/.test(a.rel)), src), "header: Open in browser (new tab, noopener)");
const iframeBox = await frameEl.evaluate((f) => f.getBoundingClientRect().height);
check(iframeBox >= 440, `the preview gets generous space (${Math.round(iframeBox)} px high)`);
let frame = await frameEl.contentFrame();
await frame.waitForFunction(() => document.body?.dataset.ready === "yes", { timeout: 20000 });
check(true, "page rendered and its static script ran");
check(await frame.evaluate(() => getComputedStyle(document.querySelector("h1")).color === "rgb(67, 56, 202)"), "static CSS loaded");
await frame.type("#name", "Ana");
await frame.click("button[type=submit]");
await frame.waitForFunction(() => /Hello, Ana!/.test(document.getElementById("out").textContent), { timeout: 10000 });
check(true, "form submitted to the real server, answer shown");
const crossOrigin = await frame.evaluate(() => { try { return !!window.parent.document.body; } catch { return false; } });
check(!crossOrigin, "the previewed page cannot read Wingman's page (different origin)");
const forged = await frame.evaluate(async (base) => {
  try {
    const r = await fetch(`${base}api/projects/greeter/runtime/launch`, { method: "POST", headers: { "content-type": "text/plain" }, body: "{}" });
    return r.status;
  } catch { return "blocked"; }
}, BASE);
check(forged === 403 || forged === "blocked", `the previewed page cannot call Wingman's API (${forged})`);
// leave and come back: same container, same server state
const webSid = await sid("greeter");
check(containers() === 1, "one preview container running");
await railClick("Evidence");
await waitHash("/evidence");
await railClick("Run & Preview");
await waitHash("/preview");
await waitState(/^Running$/, 15000);
check((await sid("greeter")) === webSid && containers() === 1, "after navigating away and back: the same session, still one container");
frame = await (await page.waitForSelector("iframe")).contentFrame();
await frame.waitForFunction(() => document.body?.dataset.ready === "yes", { timeout: 20000 });
await frame.type("#name", "Ben");
await frame.click("button[type=submit]");
await frame.waitForFunction(() => /Hello, Ben! \(#2\)/.test(document.getElementById("out").textContent), { timeout: 10000 });
check(true, "the same server kept its state (#2)");
await click(/^\s*Refresh\s*$/);
frame = await (await page.waitForSelector("iframe")).contentFrame();
await frame.waitForFunction(() => document.body?.dataset.ready === "yes", { timeout: 20000 });
check(true, "Refresh reloads the embedded page");
await page.evaluate(() => [...document.querySelectorAll("summary")].find((s) => /^Logs/.test(s.innerText))?.click());
await waitText(/POST \/api\/greet/);
check(true, "runtime logs (collapsible) show the real requests");
await page.evaluate(() => [...document.querySelectorAll("summary")].find((s) => /^Session details/.test(s.innerText))?.click());
await waitText(/Deployment files/);
check(/wingman-preview-greeter/.test(await text()), "session details: image, deployment artefact version, limits");
await axe("preview web running");
check(await click(/^\s*Stop\s*$/), "stop the web app");
await waitText(/Launch again/);
const after = await fetch(src).then(() => "reachable").catch(() => "unreachable");
check(after === "unreachable" && containers() === 0, "the preview URL is gone after stop, no container left");

// ---- 5. Startup failure ----------------------------------------------------------------------------------------
await open("broken-greeter/preview");
await waitText(/Launch application/);
await click(/Launch application/);
await waitState(/Failed|Running/);
t = await text();
check((await state()) === "Failed to run", "startup failure is reported, not success");
check(/GREETER_SECRET/.test(t) && /failed at startup/.test(t), "the real error output is shown");
rail = await railLabels();
check(rail.some((l) => l === "Run & Preview, preview failed"), "the sidebar shows Failed (the preview, not the deployment approval)");
check(/Run deployment checks/.test(t), "a recovery path is offered");
await axe("preview web failed");
check(containers() === 0, "no container left after the failure");

await browser.close();
console.log(failures ? `\n${failures} check(s) failed` : "\nall checks passed");
process.exit(failures ? 1 : 0);
