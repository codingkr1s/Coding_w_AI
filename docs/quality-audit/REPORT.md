# Wingman – Qualitätsaudit und Reparatur (26.11.2026)

Branch `audit/quality-2026-11-25`, Basis `d4c8a8b` (= `origin/main` und lokaler `main` zum Startzeitpunkt). Isolierter
Worktree `C:\Users\nevio\Coding_w_AI-audit`, isolierter Mock-Server auf Port 8031 mit leerem Scratch-Workspace. Der
Live-Server auf 8010 und alle echten Projekte (TaskFlow, Sports Booking Manager, Library) wurden nicht angefasst. Es gab
**keine bezahlten LLM-Aufrufe**: alle Läufe nutzen den Mock-Provider (`mock:fixtures`) oder skriptierte Fakes.

## A. Executive Summary

**Vertrauen in die Zuverlässigkeit: mittel bis hoch für den deterministischen Kern, mittel für Randfälle unter Last,
unbekannt für das Verhalten echter Modelle.**

- **Was gefunden wurde:** Fünf parallele Teil-Audits (Architektur, Frontend, LLM-Schicht, Testing/Sandbox, Change Studio)
  meldeten 60 Kandidaten. Nach Konsolidierung und Reproduktion sind **45 Defekte bestätigt und behoben**.
  - **32** Backend-Defekte sind durch 33 automatisierte Tests reproduziert (vorher rot, nachher grün).
  - **12** Frontend-Defekte sind durch Code-Analyse bestätigt und durch Unit- oder Browserprüfungen abgesichert.
  - **1** Barrierefreiheits-Defekt wurde von axe gemessen.
  - **14** weitere Befunde sind bewusst offen (Abschnitt C).
- **Kritischste Funde (vor dem Fix):**
  - **Freigaben:** Code ließ sich trotz veraltetem Design freigeben, Tests auf einem grünen Lauf für anderen Code. Ein
    fehlgeschlagener Design-Lauf blieb für immer „active“ und konnte ohne Review freigegeben werden.
  - **Change Studio:** Ein Restore machte spätere Anforderungs- und Design-Arbeit stillschweigend rückgängig. Das
    Ablehnen eines Reparatur-Diffs setzte die ganze Änderung zurück. Eine Reparatur ließ von der Änderung verursachte
    Testfehler als „schon vorher kaputt“ erscheinen. Eine Verifikation ohne ausgeführte Tests endete als „completed“.
  - **Testbewertung:** Ein `pytest.exit()` oder ein komplett übersprungener Lauf galt als grün. Fehlermeldungen, die nur
    das Wort „collect“ enthielten, galten als Collection-Fehler.
  - **Reparatur-Validierung:** Sie blieb gültig, obwohl andere Dateien geändert wurden, und vergab „improvement“, ohne
    dass ein Zieltest behoben war. Ein Docker-Fehler zählte als „erkannter Mutant“.
  - **Sicherheit:** Die aktuelle Chat-Nachricht und Werkzeug-Ausgaben gingen ungeschwärzt an das Modell, und `.env.local`
    war für Agenten lesbar.
  - **UI:** Jeder 404 einer Aktion ersetzte den ganzen Arbeitsbereich durch „Project not found“. Fehlgeschlagene
    Speichervorgänge verwarfen Eingaben.
- **Was behoben wurde:** alle oben genannten und die weiteren Einträge im Register (Abschnitt C), mit 33 neuen Backend-
  Tests, 2 neuen Frontend-Tests und einem neuen Browser-Lifecycle-Check mit 46 Prüfungen.
- **Restrisiken:**
  - nicht behobene Mittel- und Niedrig-Befunde (Abschnitt C, „offen“);
  - nicht atomare Mehrdatei-Schreibvorgänge im Store;
  - die Qualität echter Modellantworten;
  - kein Hypothesis/Playwright (nicht installiert, siehe E).

## B. Funktionale Abdeckungsmatrix

Maschinenlesbares Modell: `docs/quality-audit/coverage-model.json`, erzeugt aus dem echten Code durch
`docs/quality-audit/build_coverage_model.py`. Es enthält alle 94 HTTP-Routen mit Bereich, Aufruf durch UI oder Skripte und
den Backend-Tests, die die Route per HTTP-Pfad prüfen. Außerdem enthält es die Phasen-Statusmenge und die vollständige
Übergangstabelle des Change Studios (`ALLOWED`).

