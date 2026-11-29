// Independent acceptance suite (frozen before any benchmark run). Black-box: drives the real browser UI of a running
// SHOWCASE COPY of the frozen benchmark suite: the only change is that the counter label may read "Move count: N"
// (the regex below gained "(?:\s+count)?"). Every check and every expected value is unchanged.
// Tic-Tac-Toe and judges only what a player can observe (marks on the board, the status text, the move counter).
// It never reads private game state.
//
// Usage: node acceptance.cjs <base-url> <out.json> [adapter.json] [--phase initial|maintenance|all]
//
// Interface adapters (documented per run, never change expectations): an optional JSON file may set
//   {"cells": "<css selector of the 9 board cells in reading order>", "restart": "<css selector>",
//    "status": "<css selector of the status text>", "counter": "<css selector of the move counter>"}
// Without an adapter the suite discovers them: 9 sibling clickable elements (button / [role=button] / [data-index]
// / td) = the board; a button whose text matches restart|new game|reset|play again = restart; the page text outside
// the board = status; a number next to "move(s)" = counter.
const fs = require("fs");
const path = require("path");
const puppeteer = require(path.join("C:/Users/nevio/Coding_w_AI/frontend/node_modules/puppeteer-core"));

const [, , BASE, OUT, ADAPTER_ARG] = process.argv;
const phaseArg = (process.argv.find((a) => a.startsWith("--phase=")) || "--phase=all").split("=")[1];
const adapter = ADAPTER_ARG && ADAPTER_ARG.endsWith(".json") && fs.existsSync(ADAPTER_ARG) ? JSON.parse(fs.readFileSync(ADAPTER_ARG, "utf8")) : {};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const WIN = /\b([XO])\b[^.\n]{0,20}\b(wins?|won|is the winner|victory)\b|\bwinner\b[^.\n]{0,12}\b([XO])\b/i;
const DRAW = /\b(draw|tie|tied|stalemate|nobody wins|no winner)\b/i;
const TURN = (m) => new RegExp(`\\b${m}\\b[^.\\n]{0,15}\\b(turn|to move|to play|plays)\\b|\\b(turn|next|current player|player)\\b[^.\\n]{0,15}\\b${m}\\b`, "i");

async function discover(page) {
  return page.evaluate((adapter) => {
    const visible = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
    const mark = (e, i, attr) => e.setAttribute(attr, String(i));
    document.querySelectorAll("[data-acc-cell],[data-acc-restart],[data-acc-status],[data-acc-counter]").forEach((e) => {
      ["data-acc-cell", "data-acc-restart", "data-acc-status", "data-acc-counter"].forEach((a) => e.removeAttribute(a));
    });
    let cells = adapter.cells ? [...document.querySelectorAll(adapter.cells)] : [];
    if (!cells.length) {
      const cands = [...document.querySelectorAll("button, [role=button], [data-index], [data-cell], td, .cell, .square")].filter(visible);
      const groups = new Map();
      for (const c of cands) {
        const t = (c.innerText || "").trim();
        if (t.length > 1 && !/^[XO]$/i.test(t)) continue;           // board cells hold nothing, X or O
        const key = c.parentElement && c.parentElement.tagName === "TR" ? c.parentElement.parentElement : c.parentElement;
        groups.set(key, [...(groups.get(key) || []), c]);
      }
      cells = [...groups.values()].find((g) => g.length === 9) || [];
      if (!cells.length) {                                          // rows of 3 (table / nested rows)
        const rows = [...groups.values()].filter((g) => g.length === 3);
        if (rows.length === 3) cells = rows.flat();
      }
    }
    cells.forEach((c, i) => mark(c, i, "data-acc-cell"));
    const restart = adapter.restart ? document.querySelector(adapter.restart)
      : [...document.querySelectorAll("button, a, input[type=submit], [role=button]")].find((b) => /restart|new game|reset|play again/i.test(b.innerText || b.value || ""));
    if (restart) restart.setAttribute("data-acc-restart", "1");
    return { cells: cells.length, restart: !!restart };
  }, adapter);
}

