"""Entry point: `uvicorn wingman.main:app --reload` (or `python -m wingman.main`)."""

import logging

import uvicorn

from .api import create_app

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

app = create_app()

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
