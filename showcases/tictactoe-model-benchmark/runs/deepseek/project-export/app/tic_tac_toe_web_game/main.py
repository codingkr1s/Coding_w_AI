"""Application entry point for the Tic-Tac-Toe web game.

Exposes a module-level Flask application object named ``app`` built by the
``create_app()`` factory from :mod:`tic_tac_toe_web_game.controllers`, and adds
a ``GET /health`` liveness probe. Run with::

    python -m tic_tac_toe_web_game.main
"""

import os

from tic_tac_toe_web_game.controllers import create_app

app = create_app()


@app.get("/health")
def health() -> dict:
    """Liveness probe used by deployment tooling."""
    return {"status": "ok"}


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port)
