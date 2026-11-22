# Wingman UX-Redesign – Strategie

Stand 2026-11-21. Grundlage: vier lesende Recherche-Subagenten (UX-Forschung, Audit des bestehenden Frontends,
Design-System/Architektur, Barrierefreiheit) und die beobachteten Probleme A–I. Das offizielle `frontend-design`-Skill ist
in dieser Umgebung **nicht installiert**; es wurde nicht installiert und nicht aufgerufen. Seine Prinzipien (klare ästhetische
Richtung, eigene Identität, Zurückhaltung) wurden von Hand angewendet.

## 1. Probleme (verifiziert im Code)

| # | Problem | Ursache im Code |
|---|---|---|
| A | Alles gleichzeitig sichtbar | 7 Phasen + 5 Querschnittseinträge gleichrangig (`PhaseRail.tsx`), Chat 380 px fest und ab 1280 px automatisch offen (`Workspace.tsx`), bis zu zwei Banner übereinander |
| B | „Ready to generate code“ + Badge „In progress“ | Backend schreibt `active` für „Agent arbeitet“ **und** „bereit/wartet“; UI mappt `active` → „In progress“; nur `attentionFor` unterscheidet per Regex auf den Notiztext |
| C | Veralteter Chat | Vorschlags-Chips hart codiert (`ChatPanel.tsx:39-45`), ignorieren Ansicht und Freigabestatus („Approve the design“ nach Freigabe); Kopf sagt immer „Waiting for you“; Gruppierung verschluckt Aktionsknöpfe; „developer“ (Mensch) vs. „engineer“ (KI-Developer) wirkt wie Doppelung |
| D | Abweichungen an 7+ Orten | Rail-Notiz, NextStep, Banner, Liste, Dialog, Chat, Drift-Zahlen; zwei Quellen (eingefrorene `manifest.deviations` vs. aktueller Drift-Scan) widersprechen sich |
| E | „Approve code“ primär trotz Blockern | Primärknopf unabhängig von Blockern; Dialog listet Blocker unter „Verified“ |
| F | Change Studio fragt zuerst nach Kategorie | 5-Karten-Auswahl vor dem Textfeld |
| G | Blueprint-Graph unlesbar | alle Knoten/Kanten, keine Kreuzungsreduktion, `fitView` verkleinert alles |
| H | Uneinheitliche Dichte | 5 verschiedene Containerbreiten, interne Bewertungs-Codes („C2 · C5“) in Überschriften, Code-Ansicht öffnet `__init__.py` |
| I | Mock-Code wirkt echt | Mock liefert TaskFlow für jede Idee; Fallback schreibt ihm die Designklassen zu; Header zeigt Servermodus statt Herkunft der Artefakte |

## 2. Forschungsgrundlage (Auszug, Quellen im Subagenten-Bericht)
- Progressive Disclosure, höchstens zwei Ebenen, „Zusammenfassung zuerst, Belege auf Abruf“ (NN/g).
- Ein kleines Statusvokabular, Farbe nie allein, Lebenszyklus-Status getrennt vom Prüfergebnis (Carbon, GitHub Checks).
- Bestätigungen nur bei echten Folgen, Knöpfe benennen das Ergebnis (NN/g Confirmation Dialogs).
- Assistent: ein Einstieg, sagt was er sieht, Vorschläge passend zur Seite, nicht dauerhaft offen (NN/g AI chatbots, HAX).
- Große Graphen: „Search, show context, expand on demand“ (van Ham & Perer; Nx Project Graph).
- WCAG 2.2 AA: 2.4.11 Fokus nicht verdeckt, 2.5.8 Zielgröße, 4.1.3 Statusmeldungen, 1.4.1 Farbe, Kontrast.

## 3. Entscheidung: eine Richtung
**„Ruhige Präzision“**: neutrale Flächen, ein Violett-Akzent, Inter + JetBrains Mono, wenige klare Zustände.
Eine Frage pro Seite: *Was braucht mich jetzt?*

### Informationsarchitektur
```
Projekt
  Overview            ← neuer Einstieg (Standardansicht)
Build                 ← die sieben Pflichtphasen, kompakt mit Status (Icon + Text für Screenreader)
  P1 Requirements · P2 Design · P3 Refinement · P4 Code · P5 Tests · P6 Deployment · P7 Maintenance
Explore
  Changes · Living Blueprint · Verification
Insights
  Evidence · Activity & budget
```
Assistent: geschlossen per Standard, ein Knopf in der Kopfzeile; angedockt ab 1280 px, darunter Overlay mit Fokusfalle.

### Präsentationsschicht (deterministisch, `src/lib/presentation.ts`)
Einzige Stelle, die aus `ProjectMeta` + `busy` + laufendem Job + geladenen Daten ableitet:
- **Anzeigestatus je Phase** (ein Vokabular): Not started · Ready to start · Working · Needs your input ·
  Needs your review · Approved · Out of date · Failed · Blocked. „Working“ nur, wenn ein Job dieser Phase läuft.
