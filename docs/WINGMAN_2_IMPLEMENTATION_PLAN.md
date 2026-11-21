# Wingman 2.0 – Implementierungsplan

Stand: 2026-11-21. Grundlage: Audit des Repositorys (Commit `c90071a`) und Baseline-Lauf
(Backend 159 bestanden / 9 übersprungen, Frontend 34/34, `tsc` sauber, Docker 28.5.1 mit Image `wingman-sandbox:1`).

## 1. Tatsächliche Architektur (Ist)

- **Backend** FastAPI (`backend/wingman/api.py`), Orchestrator als Zustandsautomat (`orchestrator.py` P1–P3,
  `lifecycle.py` P4–P7), ein Hintergrund-Job pro Projekt, SSE-Events.
- **Agenten** (`agents/*.py`): Coordinator, Analyst, Architect, Reviewer, Developer (`engineer`), Tester, DevOps. Jeder
  Agent = Prompt + schemavalidierter Aufruf über `LLMRouter` (Fallback-Kette, Reparaturversuche, Kostenzählung).
- **Store** (`store/project_store.py`): Dateien pro Projekt, jede Artefakt-Version unter `.wingman/history/`.
- **Deterministische Werkzeuge** (`tools/`): UML-Rendering, Design-Regeln, Trace-Graph + Impact (`trace.py`,
  `codetrace.py`), AST (`pyast.py`), Drift (`drift.py`), geschützter Writer, Docker-Sandbox, Deployment-Rendering.
- **Frontend** React 19 + Tailwind 4, Hash-Routing, `useProject` (SSE), Ansichten pro Phase plus Blueprint/Trace/Activity.

## 2. Wiederverwendbar

Orchestrator-Gates, versionierter Store, `DesignModel` als einzige Quelle für Diagramme, Trace-Graph und `impact()`,
`compare_design_code`/`scan`, `CodeWriter` (Pfad- und Hash-Schutz), Sandbox (`run_tests`, `docker_command`),
`Tester.diagnose` + `Proposal`, Mock-Provider mit TaskFlow-Fixture, UI-Primitive (`ui.tsx`, `ViewHeader`, `Modal`).

## 3. Defekte und Grenzen (verifiziert)

| # | Befund | Ort |
|---|---|---|
| D1 | Design-Freigabe ignoriert blockierende Review-Fehler | `orchestrator._approve` |
| D2 | Kein Budget, kein Cache: jeder Aufruf ist bezahlt, Reparatur-Schleifen nicht gedeckelt pro Operation | `llm/router.py` |
| D3 | Änderungen laufen über drei lose Wege (Chat-Revision, Change Request, Reconcile) ohne gemeinsames Objekt, ohne Versionskonflikt-Prüfung, ohne Wiederherstellung | `lifecycle._change_request`, `_reconcile` |
| D4 | Revisions-Guard meldet nur Löschungen, keine unerwarteten Änderungen | `tools/docs.unrequested_removals` |
| D5 | Semantisches LLM-Review läuft nach jeder Design-Revision, auch wenn sich nichts geändert hat | `orchestrator._review` |
| D6 | Developer-Revision bekommt das ganze Requirements-Dokument statt der relevanten Requirements | `agents/developer.revise` |
| D7 | Kein Bug-Report-Workflow; keine Verifikation pro Requirement; Deploy-Report kennt die Code-Version nicht | – |
| D8 | Chat ab P4 leitet Änderungen direkt an `Architect.revise` weiter (ohne Plan/Impact) | `orchestrator._message` |
| D9 | Events haben keine Operations-ID; die Aktivität ist nicht nach Vorgängen gruppierbar | `orchestrator._publish` |

## 4. Neue Datenmodelle und API

