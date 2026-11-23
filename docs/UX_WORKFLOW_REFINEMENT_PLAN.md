# UX- und Workflow-Verfeinerung: Plan, Ursachen und Umsetzung

Stand: 23.11.2026. Grundlage sind die acht Probleme aus echten Tests mit DeepSeek im Projekt „Library“. Alles wurde
ohne echte KI-Aufrufe umgesetzt und geprüft: Mock-Server, Kopien der gespeicherten Artefakte und deterministische Tests.

## Interaktionsmodell

| Ort | Wofür | Was dort nicht hingehört |
|---|---|---|
| **Workspace** (Ansichten P1–P7, Changes) | Artefakte ansehen und ändern, Freigaben, Generieren | Gespräch |
| **Assistant** | Fragen, Erklärungen, Änderungswünsche in eigenen Worten | Statusmeldungen (nur auf Wunsch) |
| **Activity** | chronologische Ereignisse: Agent gestartet, Datei geschrieben, Modellaufruf | Entscheidungen |
| **Approvals** (Dialoge an den Gates) | folgenreiche Schritte bewusst freigeben, Override nur mit Grund | – |

Den Status leitet jeweils eine zentrale Funktion aus dem Backend-Zustand ab:

- `presentation.ts`: `generationState`, `conversation`, `assistantSuggestions`;
- `changeflow.ts`: `statusBadge`, `completionText`, `actionsFor`, `blockerDetail`;
- `architecture.ts`.

Die Komponenten zeigen nur an, was diese Funktionen liefern.

## Die acht Probleme

### 1. Dialog „New project“

- **Ursache:** Die lange Hilfezeile und die Buttons teilten sich eine `justify-between`-Zeile. Dadurch brach die Beschriftung „Start with the Analyst“ um.
- **Umsetzung:**
  - Formular mit dem Titel „Create a new project“ und einer Erklärung, wie der Analyst arbeitet.
  - Eigene Fußzeile mit dem Button „Create project“ (`whitespace-nowrap`).
  - Fokus-Falle; Escape schließt den Dialog; Enter sendet das Formular ab.
  - Auf dem Smartphone liegen die Buttons untereinander.

### 2. Requirements: Ansicht „All“ leer

- **Ursache:** `GroupList` merkte sich die aufgeklappten Gruppen nur beim ersten Rendern (`useState` mit `"all"` nur im flachen Modus). Beim Wechsel von „By topic“ auf „All“ wurde dieselbe Instanz mit der flachen Gruppierung gerendert. Die Gruppe „all“ war nicht offen, und die Liste wirkte leer.
- **Umsetzung:**
  - Eine flache Liste ist immer offen (`isGroupOpen`, `visibleIds`, `flatGrouping` in `groups.ts`).
  - Die Ansicht „All“ zeigt die ID und eine Markierung „quality“ für nicht-funktionale Anforderungen.
  - Tests decken 25, eine und null Anforderungen ab, ebenso funktionale und nicht-funktionale sowie das Öffnen aus der Liste.

### 3. Design Review: abgeschnitten und überladen

- **Ursache:** `design_quality._describe` kürzte KI-Findings auf 87 Zeichen plus „…“. Der volle Text stand nur unter „Technical details“, und die Erklärung war ein Standardsatz.
- **Weitere Ursache:** Gab der Architect das Design unverändert zurück, wurde trotzdem eine neue Version gespeichert. Die KI-Findings galten dann als „vor dem Fix gemeldet“.
- **Umsetzung:**
  - Der Titel ist der erste vollständige Satz (`headline`), die Erklärung ist der volle Befund.
  - Die Karte ist kompakt. „Show full finding“ zeigt den Originalbefund, die betroffenen Requirements, die UML-Elemente, den Lösungsvorschlag und was eine Korrektur für die Verifikation bedeutet.
  - Bei einem unveränderten Fix wird keine neue Version gespeichert, und die Schwere bleibt erhalten. Der Versuch wird in `ReviewReport.unchanged_fixes` festgehalten. Ein erneuter Aufruf derselben Ursache wird abgelehnt, und die UI erklärt warum.

