# Vorlage J-026: Schach mit JARVIS

Stand 25.12.2026. Nur Vorschlag, nichts gebaut. Grundlage: Quelltext von `schach-coach` (Commit
c051ba7), gelesen, nicht ausgeführt.

## Empfehlung

Die App gibt Stellung und Bewertung an JARVIS weiter. JARVIS rechnet nicht selbst und liest nicht
vom Bildschirm. Hilfe gibt es nur, wo die Daten aus der App kommen und kein Mensch Gegner ist.

## Was die App heute kann

Preact im Browser, installierbar, live unter `https://schach-coach-henna.vercel.app`.

| Thema | Befund |
|---|---|
| Schnittstelle nach außen | Keine: keine eigene API, kein `postMessage`, keine Stellung per URL |
| Engine | Stockfish 19 lite (WASM, Web Worker), je eine Instanz für Analyse und Bots |
| Bots | 20 Stufen, im Übungsmodus Hinweis und Zug zurück |
| Analyse | Import von Chess.com, Lichess oder PGN; Fehlerstufen, Kategorien (u. a. verpasstes Matt), deutsche Erklärung aus Regeln (`core/explain.ts`), Fehlerkarten |
| Lektionen | Kurs „Mattbilder“ mit 8 Lektionen, dazu Puzzle-Themen Matt in 1 bis 5 |
| Daten | IndexedDB (Dexie) im Browser. Einstellungen und Fortschritt gleichen mit Supabase ab, Partien und Auswertungen nicht |

Direkt öffnen lässt sich heute:

| Ziel | Route hinter der Adresse | Geht direkt? |
|---|---|---|
| Matt-Lektion | `#/lernen/mattbilder/m-grundreihe` (auch `m-leiter`, `m-dame-koenig`, `m-erstickt`, `m-anastasia`, `m-arabisch`, `m-schaefer`, `m-denken`) | ja |
| Matt-Puzzles | `#/puzzles/custom?themes=mateIn1` | ja, Thema vorgewählt, Start per Klick |
| Botwahl | `#/spielen/bot` | ja, ohne Gegner oder Farbe vorzugeben |
| Auswertung einer Partie | `#/analyse/partie/<id>` | nur in dem Browser, in dem die Partie gespeichert ist |
| Analyse-Brett mit Stellung | `#/analyse/brett` | nein, FEN nur per Einfügen |

Auffällig: Im Server `seiten` heißt „Schach-App“ heute **chess.com** (M10.11), Masters eigene App ist
Schach-Coach. Vorschlag: „Schach-App“ auf Schach-Coach umstellen, „Chess.com“ bleibt.

## Lizenzen

- Stockfish (npm-Paket `stockfish` 19.0.1): **GPL-3.0**. Die App liefert die WASM-Dateien an jeden
  aus, der den Link öffnet. Im Repo habe ich keine Lizenzdatei gefunden, nur die Zeile „Stockfish:
  GPL“ im README. Vermutung: GPL-Text und Verweis auf den Quelltext sollten mit ausgeliefert werden
  (nicht rechtlich geprüft).
- Figuren „cburnett“: BSD. Aufgaben und Eröffnungen: Lichess, CC0 (Angaben aus dem README).
- Übergibt die App nur Ergebnisse (FEN, Züge, Bewertung), kommt kein Stockfish-Code in JARVIS.

## Braucht JARVIS eine eigene Engine?

Nein. Die App rechnet schon und kann die beste Variante, die Bewertung und die Erklärung mitgeben.
Eine eigene Engine wäre eine neue Abhängigkeit (Rückfrage nötig), ein zweiter Rechenweg und nur
für Stellungen nötig, die nicht aus der App kommen. Genau die soll JARVIS nicht beantworten.

Das Sprachmodell darf keine Züge erfinden. JARVIS baut die Sätze mit festen Befehlen aus den Daten
der App, ohne Modell.

## Bildschirm lesen oder Übergabe durch die App

| | Stellungserkennung vom Bildschirm | Übergabe durch die App |
|---|---|---|
| Stand | `read_screen` liest Text, erkennt kein Brett | neu, klein |
| Zusätzlich nötig | Brett finden, Figuren erkennen, Zugrecht und Rochade erraten, dazu eine Engine | ein Sendeweg und ein Endpunkt |
| Fehler | wahrscheinlich bei anderen Figuren, Pfeilen, Animationen | praktisch keine |
| Fair Play | sieht jede Partie, auch gegen Menschen | sieht nur, was die App freigibt |
| Aufwand (Schätzung) | 25 bis 50 h, Ergebnis offen | 6 bis 10 h |

## Nie Hilfe gegen Menschen

Die Sperre muss im Code sitzen, nicht in einer Anweisung an das Modell.

1. **Erlaubte Quellen, alles andere abgelehnt.** Die App schickt ein Feld `art`: `bot`, `lektion`,
   `endspiel` oder `auswertung`. JARVIS nimmt nur diese an. In einer Bot-Partie erzeugt die App die
   Gegenzüge selbst, dort kann man keine Partie gegen einen Menschen nachspielen.
