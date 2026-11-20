# Manual browser checklist for the P4-P7 views

Nobody has opened these views in a browser yet (the browser extension was not connected during validation).
Run this once before the demo. Use `.\start.ps1 -Mock` (Windows) or `./start.sh --mock`, open http://localhost:8000,
keep the browser console open (F12) and note every red error.

| # | Step | Expected | Result |
|---|---|---|---|
| 1 | Create a project with any text >= 10 characters, answer or skip the questions, approve the requirements | Phase rail P1 green; design appears; chat shows Architect + Reviewer | |
| 2 | Approve the design | P4 turns "In progress"; Code tab shows "Ready to generate code" | |
| 3 | Code tab -> Generate code | Busy indicator; file tree with taskflow/*.py; deviations list; no console errors | |
| 4 | Click each file; click an element chip (e.g. class:TaskService) | Highlighted source, line numbers, trace drawer opens | |
| 5 | Edit a file, switch tab and come back | Draft is not lost while editing; Save shows an "edited" badge | |
| 6 | Approve code | P4 green, P5 "In progress" | |
| 7 | Tests tab | Banner shows the runner (Docker, or UNSANDBOXED, or "No sandbox available") | |
| 8 | Generate tests, Run tests | List of tests with requirement chips; coverage table; green when runner works; clear error banner when blocked | |
| 9 | Edit services.py: turn the empty-title `raise` into `pass`; run tests | Red tests linked to REQ-2; Diagnose button appears | |
| 10 | Diagnose, read diff, Apply fix | Tests re-run automatically and turn green | |
| 11 | Approve tests; Deployment tab -> Generate | File badges, static checks; "Not verified yet" banner | |
| 12 | Build and start container (Docker only) | Checks pass and "Verified" banner; without Docker: status "Blocked", checks "unavailable" | |
| 13 | Maintenance tab -> Scan for drift (clean project) | "match the design" message | |
| 14 | Edit a service file (add a public method), Save; scan | One "Method only in code" row; phase rail Maintenance "Needs review"; Code shows "Needs review" | |
| 15 | Select the row, "Update design from code" | New design version in the Design tab; drift cleared; history entry with + id | |
| 16 | Submit a change request | Analyst message, notice with impact, "Next steps" list in Maintenance | |
| 17 | Impact preview: `REQ-4` | Grouped chips, faded ones are inferred | |
| 18 | Type "approve" in the chat while Code waits for review | Code is approved (not the design) | |
| 19 | Reload the page mid-run | Phase statuses and chat restore; no duplicate messages | |
| 20 | Kill the backend and restart while a job runs | After restart the phase shows Failed with a retry hint | |
