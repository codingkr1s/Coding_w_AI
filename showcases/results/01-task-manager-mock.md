# Showcase 01-task-manager (small), mode: mock

> MOCK RUN: canned answers (TaskFlow) regardless of the idea; proves pipeline mechanics only.

- Total time: 25.8 s; LLM calls: 20; tokens in/out: 0/0; cost: None
- Requirements: 11; code files: 20; deviations: 2 (0 blocking)
- Tests: {"runner": "local-unsandboxed", "ok": true, "counts": {"passed": 18, "failed": 0, "error": 0, "skipped": 0}, "uncovered_requirements": [], "attempt": 2}
- Mutation: {"file": "taskflow/services.py", "replaced": "raise ValueError(\"The title must not be empty.\")", "with": "pass"}
- Deployment: {"files": [".dockerignore", ".env.example", "Dockerfile", "docker-compose.yml", "run.ps1", "run.sh"], "verified_by_real_container_run": false, "checks": {"entrypoint module exists": "passed", "requirements.txt present": "passed", "health route exists in the code": "passed", "Dockerfile is non-root and has a CMD": "passed", "docker build": "unavailable", "container starts and answers": "unavailable"}}
- Drift after maintenance: {"structural_items": 2, "edited_files": []}
- Traceability: {"requirements": 11, "with_code": 10, "with_tests": 9}
- Final phases: {"requirements": "approved", "design": "approved", "refinement": "approved", "code": "active", "tests": "stale", "deploy": "stale", "maintenance": "review"}

| Step | s | cost delta | error |
|---|---|---|---|
| P1 clarify | 0.5 | 0.0 |  |
| P1 answer round 1 (defaults) | 1.0 | 0.0 |  |
| P1 approve requirements | 4.6 | 0.0 | Some diagrams could not be rendered:
- Use cases: No PlantUML server available: http://loc |
| P3 design change (chat) | 0.9 | 0.0 |  |
| P2/P3 approve design | 0.1 | 0.0 |  |
| P4 generate code | 2.5 | 0.0 |  |
| P4 approve code | 0.1 | 0.0 |  |
| P5 generate tests | 0.7 | 0.0 |  |
| P5 run tests | 1.9 | 0.0 |  |
| P5 run tests after deliberate defect | 2.4 | 0.0 |  |
| P5 diagnose | 0.9 | 0.0 |  |
| P5 apply fix and re-run | 2.4 | 0.0 |  |
| P5 approve tests | 0.1 | 0.0 |  |
| P6 generate deployment files | 0.7 | 0.0 |  |
| P6 build and start container | 0.3 | 0.0 |  |
| P6 approve deployment | 0.0 | 0.0 |  |
| P7 maintenance change request | 0.7 | 0.0 |  |
| P7 approve changed requirements | 4.6 | 0.0 | Some diagrams could not be rendered:
- Use cases: No PlantUML server available: http://loc |
| P7 approve changed design | 0.1 | 0.0 |  |
| P7 update code from design | 0.6 | 0.0 |  |
| P7 apply code update | 0.0 | 0.0 |  |
| P7 scan drift | 0.1 | 0.0 |  |