- `models/change.py`: **`ChangePlan`** (id `CH-n`, `kind` ∈ requirement|design|code|bug, `status`-Automat,
  `request`, `base_versions`, `understanding`, `requirements_diff`, `proposed_requirements`, `design_diff`,
  `unexpected_changes`, `proposed_design`, `impact` (direct/inferred/confirmed), `code_proposal` (Dateien + Diffs),
  `tests_to_run`, `findings`, `steps` (Zeitleiste mit Agent/Tool), `verification`, `snapshot` (Vorher-Versionen +
  Dateiinhalte), `error`, `llm` (Aufrufe/Kosten dieses Vorgangs)). Gespeichert unter `maintenance/changes/CH-n.json`.
  Statusübergänge sind explizit in `ALLOWED` definiert und getestet.
- `models/verification.py`: `MutationReport`, `FitnessReport`, `RequirementVerification`.
- `DeployReport.code_version`, `TestReport.requirements_version` (Rückwärtskompatibel, Defaults).
- **API** (neu, alle bestehenden Routen bleiben):
  `GET/POST /api/projects/{id}/changes`, `GET /changes/{cid}`, `POST /changes/{cid}/approve|reject|approve-code|restore|resolve`,
  `GET /verification`, `POST /verification/mutation`, `POST /verification/fitness`,
  `GET /evidence`, `GET /budget`, `PUT /budget`, `POST /llm-cache/clear`, `GET /design/diff?a=&b=`,
  `GET /blueprint` (Graph mit Status pro Knoten).

## 5. Frontend-Architektur

- Navigation: Phasen P1–P7 + Querschnitt „Change Studio“, „Living Blueprint“, „Verification“, „Evidence Lab“,
  „Activity“. Traceability-Matrix bleibt als Listenmodus des Blueprints erreichbar.
- `ChangeStudioView` (Stepper Request → Impact → Vorschlag → Freigabe → Ausführung → Verifikation),
  `BlueprintView` 2.0 (React Flow, Spaltenlayout, Status, Fokus, Impact-Overlay, Versionsvergleich),
  `VerificationView`, `EvidenceView`, `ActivityView` gruppiert nach Vorgang, Budget-Anzeige im Header.
- Reine Logik (Layout, Statusableitung, Stepper-Position) in `src/lib/*.ts` mit `node --test`-Tests.

## 6. Integrationspunkte

Alle neuen Abläufe schreiben ausschließlich über bestehende Pfade: `_save_requirements`, `_save_design`
(rendert Diagramme, markiert Downstream als veraltet), `_store_files` (geschützter Writer, Manifest),
`_run_tests`/`sandbox`, `_scan_drift`, `_record_change`. Es gibt keinen zweiten Projektzustand.

## 7. Teststrategie

Nur Mock-Provider (`conftest.py`) – kein Test ruft ein bezahltes Modell. Neue Backend-Tests: ChangePlan-Lebenszyklus
(alle vier Arten), Versionskonflikt, Ablehnung, Wiederherstellung, Teilfehler, Budget-Durchsetzung, Cache-Treffer und
-Invalidierung, Mutationstest, Fitness-Checks, Requirement-Verifikation, Evidence. Frontend: Layout/Status/Stepper.
Docker-Tests laufen, wenn Docker verfügbar ist. Browser-Durchlauf mit `scripts/browser-smoke.mjs` (Mock-Server).

## 8. Reihenfolge

1. Stufe 1: D1, D4, D5, D6, D9 beheben; Budget + Cache im Router (alle späteren Stufen bauen darauf).
2. Stufe 2: `ChangePlan` + `ChangeService` (Backend + Tests).
3. Stufe 3: Change Studio UI.
4. Stufe 4: Blueprint 2.0.
5. Stufe 5: Verifikation (Requirement-Matrix, Mutation, Fitness, Bug-Workflow).
6. Stufe 6/7: Chat → ChangePlan, Activity-Inspector, Kontextreduktion, Cache-Integration prüfen.
7. Stufe 8: Evidence Lab + Showcase-Runner.
8. Stufe 9/10: UX-Durchgang, Browser-Check, Doku, Abschlussbericht.

