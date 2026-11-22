# Wingman UX-Redesign – Fortschritt

Stand 2026-11-21, Branch `feat/ux-redesign`, **nicht committet, nicht gepusht**. Strategie: `docs/UX_REDESIGN_STRATEGY.md`.
Validierung: `docs/UX_VALIDATION_REPORT.md`. Vorher/Nachher-Bilder: `docs/ux/before/`, `docs/ux/after/`.

Keine einzige echte KI-Anfrage in dieser Phase: alle Browserläufe gegen einen Server mit `WINGMAN_LLM=mock` und einen
Wegwerf-Workspace im Scratchpad; die Skripte brechen ab, wenn der Server nicht im Mock-Modus läuft. Das echte Showcase
(`showcases/runs/01-task-manager-real`) wurde in dieser Phase nicht verändert.

## Stufen

| Stufe | Inhalt | Status |
|---|---|---|
| 1 | Recherche (4 Subagenten), Vorher-Screenshots, Strategie | erledigt |
| 2 | Design-Tokens, Statusvokabular, Präsentationsschicht | erledigt |
| 3 | Shell: Overview, gruppierte Navigation, Assistent auf Abruf | erledigt |
| 4 | Kritische Abläufe: Code-Review, Änderungen, Living Blueprint, Verification | erledigt |
| 5 | Einheitlichkeit der übrigen Ansichten | erledigt (Breiten, Kopfzeilen, Tokens) |
| 6 | Browser-Validierung, Barrierefreiheit, Doku | erledigt |

## Was sich geändert hat

### Fundament
- **`src/lib/presentation.ts`** (neu, 8 Tests): ein Anzeigestatus pro Phase aus neun Werten (Not started, Ready, Working,
  Needs your input, Needs your review, Approved, Out of date, Failed, Blocked). „Working“ erscheint nur, wenn wirklich ein
  Job dieser Phase läuft. Problem B („Ready to generate code“ + „In progress“) ist damit behoben.
  `nextAction()` liefert genau einen nächsten Schritt mit fester Rangfolge: läuft → Fehler → offene Änderungen → Blocker im
  Code → Eingabe/Review/veraltet/bereit je Phase → fertig. `assistantSuggestions()` schlägt nie „approve“ oder „generate“ vor.
  `contextMessages()` filtert den Chat auf die aktuelle Ansicht, und `provenance()` erkennt Mock-, echte und gemischte Artefakte.
- **Tokens** in `index.css`: semantische Töne (success/warning/danger/info/neutral) für Hell und Dunkel, `--rail-w`,
  `--shadow-overlay`, Fokusring nur bei Tastatur und reduzierte Bewegung, auch für Spinner und Scrollen.
- **`StatusBadge` / `StatusMark`**: Icon + Text, Farbe nie allein.
- **`useFocusTrap`, `Drawer`, `Modal`**: echte Fokusfallen, Escape, Fokus zurück zum Auslöser.

### Shell (`Workspace.tsx`, `PhaseRail.tsx`, `OverviewView.tsx`)
- Neue Startseite **Overview**: Idee, Herkunftshinweis (Mock/echt/gemischt), *eine* Karte „Your next step“,
  Fortschritt der 7 Phasen, „Needs attention“, Verifikations-Schlagzeile, Artefaktkarten.
- Navigation in vier Gruppen: Overview / Build (P1–P7 mit Statusmarke) / Explore (Changes, Living Blueprint,
  Verification) / Insights (Evidence, Activity & budget). Interne Bewertungscodes („C2 · C5“) erscheinen nirgends mehr.
- Assistent standardmäßig **zu**; ab 1280 px angedockt, darunter als Overlay mit Fokusfalle. Unter 900 px wird die
  Navigation zu einem Menü, zwischen 900 und 1099 px zu einer Icon-Leiste.
- Skip-Link (funktioniert mit dem Hash-Routing), Fokus auf die Überschrift nach jedem Ansichtswechsel, aber nicht beim
  ersten Laden.
- Kopfzeile: „Simulated AI (mock)“ in Warnfarbe statt eines neutralen Modellnamens.

### Assistent (`ChatPanel.tsx`)
- Kontextchip (welche Ansicht), eine ehrliche Statuszeile („No agent is working.“ / „Waiting for you: …“), Umschalter
  „This view / Full history“, Vorschläge passend zur Ansicht, `role="log"` mit `aria-live`, Hinweis auf den Mock-Modus.

### Code-Review (`CodeView.tsx`) – Probleme D, E, H, I
- Eine einzige Zusammenfassungszeile („1 blocking, 1 warning: …“) statt Banner + Liste. Details in einem **Issue-Drawer**,
  gruppiert nach Blocking / Warnings / Notes, je Eintrag „Open file“ und „Show in the design trace“, dazu
  „Resolve as a tracked change“.
