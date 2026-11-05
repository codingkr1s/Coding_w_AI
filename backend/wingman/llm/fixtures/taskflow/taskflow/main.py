"""Application entry point: wires repository -> service -> controller and registers the routes."""

from __future__ import annotations

import os

from fastapi import FastAPI, Response

from taskflow.controllers import TaskController, TaskIn, TaskOut
from taskflow.repositories import TaskRepository
from taskflow.services import TaskService


def create_app(db_path: str | None = None) -> FastAPI:
    path = db_path or os.environ.get("TASKFLOW_DB", "taskflow.db")
    controller = TaskController(TaskService(TaskRepository(path)))
    app = FastAPI(title="TaskFlow")

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.post("/tasks", status_code=201, response_model=TaskOut)
    def create(payload: TaskIn):
        return controller.post_task(payload)

    @app.get("/tasks", response_model=list[TaskOut])
    def list_tasks(status: str = ""):
        return controller.get_tasks(status)

    @app.post("/tasks/{task_id}/complete", response_model=TaskOut)
    def complete(task_id: int):
        return controller.complete(task_id)

    @app.patch("/tasks/{task_id}", response_model=TaskOut)
    def patch(task_id: int, payload: TaskIn):
        return controller.patch_task(task_id, payload)

    @app.delete("/tasks/{task_id}", status_code=204)
    def delete(task_id: int):
        controller.delete_task(task_id)
        return Response(status_code=204)

    return app


app = create_app()
