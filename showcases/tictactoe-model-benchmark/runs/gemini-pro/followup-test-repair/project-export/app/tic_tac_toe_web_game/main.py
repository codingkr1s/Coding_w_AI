import os
import threading
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from tic_tac_toe_web_game.repositories import SessionRepository
from tic_tac_toe_web_game.services import GameService, SessionCleanupTask
from tic_tac_toe_web_game.controllers import GameController

HTML_CONTENT = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Tic-Tac-Toe Web Game</title>
    <style>
        body { font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; display: flex; flex-direction: column; align-items: center; background-color: #fafafa; margin-top: 50px; }
        h1 { color: #333; }
        .board { display: grid; grid-template-columns: repeat(3, 100px); grid-gap: 10px; margin: 20px; background-color: #333; padding: 10px; border-radius: 10px; }
        .cell { width: 100px; height: 100px; background-color: white; display: flex; justify-content: center; align-items: center; font-size: 4em; cursor: pointer; border-radius: 5px; color: #333; transition: background-color 0.2s; }
        .cell:hover { background-color: #f0f0f0; }
        .cell.taken { cursor: default; }
        .cell.X { color: #0078D7; }
        .cell.O { color: #D83B01; }
        #status { font-size: 1.5em; margin-bottom: 10px; font-weight: bold; color: #555; }
        #move-counter { font-size: 1.2em; margin-bottom: 20px; font-weight: bold; color: #666; }
        button { padding: 10px 20px; font-size: 1em; cursor: pointer; border: none; background-color: #0078D7; color: white; border-radius: 5px; transition: background-color 0.2s; }
        button:hover { background-color: #005A9E; }
    </style>
</head>
<body>
    <h1>Tic-Tac-Toe</h1>
    <div id="status">Loading API Specifications...</div>
    <div id="move-counter">Moves: 0</div>
    <div class="board" id="board">
        <div class="cell" onclick="makeMove(0)"></div>
        <div class="cell" onclick="makeMove(1)"></div>
        <div class="cell" onclick="makeMove(2)"></div>
        <div class="cell" onclick="makeMove(3)"></div>
        <div class="cell" onclick="makeMove(4)"></div>
        <div class="cell" onclick="makeMove(5)"></div>
        <div class="cell" onclick="makeMove(6)"></div>
        <div class="cell" onclick="makeMove(7)"></div>
        <div class="cell" onclick="makeMove(8)"></div>
    </div>
    <button onclick="resetGame()">Restart Game</button>

    <script>
        let sessionId = localStorage.getItem('ttt_session_id');
        let endpoints = {};

        async function init() {
            try {
                const specRes = await fetch('/openapi.json');
                const spec = await specRes.json();
                for (const [path, methods] of Object.entries(spec.paths)) {
                    for (const [method, op] of Object.entries(methods)) {
                        if (op.operationId.startsWith('get_game')) endpoints.get_game = {path, method};
                        if (op.operationId.startsWith('play_move')) endpoints.play_move = {path, method};
                        if (op.operationId.startsWith('reset_game')) endpoints.reset_game = {path, method};
                    }
                }
                await loadGame();
            } catch (e) {
                document.getElementById('status').textContent = "Failed to load API spec.";
                console.error(e);
            }
        }

        async function apiCall(endpointKey, body = null) {
            const ep = endpoints[endpointKey];
            if (!ep) throw new Error('Endpoint not found: ' + endpointKey);
            let url = ep.path;
            
            if (sessionId) {
                if (url.includes('{session_id}')) {
                    url = url.replace('{session_id}', encodeURIComponent(sessionId));
                } else {
                    url += (url.includes('?') ? '&' : '?') + 'session_id=' + encodeURIComponent(sessionId);
                }
            }

            const options = { method: ep.method.toUpperCase(), headers: {} };
            if (body) {
                options.headers['Content-Type'] = 'application/json';
                options.body = JSON.stringify(body);
            }
            
            const res = await fetch(url, options);
            if (!res.ok) {
                console.warn('API returned an error', res.status);
                const data = await res.json().catch(() => null);
                throw new Error(data ? JSON.stringify(data) : 'API Error');
            }
            const data = await res.json();
            if (data.session_id && !sessionId) {
                sessionId = data.session_id;
                localStorage.setItem('ttt_session_id', sessionId);
            }
            return data;
        }

        function updateBoard(game) {
            const cells = document.querySelectorAll('.cell');
            for (let i = 0; i < 9; i++) {
                let val = game.board[i];
                if (val && val.includes('.')) val = val.split('.')[1];
                
                cells[i].textContent = val !== 'EMPTY' ? val : '';
                cells[i].className = 'cell';
                if (val !== 'EMPTY' || (game.status && !game.status.includes('IN_PROGRESS'))) {
                    cells[i].classList.add('taken');
                    if (val === 'X') cells[i].classList.add('X');
                    if (val === 'O') cells[i].classList.add('O');
                }
            }
            
            let statusText = "Loading...";
            if (game.status) {
                let statusVal = game.status;
                if (statusVal.includes('.')) statusVal = statusVal.split('.')[1];
                
                let turnVal = game.current_turn;
                if (turnVal && turnVal.includes('.')) turnVal = turnVal.split('.')[1];

                if (statusVal === 'IN_PROGRESS') statusText = "Current Turn: " + turnVal;
                else if (statusVal === 'X_WON') statusText = "X Won!";
                else if (statusVal === 'O_WON') statusText = "O Won!";
                else if (statusVal === 'DRAW') statusText = "Draw!";
                else statusText = statusVal;
            }
            document.getElementById('status').textContent = statusText;
            document.getElementById('move-counter').textContent = "Moves: " + (game.move_count || 0);
        }

        async function loadGame() {
            try {
                const game = await apiCall('get_game');
                updateBoard(game);
            } catch (e) {
                console.error("loadGame failed", e);
            }
        }

        async function makeMove(position) {
            try {
                const game = await apiCall('play_move', { position: position });
                updateBoard(game);
            } catch (e) {
                console.error("makeMove failed", e);
            }
        }

        async function resetGame() {
            try {
                const game = await apiCall('reset_game');
                updateBoard(game);
            } catch (e) {
                console.error("resetGame failed", e);
            }
        }

        init();
    </script>
</body>
</html>
"""

def create_app() -> FastAPI:
    repository = SessionRepository()
    game_service = GameService(repository)
    game_controller = GameController(game_service)
    cleanup_task = SessionCleanupTask(repository)
    
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Start the background session cleanup task as a daemon thread
        thread = threading.Thread(target=cleanup_task.run, daemon=True)
        thread.start()
        yield

    app = FastAPI(title="Tic-Tac-Toe Web Game API", lifespan=lifespan)
    
    if hasattr(game_controller, "router"):
        app.include_router(game_controller.router)
    else:
        raise RuntimeError("GameController must expose a 'router' attribute set up by APIRouter.")

    @app.get("/health")
    def health():
        return {"status": "ok"}
        
    @app.get("/")
    def index():
        return HTMLResponse(content=HTML_CONTENT)

    return app

app = create_app()
