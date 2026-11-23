# Design-QA: Validierung, Selbstreparatur und gruppiertes Review

Stand 2026-11-23. Nicht committet, nicht gepusht. Keine echte DeepSeek-Anfrage während der Arbeit: alle Läufe gegen den
Mock-Provider, aufgezeichnete Artefakte und Kopien des echten Projekts.

## A. Ursache

Die 11 Fehler, 6 Warnungen und 5 Hinweise von `LibraryManager` gehen auf **einen** Fehler zurück, nicht auf elf.

| Version | Herkunft | `actors` | Regelfehler |
|---|---|---|---|
| Design v1 | `architect.design` (DeepSeek) | `[Librarian]` | 0 |
| Design v2 | `architect.revise` im Auto-Fix (DeepSeek) | `[]` | 11 |

- Die KI-Review von v1 fand 3 inhaltliche Fehler (Neuberechnung der Exemplare, Fehlerbehandlung, Menügröße). Die
  automatische Korrektur schickte sie an den Architect.
- Dessen Antwort (`architect.revise`, im LLM-Cache des Projekts nachweisbar) enthielt wörtlich `"actors": []`.
- Alle 11 Use Cases und 6 Sequenzdiagramme nennen weiterhin „Librarian“. Daraus wurden 11 Fehler
  („UC-n names the actor 'Librarian' …“) und 6 Warnungen („SEQ-n has the participant 'Librarian' …“).
- Sonst wurde nichts entfernt: Der Vergleich v1 → v2 zeigt nur `actors` als gelöscht. Die drei echten Korrekturen
  (7 neue Fehlerklassen, SEQ-6, DD-6/DD-7) sind korrekt in v2.

Der Validator lag nicht falsch. Die Regel hat ein echtes Problem gemeldet. Mitverursacher:

- **Prompt-Widerspruch:** `architect_design.md` sagte „Actors are … never classes or job titles“. „Librarian“ ist ein
  Jobtitel und gleichzeitig die einzige Nutzerrolle der Anforderungen.
- **Kein Vollständigkeitsgebot:** `architect_revise.md` verlangte keine vollständige Rückgabe unveränderter Listen. Eine
  leere Liste löscht aber deren Inhalt.

Die 5 Hinweise („UC-n realizes a must requirement but has no sequence diagram“) sind ein bekannter Zielkonflikt und
kein Fehler. Der Prompt erlaubt höchstens 5 Sequenzdiagramme, das Projekt hat 11 Use Cases mit Must-Anforderungen.

Die 5 KI-Warnungen (L-4 bis L-8) sind echte inhaltliche Hinweise, zum Beispiel PEP-604-Typen gegen die Anforderung
Python 3.9. Sie haben eigene Ursachen und bleiben einzeln sichtbar.

## B. Warum die Architect→Reviewer-Schleife scheiterte

1. **Nur eine Runde:** Nach der Korrektur lief nur noch die Regelprüfung. Sie fand die neuen Fehler, aber es gab
   keine zweite Runde und keinen Vergleich mit v1.
2. **Kein Regressionsschutz:** `unrequested_changes` existierte, wurde in der Auto-Fix-Schleife aber nicht
   aufgerufen. Dass `actor:Librarian` verschwand, blieb unbemerkt.
3. **Rückmeldung pro Befund statt pro Ursache:** Bei elf gleichen Fehlern hätte der Architect elf Zeilen erhalten.
4. **Stille bei KI-Fehlern:** KI-Befunde mit Schweregrad „error“ wurden nach der Korrektur kommentarlos entfernt. Ihre
   Behebung wurde nie geprüft.

## C. Strukturelle Validierung

- **Ursachenschlüssel:** Jeder Regelbefund trägt jetzt `rule` und `subject`, z. B. `undefined-actor` / `Librarian`.
  Alle 25 Regeln sind markiert, die Felder sind optional und abwärtskompatibel. Ältere Berichte wie der echte
  LibraryManager-Bericht werden über die Meldungstexte zugeordnet. Ein Test stellt sicher, dass beide Wege dieselben
  Gruppen ergeben.
- **`group_findings`** fasst zusammen:
  - Referenzfehler nach Subjekt (dieselbe kaputte Bezeichnung);
  - Lücken nach Regel (z. B. „5 use cases without a sequence diagram“);
  - Teilnehmer-Warnungen in Sequenzdiagrammen, die einen undefinierten Akteur nennen, unter dessen Gruppe;
  - KI-Befunde bleiben je ein eigener Punkt.
