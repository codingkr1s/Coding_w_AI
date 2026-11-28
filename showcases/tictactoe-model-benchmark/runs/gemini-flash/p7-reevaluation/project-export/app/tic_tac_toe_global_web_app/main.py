import os
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from tic_tac_toe_global_web_app.services import GameService
from tic_tac_toe_global_web_app.controllers import GameController

def create_app() -> FastAPI:
    app = FastAPI(title="Global Tic-Tac-Toe")
    service = GameService()
    controller = GameController(service)

    @app.get("/", response_class=HTMLResponse)
    def read_root():
        return """
        <!DOCTYPE html>
        <html>
        <head>
            <title>Global Tic-Tac-Toe</title>
            <style>
                body { font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; display: flex; flex-direction: column; align-items: center; background: #f4f7f6; color: #333; }
                h1 { margin-top: 40px; color: #2c3e50; }
                .status { font-size: 1.5rem; margin: 20px; font-weight: bold; height: 2rem; }
                .move-counter { font-size: 1.1rem; margin-bottom: 20px; color: #7f8c8d; }
                .board { display: grid; grid-template-columns: repeat(3, 100px); grid-template-rows: repeat(3, 100px); gap: 10px; margin-bottom: 30px; }
                .cell { width: 100px; height: 100px; background: #fff; border: 2px solid #bdc3c7; border-radius: 8px; display: flex; justify-content: center; align-items: center; font-size: 2.5rem; cursor: pointer; transition: background 0.2s; }
                .cell:hover { background: #ecf0f1; }
                .cell.occupied { cursor: default; }
                .cell.X { color: #e74c3c; }
                .cell.O { color: #3498db; }
                button { padding: 10px 25px; font-size: 1rem; cursor: pointer; background: #2ecc71; border: none; border-radius: 5px; color: white; transition: background 0.2s; }
                button:hover { background: #27ae60; }
            </style>
        </head>
        <body>
            <h1>Global Tic-Tac-Toe</h1>
            <div id="status" class="status">Loading...</div>
            <div id="move-counter" class="move-counter">Moves: 0</div>
            <div id="board" class="board"></div>
            <button onclick="resetGame()">Restart Game</button>

            <script>
                async function fetchState() {
                    const res = await fetch('/state');
                    const state = await res.json();
                    render(state);
                }

                function render(state) {
                    const statusEl = document.getElementById('status');
                    if (state.status === 'PLAYING') {
                        statusEl.innerText = `Turn: ${state.current_player}`;
                    } else if (state.status === 'DRAW') {
                        statusEl.innerText = "It's a Draw!";
                    } else {
                        statusEl.innerText = `${state.status.replace('_WINS', '')} Wins!`;
                    }

                    const moveEl = document.getElementById('move-counter');
                    moveEl.innerText = `Moves: ${state.move_count}`;

                    const boardEl = document.getElementById('board');
                    boardEl.innerHTML = '';
                    state.board.forEach((row, rIdx) => {
                        row.forEach((cell, cIdx) => {
                            const cellEl = document.createElement('div');
                            cellEl.className = 'cell' + (cell ? ' occupied ' + cell : '');
                            cellEl.innerText = cell || '';
                            cellEl.onclick = () => makeMove(rIdx, cIdx);
                            boardEl.appendChild(cellEl);
                        });
                    });
                }

                async function makeMove(row, col) {
                    const res = await fetch(`/move?row=${row}&col=${col}`, { method: 'POST' });
                    if (res.status === 400) {
                        const error = await res.json();
                        alert(error.detail || "Invalid Move");
                    } else {
                        await fetchState();
                    }
                }

                async function resetGame() {
                    await fetch('/restart', { method: 'POST' });
                    await fetchState();
                }

                fetchState();
                setInterval(fetchState, 1500);
            </script>
        </body>
        </html>
        """

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/state")
    def get_state():
        return controller.get_game_state()

    @app.post("/move")
    def post_move(row: int, col: int):
        return controller.post_move(row, col)

    @app.post("/restart")
    def post_restart():
        return controller.post_restart()

    return app

app = create_app()

if __name__ == "__main__":
    import uvicorn
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", 8000))
    uvicorn.run(app, host=host, port=port)