- Mit Blockern ist **„Review n issues“** der Primärknopf und „Approve with override…“ sekundär. Der Freigabedialog führt
  Blocker nicht mehr unter „verified“.
- Geöffnet wird die Quelldatei mit den meisten Designelementen, nicht `__init__.py`. Dateien sind in „Source“ und
  „Tests, configuration and deployment“ gruppiert, mit Problemzähler je Datei.
- Ein Mock-Banner erscheint, wenn der Code vom Mock-Provider stammt. Die Herkunft wird ausgeschrieben („written by the
  Developer agent · generation 1“).
- Backend: Dateielemente kommen jetzt aus dem AST (`_implemented_elements`) statt aus einem Fallback, der dem Mock-Code
  die Designklassen zuschrieb. `_scan_drift` ersetzt die eingefrorenen Abweichungen durch den aktuellen Scan: eine
  Quelle statt zwei.

### Änderungen (`ChangeStudioView.tsx`, `intent.ts`, `changeflow.ts`) – Problem F
- Zuerst ein Freitextfeld („What would you like to change?“) mit vier Beispielen. Eine deterministische Absichtserkennung
  (`guessIntent`, 2 Tests, keine KI) zeigt „Wingman will handle this as …“ samt Begründung. Die fünf Kategorien liegen
  hinter „Choose another type“. Vorbelegungen über `sessionStorage` (z. B. „Report a bug“) funktionieren weiter.
- Fünf verständliche Stufen: Understand → Impact → Review → Apply → Verify.
- Die Wirkung steht als **ein Satz** vorne („This change affects 2 requirements, 1 class …“), die Artefaktgruppen
  liegen aufklappbar dahinter. Überschrift „Changes“ ohne Phasen-Eyebrow.

### Living Blueprint (`BlueprintView.tsx`, `graph.ts`) – Problem G
- Standardansicht **Requirement path**: Liste der Anforderungen, die erste mit Problemen ist vorausgewählt. Rechts stehen
  vier Antworten (What implements it? / Where is its code? / How is it tested? / Is everything consistent?) und der Pfad
  Use cases → Design → Code → Tests, nur aus gespeicherten Links.
- Der volle Graph bleibt als zweiter Modus erhalten. Neu sind Barycenter-Ordnung (`orderedLayout`, mit Test „nie mehr
  Kreuzungen“) ohne neue Abhängigkeit, zurückgenommene Kanten, Tastaturauswahl über `onSelectionChange` und
  theme-sichere Statusfarben (die alten festen -700-Töne waren im Dunkelmodus unlesbar). Matrix und Versionsvergleich
  sind unverändert vorhanden. Links „Show impact“ öffnen weiterhin direkt den Graphen.

### Verification (`VerificationView.tsx`)
- Schlagzeile und sechs Eigenschaften zuerst, Details in Tabs: Summary / Requirements / Test strength /
  Architecture & deployment. Die Definitionsliste ist jetzt gültiges HTML.

### Einheitlichkeit
- Inhaltsbreiten vereinheitlicht (`max-w-[1280px]` für Arbeitsansichten, schmaler für Lese-Ansichten), `px-6 py-6`,
  keine Bewertungscodes in Kopfzeilen, Warnfarbe im Hellmodus auf `#92400e` (Kontrast ≥ 4.5:1), Akzent im
  Dunkelmodus auf `#8f86ff` mit dunkler Schrift auf Akzentknöpfen.

## Bewusst nicht gemacht
- Keine neuen Laufzeit-Abhängigkeiten. `puppeteer-core` und `axe-core` werden nur mit `--no-save` für die Prüfskripte
  installiert und stehen nicht in `package.json`.
- Das `frontend-design`-Skill ist nicht installiert. Es wurde weder installiert noch aufgerufen.
- Kein Umbau der Backend-Statuswerte: die Übersetzung passiert deterministisch in der Präsentationsschicht.
- Keine Commits, kein Push.

## Neue/geänderte Prüfwerkzeuge
- `frontend/scripts/ux-shots.mjs`: Screenshots aller Ansichten (1440 hell/dunkel, 1280, 900, Assistent offen).
- `frontend/scripts/ux-a11y.mjs`: axe-core (WCAG 2.0/2.1/2.2 A+AA) für 13 Ansichten × 2 Themes plus 6 Tastaturprüfungen.
- `frontend/scripts/wingman2-smoke.mjs`, `browser-smoke.mjs`: an die neue Navigation und Wortwahl angepasst und um
  Prüfungen für die Absichtserkennung, den Wirkungssatz, den Pfadmodus und die Tabs erweitert.
