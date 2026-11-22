// Screenshots of every view for the UX review (mock server only; refuses to run against a real model).
//
//   npm i --no-save puppeteer-core
//   WINGMAN_LLM=mock WINGMAN_WORKSPACE=<scratch> uvicorn wingman.main:app --port 8023    (in backend/, after npm run build)
//   BASE=http://127.0.0.1:8023/ WORKSPACE=<scratch> SHOTS=<dir> node scripts/ux-shots.mjs
//
// It builds one project up to green tests through the API, then renames one designed method by hand so the code view
// has a real blocking deviation, and captures each view at 1440 / 1280 / 900 px, light and dark.
import fs from "node:fs";
import path from "node:path";
import puppeteer from "puppeteer-core";

const BASE = (process.env.BASE ?? "http://127.0.0.1:8023/").replace(/\/?$/, "/");
const EXE = process.env.EDGE ?? "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const SHOTS = process.env.SHOTS ?? "ux-shots";
const WORKSPACE = process.env.WORKSPACE;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const api = async (p, init) => (await fetch(`${BASE}api/${p}`, init)).json();
const post = (p, body = {}) => api(p, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

if (!(await api("health")).mock) {
  console.error("Refusing to run: the server is not in mock mode.");
  process.exit(2);
}
async function idle(id) {
  await sleep(300);
  for (let i = 0; i < 600; i++) {
    if (!(await api(`projects/${id}`)).busy) return;
    await sleep(400);
  }
}
const project = await post("projects", { name: "Expense tracker", description: "A command-line expense tracker for one person: add an expense with amount, category and note, list expenses, delete one, and show totals per category. Data is stored locally." });
const id = project.id;
await idle(id);
await post(`projects/${id}/answers`, { answers: [] });
await idle(id);
for (const step of [
  () => post(`projects/${id}/approve`, { phase: "requirements" }),
  () => post(`projects/${id}/approve`, { phase: "design", override_reason: "screenshot fixture" }),
  () => post(`projects/${id}/code/generate`, {}),
]) {
  await step();
  await idle(id);
}
if (WORKSPACE) {
  // A hand edit that removes a designed method: the code view then shows a real blocking deviation.
  const services = path.join(WORKSPACE, id, "app", "taskflow", "services.py");
  const text = fs.readFileSync(services, "utf8");
  fs.writeFileSync(services, text.replace("def complete_task", "def finish_task"));
  await post(`projects/${id}/maintenance/scan`);
  await idle(id);
}

fs.mkdirSync(SHOTS, { recursive: true });
const browser = await puppeteer.launch({ executablePath: EXE, headless: "new", args: ["--no-sandbox"] });
const page = await browser.newPage();
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
const views = ["overview", "requirements", "design", "review", "code", "tests", "deploy", "maintenance", "changes", "blueprint", "verify", "evidence", "activity"];
for (const [width, theme, list] of [[1440, "light", views], [1440, "dark", ["overview", "code", "blueprint", "changes", "verify"]], [1280, "light", ["overview", "code", "blueprint"]], [900, "light", ["overview", "code", "changes", "blueprint"]]]) {
  await page.setViewport({ width, height: 900 });
  for (const view of list) {
    await page.goto(`${BASE}#/p/${id}/${view}`, { waitUntil: "domcontentloaded" });
    await page.evaluate((t) => { localStorage.setItem("wingman-theme", t); document.documentElement.setAttribute("data-theme", t); }, theme);
    await page.waitForSelector("main");
    await sleep(1800);
    await page.screenshot({ path: path.join(SHOTS, `${width}-${theme}-${view}.png`) });
  }
}
// the assistant, opened
await page.setViewport({ width: 1440, height: 900 });
await page.goto(`${BASE}#/p/${id}/code`, { waitUntil: "domcontentloaded" });
await page.waitForSelector("main");
await page.click('button[aria-controls="assistant"]');
await sleep(800);
await page.screenshot({ path: path.join(SHOTS, "1440-light-code-assistant.png") });
console.log(JSON.stringify({ project: id, errors }));
await browser.close();
