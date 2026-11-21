# Showcase 01-task-manager (small), mode: real

> Real LLM run.

- Total time: 607.8 s; LLM calls: 23; tokens in/out: 170498/137696; cost: 0.0738
- Requirements: 15; code files: 24; deviations: 0 (0 blocking)
- Tests: {"runner": "docker", "ok": true, "counts": {"passed": 92, "failed": 0, "error": 0, "skipped": 0}, "uncovered_requirements": [], "attempt": 1}
- Mutation: {"file": "wingman_task_cli/services.py", "replaced": "raise TaskNotFoundError(f'no task with ID {task_id}')", "with": "pass"}
- Deployment: {"files": [".dockerignore", ".env.example", "Dockerfile", "docker-compose.yml", "run.ps1", "run.sh"], "verified_by_real_container_run": true, "checks": {"entrypoint module exists": "passed", "requirements.txt present": "passed", "health route exists in the code": "passed", "Dockerfile is non-root and has a CMD": "passed", "docker build": "passed", "container starts and answers": "passed"}}
- Drift after maintenance: {"structural_items": 0, "edited_files": []}
- Traceability: {"requirements": 15, "with_code": 15, "with_tests": 15}
- Final phases: {"requirements": "approved", "design": "approved", "refinement": "approved", "code": "approved", "tests": "approved", "deploy": "stale", "maintenance": "approved"}
- Bug report (Change Studio): {"id": "CH-1", "status": "completed", "files": ["wingman_task_cli/services.py"], "llm_calls": 3, "tests": "67 passed / 0 failing", "structural_differences": 0}
- Maintenance change (Change Studio): {"id": "CH-2", "status": "completed", "files": ["wingman_task_cli/models.py", "wingman_task_cli/repositories.py", "wingman_task_cli/services.py", "wingman_task_cli/controllers.py"], "llm_calls": 4, "tests": "92 passed / 0 failing", "structural_differences": 0}
- Mutation testing: {"sampled": 6, "killed": 3, "survived": 3, "score": 0.5, "runner": "docker", "sites": 109}
- Verification summary: {"verified": 15}
- Cached AI answers: 0; budget: {"max_calls_per_operation": 40, "max_calls_per_project": 150, "max_tokens_per_project": 4000000, "max_usd_per_project": 3.0}

| Step | s | cost delta | error |
|---|---|---|---|
| P1 clarify | 6.7 | 0.00125 |  |
| P1 answer round 1 (defaults) | 6.0 | 0.00012 |  |
| P1 answer round 2 (defaults) | 18.5 | 0.0004 |  |
| P1 approve requirements | 107.8 | 0.01603 |  |
| P3 design change (chat) | 59.2 | 0.00818 |  |
| P2/P3 approve design | 0.1 | 0.0 |  |
| P4 generate code | 89.4 | 0.01201 |  |
| P4 approve code | 0.0 | 0.0 |  |
| P5 generate tests | 64.9 | 0.01086 |  |
| P5 run tests | 5.2 | 0.0 |  |
| P5 approve tests | 0.1 | 0.0 |  |
| P6 generate deployment files | 1.9 | 0.00074 |  |
| P6 build and start container | 7.1 | 0.0 |  |
| P6 approve deployment | 0.1 | 0.0 |  |
| P7 bug change: analyse | 20.7 | 0.0023 |  |
| P7 bug change: approve code diff | 4.9 | 0.0 |  |
| P5 bounded mutation testing | 21.2 | 0.0 |  |
| P7 requirement change: analyse | 127.2 | 0.0124 |  |
| P7 requirement change: approve plan | 33.4 | 0.00876 |  |
| P7 requirement change: approve code diff | 33.0 | 0.0008 |  |
| P7 scan drift | 0.1 | 0.0 |  |
