"""Application entry point.

Builds the Flask application, wires the controller and registers the HTTP
routes.  All game rules live in :mod:`tic_tac_toe.models`; this module only
connects the pieces together.
"""
import os

from flask import Flask, jsonify, request

from tic_tac_toe.controllers import GameController


def create_app() -> Flask:
    """Create and configure the Flask application."""
    app = Flask(__name__)
    app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-key-change-me")

    controller = GameController()

    @app.get("/health")
    def health():
        return jsonify(status="ok")

    @app.get("/")
    def index():
        return controller.index()

    @app.post("/move")
    def submit_move():
        return controller.submit_move(
            request.form.get("row"),
            request.form.get("col"),
        )

    @app.post("/restart")
    def restart():
        return controller.restart()

    return app


app = create_app()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")))
