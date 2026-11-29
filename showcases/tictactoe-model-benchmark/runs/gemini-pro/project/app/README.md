# Tic-Tac-Toe Web Game

A simple, modern Tic-Tac-Toe web game for two players sharing the same device. It utilizes a Vanilla JavaScript frontend and a Python REST API backend, managing state via an in-memory session dictionary to support concurrent games without needing a database.

## Features
- Play standard Tic-Tac-Toe rules (alternate turns, invalid move prevention, win/draw detection).
- Support for concurrent game sessions isolated by automatically handled session IDs.
- Automatic background cleanup of inactive sessions.
- Resume gameplay even if you refresh the page.

## Installation

Ensure you have Python 3.12 installed, then run:

```bash
pip install -r requirements.txt
```

## Running the Application

Start the server via Uvicorn:

```bash
uvicorn tic_tac_toe_web_game.main:app --reload
```

Once the server is running, navigate to `http://127.0.0.1:8000/` in your web browser to play the game.

## Environment Variables

- `CLEANUP_TIMEOUT_MINUTES`: (Optional) Specifies the period (in minutes) after which an inactive session will be pruned from memory by the cleanup background thread.

## Running Tests

To run the tests, simply execute:

```bash
python -m pytest
```