Hinweise zum Modell:
- „HTTP-Test“ zählt nur Tests, die die Route über ihren Pfad aufrufen. Die meisten Abläufe werden zusätzlich direkt über
  die Orchestrator-Methoden getestet, siehe die Spalte „Automatisierte Evidenz“.
- `runtime/reset` erscheint fälschlich als „nicht aufgerufen“: Es wird über einen Pfad-Helper ohne Platzhalter aufgerufen
  (`RunPreviewView.tsx`). Manuell geprüft.
- Nie aus der UI aufgerufen werden `POST /maintenance/change` (schreibt Anforderungen direkt, ohne Vorschlag) und
  `GET /fallback`.

| Bereich | Zustände / Übergänge (Auszug) | Automatisierte Evidenz | Lücken |
|---|---|---|---|
| Projekt, P1 | Klärung (max. 2 Runden) → Entwurf → review → approved; Bearbeitung öffnet die Freigabe neu | `test_workflow`, `test_requirements_ux`, `test_api`; Browser: `browser-smoke` 43, `lifecycle-check` A1–A4 | Keine Property-Tests für Freitext-Grenzen (nur Validierungstests) |
| P2–P3 | Erzeugung + Review (≤ 2 Auto-Fix-Runden), Fix, Re-Review, Freigabe (mit Override) | `test_design_quality`, `test_design_rereview`, QA-03/04/30; Browser: `reliability-check` (Re-Review) | Qualität des echten Reviewers nicht messbar |
| P4 | Schichtweise Erzeugung, Konformität, Verdrahtung, Smoke, Handbearbeitung, Freigabe | `test_lifecycle`, `test_codetools`, QA-01; Browser A7 | – |
| P5 | Lauf (Docker), Analyse, Diagnose, isolierte Validierung, Apply/Reject/Restore | `test_repair_safety`, `test_failures`, QA-05/16–23; Browser: `reliability-check` 45, A8/A9 | Mutation nur als Stichprobe |
| P6 | Dateien (deterministisch), Docker-Build/Start/Health, approved ≠ verified | `test_deploy_*`, `test_docker_integration`; Browser A10–A12 | – |
| Run & Preview | Launch, Befehle (je ein Container), Stop | `test_runtime*`; Browser A13 | Web-Preview nur im Mock-ASGI-Fall |
| P7 | Drift-Scan (AST), code→design, design→code, defer | `test_lifecycle`, QA-14/17; Browser A14, D3 | Verhaltens-Drift prinzipiell nicht erfasst |
| Change Studio | 13 Status, `ALLOWED`; 2 Gates, Konflikt, Verifikation, Repair, Restore | `test_changes`, `test_change_*`, QA-09–14/31; Browser D1–D5 | Teilweise angewendete Pläne nach einem Prozessabsturz |
| Blueprint / Verification / Evidence | berechnet aus den Artefakten | `test_insights`, `test_verification`; Browser E (Rendering, Zählkonsistenz) | – |
| Activity & Budget | Events, `meta.cost`, Limits | `test_observability`, `test_fallback`, QA-27/28 | Budget-Überschreitung durch einen einzelnen großen Aufruf (offen) |
| Assistent | Kontext, Routing, Evidenz, Wächter, Vorschläge | `test_assistant` 27, QA-24–26; Browser `assistant-check` 28 | Routing mit echtem Modell nicht verifiziert |
| UX/A11y | Tastatur, axe hell/dunkel, Breiten, Reload, Doppel-Submit | `ux-a11y` 26+3, Browser G, `RepairCard`-Sperre | Tabs ohne `aria-controls` (offen) |

## C. Defekt-Register

Schwere: K = kritisch, H = hoch, M = mittel, N = niedrig. Für alle QA-Einträge gilt: Der Test steht in
`backend/tests/test_quality_audit.py` (gleicher Name `test_qaNN_…`), er schlägt auf `d4c8a8b` fehl und läuft nach dem Fix
grün.

### Behoben (Backend, mit Regressionstest)