- Die Regeln selbst wurden nicht abgeschwächt. Geprüft wird weiterhin:
  - Akteure, Use Cases, Klassen, Methoden in Sequenzen, Beziehungen, Komponenten, Konnektoren, Deployment;
  - Anforderungsabdeckung, Duplikate, Namenskonventionen.
- Die Review-Ansicht prüft das aktuelle Modell bei jedem Laden neu, ohne KI. Zahlen und Gruppen sind deshalb auch nach
  einer Reparatur sofort richtig.

## D. Deterministische Reparatur

Es gibt vier Arten von Reparatur, jede mit Begründung („evidence“), Änderungsvorschau und den Elementen, die sie
berührt.

**Automatisch (`safe`)**, nur bei einem frisch erzeugten, noch nicht freigegebenen Design und protokolliert:

| Reparatur | Bedingung | Beispiel |
|---|---|---|
| Schreibvariante vereinheitlichen | genau ein definierter Name passt bis auf Groß/Klein, Leerzeichen, `-`, `_` | `librarian` → `Librarian`, `TaskRepo` vs `taskrepo`, `addTask()` → `add_task()` |
| Akteur wiederherstellen | die Vorversion definierte ihn, Referenzen bestehen weiter, die Änderungsnotiz erwähnt ihn nicht | der LibraryManager-Fall |
| Identische Duplikate entfernen | alle Kopien inhaltlich gleich | doppelter Use Case |

**Nur als Vorschlag** (Klick plus Bestätigung nötig, wird nie automatisch angewendet):

- Akteur aus einer Nutzerrolle der Anforderungen anlegen (ohne Vorversion). Dass es ein Mensch ist, wird angenommen.
- Klasse oder Komponente aus der Vorversion wiederherstellen. Vielleicht war die Entfernung gewollt.
- Wiederherstellung eines Akteurs, wenn die Änderungsnotiz ihn erwähnt.

**Bewusst nicht repariert:**

- Akteur ohne Beleg, z. B. „Clock“: Wingman würde sonst Architektur erfinden.
- Mehrdeutige Schreibweisen (zwei passende Namen).
- Duplikate mit unterschiedlichem Inhalt.
- Alle KI-Befunde.

**Prüfung jeder Reparatur (`verify_repairs`):**

- Die Zielgruppen müssen verschwinden.
- Es dürfen keine neuen blockierenden Probleme entstehen.
- `design_diff` darf nur die angekündigten Elemente zeigen.

Schlägt eine Prüfung fehl, wird nichts übernommen. Jede Reparatur erzeugt eine neue Designversion, die alte bleibt in
der Historie. Freigabe-Tore bleiben unverändert: Eine Reparatur an einem freigegebenen Design setzt es auf „review“
zurück.

**Verbesserte Schleife (`_review`):**

1. Die Regelprüfung gruppiert die Befunde. Pro Ursache geht eine Zeile an den Architect, mit betroffenen Elementen und
   dem Gebot „alle übrigen Elemente unverändert zurückgeben“.
2. Nach der Revision repariert Wingman sicher, was die Vorversion belegt, dann folgt die erneute Regelprüfung.
3. Ungefragte Löschungen und neu eingeführte Fehler werden im Chat gemeldet.
4. Höchstens 2 KI-Revisionen. Sind die blockierenden Ursachen dieselben wie vor dem letzten Versuch, fragt Wingman
   nicht erneut.

**Prompts** (je 1–2 Zeilen):

- „Librarian“ und „Customer“ sind ausdrücklich gültige Akteure, die Nutzerrollen der Anforderungen werden verwendet.
- Jede referenzierte Bezeichnung muss exakt definiert sein.
- Revisionen geben alle Listen vollständig zurück; eine leere Liste löscht.

## E. Benutzeroberfläche

Ohne KI-Aufruf hat die Review-Ansicht jetzt folgenden Aufbau:

- **Kopfzeile des Reviewers:** „11 blocking findings from 1 root cause. Normal approval is blocked until they are
  resolved.“ und „27 findings grouped into 7 problems by cause.“
