# Wingman UX-Redesign – Validierungsbericht

Stand 2026-11-21, Branch `feat/ux-redesign` (nicht committet). Alle Läufe gegen einen lokalen Server mit
`WINGMAN_LLM=mock` und einem Wegwerf-Workspace. **0 echte KI-Anfragen, 0 USD.** Jedes Prüfskript bricht ab, wenn der
Server nicht im Mock-Modus läuft. Browser: Microsoft Edge (Chromium) headless über `puppeteer-core`.

## 1. Ergebnisse auf einen Blick

| Prüfung | Ergebnis |
|---|---|
| Frontend-Unit-Tests (`npm test`, inkl. neu `presentation`, `intent`, Graph-Ordnung) | 62/62 bestanden |
| TypeScript (`tsc --noEmit`) und Produktions-Build (`vite build`) | sauber |
| Browser-Journey Wingman 2.0 (`scripts/wingman2-smoke.mjs`) | 44/44 bestanden |
| Browser-Journey Requirements (`scripts/browser-smoke.mjs`) | 43/43 bestanden |
| axe-core, WCAG 2.0/2.1/2.2 A + AA, 13 Ansichten × hell/dunkel (`scripts/ux-a11y.mjs`) | 26/26 ohne Verstoß (erster Lauf: 22 von 26 mit ernsten Verstößen) |
| Tastatur: Skip-Link, Fokus nach Navigation, Drawer-Fokusfalle, Escape + Fokusrückgabe | 6/6 |
| Assistent per Tastatur (öffnen, schließen, Fokus zurück, Overlay < 1280 px mit Fokusfalle) | bestanden |
| Primärknöpfe je Ansicht (1440 und 900 px) | höchstens 1 je Ansicht (nach Korrektur der Maintenance-Ansicht) |
| Horizontales Scrollen der Seite bei 900 px, alle 13 Ansichten | 0 px |
| Backend (`pytest`, gesamte Suite) | 218 bestanden, 8 übersprungen (Docker-/Netz-abhängig), 0 fehlgeschlagen |

## 2. Akzeptanzkriterien aus der Strategie

| # | Kriterium | Status | Beleg |
|---|---|---|---|
| 1 | Overview ist Standard, jede Phase mit einem Klick erreichbar | erfüllt | `useHashRoute` (Standard `overview`), Navigation „Build“ |
| 2 | Höchstens ein Primärknopf je Bildschirm | erfüllt | automatische Zählung über alle 13 Ansichten, siehe 1. Ausnahme: Eine Ansicht, in der ein Maintenance-Vorschlag **und** Drift gleichzeitig offen sind, kann zwei zeigen; dieser Zustand kam im Lauf nicht vor |
| 3 | „Working“ nur bei laufendem Job; nie „Ready“ zusammen mit „In progress“ | erfüllt | `presentation.test.ts` |
| 4 | Assistent standardmäßig zu, per Tastatur bedienbar, Fokus kehrt zurück, keine Vorschläge für erledigte Schritte | erfüllt | Tastaturprüfung; 0 Vorschläge mit „approve/generate“ |
| 5 | Code-Blocker in genau einer Zusammenfassung + Explorer; Freigabe mit Blockern nur per Override | erfüllt | Screenshot `after/1440-light-code.png`, Freigabedialog verlangt Begründung |
| 6 | Change Studio startet mit Freitext, keine KI beim Öffnen; Kategorien erreichbar | erfüllt | Smoke: „request classified as a requirement change“, „recognised as a bug report“ |
| 7 | Blueprint startet mit Requirement-Pfad; voller Graph erreichbar; Knoten per Tastatur wählbar | erfüllt / teilweise | Pfad und Graph durch Smoke geprüft; Tastaturauswahl über `onSelectionChange` implementiert, aber **nicht automatisch geprüft** |
| 8 | Mock-Artefakte als simuliert gekennzeichnet | erfüllt | Kopfzeile „Simulated AI (mock)“, Overview-Hinweis, Code-Banner, Issue-Drawer, Evidence-Badge |
| 9 | axe: 0 kritische/ernste Verstöße, hell und dunkel | erfüllt | 26/26 |
| 10 | Kein horizontales Scrollen bei 900 px; 1440/1280/900 geprüft | erfüllt | Messung und Screenshots |
| 11 | Funktionen erreichbar, Backend grün, keine echten LLM-Aufrufe | erfüllt | Smoke-Suiten, pytest, Mock-Sperre |

## 3. Gefundene und behobene Fehler während der Validierung
1. **Kontrast** (axe, ernst): Die Warnfarbe `#b45309` lag auf getönten Flächen bei 4.26–4.45:1, jetzt `#92400e`. Der
   Dunkelmodus-Akzent `#7b70f2` ergab mit weißer Schrift 3.85:1, jetzt `#8f86ff` mit dunkler Schrift (≈ 6.5:1).
   Zeilennummern im Code: 2.38:1 → Token `slate-500`.