| ID | S | Ablauf | Ursache (Quelle) | Fix |
|---|---|---|---|---|
| QA-01 | H | Code-Freigabe | `_approve_code` prüfte weder den Design-Status noch `manifest.design_version` | Verweigert ohne Override, wenn das Design nicht freigegeben ist oder der Code aus einem anderen Design stammt |
| QA-02 | H | Test-Freigabe | `_approve_tests` prüfte nur `report.ok`, nicht die Aktualität | `_currency` muss gültig sein (oder Override) |
| QA-03 | H | Design-Erzeugung | Job mit `phase=""`, Fehler ließ das Design `active`; die Freigabe prüfte nur `stale` | Phase `failed`; Freigabe verweigert bei `active/failed/locked` |
| QA-04 | M | Design-Freigabe | Freigabe trotz nicht freigegebener Anforderungen möglich | Verweigert ohne Override |
| QA-05 | M | Reparatur ablehnen | `reject_proposal` ohne Busy-Prüfung; die laufende Validierung überschrieb die Ablehnung | Busy-Prüfung; die Validierung hinterlässt nie ein stehendes `validating` |
| QA-06 | M | Change umwidmen | `retarget_change` speicherte vor der Busy-Prüfung | Busy-Prüfung zuerst |
| QA-07 | M | KI-Review-Fix | `resolve_issue` ignorierte `requirements_version` | Veraltete Fixes werden abgelehnt |
| QA-08 | M | `PUT /requirements` | Keine ID-Validierung (doppelt, ungültig, leer) | Abgelehnt (409 mit Begründung) |
| QA-09 | H | Change-Repair | Die Baseline war der fehlgeschlagene Verifikationslauf selbst | `baseline_failures` der ersten Verifikation |
| QA-10 | H | Repair-Diff ablehnen | Behandelt wie die Ablehnung des ersten Gates: Restore | Zurück zu `verification_failed`, nichts wird zurückgesetzt |
| QA-11 | N/M | Jede Operation | Fehler in der `finally`-Buchhaltung ließen das Projekt dauerhaft busy | Freigabe in äußerem `finally`, Fehler protokolliert |
| QA-12 | H | Change-Restore | Restore schrieb Anforderungen und Design zurück, egal wer sie später geändert hatte | Verweigert bei späterer Arbeit; stellt nur selbst Geschriebenes zurück; setzt die eigene Freigabe zurück |
| QA-13 | M | Change-Verifikation | Keine Testergebnisse (Timeout, Preflight) führten zu `completed` | `verification_failed` mit Begründung |
| QA-14 | H | design→code ohne Diff | Unerlaubter Übergang `applying→verification_failed` führte zu `failed` | Über `verifying` |
| QA-15 | M | Mutationstest | Docker- oder Runner-Fehler zählten als „killed“; ein kaputtes JUnit brach den Lauf ab | Exit 3/4/5/125/137 ohne Fehlschlag gilt als `error` |
| QA-16 | H | Fehleranalyse | `"collect" in msg` machte Assertion-Fehler zu Collection-Fehlern | Präzise Erkennung über `collection failure` / `error collecting` am Anfang der Meldung |
| QA-17 | H | Maintenance-Sync | `sync_code`-Vorschläge ohne Basis-Hashes überschrieben spätere Bearbeitungen | Basis-Hashes; Anwenden verweigert |
| QA-18 | M | Reparatur anwenden | Nur die eigenen Dateien wurden geprüft; `base_fingerprint` blieb ungenutzt | Fingerprint-Vergleich: jede Änderung macht die Validierung veraltet |
| QA-19 | M | Validierung | Jeder behobene Test galt als „improvement“ | Mindestens ein Zieltest muss behoben sein |
| QA-20 | M | Validierung | fehlgeschlagen → übersprungen blieb unsichtbar; `skip`/`xfail` wurde nicht erkannt | Gilt als Regression bzw. blockierende Abschwächung |
| QA-21 | M | Testlauf | Exit-Code ignoriert; ein komplett übersprungener Lauf galt als grün | Nicht grün, mit Begründung |
| QA-22 | M | Reparatur-Restore | Der alte Vorschlag wurde wieder „aktuell“ | Der aktuelle Vorschlag bleibt aktuell |
| QA-23 | M | Validierung | Baseline und Kandidat konnten in verschiedenen Umgebungen laufen | `TestReport.image`; abweichendes Image gilt als nicht vergleichbar |
| QA-24 | M | Chat | Wächter reagierten auf Fachwörter („approval step“, „password reset“, „run command“) | Nur noch auf echte Anweisungen |
| QA-25 | M | Secrets | Aktuelle Nachricht und Werkzeug-Ausgaben ungeschwärzt; Lücken bei Bearer-Tokens, URL-Credentials, PEM-Schlüsseln, Werten in Anführungszeichen; Kürzen vor dem Schwärzen | Alles geschwärzt, Schwärzen vor dem Kürzen |
| QA-26 | N | Chat | Eine Binärdatei im Fokus ließ den Job abstürzen | Wird als „not a text file“ gemeldet |
| QA-27 | H | LLM-Fallback | Fallback-Fehler kamen als rohe `ProviderError` (ohne Klassifizierung) | `LLMUnavailableError` / `ProviderQuotaError` |
| QA-28 | N | LLM-Cache | Abgeschnittene Freitexte wurden dauerhaft gecacht | Nicht gecacht (`truncated`) |
| QA-29 | M | Werkzeuge | `.env.local`/`.env.production` waren gelistet und lesbar | Alle `.env*` sind gesperrt |
| QA-30 | M | Design-Review | Ein neuer semantischer Review verwarf akzeptierte Findings und vergab ihre IDs neu | Deterministischer Abgleich (IDs und Akzeptanz bleiben) |
| QA-31 | H | Change-Konflikt | Konflikt nach Gate 1 war nicht restaurierbar (ALLOWED); die Freigaben blieben stehen | `conflict → restored` erlaubt |
| QA-32 | N | Werkzeug `preflight` | Operator-Präzedenz: „No issues.“ erschien nie | Korrigiert |

