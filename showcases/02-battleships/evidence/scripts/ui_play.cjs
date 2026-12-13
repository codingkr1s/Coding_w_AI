// Play Battleships through the real browser UI (headless Microsoft Edge via puppeteer-core) against the deployed
// container on http://127.0.0.1:18766. Only clicks and typing, like a user; screenshots go to ./ui-shots/.
// Usage: node ui_play.cjs
const fs = require("fs");
const path = require("path");
const puppeteer = require(path.join("C:/Users/nevio/Coding_w_AI/frontend/node_modules/puppeteer-core"));

const BASE = "http://127.0.0.1:18766/";
const SHOTS = path.join(__dirname, "ui-shots");
fs.mkdirSync(SHOTS, { recursive: true });
const log = [];
const check = (step, ok, detail = "") => { log.push({ step, ok, detail }); console.log(`${ok ? "PASS" : "FAIL"} ${step}${detail ? ": " + detail : ""}`); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  const browser = await puppeteer.launch({
    executablePath: "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    headless: "new", args: ["--no-first-run", "--disable-extensions"],
  });
  const page = await browser.newPage();
  await page.setViewport({ width: 1280, height: 900 });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  const text = () => page.evaluate(() => document.body.innerText);
  const shot = (n) => page.screenshot({ path: path.join(SHOTS, `${n}.png`) });
  const click = async (sel) => { await page.waitForSelector(sel, { timeout: 5000 }); await page.click(sel); await sleep(400); };
  const errorText = () => page.evaluate(() => (document.querySelector(".error") || {}).innerText || "");

  await page.goto(BASE, { waitUntil: "networkidle0" });
  await shot("01-start");
  await page.type("input[name=p1]", "Alice");
  await page.type("input[name=p2]", "Bob");
  await click("#start-form button[type=submit]");
  check("start screen creates a game", (await text()).toLowerCase().includes("place"), page.url());
  const gameUrl = page.url();

  const placeAndReady = async (who) => {
    const auto = await page.$$eval("button", (bs) => bs.map((b) => b.innerText));
    const autoIdx = auto.findIndex((t) => /auto/i.test(t));
    const buttons = await page.$$("button");
    await buttons[autoIdx].click(); await sleep(500);
    await shot(`02-placement-${who}`);
    const readyIdx = (await page.$$eval("button", (bs) => bs.map((b) => b.innerText))).findIndex((t) => /ready|confirm/i.test(t));
    await (await page.$$("button"))[readyIdx].click(); await sleep(500);
    check(`${who} auto-places and confirms the fleet`, !(await errorText()), await errorText());
  };
  const confirmHandover = async (expected) => {
    const t = await text();
    check(`handover screen names ${expected}`, t.includes(`I am ${expected}`), t.split("\n").slice(0, 6).join(" | "));
    await click("#confirm-handover");
    const err = await errorText();
    check(`${expected} confirms the handover`, !err, err);
  };

  await placeAndReady("Alice");
  await shot("03-handover-to-bob");
  await confirmHandover("Bob");
  await placeAndReady("Bob");
  await confirmHandover("Alice");
  await shot("04-battle-alice");

  // battle: each player clicks the next untried enemy cell; handovers in between; until game over
  const tried = { Alice: 0, Bob: 0 };
  let turn = "Alice", finished = false, firstAttackChecked = false;
  for (let i = 0; i < 140 && !finished; i++) {
    const cells = await page.$$("#enemy-board button:not([disabled])");
    if (!cells.length) { check(`${turn} has clickable enemy cells`, false, (await text()).slice(0, 200)); break; }
    await cells[0].click(); await sleep(350);
    tried[turn]++;
    const t = await text();
    if (!firstAttackChecked) {
      firstAttackChecked = true;
      check("first attack accepted and the turn passes (handover to Bob)", t.includes("I am Bob"), (await errorText()) || "");
      await shot("05-after-first-attack");
    }
    if (/wins!/.test(t)) { finished = true; break; }
    const next = turn === "Alice" ? "Bob" : "Alice";
    if (!t.includes(`I am ${next}`)) { check(`handover to ${next}`, false, t.slice(0, 200)); break; }
    await page.click("#confirm-handover"); await sleep(350);
    turn = next;
  }
  await shot("06-game-over");
  const end = await text();
  const winner = (end.match(/(\w+) wins!/) || [])[1];
  check("the game ends with a named winner", finished && (winner === "Alice" || winner === "Bob"), `winner=${winner}, attacks Alice=${tried.Alice} Bob=${tried.Bob}`);
  check("no 'Nobody wins' / 'Player' fallbacks", !/Nobody wins|I am Player/.test(end));

  // refresh keeps the finished game
  await page.goto(gameUrl, { waitUntil: "networkidle0" }); await sleep(500);
  check("reloading the game URL shows the finished game", (await text()).includes(`${winner} wins!`));

  // statistics screen
  await click("#statistics");
  await sleep(800);
  await shot("07-statistics");
  const stats = await text();
  check("statistics screen lists the winner with 1 win", stats.includes(winner) && /\b1\b/.test(stats), stats.split("\n").slice(0, 8).join(" | "));
  check("no JavaScript errors", errors.length === 0, errors.join("; "));
  fs.writeFileSync(path.join(__dirname, "ui_play_log.json"), JSON.stringify(log, null, 1));
  console.log(`\n${log.filter((l) => l.ok).length}/${log.length} UI checks passed`);
  await browser.close();
})().catch((e) => { console.error("ERROR", e); process.exit(1); });