## 9. Technische Risiken

- Echte LLM-Ausgaben für P4–P7 sind ungetestet; die Mock-Fixtures decken nur TaskFlow ab.
- Mutationstests kosten Laufzeit (ein Container pro Mutant) → feste Obergrenze (Standard 12 Mutanten, 60 s je Lauf).
- Teilfehler bei Mehr-Artefakt-Änderungen: gelöst durch Snapshot vor dem Anwenden und expliziten Status `partial`.
- React Flow als neue Abhängigkeit (≈ 50 kB gz): gerechtfertigt durch Zoom/Pan/Tastatur/Minimap statt Eigenbau.

## 10. Gemini-Minimierung

- **Budget** pro Projekt und pro Operation (Aufrufe, Tokens, USD) in `config/models.toml` `[budget]`, über die UI
  änderbar; Überschreitung stoppt sauber mit Fortsetzungsangebot. Unbekannte Preise werden als „unsicher“ markiert.
- **Cache** pro Projekt: Schlüssel = SHA-256 über Task, Agent, Modell, Effort, Prompt, Nachrichten, Schema,
  `CACHE_VERSION`. Nur valide Ergebnisse werden gespeichert. Treffer kosten nichts und werden als `cached` geloggt.
- **Deterministisch zuerst**: Impact, Diffs, Review-Regeln, Fitness, Mutationen, Verifikation, Drift, Code→Design.
- **Inkrementell**: Änderungen erzeugen nur betroffene Module (Developer bekommt nur betroffene Dateien/Klassen/
  Requirements) und nur Tests für geänderte/neue Requirements.
- **Keine redundanten Reviews**: LLM-Review nur bei tatsächlicher Designänderung; im Change-Ablauf nur Regelprüfung,
  LLM-Review auf ausdrücklichen Wunsch.
- **Retries**: Reparaturversuche zählen ins Budget; keine stillen Fallback-Ketten (Konfiguration hat ein Modell).

## 11. Akzeptanzkriterien je Arbeitspaket

| Paket | Kriterium |
|---|---|
| Stufe 1 | Design-Freigabe mit Review-Fehler nur per Override; Budget-Überschreitung stoppt mit klarer Meldung; identischer Aufruf zweimal = 1 Provider-Aufruf |
| ChangePlan | Requirement-, Design-, Code- und Bug-Änderung laufen mit Mock bis `completed`; Konflikt bei veralteter Basis; Ablehnung ändert nichts; Wiederherstellung stellt Vorher-Zustand her |
| Studio | Jeder Schritt zeigt echten Status aus dem Backend; Diffs vor Freigabe; Fehler mit Wiederholungsaktion |
| Blueprint | Knoten/Kanten = Trace-Graph; Status aus persistiertem Zustand; Impact direkt/abgeleitet/bestätigt unterscheidbar |
| Verifikation | Requirement-Tabelle aus echtem Testlauf; Mutant wird erkannt; Struktur vs. Verhalten getrennt ausgewiesen |
| Evidence | Nur gemessene Werte, sonst „Nicht gemessen“; Mock und Real getrennt |

## Nachtrag 2026-11-21: Modellwechsel auf OpenRouter/DeepSeek

Die Universität stellt einen OpenRouter-Schlüssel für `deepseek/deepseek-v4.1-flash-1017` mit 10 USD Tagesbudget bereit.
Entscheidung: dieses Modell ist der einzige Standard für alle Agenten, ohne Fallback (kein stilles Umschalten auf ein
nicht genehmigtes oder teureres Modell). Der bestehende Router, Cache, Budget-Manager und alle Schemas blieben unverändert;
nur der OpenRouter-Adapter wurde nach der offiziellen Doku neu geschrieben (Fehlerarten, Strukturausgabe, Reasoning, Usage).
Prompts wurden geprüft und nicht geändert: sie enthalten keine Gemini-Annahmen, und der echte Lauf brauchte 0 Reparaturen.