### Behoben (Frontend)

Absicherung: Code-Analyse plus die angegebenen Tests und Browser-Checks.

| ID | S | Defekt | Fix |
|---|---|---|---|
| FE-01 | H | Jeder 404 einer Aktion zeigte „Project not found“ | Nur noch das Laden des Projekts selbst |
| FE-02 | H | Eine fehlgeschlagene Anforderungsbearbeitung oder Antwort ging verloren | `run()` liefert Erfolg; Editor und Antworten bleiben stehen |
| FE-03 | H | Die Reparaturkarte hing in „validating“ fest | Zählt nur, solange ein Job läuft; Backend setzt den Status bei Fehlern zurück |
| FE-04 | M/H | Nach einem Reconnect blieben die meisten Ansichten veraltet | `tick` + alle Ladefunktionen |
| FE-05 | M | Fehler bei Deploy-, Maintenance- und Run-&-Preview-Buttons waren unsichtbar | `actions.call` zeigt den Fehler an; Run & Preview navigiert nur bei Erfolg |
| FE-06 | M | „Accept finding“ akzeptierte nur das erste Finding der Gruppe | Alle Findings der Gruppe |
| FE-07 | M | „Apply validated repair“ wurde angeboten, obwohl das Backend ablehnt | `apply_blocker` aus `GET /tests` |
| FE-08 | M | Doppelklick sendete zweimal (Reparaturkarte) | Lokale Sperre (in den anderen Ansichten weiter nur über `busy`) |
| FE-09 | M | Ältere Antworten überschrieben neuere | Request-Zähler in `useRemote` |
| FE-10 | N | Unbekannte View: leere Seite, Chat mit 422 | Rückfall auf `overview` (Test `routing.test.ts`) |
| FE-11 | N | Ungültige Element-ID blockierte die Chat-Nachricht | Wird nicht gesendet (Test in `assistant.test.ts`) |
| FE-12 | N | Abgelehnter Sync-Vorschlag war weiter anwendbar | Ausgeblendet |
| A11Y-1 | N | Badge „Restored“ auf der ausgewählten Zeile: Kontrast 4,37:1 | `.tone-neutral` → `--ink-2` (`ux-a11y` 26/26) |

### Testskript-Defekte (kein Produktfehler)

- **`browser-smoke`:** erwartete die Überschrift „Projects“ auch bei leerem Workspace, wo korrekt das Onboarding
  erscheint. Erwartung erweitert.