2. **Ungültige Definitionsliste** in Verification (`dl > div > div > dt`) → gültige Struktur.
3. **Nicht fokussierbarer Scrollbereich** (Evidence) → Inhaltscontainer fokussierbar.
4. **Skip-Link verließ die Projektansicht**: `href="#…"` kollidierte mit dem Hash-Routing. Jetzt setzt der Link den Fokus
   per Skript.
5. **Fokus nach Navigation** erreichte Ansichten mit verzögert geladener Überschrift nicht. Jetzt wird bis zu etwa einer
   Sekunde wiederholt; beim ersten Laden gibt es bewusst keinen Fokuswechsel, damit der Skip-Link der erste Halt bleibt.
6. **Overview empfahl „Review code“ trotz Blocker**: Die Blockerzahl wurde erst geladen, als Code schon existierte
   (`useRemote` reagierte nicht auf diesen Zustand). Jetzt kennt `useRemote` einen zusätzlichen Schlüssel.
7. **Absichtserkennung**: „…is accepted, but it must be rejected“ wurde nicht als Bug erkannt (Smoke schlug fehl).
   Die Regel ist erweitert und durch einen Test abgedeckt.
8. **Zwei Primärknöpfe** in Maintenance → „Request a change“ wird sekundär, solange Drift zu lösen ist.

## 4. Vorher/Nachher
`docs/ux/before/` (11 Bilder, alter Stand) und `docs/ux/after/` (15 Bilder: 1440 hell/dunkel, 900, Assistent offen).
Die wichtigsten Paare:

| Ansicht | vorher | nachher |
|---|---|---|
| Einstieg | `before/requirements.png` (Phase 1 als Start, Chat offen) | `after/1440-light-overview.png` |
| Code | `before/code.png` (Banner + Liste, „Approve code“ primär, `__init__.py`) | `after/1440-light-code.png` |
| Änderungen | `before/change-studio-new.png` (5 Kategorien zuerst) | `after/1440-light-changes.png` |
| Blueprint | `before/blueprint.png` (voller Graph) | `after/1440-light-blueprint.png`, `after/1440-dark-blueprint.png` |
| Verification | `before/verify.png` (alles untereinander) | `after/1440-light-verify.png` |
| Schmales Fenster | — | `after/900-light-overview.png`, `after/900-light-code.png` |

## 5. Backend
`pytest` über die gesamte Suite: **218 bestanden, 8 übersprungen, 0 fehlgeschlagen** (299 s). Die einzige Backend-Änderung dieser Phase
betrifft `lifecycle.py` (Dateielemente aus dem AST, ein Drift-Scan als einzige Quelle). `test_lifecycle` und
`test_changes` waren direkt danach grün (37 bestanden).

## 6. Grenzen der Validierung (ehrlich)
- Kein Test mit einem echten Screenreader (NVDA/JAWS/VoiceOver). Geprüft wurden nur axe-Regeln und Tastaturabläufe.
- axe findet erfahrungsgemäß nur einen Teil der WCAG-Probleme. Verständlichkeit, Reihenfolge der Ansagen und
  Zielgrößen im dichten Graphen sind nicht vollständig maschinell prüfbar.
- Alle Bildschirme zeigen Mock-Artefakte, die Inhalte stammen also vom TaskFlow-Fixture. Das reale Showcase wurde zum
  Navigieren nicht verändert und nicht neu erzeugt.
- Keine Nutzerstudie. Die Bewertung von Verständlichkeit beruht auf Heuristiken (NN/g, Carbon, WCAG), nicht auf
  Messungen mit Menschen.
- Die Tastaturauswahl im vollen Graphen ist implementiert, aber nicht automatisch geprüft.
- `puppeteer-core` und `axe-core` sind nur mit `--no-save` installiert. Wer die Prüfskripte nutzen will, muss sie lokal
  nachinstallieren (siehe Skriptköpfe).

## 7. Reproduzieren
```bash
# Backend (Mock, Wegwerf-Workspace)
cd backend && WINGMAN_LLM=mock WINGMAN_WORKSPACE=<scratch> .venv/Scripts/python.exe -m uvicorn wingman.main:app --port 8023
# Frontend
cd frontend && npm run build && npm test && npm i --no-save puppeteer-core axe-core
BASE=http://127.0.0.1:8023/ WORKSPACE=<scratch> SHOTS=<dir> node scripts/ux-shots.mjs
BASE=http://127.0.0.1:8023/ PROJECT=<id aus ux-shots> node scripts/ux-a11y.mjs
BASE=http://127.0.0.1:8023/ WORKSPACE=<scratch> node scripts/wingman2-smoke.mjs
BASE=http://127.0.0.1:8023/ node scripts/browser-smoke.mjs
```