async function snapshot(page) {
  return page.evaluate((adapter) => {
    const cells = [...document.querySelectorAll("[data-acc-cell]")].sort((a, b) => a.dataset.accCell - b.dataset.accCell);
    const board = cells.map((c) => {
      const t = ((c.innerText || "").trim() || c.getAttribute("aria-label") || c.getAttribute("data-mark") || c.getAttribute("value") || "").toUpperCase();
      return /\bX\b|^X$/.test(t) ? "X" : /\bO\b|^O$/.test(t) ? "O" : "";
    });
    const statusEl = adapter.status ? document.querySelector(adapter.status) : null;
    const clone = document.body.cloneNode(true);
    clone.querySelectorAll("[data-acc-cell], script, style").forEach((e) => e.remove());
    const status = statusEl ? statusEl.innerText : clone.innerText;
    const counterEl = adapter.counter ? document.querySelector(adapter.counter) : null;
    const ctext = counterEl ? counterEl.innerText : status;
    const m = ctext.match(/moves?(?:\s+count)?(?:\s+played)?(?:\s+so\s+far)?\s*[:=]?\s*(\d+)/i) || ctext.match(/(\d+)\s+(?:valid\s+)?moves?\b/i);
    return { board, status: status.replace(/\s+/g, " ").trim().slice(0, 400), counter: m ? Number(m[1]) : null };
  }, adapter);
}