- **`test_fallback.py::test_fallback_answer_is_validated_with_the_same_schema`:** schrieb mit dem Fehlertyp
  `ProviderError` genau den Defekt QA-27 fest. Der Typ ist jetzt `LLMUnavailableError`; die inhaltliche Prüfung
  (`match="no valid Point"`) bleibt unverändert.

### Offen nach Runde 1, Stand nach Runde 2 (siehe Abschnitt H)

| Quelle | S | Befund | Status Runde 2 |
|---|---|---|---|
| Arch F9 | H | `Project.write` nicht absturzsicher; Version und Inhalt können auseinanderlaufen | **Behoben** (r01–r05) |
| Arch F10 | N | `approved_versions["code"]` driftet durch Test- und Deploy-Versionen | **Behoben** (r06) |
| CS F5 (Design) | M | Restore setzt eine vom Plan geschriebene Design-Freigabe nicht zurück | **Behoben** (r07) |
| CS F6 | M | Restore ohne Verifikation schreibt das alte Manifest komplett zurück | **Behoben** (r08) |
| CS F8 | M | Repair-Freigabe schreibt `tests_to_write` erneut | **Behoben** (r09) |
| CS F11/F12 | H | code→design gab Code automatisch frei, lief mit KI-Review, falsche Alignment-Richtung, übernahm bekannte Extras | **Behoben gemäß Entscheidung** (r11–r13, r19) |
| TS F11 | M | Regenerierung zieht Change-Tests mit abweichendem Namen ein | **Behoben** (r10) |
| LLM F2 | M | `investigate` verschluckt eine Fallback-Zustimmungsanfrage | **Behoben** (r15) |
| LLM F8 | M | Änderungs-Analyse übernimmt Dateien außerhalb des Scopes | **Behoben** (r14) |
| LLM F11 | N | `strict_schema` verliert Feldbeschreibungen neben `$ref` | **Behoben** (r16); Längen-Constraints bleiben bewusst entfernt |
| LLM F12 | N | Gemeinsamer Werkzeug-Pool blockiert bei hängenden Werkzeugen | **Behoben** (r17) |
| UI | M | `POST /maintenance/change` schrieb Anforderungen direkt | **Behoben**: öffnet einen Change-Studio-Plan (r18) |
| LLM F10 | N | Budget kann durch einen einzelnen großen Aufruf überschritten werden | **Offen** (Trade-off: braucht Token-Vorabschätzung; Überschreitung max. 1 Aufruf) |
| FE F13, A11y-Tabs | N | Uneinheitliche Verbindungsfehler-Texte; Tabs ohne `aria-controls` | **Offen** (kosmetisch; axe meldet keinen Verstoß) |

## D. Technische Erkenntnisse

- **Frontend/Backend:** Alle UI-Aufrufe treffen existierende Routen mit korrektem Body. Die Inkonsistenzen lagen in der
  Fehlerbehandlung und im Nachladen (FE-01 bis FE-09) sowie in UI-Zuständen, die vom gespeicherten statt vom laufenden
  Zustand abgeleitet wurden (FE-03, FE-07).
- **Agenten und LLM:** Die Orchestrierung ist fest in Python, Agenten können keine Gates umgehen. Schwachstellen lagen in
  den Rändern: Fallback-Fehlerpfade, Schwärzung, Cache bei abgeschnittenen Antworten, Wiederverwendung von Finding-IDs.
- **Zustandsverwaltung:** Die meisten schweren Fehler waren fehlende Vorbedingungen in Gates und Restore-Pfaden, also
  Stellen, an denen „gespeichert“ mit „gültig“ verwechselt wurde.
- **Wiederherstellung:** Ein Restore muss sich auf das beschränken, was der Plan selbst geschrieben hat, und neuere Arbeit
  respektieren (QA-12, QA-31, `written_changes`).
- **Irreführende UI:** „Approved“ ohne gültige Evidenz (QA-01/02), „improvement“ ohne Zieltest (QA-19), „completed“ ohne
  Testlauf (QA-13), „killed“ bei Runner-Fehler (QA-15).

## E. Testergebnisse vorher und nachher

Alle Läufe mit `backend/.venv` und Python 3.12, Mock-LLM, Docker 28.5.1, Edge über `puppeteer-core`.

