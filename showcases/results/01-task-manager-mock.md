# Showcase 01-task-manager (small), mode: mock

> MOCK RUN: canned answers (TaskFlow) regardless of the idea; proves pipeline mechanics only.

- Total time: 42.8 s; LLM calls: 21; tokens in/out: 0/0; cost: None
- Requirements: 11; code files: 20; deviations: 0 (0 blocking)
- Tests: {"runner": "docker", "ok": true, "counts": {"passed": 18, "failed": 0, "error": 0, "skipped": 0}, "uncovered_requirements": ["REQ-11"], "attempt": 1}
- Mutation: {"file": "taskflow/services.py", "replaced": "raise ValueError(\"The title must not be empty.\")", "with": "pass"}
- Deployment: {"files": [".dockerignore", ".env.example", "Dockerfile", "docker-compose.yml", "run.ps1", "run.sh"], "verified_by_real_container_run": true, "checks": {"entrypoint module exists": "passed", "requirements.txt present": "passed", "health route exists in the code": "passed", "Dockerfile is non-root and has a CMD": "passed", "docker build": "passed", "container starts and answers": "passed"}}
- Drift after maintenance: {"structural_items": 2, "edited_files": []}
- Traceability: {"requirements": 11, "with_code": 10, "with_tests": 9}
- Final phases: {"requirements": "approved", "design": "approved", "refinement": "approved", "code": "stale", "tests": "approved", "deploy": "stale", "maintenance": "review"}
- Bug report (Change Studio): {"id": "CH-1", "status": "completed", "files": ["taskflow/services.py"], "llm_calls": 2, "tests": "18 passed / 0 failing", "structural_differences": 0}
- Maintenance change (Change Studio): {"id": "CH-2", "status": "verification_failed", "files": [], "llm_calls": 5, "tests": "18 passed / 0 failing", "structural_differences": 2}
- Mutation testing: {"sampled": 6, "killed": 5, "survived": 1, "score": 0.833, "runner": "docker", "sites": 48}
- Verification summary: {"verified": 9, "n/a": 1, "unverified": 1}
- Cached AI answers: 0; budget: {"max_calls_per_operation": 40, "max_calls_per_project": 400, "max_tokens_per_project": 4000000, "max_usd_per_project": 10.0}

| Step | s | cost delta | error |
|---|---|---|---|
| P1 clarify | 0.5 | 0.0 |  |
| P1 answer round 1 (defaults) | 1.0 | 0.0 |  |
| P1 approve requirements | 2.7 | 0.0 |  |
| P3 design change (chat) | 0.9 | 0.0 |  |
| P2/P3 approve design | 0.1 | 0.0 |  |
| P4 generate code | 2.3 | 0.0 |  |
| P4 approve code | 0.1 | 0.0 |  |
| P5 generate tests | 0.6 | 0.0 |  |
| P5 run tests | 2.6 | 0.0 |  |
| P5 approve tests | 0.0 | 0.0 |  |
| P6 generate deployment files | 0.6 | 0.0 |  |
| P6 build and start container | 4.2 | 0.0 |  |
| P6 approve deployment | 0.0 | 0.0 |  |
| P7 bug change: analyse | 3.8 | 0.0 |  |
| P7 bug change: approve code diff | 2.7 | 0.0 |  |
| P5 bounded mutation testing | 14.4 | 0.0 |  |
| P7 requirement change: analyse | 0.9 | 0.0 |  |
| P7 requirement change: approve plan | 3.9 | 0.0 |  |
| P7 requirement change: repair | 0.9 | 0.0 |  |
| P7 scan drift | 0.1 | 0.0 |  |