- **Je Ursache eine Karte:**
  - Titel („Undefined actor: Librarian“), Anzahl der Befunde und Herkunft (Regel oder KI);
  - eine verständliche Erklärung („11 use cases and 6 sequence diagrams refer to the role 'Librarian', but the role is
    missing …“);
  - aufklappbar: betroffene Elemente als Links und technische Details (die Originalmeldungen).
- **Aktionen, nur wenn sie wirklich funktionieren:**
  - „Apply safe repair“ (grün, „no AI call“) mit Vorschau, Beleg und dem Hinweis auf die neue Version;
  - „Review suggested fix“ für Vorschläge: erst Vorschau, dann eine Bestätigungs-Checkbox, dann „Apply this fix“;
  - „Ask the Architect to fix“: ein KI-Aufruf nur für diese Ursache, Ergebnis wird erneut geprüft. Ist das Budget
    erschöpft (Projektlimit oder Tagesbudget des Anbieters), ist der Knopf deaktiviert und nennt den Grund.
  - Mehrere sichere Reparaturen lassen sich gesammelt anwenden.
- **Fortschritt und Ergebnis:** Während der Arbeit steht dort, ob ein KI-Aufruf läuft. Danach zeigt „Last fix: …“,
  was angewendet wurde, was gelöst ist und was offen bleibt. Die Texte kommen vom Server und sind nicht erfunden.
- **Overview:** Der nächste Schritt lautet „The design has 11 blocking issues from 1 root cause“ und der Knopf
  „Resolve design issues“ führt direkt ins Review.
- **Bewusst weggelassen:** Eine Aktion „Defer issue“ gibt es nicht. Ohne Speicherung im Backend wäre sie nur
  kosmetisch.

## F. Freigabe

- **Mit Blockern:**
  - Hauptknopf „Resolve design issues“, dazu ein roter Hinweis „Approval is blocked: … The code would be generated
    from an inconsistent design.“
  - „Approve with override…“ ist nur noch ein unauffälliger Nebenknopf.
  - Der Dialog listet die Ursachen mit Anzahl statt elf gleicher Zeilen und nennt das Risiko (das Design wird zum
    Vertrag für den Code).
  - Er verlangt eine Begründung von mindestens 5 Zeichen. Der Knopf heißt „Override and approve“.
- **Backend unverändert streng:** Eine Freigabe ohne Begründung wird abgelehnt (Test), eine Freigabe mit Begründung
  wird als „override“ in `changes.jsonl` protokolliert (Test).
- **Ohne Blocker** ist „Approve design“ wieder der Hauptknopf.

## G. Testergebnisse

| Prüfung | Ergebnis |
|---|---|
| Backend pytest (gesamt) | 242 bestanden, 8 übersprungen (vorher 218 + 8), 0 fehlgeschlagen |
| davon neu: `tests/test_design_quality.py` | 24 bestanden |
| Frontend-Unit-Tests (`npm test`) | 65/65 bestanden (davon 4 neu bzw. erweitert) |
| TypeScript (`tsc --noEmit`) | sauber |
| Produktions-Build (`npm run build`) | erfolgreich |
| `scripts/design-review-check.mjs` (neu, Browser, Kopie von LibraryManager) | 17/17 bestanden, inkl. axe hell/dunkel ohne ernste Verstöße |
| `scripts/wingman2-smoke.mjs` | 44/44 |
| `scripts/browser-smoke.mjs` | 1. Lauf 42/43, 2. Lauf 43/43 |

Zum ersten Lauf von `browser-smoke.mjs`: Fehlgeschlagen ist „the Living Blueprint still renders“. Das Skript wartet
eine feste Zeit von 1,8 s auf die nachgeladene Blueprint-Ansicht; diese Stelle wurde nicht geändert.

Die neuen Backend-Tests decken ab:

- Gruppierung (echter Fall und alte Berichte);
- sichere Wiederherstellung und Erhalt aller übrigen Elemente;
- Vorschlag statt Automatik ohne Historie und bei erwähnter Entfernung;
- kein Beleg bedeutet keine Reparatur;
- Schreibvarianten bei Akteur, Klasse und Methode; mehrdeutige Fälle;
- zwei fehlende Akteure; entfernte Klasse; Duplikate;
- Ablehnung von Reparaturen, die mehr ändern als angekündigt;
- Schleife: ein Aufruf mit Reparatur, keine Wiederholung bei gleichem Fehler, eine zweite Runde nur bei neuen Fehlern;
- API: Gruppen und Reparatur samt Versionierung;
- Freigabe ohne und mit Override;
- gezielte Korrektur und Budget-Abbruch ohne Änderung.

