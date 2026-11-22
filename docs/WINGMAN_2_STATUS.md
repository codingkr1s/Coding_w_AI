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

### OpenRouter / DeepSeek (2026-11-21)
- [x] `llm/openrouter_provider.py` neu: Fehlerklassifikation nach OpenRouter-Doku (402/Budget-403 = Limit erreicht, nie
      wiederholt, kein Fallback; 401/403 Auth; 408/429/5xx transient mit `Retry-After`), Fehler im 200-Body,
      `response_format: json_schema` strikt + `provider.require_parameters`, Reasoning-Effort-Mapping mit `exclude`,
      Usage inkl. gemeldeter Kosten, `key_info()` liest das Tagesbudget ohne Inferenz. `OPENROUTER_BASE_URL` aus `.env`.
- [x] Router: `ProviderQuotaError` stoppt sofort (Vorgangsstatus `quota`), Retry-After (max. 30 s) respektiert.
- [x] `config/models.toml`: alle Agenten → `openrouter:deepseek/deepseek-v4.1-flash-1017`, kein Fallback; Budget 150 Aufrufe / 3 USD.
- [x] UI: Provider-Tagesbudget im Budget-Panel; Status „provider budget used up“ im Inspector.
- [x] Tests `test_openrouter_provider.py` (19, aufgezeichnete bereinigte Antworten), `test_config_defaults.py` angepasst.
- [x] Durch den echten Lauf gefunden und behoben: Health-Check meldete bei CLI-Apps „passed“ (jetzt „skipped“, Test);
      Verifikationskachel zählte nicht-funktionale Requirements im Zähler mit („15 / 11“); lange Modell-ID lief aus der Spalte.

## Echter Lauf: Showcase 1 mit DeepSeek (2026-11-21)

Modell: `openrouter:deepseek/deepseek-v4.1-flash-1017` (von der Universität vorgegeben), kein Fallback.
Ergebnis: `showcases/results/01-task-manager-real.{json,md}`, alle Artefakte: `showcases/runs/01-task-manager-real/`.

| Phase | Ergebnis | Evidenz |
|---|---|---|
| P1 | erfolgreich | 2 Rückfragerunden, 14 Requirements (später 15) mit Akzeptanzkriterien, alle Antworten beim 1. Versuch schemakonform |
| P2 | erfolgreich | DesignModel v1: 9 Klassen, 5 Use Cases, 4 Sequenzen, 4 Komponenten, 6 Entscheidungen, Review fand blockierenden Fehler → 1 Architect-Revision → regelbasiert grün; Diagramme gerendert |
| P3 | erfolgreich | Chat-Änderung „Designentscheidung SQLite statt In-Memory“ → DD-9; keine unerwarteten Änderungen/Löschungen; Freigabe ohne Override |
| P4 | erfolgreich | 4 Schichten + Einstiegspunkt (`wingman_task_cli`, 949 Zeilen), 0 blockierende Abweichungen, Abweichungen offen als „info“ gemeldet |
| P5 | erfolgreich | 67 generierte Tests grün in Docker; jedes funktionale Requirement verlinkt |
| P5 Bug | erfolgreich | absichtlicher Defekt reproduziert (2 Tests rot), Diagnose korrekt (`mark_done` ohne None-Prüfung), Diff angewendet, 67/67 grün |
| P5 Mutation | teilweise | 3 von 6 Mutanten erkannt: CLI-Einstieg (`__main__`) und Exit-Code werden von den Tests nicht geprüft |
| P6 | erfolgreich | Image gebaut, Container `list` → Exit 0 („No open tasks“); nach den Änderungen korrekt als veraltet markiert |
| P7 | erfolgreich | CH-2 Priorität: REQ-15 neu, REQ-1/REQ-4 geändert, Design v4 (+Priority, +DD-10), 4 Module gezielt geändert, Tests für REQ-15 ergänzt, 92/92 grün, 0 strukturelle Abweichungen |

Nutzung: 23 Modellaufrufe, 170 498 Input- / 137 696 Output-Tokens, **0,0738 USD** (von OpenRouter gemeldet), 0 Wiederholungen,
0 Schema-Reparaturen, 0 Budget-Unterbrechungen, 0 Cache-Treffer (jede Anfrage war neu), Laufzeit 608 s.

### Verifikationslücke schließen (2026-11-21, ohne LLM-Aufruf)
Ursachen der 6 ursprünglichen Mutanten (echter Task-Manager-Lauf):
- M1 `argv is None`→`is not None` (`__main__.main`) und M6 `or`→`and` (`resolve_db_path`): **echte Lücke** – kein Test startet
  das Programm (`python -m wingman_task_cli`); Einstieg und DB-Pfad-Variable nie ausgeführt.
- M2 `raise SystemExit(2)`→`pass` (`parser.error`): **gegenüber der Spezifikation äquivalent** – empirisch geprüft:
  unbekanntes Kommando endet weiter mit Exit 2, fehlendes Argument mit 1 statt 2; REQ-12 verlangt nur „non-zero“.