| Prüfung | Vorher (`d4c8a8b`) | Nachher (`e89a12a` + Bericht) |
|---|---|---|
| Backend gesamt | 510 bestanden, 8 übersprungen, 0 fehlgeschlagen (Lauf vom 25.11. auf identischem Commit) | **543 bestanden, 8 übersprungen, 0 fehlgeschlagen** (in 7 Paketen gelaufen, siehe unten) |
| Neue QA-Regressionstests | **33/33 fehlgeschlagen** (gegen den unveränderten Worktree `Coding_w_AI-assistant` = `d4c8a8b`) | **33/33 bestanden** |
| Frontend-Unit-Tests | 134/134 | **136/136** |
| TypeScript, Produktions-Build | fehlerfrei | fehlerfrei |
| `lifecycle-check` (neu) | – | **46/46** |
| `reliability-check` | alle bestanden | alle bestanden (45 Prüfungen laut Skript) |
| `assistant-check` | alle bestanden | alle bestanden (28 Prüfungen laut Skript) |
| `browser-smoke` | 42/43 (Fixture-Annahme, siehe C) | **43/43** |
| `ux-a11y` | nicht gelaufen | **26/26 axe, 3/3 Tastatur** (vor dem A11Y-1-Fix 25/26) |
| Docker-Sandbox (`test_docker_integration`) | 4/4 | 4/4 |
| Mutations-Stichprobe (Lifecycle-Projekt, Docker, Limit 6) | – | 6 Mutanten: 5 erkannt, 1 überlebt, Score 0,83 |

Befehle (aus `backend/` bzw. `frontend/`):
- Backend: `PYTHONPATH=. python -m pytest -q -p no:cacheprovider tests/<dateien>`.
  - Die volle Suite in einem Lauf wurde vom System wegen Speichermangels abgebrochen: andere Anwendungen belegten
    26–27 GB von 27,8 GB.
  - Deshalb lief sie in 7 Paketen: 136 + 109 + 87 + 95 (8 übersprungen) + 26 + 53 + 37 = 543 bestanden.
- Vorher-Evidenz: `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<Worktree d4c8a8b>/backend python -m pytest --rootdir=<scratch> -o asyncio_mode=auto <audit>/backend/tests/test_quality_audit.py`.
- Frontend: `npx tsc --noEmit`, `npm test`, `npx vite build`.
- Browser: `BASE=http://127.0.0.1:8031/ node scripts/<check>.mjs` gegen einen Mock-Server mit leerem Workspace.

Nicht ausgeführt, mit Grund:
- **Playwright und Hypothesis:** nicht installiert. Eine Installation hätte Downloads und Änderungen an der venv
  bedeutet, die auch der Live-Server nutzt. Ersatz: `puppeteer-core` mit Edge, deterministische Grenzfall-Tests.
- **Paarweise Kombinatorik:** nur risikogewichtet umgesetzt, nicht systematisch generiert.
- **Browser-Checks mit SBM-Fixtures** (`p5-testing-check`, `run-preview-check`, `audit-fixes-check`, `deploy-check`,
  `changes-blueprint-check`, `design-review-check`, `test-diagnosis-check`, `engineering-check`,
  `evidence-activity-check`, `ux-workflow-check`): Sie brauchen Kopien echter Projekte, deren Stand von der Erwartung
  abweicht. `p5-testing-check` erwartet 75 Tests, die Kopie hat heute 120.
- **Echte Modellläufe:** Es gab keine Budgetfreigabe.

## F. Empfehlungen nach Risiko

1. **Transaktionale Store-Schreibvorgänge** (Arch F9): ein Journal oder Temp-Verzeichnis mit Umbenennen pro Operation.
   Das ist das größte verbleibende Risiko für inkonsistente Zustände nach einem Absturz.
2. **Restore-Semantik vervollständigen** (CS F5 Design, CS F6): Design-Freigabe symmetrisch zu den Anforderungen,
   Manifest zusammenführen statt ersetzen.
3. **code→design-Freigabe entscheiden** (CS F11): automatisch freigeben oder als expliziten Gate-Schritt modellieren.
4. **Echter Modelllauf** mit Budget für Routing, Diagnose und Re-Review (Stichprobe).
5. **Hypothesis-Property-Tests** für `requirements_diff`, `reconcile`, `judge` und `redact`, sobald die Abhängigkeit
   bewusst aufgenommen ist.
