# Wingman 2.0 – Umsetzungsstatus

Laufend gepflegt. Ziel: Arbeit nach Kontext-Kompression oder in einer neuen Sitzung ohne Wissensverlust fortsetzen.
Plan: `docs/WINGMAN_2_IMPLEMENTATION_PLAN.md`. Regel: keine bezahlten LLM-Aufrufe, keine Commits/Pushes ohne Auftrag.

## Baseline (vor Wingman 2.0, 2026-11-21)
Backend 159 bestanden / 9 übersprungen; Frontend 34/34; `tsc` sauber; Docker 28.5.1, Image `wingman-sandbox:1` vorhanden.

## Erledigt

### Stufe 1 – Fundament
- [x] **Budget-Manager** `llm/budget.py`: `BudgetLimits` (Aufrufe/Operation, Aufrufe/Projekt, Tokens, USD), Prüfung VOR jedem
      Provider-Request inkl. Retries (`CallScope.check`), `BudgetExceededError` → Operation `budget`, Phase `failed`, Chat-Meldung.
      Defaults in `config/models.toml [budget]` überschreibbar, pro Projekt in `ProjectMeta.budget` (API `GET/PUT /budget`).
- [x] **LLM-Cache** pro Projekt (`.wingman/llm-cache/`), Schlüssel = SHA-256(Version, Agent, Task, Modellkette, Effort,
      System-Prompt, Nachrichten, Schema). Nur validierte Ergebnisse. `fresh`-Operationen lesen nicht aus dem Cache.
      Treffer erscheinen als `llm`-Event `status: cached`, zählen in `meta.cost.cached`. API `POST /llm-cache/clear`.
- [x] **Operationen**: jeder Hintergrund-Job hat eine `op`-ID; alle Events tragen sie; `operation`-Events (started/completed/failed/budget mit Aufrufzahl).
- [x] **D1** Design-Freigabe blockiert bei Review-Fehlern; Override mit Begründung wird protokolliert.
- [x] **D4** `unrequested_changes` meldet auch unerwartete Änderungen (strenge Namensregel), nicht nur Löschungen.
- [x] **D5** LLM-Review nur, wenn sich das Design geändert hat; Re-Check nach Auto-Fix ist regelbasiert.
- [x] **D6** Developer-Revision bekommt nur die Requirements der betroffenen Klassen.
- [x] **Bugfix (vorbestehend)**: Store schrieb mit cp1252 (Windows) → Absturz bei „→“ etc. Jetzt UTF-8 mit cp1252-Lesefallback.

### Stufe 2 – ChangePlan (Backend)
- [x] `models/change.py` (Status-Automat `ALLOWED`, Snapshot, Verification, Impact, CodeChange mit `base_sha`).
- [x] `changes.py` `ChangeMixin`: Arten requirement / design / code / bug; Analyse → Freigabe → gezielter Code-Diff → Freigabe →
      Schreiben über `_store_files` → Verifikation (Tests + Drift) → completed / verification_failed; `restore`, `repair` (≤2 Runden),
      Versionskonflikt-Prüfung (Artefakte und Datei-Hash), `partial` bei Teilfehlern.
- [x] Chat nach Design-Freigabe erzeugt ChangePlan statt Direktänderung (D8).
- [x] API: `/changes` (list/create/get/analyze/approve/approve-code/reject/restore/repair), `/budget`, `/llm-cache/clear`.
- [x] Tests `tests/test_changes.py` (15).

### Stufe 5 – Verifikation (Backend)
- [x] `tools/verification.py`: Requirement-Matrix (verified/failing/stale/not_run/unverified/n/a, „thin“), Fitness F1–F10
      (Parsen, Klassen, Methoden, Signaturen, Vererbung, Schichtgrenzen, Importe, Einstiegspunkt, Deployment-Version, Handänderungen).
- [x] `tools/mutation.py` + `verify.py`: begrenzte Mutationstests (eigener AST-Mutator, 6 Operatoren, Standard 10 Mutanten, 60 s,
      Sandbox-Runner); verweigert ohne grünen Lauf auf aktuellem Code.