2. **Nie gesendet:** Analyse-Brett (freie Stellung), eingefügte PGN (ein Ergebnis lässt sich
   dazuschreiben), Puzzle-Duelle, gewertete Puzzles, Rush und Tagesrätsel (zählen im Vergleich mit
   Freunden).
3. **Auswertung nur nach der Partie:** nur Bot-Partien und Importe von Chess.com oder Lichess mit
   Ergebnis. Vermutung: beide Schnittstellen liefern nur beendete Partien; vor dem Bau prüfen.
4. **Prüfung doppelt:** die App sendet nur diese Fälle, der Core prüft `art`, Ergebnis und
   Legalität der Felder erneut und verwirft alles andere. Tests für jeden Ablehnungsfall.
5. **Kein Umweg über vorhandene Werkzeuge:** Fenster und Adressen von chess.com und lichess.org
   kommen auf die Sperrliste für `read_screen` und den Piloten. JARVIS zieht dort nie Figuren.
6. **Kein freies FEN:** JARVIS bietet keinen Weg, eine diktierte oder getippte Stellung an eine
   Engine zu geben.

Grenze: Fragt Master das Sprachmodell frei nach einem Zug, lässt sich eine Antwort nicht sicher
verhindern (sie wäre ohne Engine vermutlich schwach). Und wer selbst betrügen will, braucht dafür
JARVIS nicht. Zugesichert wird nur: JARVIS liefert keine Engine-Hilfe zu Partien gegen Menschen.

„Bots“ heißt in dieser Vorlage die Bots in Schach-Coach. Bots auf chess.com sind bewusst nicht
dabei: JARVIS könnte sie nur am Bildschirm von Menschen unterscheiden.

## Architektur

```
Schach-Coach (Browser)  --POST /v1/schach, nur 127.0.0.1-->  JARVIS Core
  Stockfish, Erklärung        {art, fen, zug, linien,         prüft art, merkt sich die
                               notizen, ergebnis}             letzte Stellung (nur RAM)
                                                                      |
                              feste Befehle: "Welcher Zug?", "Warum?", "Was war mein Fehler?"
                                                                      |
                                                              Stimme und HUD
JARVIS --open_site--> Lektion oder Puzzle-Seite
```

- **In der App:** Schalter „Mit JARVIS verbinden“ (Standard aus). Token im `localStorage` oder
  unter einem Schlüssel mit `local:`, sonst wandert es mit dem Abgleich zu Supabase. Die
  Sicherungsdatei darf es nicht enthalten.
- **Im Core:** ein Endpunkt mit eigenem Token, das nur diesen Endpunkt darf (nicht `api_token`),
  CORS nur für die Adresse der App. Die Befehle kommen zu den festen Befehlen in `agent`.
- **Grenze im Browser:** Eine HTTPS-Seite, die auf `127.0.0.1` sendet, kann eine Browser-Erlaubnis
  brauchen; Safari blockt das womöglich ganz. Vermutung, zuerst ausprobieren.
- **Geräte:** zuerst Browser und Core auf demselben Rechner. iPhone wäre eine spätere Stufe
  (HTTPS im Tailnet).

## Schritte und Aufwand (Schätzung)

| Schritt | Inhalt | Stunden |
|---|---|---|
| 0 | Probe: sendet der Browser an den lokalen Core? | 1–2 |
| 1 | „Öffne die Matt-Lektion …“, Matt-Puzzles; ohne Änderung an der App | 2–3 |
| 2 | Endpunkt, Token, Prüfregeln, Ablehnungstests, Sperrliste | 6–8 |
| 3 | App: Übergabe in Bot-Partie, Endspiel, Lektion; Schalter | 4–6 |
| 4 | Feste Befehle während der Partie („Was droht?“, „Welcher Zug?“, „Warum?“) | 3–4 |
| 5 | Nach der Partie: Fehler und verpasste Matts vorlesen, passende Lektion anbieten | 3–4 |
| 6 | Live mitreden nach Bot-Zügen, abschaltbar, mit echtem Gerät erprobt | 3–5 |

Zusammen etwa 22 bis 32 Stunden. Schritt 1 ist für sich nützlich. Ob JARVIS von sich aus sprechen
kann, ohne gefragt zu werden, muss vor Schritt 6 am Sprachclient geprüft werden.

## Offene Freigaben

1. Zugriff aus der Web-App auf den Core (CORS und neues Token): ändert eine Sicherheitsgrenze,
   eigener ADR.
2. Änderungen im Repo `schach-coach`. Ein Merge dort veröffentlicht vermutlich automatisch bei
   Vercel, braucht also ein eigenes Ja.
3. „Schach-App“ auf Schach-Coach statt chess.com.
4. chess.com und lichess.org auf die Sperrliste (dann liest JARVIS dort gar nichts vom Bildschirm).
5. Reicht „gegen Bots“ die eigene App?
6. Lizenzhinweis für Stockfish in der App ergänzen.