6. **SBM-Browser-Fixtures** auf den heutigen Stand bringen, damit die zehn fixture-gebundenen Checks wieder laufen.
7. **Toten Pfad `/maintenance/change` entfernen** oder an die Vorschlagslogik anbinden.

## G. Änderungsübersicht und Integration

Commits auf `audit/quality-2026-11-25` (nicht gepusht, nicht gemergt):
- `4f30758` Fix approval, change, repair and assistant defects found by the quality audit
- `e89a12a` Keep user input on failures and show the real repair state
- Bericht-Commit (dieses Dokument, Coverage-Modell und Generator)

Geänderte Dateien:
- **Backend:** `api.py`, `assistant.py`, `changes.py`, `lifecycle.py`, `llm/router.py`, `models/change.py`,
  `models/code.py`, `orchestrator.py`, `tools/codewriter.py`, `tools/failures.py`, `tools/registry.py`,
  `tools/repair_validation.py`, `verify.py`.
- **Frontend:** `useProject.ts`, `useRemote.ts`, `useHashRoute.ts`, `assistant.ts`, `types.ts`, `index.css`,
  `RepairCard.tsx`, `TestsView.tsx`, `DeployView.tsx`, `MaintenanceView.tsx`, `RunPreviewView.tsx`,
  `RequirementsView.tsx`, `QuestionsCard.tsx`, `DesignReviewPanel.tsx`.

Neue Tests:
- `backend/tests/test_quality_audit.py` (33);
- `frontend/src/lib/routing.test.ts` und 1 Test in `assistant.test.ts`;
- `frontend/scripts/lifecycle-check.mjs` (46 Browser-Prüfungen).

Neue Felder, abwärtskompatibel, alle mit Default:
- `TestReport.image`;
- `ChangePlan.written_changes` und `ChangePlan.baseline_failures`;
- `LLMResult.truncated`;
- `GET /tests` liefert `apply_blocker`.

Übergänge in `ALLOWED`:
- `awaiting_code_approval → verification_failed` (Repair-Diff abgelehnt);
- `conflict → restored`.

Gespeicherte Artefakte werden nicht umgeschrieben.

Verhaltensänderungen, die Nutzer bemerken:
- Freigaben von Code, Tests und Design verlangen jetzt gültige Vorbedingungen oder eine protokollierte Begründung.
- `PUT /requirements` lehnt ungültige IDs ab.
- Ein Restore verweigert, wenn danach weitergearbeitet wurde.
- Ein komplett übersprungener oder vorzeitig beendeter Testlauf ist nicht mehr grün.

Integration, sobald niemand den Live-Server nutzt:
1. Review: `git log d4c8a8b..audit/quality-2026-11-25`, `git diff d4c8a8b..audit/quality-2026-11-25`.
2. Im Haupt-Checkout: `git fetch`, prüfen, ob `main` noch auf `d4c8a8b` steht, dann
   `git merge --ff-only audit/quality-2026-11-25`.
3. Den Live-Server stoppen (Strg+C im `start.ps1`-Fenster), dann `.\start.ps1 -Port 8010`. Das baut die UI neu.
4. Auf Wunsch `git push origin main`, als normaler Fast-Forward ohne Force.
5. Aufräumen: zuerst die Junction `frontend\node_modules` im Audit-Worktree entfernen (`cmd /c rmdir …`), dann
   `git worktree remove ..\Coding_w_AI-audit`.

## H. Runde 2 (26.11.2026)

Commits: `ffe0df0` (Speicher, Restore, code→design, LLM-Schicht, Endpunkt), `f05ecaf` (im Browser gefundener Folgefehler).

**Entscheidung code→design:** Es wird nichts automatisch freigegeben. Design und Refinement gehen auf `review`, Code
(auch zuvor `stale`) auf `review` mit dem Hinweis, nach dem Design freigegeben zu werden. Nur Regelprüfungen, kein
KI-Aufruf. Neuer Alignment-Zustand `design_from_code` (Backend, `types-v2.ts`, `alignment.ts`, Maintenance-Texte). Tests
und Deployment warten auf beide Freigaben.