### 4. Design und Refinement als doppelte Seiten

- **Ursache:** P2 und P3 zeigten in der Navigation auf dieselbe `DesignView`.
- **Umsetzung:**
  - Ein Eintrag „P2–P3 Architecture“. Sein Status ist der Refinement-Status, der dem Design bis zu dessen Freigabe folgt.
  - Drei Bereiche: Explore design, Review & refine, Revisions (Versionsliste mit Vergleich).
  - Im Kopf steht die Version, und ob es das Originaldesign oder eine Revision ist.
  - „Request a change“: vor der Freigabe überarbeitet der Architect das Design direkt (P3), danach entsteht ein Change-Plan.
  - Alte Links auf `#/…/review` öffnen „Review & refine“. Phasen und Gates im Backend sind unverändert.

### 5. Assistant

- **Ursache:** Die Tabs „This view“ und „Full history“ filterten dieselben Nachrichten zweimal. Feste Vorschläge wie „Why this architecture?“ erschienen ohne Bezug, und Statusmeldungen wiederholten Change Studio und Activity.
- **Umsetzung:**
  - Eine Unterhaltung in allen Ansichten. Statusmeldungen sind standardmäßig ausgeblendet, mit Zähler und Menüoption „Show status updates“. Gelöscht wird nichts.
  - Vorschläge erscheinen nur zum ausgewählten Element („Explain class User“) und werden erst beim Klick gesendet.
  - Der Kontext-Chip zeigt Ansicht und Element.

### 6. UML-Diagramme

- **Ursache:** Die Ansicht passte nur auf die Breite ein und verkleinerte dabei bis auf 20 %.
  - Es gab kein Verschieben, keinen Vollbildmodus, und das Zoomen bezog sich auf die linke obere Ecke.
  - Zusätzlich war die Diagrammfläche im Light-Theme dunkel umrandet: Dort ist `--color-white` invertiert, und `bg-white` wird dadurch dunkel.
- **Umsetzung (`diagramZoom.ts`, getestet):**
  - Das Diagramm öffnet lesbar: auf Breite eingepasst, aber nie unter 70 %, mit dem Hinweis „Large diagram“.
  - Steuerung: „Fit“ zeigt das ganze Diagramm, dazu „100%“ und Zoom um die Mitte.
  - Verschieben per Ziehen. Tastatur: + / − / 0 / F.
  - „Expand“ öffnet eine Vollbildansicht über allem, auch über dem Assistant.
  - Die Rahmenhöhe richtet sich nach dem Diagramm, kleine Diagramme brauchen keinen inneren Scrollbalken.
  - Das ausgewählte Element wird in den sichtbaren Bereich geholt. Der Hintergrund ist fest weiß.

### 7. Code-Generierung zeigt widersprüchliche Zustände

- **Ursache:** Ohne Manifest prüfte `CodeView` nur, ob das Design freigegeben ist. Den laufenden Job (`busy`, `meta.job`) ignorierte die Ansicht. Das Backend schreibt „active“ sowohl für „bereit“ als auch für „arbeitet“, und das Manifest entsteht erst am Ende.
- **Umsetzung:**
  - `generationState` kennt die Zustände `ready`, `running`, `done`, `failed`, `interrupted` und `blocked`. Grundlage sind der Job und die Phase.
  - `useProject` lädt das Projekt bei beiden Busy-Flanken neu und sammelt Aktivitäts-Events pro Job (auch nach einem Neuladen aus dem Event-Log).
  - Während der Generierung zeigt die Hauptansicht „Generating your application“, den aktuellen Schritt, die erledigten Module und den nächsten Schritt, ohne Prozentangaben.
  - Bei einer Neugenerierung erscheint ein Banner. Fehler und Unterbrechung werden ausdrücklich benannt.

### 8. Change Studio versteht die Absicht nicht

**Ursachen:**