Screenshots: `docs/ux/design-review/01–04`.

## H. Kosten

- **Keine Kosten durch Reparatur und Gruppierung:** Die Reparaturschicht, die Gruppierung und die Neuprüfung beim
  Laden laufen ohne LLM.
- **Kein zweiter KI-Aufruf im LibraryManager-Fall:** Die Wiederherstellung passiert ohne KI.
- **Keine Wiederholung unveränderter Fehler:** Gleiche blockierende Ursachen lösen keine zweite Anfrage aus.
- **Kürzere Rückmeldung an den Architect:** Eine Zeile pro Ursache statt pro Befund.
- **Gezielte Korrektur:** Sie schickt nur die gewählten Ursachen. Die erneute Prüfung danach ist regelbasiert, es
  folgt keine zweite KI-Review.
- **Budget:** Budgetmanager und Cache sind unverändert. Bei erschöpftem Budget ist die KI-Korrektur vorab deaktiviert.
  Wird ein Limit trotzdem erreicht, ändert sich nichts (Test), und die deterministischen Reparaturen bleiben
  verfügbar.
- **Cache:** Die Prompt-Änderungen verändern den Cache-Schlüssel der Architect-Aufgaben. Ein exakt wiederholter
  früherer Lauf würde diese beiden Aufrufe also nicht aus dem Cache bedienen.

## I. LibraryManager erneut verarbeitet

Das echte Projekt wurde **nicht** verändert. Die Prüfsumme von `design/model.json` und `design/review.json` entspricht
dem Manifest, die Historie hat weiterhin 2 Designversionen, die letzte Änderung stammt vom DeepSeek-Lauf um 08:20.
Getestet wurde an Kopien: Fixtures in `backend/tests/fixtures/actor_loss` und eine Wegwerf-Kopie im Scratchpad für den
Browser.

Öffnet man das Projekt mit dem neuen Stand, zeigt das Review statt 27 Einzelkarten 7 Gruppen. Davon blockiert eine
(„Undefined actor: Librarian“) mit der sicheren Reparatur „Restore the actor 'Librarian'“. Ein Klick erzeugt v3:

- nur `actor:Librarian` kommt hinzu;
- 0 blockierende Fehler, die KI-Warnungen bleiben;
- „Approve design“ ist wieder der Hauptknopf.

Würde dieselbe DeepSeek-Antwort heute in der Auto-Fix-Schleife ankommen, würde Wingman den Akteur noch vor dem
Speichern wiederherstellen (Test mit genau dieser Antwort) und im Chat melden. Den Klick im echten Projekt habe ich
nicht ausgeführt; das entscheidest du.

## J. Offene Punkte

- **Echter DeepSeek-Lauf:** Nicht geprüft, ob die geschärften Prompts die Akteursliste künftig zuverlässig erhalten.
  Dafür bräuchte es einen echten Lauf (Freigabe nötig). Der Reparaturpfad fängt den Fehler unabhängig davon ab.
- **Entwickler-Änderungen per Chat:** `_revise_design` repariert weiterhin nicht automatisch, damit der Entwickler
  entscheidet. Die Reparatur steht aber sofort im Review-Tab bereit.
- **KI-Befunde nach einer Korrektur:** Sie werden nicht automatisch neu geprüft, weil das eine weitere KI-Review kosten
  würde. Sie bleiben als „not re-checked“-Warnungen sichtbar.
- **Sequenzdiagramm-Limit:** Der Zielkonflikt „höchstens 5 Diagramme“ gegen „jede Must-Anforderung“ ist nicht
  aufgelöst, nur ehrlich als Hinweis gruppiert.
- **Kein „Defer“:** Siehe E.
- **Weitere Ansichten:** Der Server auf Port 8010 läuft noch mit dem Backend-Stand von vor dieser Arbeit (ohne
  Neustart). Die gruppierte Ansicht braucht das neue Backend; ohne `quality` zeigt sie die gespeicherten Befunde als
  einfache Liste. Nach einem Neustart ist alles da.
- **Nicht committet, nicht gepusht.**