**Speicher:** Reihenfolge Snapshot → Artefakt → Versionsnummer. `repair_versions()` beim Start vervollständigt oder
verwirft einen unterbrochenen Schreibvorgang und übernimmt unversionierte Live-Inhalte als neue Version.
`amend()` ersetzt `put("code")`, damit Historie und Live-Datei identisch bleiben. Nach einem unterbrochenen Job werden
Stale-Markierungen aus den Versionen neu abgeleitet.

**Neu gefunden:**
- Restore nach Plan mit Design-Änderung übernahm die Herkunft (`design_version`) des zurückgenommenen Plans
  (aufgedeckt durch `test_b3_restore_leaves_no_false_code_update`, behoben).
- Stale-Code blieb nach code→design `stale`; die Code-Freigabe wurde mit widersprüchlicher Meldung verweigert
  (aufgedeckt durch den Lifecycle-Browsercheck, behoben, r19).

**Angepasste bestehende Tests (bewusst, wegen der Entscheidung):** zwei Asserts in `test_lifecycle.py` erwarteten die
automatische Code-Freigabe nach code→design. Sie prüfen jetzt `review` und anschließend die explizite Freigabe.

**Ergebnisse:**
- 19 neue Tests in `test_quality_audit_2.py`, alle vorher rot (gegen `b8d1d13` bzw. ohne Fix), nachher grün.
- Backend in 9 Paketen: 562 passed, 8 skipped, 0 failed (vorher 543; +19 neue Tests). Ein Docker-Test schlug einmal unter RAM-Druck fehl
  („image did not build“) und lief einzeln grün.
- Frontend: 137/137 Unit-Tests, `tsc` und Build sauber.
- Browser (Mock-Server 8031, frischer Workspace): Lifecycle 51/51, reliability-check, assistant-check, browser-smoke
  43/43, ux-a11y 26/26 axe und 3/3 Tastatur.
- Alle Ergebnisse mit Mock-LLM; sie belegen nicht die Zuverlässigkeit echter Modelle.

## I. Mutation testing: honest outcomes (Branch `fix/mutation-outcomes`, auf Basis von `audit/quality-2026-11-25`)

**Ursache:** `MutationReport.killed` zählte `timeout` als gefangen („killed after 60s (counts as caught)“). `verify.py`
wertete jeden Exit ≠ 0 ohne fehlschlagenden Test als `killed` („could not even import“), also auch Collection- und
Importfehler. Exit 0 ohne Testergebnisse galt als `survived`. Ein abgebrochener Lauf hinterließ keinen Bericht, und ein
abgebrochener Prozess oder Container lief weiter.

**Kategorien:**
- `killed`: ein ausgeführter Test schlug fehl (Evidenz `test_failure` oder `test_error`).
- `survived`: alle ausgeführten Tests grün.
- `timeout`: Zeitlimit überschritten.
- `error`: Runner, Docker, Collection oder Bericht defekt.
- `inconclusive`: keine Ergebnisse oder widersprüchlicher Exit.
- `invalid`: Mutant nicht baubar, nicht ausgeführt.

**Score:** `killed / (killed + survived)`. Als equivalent bewertete Survivors, Timeouts, Fehler, inconclusive und
invalid Mutanten sind ausgeschlossen. Ist der Nenner 0, gibt es keinen Score („unavailable“).
`evaluated = killed + survived`, `attempted = alle außer invalid`.

**Zuverlässigkeit:**
- Der Bericht wird vor dem ersten Mutanten gespeichert und nach jedem Mutanten aktualisiert (`complete`, `interrupted`,
  `sampled`).
- Ein Abbruch beendet den Prozess (`_exec`) und den Container (`docker kill`).
- Ältere gespeicherte Berichte werden beim Lesen ehrlich umgedeutet.

**Tests:**
- `backend/tests/test_mutation_outcomes.py`: 21 Tests, alle vorher rot (u. a. „10 Timeouts = 10/10 gefangen“
  reproduziert).
- `frontend/src/lib/mutation.test.ts`: 7 Tests.
- `frontend/scripts/mutation-check.mjs`: 27 Browser-Prüfungen inklusive axe hell/dunkel.
- `wingman2-smoke.mjs` erwartet den neuen Headline-Text.
