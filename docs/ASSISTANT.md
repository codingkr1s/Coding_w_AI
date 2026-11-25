# The Assistant panel

The Assistant is the chat beside every Wingman page. It explains the project from its real artefacts, and turns change
requests into reviewable proposals. It never approves, applies, runs or deletes anything by itself.

Code: `backend/wingman/assistant.py` (context, evidence, guards, design proposals), `Orchestrator._message`
(`orchestrator.py`), `agents/prompts/assistant_answer.md`, `agents/prompts/coordinator.md`, and
`frontend/src/components/ChatPanel.tsx` with `frontend/src/lib/assistant.ts`.

## What happens to a message

1. **Context (a hint, validated).**
   - The UI sends the page and what that page really has open: a requirement in focus, a selected design element, the
     open source file (P4), and the open change request (Change Studio).
   - `resolve_focus` checks every id against the project. Unknown ids are dropped, and the agent is told so.
   - A file is accepted only if it is one of the application's files. Client paths are never opened.
2. **Guards (no AI call).**
   - An approval request ("approve", "approve CH-3", "freigeben") approves nothing. The reply names the exact control
     (phase button or Change Studio gate) and links to it.
   - "Approve everything" is refused; each approval is a separate decision.
   - Requests for credentials, and requests to run shell commands, get a scope answer.
3. **Routing (one AI call).**
   - The Coordinator returns `intent` (question, change, approve, unclear, out_of_scope, other), `topic`, `restated` and,
     for several changes in one message, `requests`.
   - It sees phases, ids, change requests, the validated focus and the recent conversation.
4. **Answer or proposal.**
   - A question gets one specialist call with evidence for its topic. The topic is taken from the message; when the
     message names none, the page decides.
   - A change becomes a proposal (see below). `unclear` asks one clarifying question. `out_of_scope` and `other` get a
     short scope answer.

A question costs two AI calls (routing plus answer). Guards cost none. Budgets and fallback consent apply as for every
other call.

## Topics, specialists and evidence

All evidence is read-only and built from existing services. It is redacted, fenced as data (`<<<data … data>>>`) and
bounded: 9 000 characters per block, 26 000 per answer, with truncation markers.

| Topic | Specialist | Evidence (service) |
|---|---|---|
| requirements | Analyst | requirement in focus with its verification state, the document, clarifications |
| design | Architect | selected element with relationships and implementing file, classes named in the question, decisions, review findings, the model |
| code | Developer | code version and provenance, file list, deviations, the open file or symbol, files and classes named in the question (`resolve_files`, `module_map`) |
| tests | Tester | `test_analysis`: currency (CURRENT/OUTDATED), root-cause groups, the leading or selected group with its traceback, requirement states |
| verification | Tester | `verification_of`: rows, risks, test and mutation currency, acceptance criteria |
| deploy | DevOps | `deploy_status` (approved vs verified), checks, outcome, diagnosis, Dockerfile/compose excerpt |
| runtime | DevOps | `runtime_context`: only when the question is asked on Run & Preview |
| maintenance | Developer | the stored drift scan and whether it is current, alignment, open code update |
| changes | Coordinator | all change requests, what waits at gate 1 or 2, details of the open or named CH-n |
| traceability | Architect | trace graph counts, elements without links, `trace_impact` of the selection |
| budget | Coordinator | `evidence_of` (calls, tokens, cost, models, by agent), budget limits, recent operations |
| project | Coordinator | alignment, open work, deployment state, latest test run, cost |

The project status (phases, versions, approvals) is always included. Ids in the question that do not exist are listed
as such. Missing data is marked NOT AVAILABLE, and the answer names the Wingman action that produces it.

Each answer records `sources` and `missing`. The panel shows them under the answer ("Read from the project …", "Not
available …").

## Conversation

- The Coordinator and the specialist both receive the last 8 developer and agent messages of this project only. Each
  message is cut to 600 characters and the history to 3 500 characters in total; status lines are excluded and the
  history is redacted.
- The Coordinator's `restated` question is passed along, so "that decision" is resolved.
- Current artefacts always come from the evidence, never from the history.

## Changes

| When | Request | Result |
|---|---|---|
| Before the design approval | requirement | Analyst suggestion (accept or reject), unchanged |
| Before the design approval | design | **Design proposal** (`design/proposals.json`): Architect revision, diff, unrequested edits, rule findings. Accept writes a new design version and runs the review; reject writes nothing. A proposal is outdated once the design changes or is approved. |
| After the design approval, or when code exists | any change, including one to a requirement in focus | Change Studio plan (impact preview, gates 1 and 2), unchanged |
| Any time | several independent changes in one message | Nothing is created; the parts are listed so they can be sent one at a time |

The dedicated "Ask the Architect" fix in the Review tab is unchanged.

## UI

- **Context bar ("In context")** shows the selected element, the open file and the open change request; each can be
  removed.
- A requirement focus ("Talking about REQ-n") ends when you leave P1, unless you keep it with the pin button.
- **Badges** mark each message: *Explanation*, *Proposal · needs your decision*, *Your action*, *Question to you*, *Out of
  scope*.
- **Drafts:**
  - A draft longer than 8 000 characters is refused before sending, with a counter from 6 400 characters.
  - A failed send keeps the text and says so.
  - Send is disabled while a message is on its way.
- Suggested questions are offered on Tests, Deployment, Run & Preview, Code, Maintenance, Blueprint, Verification and
  Activity.

## Compatibility

- Requests without the new context fields behave as before: `view` is optional.
- `view: "preview"` still sends the runtime state; without it, the runtime state is not sent.
- Stored chats, suggestions and change plans are unchanged.

Behaviour changed on purpose:

- A chat "approve" no longer approves.
- A chat design change before approval is a proposal.
- A change to a focused requirement after the design approval is tracked in the Change Studio.

## Limits

- The quality of real-model answers and routing is not measured; the tests use the mock provider (keyword routing and
  answers that list their evidence).
- No dedicated selection exists yet for a test case, a failure group, a verification row or a Blueprint edge. The page
  topic and the named ids cover these. The backend accepts `failure_group`, but the UI does not send it yet.
- There is no conversation summary beyond the bounded recent history.
- Prompt-injection protection relies on data fencing, prompt rules and the fact that answers cannot act. No classifier
  is involved.
