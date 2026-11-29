"""HTML rendering service for the Tic-Tac-Toe web interface.

This module contains the :class:`PageRenderer`, which turns a :class:`Game`
into a complete server-rendered HTML page.  It has no knowledge of Flask
request or session objects; the controller passes in the game and any inline
error message.
"""

from __future__ import annotations

from jinja2 import Environment

from tic_tac_toe.models import Game


_TEMPLATE_SOURCE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Tic-Tac-Toe</title>
  <style>
    :root {
      color-scheme: light dark;
      font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }
    body {
      margin: 0;
      min-height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      background: #f4f4f5;
      color: #18181b;
    }
    main {
      width: min(92vw, 28rem);
      padding: 1.5rem;
      background: #ffffff;
      border-radius: 0.75rem;
      box-shadow: 0 10px 30px rgba(0, 0, 0, 0.08);
    }
    h1 {
      margin: 0 0 0.75rem;
      font-size: 1.5rem;
      text-align: center;
    }
    .status {
      margin: 0 0 0.75rem;
      min-height: 1.5rem;
      font-size: 1.125rem;
      font-weight: 600;
      text-align: center;
    }
    .move-counter {
      margin: 0 0 0.75rem;
      font-size: 0.95rem;
      font-weight: 500;
      text-align: center;
      color: #52525b;
    }
    .error {
      margin: 0 0 0.75rem;
      padding: 0.5rem 0.75rem;
      border-radius: 0.375rem;
      background: #fee2e2;
      color: #991b1b;
      font-size: 0.95rem;
      text-align: center;
    }
    .board {
      display: grid;
      grid-template-rows: repeat(3, 1fr);
      gap: 0.5rem;
      margin: 0 auto 1rem;
      width: 100%;
      aspect-ratio: 1 / 1;
    }
    .board-row {
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 0.5rem;
    }
    .cell-form {
      display: contents;
    }
    .cell {
      width: 100%;
      height: 100%;
      min-height: 4rem;
      border: 2px solid #d4d4d8;
      border-radius: 0.5rem;
      background: #fafafa;
      color: #18181b;
      font-size: clamp(2rem, 8vw, 3rem);
      font-weight: 700;
      line-height: 1;
      cursor: pointer;
      transition: background 120ms ease, border-color 120ms ease;
    }
    .cell:hover {
      background: #f0f0f1;
      border-color: #a1a1aa;
    }
    .cell:focus-visible {
      outline: 3px solid #2563eb;
      outline-offset: 2px;
    }
    .cell.taken {
      background: #e4e4e7;
      border-color: #a1a1aa;
      cursor: not-allowed;
    }
    .cell.taken:hover {
      background: #e4e4e7;
      border-color: #a1a1aa;
    }
    .restart-form {
      display: flex;
      justify-content: center;
    }
    .restart {
      padding: 0.6rem 1.25rem;
      border: 2px solid #2563eb;
      border-radius: 0.5rem;
      background: #2563eb;
      color: #ffffff;
      font-size: 1rem;
      font-weight: 600;
      cursor: pointer;
    }
    .restart:hover {
      background: #1d4ed8;
      border-color: #1d4ed8;
    }
    .restart:focus-visible {
      outline: 3px solid #1e40af;
      outline-offset: 2px;
    }
    @media (prefers-color-scheme: dark) {
      body { background: #18181b; color: #f4f4f5; }
      main { background: #27272a; box-shadow: none; }
      .cell { background: #3f3f46; border-color: #52525b; color: #f4f4f5; }
      .cell:hover { background: #52525b; border-color: #71717a; }
      .cell.taken { background: #52525b; border-color: #71717a; }
      .cell.taken:hover { background: #52525b; border-color: #71717a; }
      .move-counter { color: #d4d4d8; }
      .error { background: #7f1d1d; color: #fecaca; }
    }
  </style>
</head>
<body>
  <main>
    <h1>Tic-Tac-Toe</h1>
    <p id="status" class="status" role="status" aria-live="polite">{{ status_text }}</p>
    <p id="move-counter" class="move-counter" aria-label="Move count" data-move-count="{{ move_count }}">Move count: {{ move_count }}</p>
    {% if error_message %}
    <p class="error" role="alert">{{ error_message }}</p>
    {% endif %}
    <div class="board" aria-label="Tic-Tac-Toe board">
      {% for row_cells in rows %}
      <div class="board-row">
        {% for cell in row_cells %}
        <form method="post" action="/move" class="cell-form">
          <input type="hidden" name="row" value="{{ cell.row }}">
          <input type="hidden" name="col" value="{{ cell.col }}">
          <button type="submit" class="cell{% if cell.mark %} taken{% else %} empty{% endif %}" aria-label="{{ cell.label }}">{{ cell.mark if cell.mark else '' }}</button>
        </form>
        {% endfor %}
      </div>
      {% endfor %}
    </div>
    <form method="post" action="/restart" class="restart-form">
      <button type="submit" class="restart">Restart</button>
    </form>
  </main>
</body>
</html>
"""


_ENVIRONMENT = Environment(autoescape=True)
_TEMPLATE = _ENVIRONMENT.from_string(_TEMPLATE_SOURCE)


class PageRenderer:
    """Render the complete Tic-Tac-Toe HTML page from a :class:`Game`.

    Every one of the nine cells is rendered as its own form that posts the
    cell's row and column to ``POST /move``.  Occupied cells and cells of a
    finished game are still rendered as submittable forms so that the server
    can return the appropriate inline error message.  The page also renders the
    move counter read from :meth:`Game.get_move_count`.

    [wingman: class:PageRenderer REQ-1 REQ-5 REQ-10 REQ-11 REQ-13 REQ-14 REQ-17 REQ-19 REQ-20 REQ-26 REQ-29]
    """

    def render_page(self, game: Game, error_message: str | None) -> str:
        """Render the full HTML page for ``game`` with an optional inline error.

        The returned markup always contains exactly nine cell buttons arranged
        in three rows of three.  Each button is inside its own form with hidden
        ``row`` and ``col`` fields targeting ``POST /move``.  The status line is
        exposed as a live region, the move counter is rendered with a text
        label identifying it as the move count, and every cell carries an
        accessible label describing its position and content.

        [wingman: REQ-1 REQ-5 REQ-10 REQ-11 REQ-13 REQ-14 REQ-17 REQ-19 REQ-20 REQ-26 REQ-29]
        """
        if game is None:
            raise ValueError("A Game instance is required to render the page.")
        if error_message is not None and not isinstance(error_message, str):
            raise TypeError("error_message must be a string or None.")

        rows: list[list[dict[str, object]]] = []
        for row in range(1, 4):
            row_cells: list[dict[str, object]] = []
            for col in range(1, 4):
                mark = game._board.cell_at(row, col)
                label = f"Row {row}, column {col}, {mark if mark else 'empty'}"
                row_cells.append(
                    {
                        "row": row,
                        "col": col,
                        "mark": mark,
                        "label": label,
                    }
                )
            rows.append(row_cells)

        return _TEMPLATE.render(
            rows=rows,
            status_text=game.status_text(),
            move_count=game.get_move_count(),
            error_message=error_message,
            game_over=game.is_over(),
        )