- M3–M5 erkannt. REQ-13: „kein Fremdpaket“ ist deterministisch (Fitness F7), „sauberes Python 3.9“ in der 3.12-Sandbox nicht prüfbar.
Systemursache: der Tester kannte weder Einstiegspunkt noch Umgebungsvariablen; die Verifikation setzte „mit REQ verlinkt“
mit „Kriterium geprüft“ gleich.

Umgesetzt (generisch, nicht showcase-spezifisch):
- [x] `tools/testquality.py`: Kriterienabdeckung (Marker `@pytest.mark.criterion("REQ-n", k)`, sonst als „inferred“
      gekennzeichnete Wortlaut-Zuordnung), Status passed/failed/not_run/stale/no_test; Einstiegspunkt-Evidenz (CLI als Prozess,
      Exit-Codes, Ausgabe, Fehlerpfade, Persistenz über zwei Läufe; API: HTTP-Client, Statuscodes, 4xx); priorisierte Lücken.
- [x] `pyast`: `criterion_markers`, `test_facts` (AST, folgt lokalen Helfern und Fixtures).
- [x] Tester: neuer Prompt (Kategorien, Tests am Einstiegspunkt, Marker), Einstiegsfakten deterministisch im Kontext
      (`python -m <pkg>`, gelesene Umgebungsvariablen); `improve_tests` + Prompt `tester_improve.md`.
- [x] ChangePlan-Art `tests` („Close these gaps“): Lückenanalyse ohne KI → 1 Tester-Aufruf → neue Testdatei als Diff →
      Freigabe → Tests → Mutationstest neu gemessen.
- [x] Mutation: Funktion und betroffene Requirements je Mutant, Hinweis für Überlebende (nie ausgeführt / nicht geprüft),
      nicht kompilierende Mutanten = `invalid`, Entwickler-Urteil „äquivalent“ (mit Begründung, aus dem Score ausgenommen).
- [x] Deployment: jede Änderung validiert ein vorhandenes Deployment automatisch neu (kein LLM); statische Checks werden
      bei jeder Validierung gegen den aktuellen Code neu berechnet.
- [x] Verification-View: Kopfsatz + sechs getrennte Eigenschaften (Tests / verlinkt / Kriterien / Mutanten / Struktur /
      Deployment), Testqualitätskarte, Kriterien je Requirement, Überlebende mit Sprung in den Code und Bewertung.
- [x] Tests: `test_test_quality.py` (10, Szenarien CLI / Service / HTTP-API, Regression gegen die echten Artefakte),
      `verdict.test.ts` (4). Backend **218 bestanden, 8 übersprungen**; Frontend **50/50**; Browser **39/39**.

Neubewertung des echten Showcases (`scripts/reevaluate_showcase.py`, 0 Modellaufrufe; `showcases/runs/01-task-manager-real/reevaluation.json`):
| | vorher | nachher |
|---|---|---|
| Tests | 92/92 | 92/92 (Docker, Code v6) |
| Mutation (gleiche Stichprobe 6) | 3/6 (Code v4) | 3/6 (Code v6) – jetzt mit Ursache je Überlebendem |
| Mutation (Stichprobe 12) | – | 7/12; 3 Überlebende im nie ausgeführten Einstieg, 1 äquivalent (M2), 1 `Database.connect` (= REQ-14#1 ohne Test) |
| Akzeptanzkriterien | nicht gemessen | 34/43 mit grünem Test, alle nur per Wortlaut zugeordnet; 9 ohne Test |
| Einstiegspunkt | nicht gemessen | nie ausgeführt (Lücke „high“) |
| Deployment | veraltet (Code v3) | **validiert für Code v6** (Build + Start + `list`) |
| Drift | 0 | 0 |
Die Testlücken des Showcases selbst sind noch offen: Schließen braucht 1 DeepSeek-Aufruf („Close these gaps“), Freigabe ausstehend.

## Offen
- [ ] **Echte Gemini-Läufe der drei Showcases** – wartet auf ausdrückliche Budget-Freigabe (Schätzung im Abschlussbericht).
- [ ] UI-Browserprüfung der alten P4–P6-Ansichten über den Smoke-Test hinaus (manuell, `docs/BROWSER_CHECKLIST.md`).

## Entscheidungen
- Eigener AST-Mutator statt mutmut (Sandbox ohne Netz, feste Pakete; mutmut schreibt in-place und bringt eigenen Treiber mit).
- Im Change-Ablauf nur regelbasiertes Design-Review (LLM-Review auf Wunsch) → 2 LLM-Aufrufe für Analyse einer Requirement-Änderung.
- Plan-Freigabe = Freigabe von Requirements und Design; Code nur nach separater Diff-Freigabe.
- Verifikation: Tests grün UND 0 strukturelle Abweichungen → completed; sonst verification_failed. Ohne Tests: completed mit „unverified“.