- **Nächste Aktion** (eine), Priorität: läuft → Fehler/blockiert → wartende Änderungen → Eingabe nötig → Review →
  veraltet → bereit → fertig.
- **Assistenten-Vorschläge** je Ansicht und Zustand; nie eine Freigabe für bereits Freigegebenes, nie „Generate“ für Erledigtes.
- **Herkunft der Artefakte** (Mock/echt) aus den gespeicherten LLM-Events.

## 4. Bildschirm für Bildschirm
| Ansicht | Neu |
|---|---|
| Overview | Projektbeschreibung, Phasen-Zeitleiste, **eine** Next-Action-Karte, „Braucht Aufmerksamkeit“, Verifikationszeile, Artefakt-Kacheln, Links zu Blueprint/Changes |
| Code | Kopf mit Status + Zusammenfassung; **eine** Problemzeile („4 blockierende Abweichungen“ → „Review issues“), Problem-Explorer als Drawer (gruppiert, mit Sprung zur Datei); Primäraktion „Review issues“ bei Blockern, Freigabe dann nur sekundär „Approve with override…“; Mock-Hinweis |
| Change Studio | „Was möchtest du ändern?“ – ein Textfeld, Beispiele, deterministische Einordnung als änderbarer Chip, Kategorien unter „Erweitert“; Ablauf *Understand → Impact → Review → Apply → Verify*; Impact zuerst als Satz |
| Living Blueprint | Standard: **Requirement-Pfad** (Liste links, ein Pfad Requirement → Use case → Klasse → Code → Tests, vier Antworten oben); voller Graph als Zweitmodus mit Kreuzungsreduktion und gedämpften Kanten; Matrix bleibt |
| Verification | Kopfsatz + sechs Eigenschaften, Details in Tabs (Requirements · Test strength · Architecture) |
| Requirements/Design/Tests/Deploy/Maintenance | einheitlicher Seitenkopf ohne interne Codes, eine Primäraktion, gleiche Breite |
| Assistent | sagt, welchen Kontext er sieht; Vorschläge passend zur Ansicht; „Diese Phase“ / „Gesamter Verlauf“; Hinweis, dass Senden eine KI-Anfrage auslöst |

## 5. Design-System
Semantische Tokens (`--color-fg`, `fg-muted`, `success/warning/danger/info` mit Light/Dark) neben der bestehenden
Slate-Umkehr (schrittweise Migration, kein Big Bang); Kontrast der kleinen Grautexte angehoben; Fokusring 2 px Akzent;
`prefers-reduced-motion` auch für JS-Scrollen und Pulsieren. Komponenten: `PageHeader`, `NextActionCard`, `StatusBadge`
(einziges Vokabular), `IssueSummary` + `IssueDrawer`, `Drawer`, `Disclosure`, `EmptyState`.

## 6. Umsetzungsplan
1. Präsentationsschicht + Tests. 2. Shell (Navigation, Overview, Assistent). 3. Code, Change Studio, Blueprint.
4. Übrige Ansichten. 5. Tokens/A11y. 6. Browser-Validierung (puppeteer-core + axe-core, beide ohne Projekt-Abhängigkeit),
Screenshots vorher/nachher. 7. Stabilisierung.

## 7. Akzeptanzkriterien (prüfbar)
1. Overview ist Standard; jede der 7 Phasen ist mit einem Klick erreichbar.
2. Kein Bildschirm zeigt mehr als **einen** Primärknopf.
3. Eine Phase zeigt „Working“ nur, wenn ihr Job läuft; „Ready to start“ nie zusammen mit „In progress“.
4. Assistent ist standardmäßig zu; öffnen/schließen per Tastatur, Fokus kehrt zurück; Vorschläge nie für erledigte Schritte.
5. Code: Blocker erscheinen in genau einer Zusammenfassung + Explorer; Freigabe mit Blockern nur über Override mit Begründung.
6. Change Studio startet mit Freitext, keine KI-Anfrage beim Öffnen; Kategorien weiter erreichbar.
7. Blueprint startet mit einem Requirement-Pfad; voller Graph erreichbar; Knoten per Tastatur auswählbar.
8. Mock-Artefakte sind sichtbar als simuliert gekennzeichnet.
9. axe (wcag2a/aa, 21aa, 22aa): 0 kritische/ernste Verstöße auf den Hauptansichten, hell und dunkel.
10. Keine horizontale Scrollleiste bei 900 px; Ansichten bei 1440/1280/900 geprüft.
11. Alle bisherigen Funktionen erreichbar; Backend-Tests unverändert grün; keine echten LLM-Aufrufe in Tests.