- [x] `DeployReport.code_version`; API `GET /verification`, `POST /verification/mutation`.
- [x] Tests `tests/test_verification.py` (6).

### Stufe 4/8 – Lesemodelle (Backend)
- [x] `insights.py`: `GET /blueprint` (Status pro Knoten aus persistiertem Zustand), `GET /compare` (Element- und
      Beziehungsdiff zweier Versionen), `GET /evidence` (nur Messwerte; mock/real getrennt; Showcase-Ergebnisse). Tests `test_insights.py` (5).

### Stufen 3/4/6/9 – Frontend
- [x] Change Studio (`ChangeStudioView.tsx`): Stepper, Kopfzeile „was passiert / muss ich handeln“, Risiken, Impact
      (bestätigt/direkt/abgeleitet), Requirement-/Design-/Code-Diffs, Verifikation (Tests / Struktur / Verhalten getrennt),
      Zeitleiste, Freigabedialoge, Restore/Repair/Re-Analyse; Vorbelegung aus Verification/Maintenance/Chat.
- [x] Living Blueprint 2.0 (`BlueprintView.tsx`, React Flow 12.3.6, lazy geladen): Spaltenlayout, Status mit Icon+Text,
      Fokus, Suche, Impact-Overlay (Auswahl oder ChangePlan), Details mit Begründung, Legende, Versionsvergleich, Matrix.
- [x] Verification-, Evidence-View, Activity-Inspector (nach Operation gruppiert) + Budget-Panel, `GateDialog` für
      Design/Code/Tests/Deploy (ersetzt `window.prompt`), Navigation „Across phases“ mit Freigabe-Badge und Hinweisbanner.
- [x] Logik-Tests `graph.test.ts`, `changeflow.test.ts` (12). Browser-Durchlauf `frontend/scripts/wingman2-smoke.mjs`: **36/36** (Mock-Server, Docker-Sandbox, Edge headless).
- [x] Behoben: Chat-Button „Open code/tests“ führte immer zu Requirements.

### Stufe 8 – Showcase-Runner
- [x] `scripts/run_showcase.py`: Bug über ChangePlan, Mutationstest, Wartungsänderung als ChangePlan (inkl. Repair),
      Verifikations-Snapshot, Modellkonfiguration, Budget-Grenzen für echte Läufe (`--max-usd`, `--max-calls`), sichtbare Overrides.

## Letzter Verifikationsstand (2026-11-21)
- Backend: **187 bestanden, 8 übersprungen, 0 fehlgeschlagen** (7 Gemini-Live absichtlich aus, 1 Symlink/Windows); Docker-Tests liefen.
- Frontend: `tsc` sauber, Build ok, **46/46** Logik-Tests; Browser-Durchlauf **36/36**.
- Mock-Showcase 1 (`showcases/results/01-task-manager-mock.md`): Bug über Change Studio → completed; Mutation 5/6 (Docker);
  Container gebaut und gestartet; Wartungsänderung → verification_failed (Mock-Developer liefert keinen Code, 2 strukturelle Abweichungen ehrlich gemeldet).
- Während der Arbeit behobene eigene Regression: `run_tests`-Timeout band den Default zur Definitionszeit (Docker-Timeout-Test schlug fehl).

## Offen
- [ ] **Echte Gemini-Läufe der drei Showcases** – wartet auf ausdrückliche Budget-Freigabe (Schätzung im Abschlussbericht).
- [ ] UI-Browserprüfung der alten P4–P6-Ansichten über den Smoke-Test hinaus (manuell, `docs/BROWSER_CHECKLIST.md`).

## Entscheidungen
- Eigener AST-Mutator statt mutmut (Sandbox ohne Netz, feste Pakete; mutmut schreibt in-place und bringt eigenen Treiber mit).
- Im Change-Ablauf nur regelbasiertes Design-Review (LLM-Review auf Wunsch) → 2 LLM-Aufrufe für Analyse einer Requirement-Änderung.
- Plan-Freigabe = Freigabe von Requirements und Design; Code nur nach separater Diff-Freigabe.
- Verifikation: Tests grün UND 0 strukturelle Abweichungen → completed; sonst verification_failed. Ohne Tests: completed mit „unverified“.