- **CH-1:**
  - Der Text kam aus dem Chat. Der Coordinator kennt nur Analyst und Architect, deshalb wurde daraus `kind=design`.
  - Der Architect änderte nur die Beschreibung von `WebFrontend` (Design v6).
  - `_propose_code` betrachtet nur `.py`-Module betroffener Klassen, also wurde keine Datei geändert.
  - Ohne Tests endete der Plan als „completed“. `login.html` enthält kein „hello“, das zeigt die Datei-Evidenz.
- **CH-2:** Der Plan wurde im Studio erstellt. Der Frontend-Regex (`intent.ts`) stufte das Wort „test“ als Test-Verbesserung ein. Es folgte der Fehler „no generated tests“ mit zwei Retry-Buttons, die nichts lösen konnten.

**Umsetzung:**

- `tools/change_intent.py` (ohne KI):
  - trennt Instruktion und zu schreibenden Text (Zitate, „saying“, „that states“ …);
  - erkennt die Absicht: requirement, design, edit, bug, tests, code, jeweils mit Konfidenz;
  - löst genannte Dateien gegen die echten Dateien auf (vorhanden, mehrdeutig oder fehlend mit ähnlichen Kandidaten);
  - erzeugt einfache Kommentar-Änderungen deterministisch (Jinja-Kommentar `{# #}` in Templates, Position wie verlangt, tolerant gegenüber Tippfehlern wie „secind line“).
- Neue Art **`edit`**, im UI als „Edit code“:
  - Datei finden; die Änderung deterministisch erzeugen oder mit einem Developer-Aufruf, der auf die Datei begrenzt ist.
  - Diff gegen den echten Inhalt; Freigabe; Schreiben über den geschützten Writer mit sha-Prüfung (`conflict`, wenn sich die Datei inzwischen geändert hat).
  - Nach dem Schreiben wird die Datei erneut gelesen (`files_checked`). Danach laufen die vorhandenen Tests.
  - Ein Edit gibt Code, der noch nicht freigegeben war, nie frei.
- Neuer Status **`blocked`** mit `blocker`: fehlende Datei, unklare Datei, kein Code, keine Tests, kein Design … Die UI zeigt nur passende Aktionen: Datei wählen, Phase öffnen, andere Art wählen, Verwerfen. Retry erscheint nur bei echten Fehlern.
- Ältere Pläne behalten ihren Datensatz. `blocker_of` leitet den Blocker aus bekannten Vorbedingungsmeldungen ab. **Retarget** analysiert denselben Wunsch mit einer anderen Art neu, die Historie bleibt erhalten.
- **Abschluss:**
  - „Verified“ nur bei bestandenen Tests.
  - „Applied · not tested“, wenn keine Tests liefen.
  - „Applied · no new failures“, wenn alle Fehlschläge schon vor der Änderung bestanden. Dafür ist die Verifikation jetzt baseline-basiert (`preexisting_failures`).
  - Der Satz nennt, was geschrieben wurde (CH-1: „Applied: design v6. No code file was changed. Behavioural tests were not run“).
- **Formular:** Der Vorschlag kommt vom Backend (`GET /changes/suggest`, ohne KI). Eine fehlende Datei wird vor dem Absenden erklärt, mit ähnlichen Dateien als Auswahl. Bei unsicherer Erkennung wird nachgefragt.
- **Chat:** Ist das Design freigegeben, werden Edit, Bug, Test und Abgleich am Text des Entwicklers erkannt und nicht mehr pauschal als Design-Änderung behandelt.
- **Timeline:** Identische Wiederholungen werden zusammengefasst (5×). Change-Statusmeldungen erscheinen nicht mehr im Chat.

## Prüfung

- `backend/tests/test_change_intent.py`: Szenarien G–L, CH-1/CH-2 wörtlich, Baseline-Fehler, Chat-Routing.
- `backend/tests/test_design_quality.py`: unveränderter Architect-Fix, vollständige Titel.
- Frontend: `changeflow`, `groups`, `presentation`, `diagramZoom`, `architecture` mit `node --test`.
- `frontend/scripts/ux-workflow-check.mjs`:
  - Browser-Check gegen einen Mock-Server mit Kopien des Library-Projekts, 69 Checks;
  - mit axe in hellem und dunklem Theme;
  - Screenshots unter `docs/ux/workflow-refinement/`.