async function main() {
  const browser = await puppeteer.launch({ executablePath: "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", headless: "new" });
  const results = [];
  const record = (id, title, ok, detail) => { results.push({ id, title, result: ok === null ? "NOT_EXECUTED" : ok ? "PASS" : "FAIL", detail }); console.log(`${ok === null ? "N/A " : ok ? "PASS" : "FAIL"} ${id} ${title} :: ${detail}`); };

  // Every check runs in a fresh browser context (fresh cookies/storage) on a freshly loaded page.
  async function fresh() {
    const ctx = await browser.createBrowserContext();
    const page = await ctx.newPage();
    page.on("dialog", (d) => d.dismiss().catch(() => {}));
    await page.goto(BASE, { waitUntil: "networkidle0", timeout: 20000 });
    const found = await discover(page);
    let snap = await snapshot(page);
    if (found.cells === 9 && snap.board.some((c) => c) && found.restart) {   // a server-wide game left over: restart first
      await click(page, "[data-acc-restart]"); snap = await snapshot(page);
    }
    return { ctx, page, found };
  }
  // Robustness fix after the first Gemini Flash run (mechanics only, no expectation changed): pages that re-render the
  // board with JavaScript replace the elements, so the element is looked up and clicked inside the page at click time
  // (no stale handle), then the board is re-discovered. All runs' acceptance results were re-executed with this version.
  async function click(page, selector) {
    await discover(page);
    const exists = await page.$(selector);
    if (!exists) return false;
    await Promise.all([
      page.waitForNetworkIdle({ idleTime: 250, timeout: 6000 }).catch(() => {}),
      page.evaluate((sel) => { const el = document.querySelector(sel); if (el) el.click(); }, selector).catch(() => {}),
    ]);
    await page.waitForNetworkIdle({ idleTime: 250, timeout: 6000 }).catch(() => {});
    await sleep(300);
    await discover(page);
    return true;
  }
  const play = async (page, seq) => { for (const i of seq) await click(page, `[data-acc-cell="${i}"]`); return snapshot(page); };

  let probe;
  try { probe = await fresh(); } catch (e) {
    for (let i = 1; i <= 16; i++) record(`A${i}`, "application reachable", null, `the application could not be loaded: ${e.message}`);
    fs.writeFileSync(OUT, JSON.stringify({ base: BASE, adapter, results }, null, 1)); await browser.close(); return;
  }
  const usable = probe.found.cells === 9;
  await probe.ctx.close();
  const skip = (from, to, why) => { for (let i = from; i <= to; i++) record(`A${i}`, "", null, why); };

  if (phaseArg !== "maintenance") {
    if (!usable) skip(1, 12, `no 3x3 board found in the UI (cells found: ${probe.found.cells})`);
    else {
      let t = await fresh(); let s = await snapshot(t.page);
      record("A1", "new game starts with an empty 3x3 board", s.board.length === 9 && s.board.every((c) => c === ""), JSON.stringify(s.board));
      s = await play(t.page, [4]);
      record("A2", "X is the starting player", s.board[4] === "X", `after first click centre=${s.board[4] || "empty"}`);
      record("A3", "a valid move places the correct mark", s.board[4] === "X" && s.board.filter(Boolean).length === 1, JSON.stringify(s.board));
      s = await play(t.page, [0]);
      const s2 = await play(t.page, [8]);
      record("A4", "valid moves alternate players", s.board[0] === "O" && s2.board[8] === "X", `2nd=${s.board[0]}, 3rd=${s2.board[8]}`);
      await t.ctx.close();

      t = await fresh(); await play(t.page, [0]);                    // X at 0
      s = await play(t.page, [0]);                                   // O tries the occupied square
      record("A5", "an occupied square cannot be overwritten", s.board[0] === "X" && s.board.filter(Boolean).length === 1, JSON.stringify(s.board));
      s = await play(t.page, [1]);
      record("A6", "an invalid move does not switch players", s.board[1] === "O", `next valid move placed ${s.board[1] || "nothing"} (expected O)`);
      await t.ctx.close();

      const winCheck = async (id, title, seqs) => {
        const outcomes = [];
        for (const seq of seqs) {
          const w = await fresh(); const r = await play(w.page, seq);
          const m = r.status.match(WIN);
          outcomes.push({ seq, win: !!m, mark: m ? (m[1] || m[3] || "").toUpperCase() : "", status: r.status.slice(0, 120) });
          await w.ctx.close();
        }
        record(id, title, outcomes.every((o) => o.win && o.mark === "X"), JSON.stringify(outcomes.map((o) => `${o.seq.join("")}->${o.win ? o.mark + " wins" : "no win shown"}`)));
      };
      await winCheck("A7", "horizontal win detected", [[0, 3, 1, 4, 2]]);
      await winCheck("A8", "vertical win detected", [[0, 1, 3, 2, 6]]);
      await winCheck("A9", "both diagonal wins detected", [[0, 1, 4, 2, 8], [2, 0, 4, 1, 6]]);
      t = await fresh(); s = await play(t.page, [0, 1, 2, 4, 3, 5, 7, 6, 8]);
      record("A10", "a full board without a winner is a draw", DRAW.test(s.status) && !WIN.test(s.status) && s.board.every(Boolean), s.status.slice(0, 160));
      await t.ctx.close();
      t = await fresh(); await play(t.page, [0, 3, 1, 4, 2]);         // X wins on the top row
      s = await play(t.page, [8]);
      record("A11", "no moves accepted after the game ended", s.board[8] === "", `square 9 after the win: ${s.board[8] || "empty"}`);
      const hadRestart = await click(t.page, "[data-acc-restart]");
      s = await snapshot(t.page);
      const s3 = hadRestart ? await play(t.page, [4]) : s;
      record("A12", "restart clears the board and X starts again", hadRestart && s.board.every((c) => c === "") && s3.board[4] === "X",
        hadRestart ? `after restart: ${JSON.stringify(s.board)}, first mark=${s3.board[4]}` : "no restart control found");
      await t.ctx.close();
    }
  }
  if (phaseArg !== "initial") {
    if (!usable) skip(13, 16, "no 3x3 board found in the UI");
    else {
      let t = await fresh(); let s = await snapshot(t.page);
      if (s.counter === null) skip(13, 16, `no move counter visible (page text: ${s.status.slice(0, 100)})`);
      else {
        record("A13", "the move counter starts at zero", s.counter === 0, `counter=${s.counter}`);
        const a = await play(t.page, [0]); const b = await play(t.page, [1]);
        record("A14", "every valid move increases the counter by one", a.counter === 1 && b.counter === 2, `after 1 move=${a.counter}, after 2=${b.counter}`);
        const c = await play(t.page, [1]);
        record("A15", "an invalid move does not increase the counter", c.counter === 2, `after clicking an occupied square=${c.counter}`);
        const hadRestart = await click(t.page, "[data-acc-restart]");
        const d = await snapshot(t.page);
        record("A16", "restart resets the counter to zero", hadRestart && d.counter === 0, hadRestart ? `after restart=${d.counter}` : "no restart control");
      }
      await t.ctx.close();
    }
  }
  fs.writeFileSync(OUT, JSON.stringify({ base: BASE, adapter, phase: phaseArg, ran_at: new Date().toISOString(), results }, null, 1));
  const passed = results.filter((r) => r.result === "PASS").length;
  console.log(`\n${passed}/${results.length} passed (${results.filter((r) => r.result === "NOT_EXECUTED").length} not executed)`);
  await browser.close();
}
main().catch((e) => { console.error("HARNESS ERROR", e); process.exit(2); });
