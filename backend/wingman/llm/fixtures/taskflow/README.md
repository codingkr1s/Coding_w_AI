# TaskFlow

A small task manager with a REST API and SQLite persistence.

## Run locally

```bash
pip install -r requirements.txt
uvicorn taskflow.main:app --port 8000
```

Environment variables: `TASKFLOW_DB` (path of the SQLite file, default `taskflow.db`).

## Endpoints

`GET /health`, `POST /tasks`, `GET /tasks?status=open|done`, `POST /tasks/{id}/complete`, `PATCH /tasks/{id}`, `DELETE /tasks/{id}`.

## Tests

```bash
pip install pytest httpx
python -m pytest
```
