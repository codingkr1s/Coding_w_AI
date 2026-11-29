// Battleships hot-seat frontend: vanilla ES modules, no framework.

const API = "/api";
const BOARD_SIZE = 8;
const FLEET = [2, 3, 3, 4, 5];
const SESSION_PREFIX = "battleships.session.";
const LAST_GAME_KEY = "battleships.lastGame";

const app = {
  gameId: null,
  tokens: {},
  me: null,
  state: null,
  board: null,
  orientation: "HORIZONTAL",
  length: null,
  selectedShipId: null,
  error: "",
  busy: false,
  showStatistics: false,
  statistics: null,
};

/* ------------------------------ helpers ------------------------------ */

function escapeHtml(value) {
  return String(value === undefined || value === null ? "" : value).replace(
    /[&<>"']/g,
    (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]),
  );
}

function errorHtml() {
  return app.error ? `<p class="error">${escapeHtml(app.error)}</p>` : "";
}

async function api(path, options = {}) {
  const response = await fetch(API + path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  let payload = null;
  try {
    payload = await response.json();
  } catch (error) {
    payload = null;
  }
  if (!response.ok) {
    const raw = payload && (payload.message || payload.detail);
    const message = typeof raw === "string" ? raw : `Request failed with status ${response.status}`;
    throw new Error(message);
  }
  return payload;
}

function token() {
  return app.tokens[app.me];
}

function saveSession() {
  if (!app.gameId) return;
  localStorage.setItem(
    SESSION_PREFIX + app.gameId,
    JSON.stringify({ tokens: app.tokens, me: app.me }),
  );
  localStorage.setItem(LAST_GAME_KEY, app.gameId);
}

function loadSession(gameId) {
  try {
    return JSON.parse(localStorage.getItem(SESSION_PREFIX + gameId) || "null");
  } catch (error) {
    return null;
  }
}

function players() {
  return app.state && Array.isArray(app.state.players) ? app.state.players : [];
}

function playerName(id) {
  const found = players().find((player) => Number(player.id) === Number(id));
  return found && found.name ? found.name : "Player";
}

function playerIdByName(name) {
  if (name === undefined || name === null) return null;
  const found = players().find((player) => String(player.name) === String(name));
  return found ? found.id : null;
}

function isHandoverPending() {
  if (!app.state) return false;
  if (app.state.handover_pending) return true;
  if (app.state.handover_player !== undefined && app.state.handover_player !== null) return true;
  return app.state.pending_handover_player_id !== undefined && app.state.pending_handover_player_id !== null;
}

function pendingPlayerId() {
  if (!app.state) return null;
  if (app.state.pending_handover_player_id !== undefined && app.state.pending_handover_player_id !== null) {
    return app.state.pending_handover_player_id;
  }
  if (app.state.pending_player_id !== undefined && app.state.pending_player_id !== null) {
    return app.state.pending_player_id;
  }
  return playerIdByName(app.state.handover_player);
}

function currentPlayerId() {
  if (!app.state) return null;
  if (app.state.current_player_id !== undefined && app.state.current_player_id !== null) {
    return app.state.current_player_id;
  }
  return playerIdByName(app.state.current_player);
}

function winnerId() {
  if (!app.state) return null;
  if (app.state.winner_id !== undefined && app.state.winner_id !== null) {
    return app.state.winner_id;
  }
  return playerIdByName(app.state.winner);
}

function attacks() {
  if (!app.state) return [];
  if (Array.isArray(app.state.attacks)) return app.state.attacks;
  if (Array.isArray(app.state.history)) return app.state.history;
  return [];
}

function attackAttackerId(attack) {
  if (attack.attacker_id !== undefined && attack.attacker_id !== null) return attack.attacker_id;
  return playerIdByName(attack.attacker);
}

function attackTargetId(attack) {
  if (attack.target_player_id !== undefined && attack.target_player_id !== null) return attack.target_player_id;
  return playerIdByName(attack.target);
}

function cellsOf(ship) {
  const cells = [];
  const horizontal = String(ship.orientation || "HORIZONTAL").toUpperCase().startsWith("H");
  for (let index = 0; index < Number(ship.length || 0); index += 1) {
    cells.push({
      row: Number(ship.row) + (horizontal ? 0 : index),
      col: Number(ship.col) + (horizontal ? index : 0),
    });
  }
  return cells;
}

function shipAt(ships, row, col) {
  return ships.find((ship) =>
    cellsOf(ship).some((cell) => cell.row === row && cell.col === col),
  );
}

function remainingLengths(ships) {
  const pool = FLEET.slice();
  ships.forEach((ship) => {
    const index = pool.indexOf(Number(ship.length));
    if (index >= 0) pool.splice(index, 1);
  });
  return pool;
}

function coordinateLabel(row, col) {
  return `${String.fromCharCode(65 + Number(row))}${Number(col) + 1}`;
}

function sunkCellKeys(name) {
  const sunk = app.state && Array.isArray(app.state.sunk_ships) ? app.state.sunk_ships : [];
  const keys = new Set();
  sunk.forEach((ship) => {
    if (!ship || String(ship.player) !== String(name)) return;
    const cells = Array.isArray(ship.cells) ? ship.cells : [];
    cells.forEach((label) => {
      const match = /^([A-Za-z])(\d+)$/.exec(String(label));
      if (!match) return;
      const row = match[1].toUpperCase().charCodeAt(0) - 65;
      const col = Number(match[2]) - 1;
      keys.add(`${row},${col}`);
    });
  });
  return keys;
}

function boardHtml({ id = "", ships = [], shots = [], interactive = false, showShips = true, label = "board", sunkCells = new Set() }) {
  const shipCells = new Set();
  if (showShips) {
    ships.forEach((ship) => cellsOf(ship).forEach((cell) => shipCells.add(`${cell.row},${cell.col}`)));
  }
  const shotMap = new Map();
  shots.forEach((shot) => shotMap.set(`${shot.row},${shot.col}`, String(shot.result || "").toUpperCase()));

  const cells = [];
  for (let row = 0; row < BOARD_SIZE; row += 1) {
    for (let col = 0; col < BOARD_SIZE; col += 1) {
      const key = `${row},${col}`;
      const classes = ["cell"];
      if (shipCells.has(key)) classes.push("ship");
      const result = shotMap.get(key);
      if (result === "HIT") classes.push("hit");
      else if (result === "MISS") classes.push("miss");
      if (sunkCells.has(key)) classes.push("sunk");
      const disabled = !interactive || Boolean(result);
      cells.push(
        `<button type="button" class="${classes.join(" ")}" data-row="${row}" data-col="${col}"` +
          ` aria-label="${escapeHtml(label)} ${coordinateLabel(row, col)}"${disabled ? " disabled" : ""}></button>`,
      );
    }
  }
  return `<div class="board"${id ? ` id="${id}"` : ""} role="grid">${cells.join("")}</div>`;
}

function normalizeGameResponse(data) {
  const payload = data || {};
  const id = payload.id || payload.game_id || payload.gameId || null;
  const list = Array.isArray(payload.players) ? payload.players : [];
  const tokens = {};
  list.forEach((player) => {
    if (player && player.token) tokens[player.id] = player.token;
  });
  if (payload.tokens && typeof payload.tokens === "object") {
    Object.keys(payload.tokens).forEach((key) => {
      if (!tokens[key]) tokens[key] = payload.tokens[key];
    });
  }
  return { id, players: list, tokens };
}

/* ----------------------------- data flow ----------------------------- */

async function refresh() {
  if (!app.gameId) {
    render();
    return;
  }
  app.state = await api(`/games/${app.gameId}`);
  app.board = null;
  if (!isHandoverPending() && app.me !== null && token()) {
    try {
      app.board = await api(`/games/${app.gameId}/board?token=${encodeURIComponent(token())}`);
    } catch (error) {
      app.board = null;
    }
  }
  render();
}

async function run(action) {
  if (app.busy) return;
  app.busy = true;
  app.error = "";
  render();
  try {
    await action();
    app.busy = false;
    await refresh();
  } catch (error) {
    app.busy = false;
    app.error = error && error.message ? error.message : String(error);
    render();
  }
}

/* ------------------------------- views ------------------------------- */

function render() {
  const root = document.getElementById("app");
  if (!root) return;
  if (app.showStatistics) {
    renderStatistics(root);
    return;
  }
  if (!app.gameId) {
    renderStart(root);
    return;
  }
  if (!app.state) {
    root.innerHTML = `<section class="card"><p>Loading&hellip;</p>${errorHtml()}</section>`;
    return;
  }
  const status = String(app.state.status || "").toUpperCase();
  if (status === "FINISHED") {
    renderFinished(root);
    return;
  }
  if (isHandoverPending()) {
    renderHandover(root);
    return;
  }
  if (status === "PLACING") {
    renderPlacement(root);
    return;
  }
  renderBattle(root);
}

function renderStart(root) {
  root.innerHTML = `
    <section class="card">
      <h2>New game</h2>
      <form id="start-form" class="stack">
        <label>Player 1 name
          <input name="p1" maxlength="20" required autocomplete="off" />
        </label>
        <label>Player 2 name
          <input name="p2" maxlength="20" required autocomplete="off" />
        </label>
        <button type="submit" ${app.busy ? "disabled" : ""}>Start game</button>
      </form>
      <button type="button" id="statistics" ${app.busy ? "disabled" : ""}>Statistics</button>
      ${errorHtml()}
    </section>`;
  const form = document.getElementById("start-form");
  if (form) form.addEventListener("submit", onStart);
  const statsButton = document.getElementById("statistics");
  if (statsButton) statsButton.addEventListener("click", () => openStatistics());
}

function renderHandover(root) {
  const pendingId = pendingPlayerId();
  const name = app.state.handover_player || app.state.pending_player_name || playerName(pendingId);
  root.innerHTML = `
    <section class="card handover">
      <h2>Handover</h2>
      <p class="handover-name">${escapeHtml(name)}</p>
      <p>Pass the device to ${escapeHtml(name)}. Both boards stay hidden until the handover is confirmed.</p>
      <button id="confirm-handover" ${app.busy ? "disabled" : ""}>I am ${escapeHtml(name)}</button>
      ${errorHtml()}
    </section>`;
  const button = document.getElementById("confirm-handover");
  if (button) {
    button.addEventListener("click", () => {
      app.me = pendingId;
      saveSession();
      run(() =>
        api(`/games/${app.gameId}/handover`, {
          method: "POST",
          body: JSON.stringify({ token: token() }),
        }),
      );
    });
  }
}

function renderPlacement(root) {
  const ships = (app.board && app.board.ships) || [];
  const remaining = remainingLengths(ships);
  if (!remaining.includes(app.length)) {
    app.length = remaining.length ? remaining[0] : null;
  }
  const name = playerName(app.me);

  root.innerHTML = `
    <section class="card">
      <h2>${escapeHtml(name)} &mdash; place your fleet</h2>
      <p class="hint">Pick a ship length and an orientation, then click a cell. Click a placed ship to select it, then click a cell to move it.</p>
      <div class="toolbar">
        <div class="lengths">
          ${FLEET.map((length) => {
            const available = remaining.includes(length);
            const active = app.length === length;
            return `<button type="button" class="chip${active ? " active" : ""}" data-length="${length}"${available ? "" : " disabled"}>${length}</button>`;
          }).join("")}
        </div>
        <div class="orientations">
          <button type="button" class="chip${app.orientation === "HORIZONTAL" ? " active" : ""}" data-orientation="HORIZONTAL">Horizontal</button>
          <button type="button" class="chip${app.orientation === "VERTICAL" ? " active" : ""}" data-orientation="VERTICAL">Vertical</button>
        </div>
      </div>
      ${boardHtml({ id: "placement-board", ships, shots: [], interactive: true, showShips: true, label: "placement" })}
      <div class="actions">
        <button type="button" id="auto-place" ${app.busy ? "disabled" : ""}>Auto place</button>
        <button type="button" id="ready" ${app.busy || remaining.length ? "disabled" : ""}>Ready</button>
      </div>
      ${errorHtml()}
    </section>`;

  root.querySelectorAll("[data-length]").forEach((button) => {
    button.addEventListener("click", () => {
      app.length = Number(button.dataset.length);
      app.selectedShipId = null;
      render();
    });
  });

  root.querySelectorAll("[data-orientation]").forEach((button) => {
    button.addEventListener("click", () => {
      app.orientation = button.dataset.orientation;
      render();
    });
  });

  const board = document.getElementById("placement-board");
  if (board) {
    board.querySelectorAll(".cell").forEach((cell) => {
      cell.addEventListener("click", () => {
        onPlacementCell(Number(cell.dataset.row), Number(cell.dataset.col));
      });
    });
  }

  const autoButton = document.getElementById("auto-place");
  if (autoButton) {
    autoButton.addEventListener("click", () => {
      app.selectedShipId = null;
      run(() =>
        api(`/games/${app.gameId}/ships/auto`, {
          method: "POST",
          body: JSON.stringify({ token: token() }),
        }),
      );
    });
  }

  const readyButton = document.getElementById("ready");
  if (readyButton) {
    readyButton.addEventListener("click", () => {
      app.selectedShipId = null;
      run(() =>
        api(`/games/${app.gameId}/ready`, {
          method: "POST",
          body: JSON.stringify({ token: token() }),
        }),
      );
    });
  }
}

function renderBattle(root) {
  const myId = Number(app.me);
  const all = attacks();
  const ownShots = all.filter((attack) => Number(attackTargetId(attack)) === myId);
  const enemyShots = all.filter((attack) => Number(attackAttackerId(attack)) === myId);
  const ownShips = (app.board && app.board.ships) || [];
  const activeId = currentPlayerId();
  const myTurn = activeId !== null && activeId !== undefined && Number(activeId) === myId;
  const myName = playerName(myId);
  const opponent = players().find((player) => Number(player.id) !== myId);
  const opponentName = opponent && opponent.name ? opponent.name : null;
  const ownSunkCells = sunkCellKeys(myName);
  const enemySunkCells = opponentName ? sunkCellKeys(opponentName) : new Set();

  const history = all
    .slice()
    .reverse()
    .map((attack) => {
      const result = String(attack.result || "").toUpperCase();
      return `<li><span class="who">${escapeHtml(playerName(attackAttackerId(attack)))}</span> &rarr; ${escapeHtml(
        coordinateLabel(attack.row, attack.col),
      )} <span class="result ${result === "HIT" ? "hit" : "miss"}">${escapeHtml(result)}</span></li>`;
    })
    .join("");

  root.innerHTML = `
    <section class="card">
      <h2>${escapeHtml(playerName(myId))} &mdash; ${myTurn ? "your turn" : "waiting"}</h2>
      <div class="boards">
        <div>
          <h3>Your waters</h3>
          ${boardHtml({ ships: ownShips, shots: ownShots, interactive: false, showShips: true, label: "own", sunkCells: ownSunkCells })}
        </div>
        <div>
          <h3>Enemy waters</h3>
          ${boardHtml({ id: "enemy-board", ships: [], shots: enemyShots, interactive: myTurn, showShips: false, label: "enemy", sunkCells: enemySunkCells })}
        </div>
      </div>
      ${errorHtml()}
      <h3>Attack history</h3>
      <ol class="history">${history || "<li>No attacks yet.</li>"}</ol>
    </section>`;

  const enemyBoard = document.getElementById("enemy-board");
  if (enemyBoard && myTurn) {
    enemyBoard.querySelectorAll(".cell").forEach((cell) => {
      cell.addEventListener("click", () => {
        onAttack(Number(cell.dataset.row), Number(cell.dataset.col));
      });
    });
  }
}

function renderFinished(root) {
  const winner = winnerId();
  const winnerLabel = winner === undefined || winner === null ? "Nobody" : playerName(winner);
  root.innerHTML = `
    <section class="card handover">
      <h2>Game over</h2>
      <p class="handover-name">${escapeHtml(winnerLabel)} wins!</p>
      <button id="new-game" ${app.busy ? "disabled" : ""}>Start a new game</button>
      <button type="button" id="statistics" ${app.busy ? "disabled" : ""}>Statistics</button>
      ${errorHtml()}
    </section>`;
  const button = document.getElementById("new-game");
  if (button) button.addEventListener("click", onNewGame);
  const statsButton = document.getElementById("statistics");
  if (statsButton) statsButton.addEventListener("click", () => openStatistics());
}

function renderStatistics(root) {
  const rows = Array.isArray(app.statistics) ? app.statistics : [];
  let body;
  if (app.statistics === null) {
    body = `<p>Loading&hellip;</p>`;
  } else if (rows.length) {
    body = `<ul class="statistics">${rows
      .map(
        (player) =>
          `<li><span class="who">${escapeHtml(player.name)}</span> <span class="wins">${escapeHtml(player.wins)}</span></li>`,
      )
      .join("")}</ul>`;
  } else {
    body = `<p>No games completed yet</p>`;
  }
  root.innerHTML = `
    <section class="card">
      <h2>Statistics</h2>
      ${body}
      ${errorHtml()}
      <button type="button" id="statistics-back" ${app.busy ? "disabled" : ""}>Back</button>
    </section>`;
  const backButton = document.getElementById("statistics-back");
  if (backButton) {
    backButton.addEventListener("click", () => {
      app.showStatistics = false;
      app.statistics = null;
      app.error = "";
      render();
    });
  }
}

/* ------------------------------ actions ------------------------------ */

async function openStatistics() {
  app.showStatistics = true;
  app.statistics = null;
  app.error = "";
  render();
  try {
    const data = await api("/statistics");
    app.statistics = data && Array.isArray(data.players) ? data.players : [];
  } catch (error) {
    app.statistics = [];
    app.error = error && error.message ? error.message : String(error);
  }
  render();
}

async function onStart(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const player1 = form.p1.value.trim();
  const player2 = form.p2.value.trim();
  if (!player1 || !player2) {
    app.error = "Both player names are required";
    render();
    return;
  }
  await run(async () => {
    const data = await api("/games", {
      method: "POST",
      body: JSON.stringify({ player1_name: player1, player2_name: player2 }),
    });
    const game = normalizeGameResponse(data);
    if (!game.id) throw new Error("The server did not return a game id");
    app.gameId = game.id;
    app.tokens = game.tokens;
    app.me = game.players.length ? game.players[0].id : Number(Object.keys(game.tokens)[0]);
    app.state = null;
    app.board = null;
    app.selectedShipId = null;
    saveSession();
    const url = new URL(window.location.href);
    url.searchParams.set("game", game.id);
    window.history.replaceState({}, "", url);
  });
}

async function onPlacementCell(row, col) {
  const ships = (app.board && app.board.ships) || [];
  const existing = shipAt(ships, row, col);

  if (app.selectedShipId !== null) {
    const shipId = app.selectedShipId;
    app.selectedShipId = null;
    await run(() =>
      api(`/games/${app.gameId}/ships/${shipId}`, {
        method: "PUT",
        body: JSON.stringify({ token: token(), row, col, orientation: app.orientation }),
      }),
    );
    return;
  }

  if (existing) {
    app.selectedShipId = existing.id;
    render();
    return;
  }

  if (!app.length) {
    app.error = "Select a ship length first.";
    render();
    return;
  }

  const length = app.length;
  await run(() =>
    api(`/games/${app.gameId}/ships`, {
      method: "POST",
      body: JSON.stringify({ token: token(), length, row, col, orientation: app.orientation }),
    }),
  );
}

async function onAttack(row, col) {
  await run(() =>
    api(`/games/${app.gameId}/attacks`, {
      method: "POST",
      body: JSON.stringify({ token: token(), row, col }),
    }),
  );
}

async function onNewGame() {
  await run(async () => {
    const data = await api(`/games/${app.gameId}/new`, { method: "POST" });
    const game = normalizeGameResponse(data);
    if (!game.id) throw new Error("The server did not return a game id");
    app.gameId = game.id;
    app.tokens = game.tokens;
    app.me = game.players.length ? game.players[0].id : Number(Object.keys(game.tokens)[0]);
    app.state = null;
    app.board = null;
    app.selectedShipId = null;
    saveSession();
    const url = new URL(window.location.href);
    url.searchParams.set("game", game.id);
    window.history.replaceState({}, "", url);
  });
}

/* -------------------------------- boot -------------------------------- */

async function boot() {
  const params = new URLSearchParams(window.location.search);
  const gameId = params.get("game") || localStorage.getItem(LAST_GAME_KEY);
  if (gameId) {
    const session = loadSession(gameId);
    if (session && session.tokens && Object.keys(session.tokens).length) {
      app.gameId = gameId;
      app.tokens = session.tokens;
      app.me = session.me === undefined || session.me === null ? Number(Object.keys(session.tokens)[0]) : session.me;
      try {
        await refresh();
        return;
      } catch (error) {
        app.gameId = null;
        app.tokens = {};
        app.me = null;
        app.state = null;
        app.error = "Could not resume the saved game. Start a new one.";
      }
    }
  }
  render();
}

boot();
