# Deployment fix: WSGI (Flask) support in Wingman

| | Commit | Content |
|---|---|---|
| Platform fix | `904e623` | WSGI runtime type, static server check, deterministic repair, Run & Preview |
| Follow-up | `52de990` | the static check follows an app factory into the module that defines it |
| Original benchmark | `e9ba763` | unchanged code base of the three runs |

## Root cause (verified in the code)

1. **Schema.** `DeploymentSpec.kind` was `Literal["asgi", "cli"]` (`backend/wingman/models/code.py`). Wingman forces
   structured output, so the DevOps agent *had* to call every web app "asgi", including a Flask (WSGI) app. The
   DevOps prompt also only mentioned "ASGI web/api applications".
2. **Rendering.** `render_files` (`backend/wingman/tools/deploy.py`) started every "asgi" spec with
   `uvicorn <entrypoint>`. A WSGI app under uvicorn fails on every request:
   `Flask.__call__() missing 1 required positional argument: 'start_response'`.
3. **No cross-check.** Nothing compared the configured server with the application object in the code.
4. **No repair.** `deploy_diagnosis` had no pattern for this failure and reported "No known pattern matched"
   (`repair: null`).

**What already worked correctly:** deployment validation already kept *build succeeded* apart from *startup failed*
("Image built. Application startup failed."). The defect was the server choice, not the reporting.

## Changes

| File | Change |
|---|---|
| `models/code.py` | `DeploymentSpec.kind`: `"asgi" \| "wsgi" \| "cli"`, with a description that names the frameworks |
| `tools/web_runtime.py` (new) | Deterministic detection from the code. Follows the object the entry point names: `app = Flask(...)`, `app = FastAPI()`, `app = create_app()` with the factory in the same module or one import away (body or `-> Flask` annotation). Otherwise it uses the framework imports of the entry module. Unknown or mixed code is **reported as undetermined, never guessed**. Includes the traceback signatures of both mismatches. |
| `tools/deploy.py` | **WSGI** is served by `gunicorn --bind 0.0.0.0:<port> --workers 1 --threads 4`. One worker because generated apps often keep game or session state in memory, which several processes would split. **ASGI** is unchanged (uvicorn). **CLI** is unchanged. New static check **"server matches the application"**: passed / failed / skipped with the reason. |
| `tools/deploy_diagnosis.py` | New cause `server_mismatch`, in both directions (WSGI app under uvicorn, ASGI app under gunicorn). It is confirmed by the startup traceback and/or the static check. It proposes a **deterministic repair**: the Dockerfile installs and runs the matching server, and the spec records the corrected type. `ai_needed: false`; nothing is written without the developer's approval. |
| `lifecycle.py` | During generation, the plan's type is reconciled with the code. A correction is announced in the chat and stays visible as the static check. Applying the repair also updates `spec.kind`. |
| `runtime.py`, `RunPreviewView.tsx`, `runtimeApi.ts`, `runtime.ts` | Run & Preview treats WSGI as a web app (URL, browser preview, logs). |
| `agents/prompts/devops.md` | `kind` is explained: asgi / wsgi / cli. |

No other Wingman behaviour was changed.

## Regression tests

| Suite | Result |
|---|---|
| `backend/tests/test_wsgi_deploy.py` (new, 13 tests) | **13 passed**, incl. one **real Docker build**: a Flask app configured as ASGI builds, fails at startup, gets the `server_mismatch` diagnosis, the repair is applied, and it answers `GET /health -> 200` |
| Deploy, diagnosis, repair flow, runtime, preview, smoke, devops tests across the suite | **35 passed** + the codetools test below |
| `tests/test_codetools.py::test_deployment_files_for_services_and_cli` | Updated, not weakened. Its fake app (`app = 1`) has no known framework, so the new check reports "skipped" with a reason. The test now asserts exactly that, and still asserts that every other check passes. |
| Frontend (`npm test`, `tsc`) | **154 passed**; typecheck clean |

The new tests cover:
- Flask → WSGI, FastAPI → ASGI, app factories in the same and in another module;
- ambiguous or unknown code is not guessed;
- an unsupported runtime type is rejected by the schema;
- the WSGI Dockerfile (gunicorn, `0.0.0.0:<port>`, 1 worker, healthcheck);
- ASGI and CLI files are unchanged;
- the static check (failed / passed / skipped);
- diagnosis and repair in both directions, while other startup failures keep their diagnosis;
- the generation-time correction is visible in the chat;
- the repair of an existing ASGI-configured Flask project through the orchestrator, with **0 AI calls**;
- the real Docker build and start of a Flask app.
