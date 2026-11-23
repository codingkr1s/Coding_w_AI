# Testdiagnose, Ursachenanalyse und Reparatur der Testumgebung

Stand: 23.11.2026. Grundlage ist der echte DeepSeek-Lauf des Projekts „Library“. Das Projekt hat 60 Tests: 4 bestanden, 4 schlugen fehl, 52 endeten mit einem Setup-Error.

## Ursache der 56 Fehlschläge

| Gruppe | Tests | Kategorie | Beleg |
|---|---|---|---|
| `missing-module:jinja2` | 55 (52 Setup, 3 im Testkörper) | Umgebung | `ModuleNotFoundError: No module named 'jinja2'` beim Import von `library_management_system/main.py` |
| `assertion:…test_verify_password_against_hash` | 1 | Assertion (REQ-21) | `verify_password` liefert für den eigenen Hash `False` |

**`jinja2` war korrekt in `requirements.txt` deklariert.** Die Ursache liegt in der Sandbox:

- `infra/sandbox/Dockerfile` installiert eine feste Paketliste (`pytest fastapi httpx pydantic uvicorn requests`).
- Die Tests laufen mit `--network none`.
- Die deklarierten Abhängigkeiten eines generierten Projekts wurden also nie installiert.
- Bei der Code-Generierung gab es nur eine Warnung mit dem Rat, das Sandbox-Dockerfile von Hand zu ändern.
- Die anschließende Diagnose kostete einen KI-Aufruf, um dasselbe festzustellen.
- Das Deployment-Dockerfile installiert `requirements.txt` korrekt. Die Lücke lag nur in P5.

Der Preflight findet einen zweiten, bisher verdeckten Blocker: `python-multipart` ist deklariert, aber ebenfalls nicht installiert.

In einer isolierten Kopie habe ich die Umgebung repariert. Danach scheitert kein Test mehr an `jinja2`. Sichtbar wird die nächste echte Ursache:

- ein Anwendungsfehler in `repositories._connection_of` (`AttributeError: UnitOfWork does not expose a sqlite3 connection attribute`, 55 Tests);
- weiterhin die Assertion zu REQ-21.

## Was Wingman jetzt tut

1. **Preflight** (`tools/preflight.py`, ohne KI):
   - Es vergleicht die Importe des Codes (AST; Standardbibliothek, projekteigene Module, optionale Importe und reine Test-Tools ausgenommen) mit `requirements.txt` (geparst mit `packaging`; URLs, Pfade und pip-Optionen werden abgelehnt) und mit dem, was das Sandbox-Image wirklich bereitstellt.
   - Letzteres ermittelt eine Probe im Image: `importlib.metadata.packages_distributions()` bei `--network none`.
   - Import- und Paketnamen werden nur über installierte Metadaten oder gleiche normalisierte Namen verknüpft. Unbekanntes wird als „unresolved“ gemeldet, nie geraten.
   - Bei blockierenden Problemen laufen die Tests nicht. Stattdessen sagt Wingman, was fehlt. „Run anyway“ bleibt möglich.
2. **Projekt-Testumgebung:**
   - `wingman-sandbox-env:<hash>` wird FROM dem Sandbox-Image mit genau den validierten deklarierten Paketen gebaut.
   - Exec-Form-`RUN`, kein Shell-String; das Netz wird nur beim Build genutzt.
   - Die Tests laufen danach weiter ohne Netz, read-only und als Nicht-Root-Nutzer.
   - Der Build ist eine ausdrückliche Aktion mit Freigabe und ändert keine Projektdatei.
   - Auch die Mutationstests nutzen diese Umgebung.
3. **Fehlende Deklaration:** Ist das Paket aus installierten Metadaten bekannt, gibt es den Vorschlag „Review dependency fix“. Er schreibt eine Zeile in `requirements.txt` als neue Code-Version, mit Freigabe und Versionsprüfung (409 bei veraltetem Stand).
4. **Ursachengruppen** (`tools/failures.py`, ohne KI):
   - Grundlage sind Phase (Setup, Call, Collection), Root-Exception, raisender Frame und eine normalisierte Signatur (ohne Adressen, Temp-Pfade und Zahlen).
   - Kategorien: Umgebung, Test-Setup, Anwendung, Assertion, Testqualität und Unklar.
   - Assertions werden nie zusammengefasst. Derselbe Anwendungsfehler im Setup und im Testkörper bildet dagegen eine Gruppe.
5. **Requirements:** verified, failing, blocked (Umgebung oder Setup), not run, unverified, stale. Diese Zustände gelten einheitlich in Tests, Verification, Blueprint und Change-Verifikation.
6. **Diagnose:**
   - Umgebungs- und Setup-Ursachen werden ohne KI erklärt.
   - Der Tester bekommt nur Tests, die wirklich gelaufen und gescheitert sind.
   - Dieselben Ursachen auf derselben Code-Version werden nicht erneut diagnostiziert.
7. **UI:**
   - zuerst eine Kernaussage mit gemessenen Zahlen;
   - Zähler für bestanden, fehlgeschlagene Assertions, nicht lauffähig, übersprungen und Ursachen;
   - Ursachengruppen mit Evidenz, repräsentativem Traceback und den betroffenen Tests;
   - jede Aktion sagt, ob sie KI nutzt, Dateien ändert und eine Freigabe braucht;
   - die Einzelergebnisse sind aufklappbar.

## Prüfung

- `backend/tests/test_failures.py`: echte Library-Fixture, 20 Szenarien und ein echter Docker-Build.
- `frontend/src/lib/testing.test.ts`.
- `frontend/scripts/test-diagnosis-check.mjs`: 29 Browser-Checks mit axe (hell und dunkel) und 390 px; Ausgabe in `docs/ux/test-diagnosis/`.

Es gab keinen echten KI-Aufruf. Das Original `workspace/library` blieb unverändert; alle Reparaturen liefen auf Kopien.
