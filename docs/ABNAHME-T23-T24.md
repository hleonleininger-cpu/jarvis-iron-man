# Abnahme T23 (Mac) und T24 (PC)

Teststand: **699bade**. Am PC eingespielt, am Mac läuft noch 5b4ed57 (Schritt M0 holt ihn nach).
Grundlage: T23 und T24 in `ANLEITUNG-TEST.md`, dazu T22 Nr. 1, 2 und 4 (T24 Zeile 1). Termine:
Mac 26. bis 30.12. abends, nur MacBook; PC am 01.01.

## Widersprüche in ANLEITUNG-TEST.md (dort nicht geändert, hier gilt 699bade)

1. **PC-Stand:** T24 nennt a6352de. Eingespielt ist 699bade.
2. **Mac-Stand:** T23 nennt 5b4ed57. Getestet wird 699bade.
3. **"Bekannt in diesem Stand" (T23 und T24)** gilt mit 699bade nicht mehr: Abbrechen, Vollbild-HUD,
   getrennte Kopfhörer, 80 s bei ausgeschaltetem PC und der Hinweiston sind darin behoben (am Gerät
   ungeprüft). Die Umwege "erst Öffne den Editor" und "4.2 vor 4.3" sind damit nicht mehr nötig.
4. **J-021:** T24 sagt "erst nach dem Einspielen"; das ist in 699bade enthalten. T23 4.3 beschreibt die
   J-021-Rückfrage, obwohl 5b4ed57 sie noch nicht hat.
5. **Termine:** T23 und T24 nennen den 25.12.
6. **Dauer T24:** "etwa 95 Minuten", die Zeilen ergeben 86.
7. **Dauer T23:** "ca. 35 Minuten", die Blöcke ergeben 33, ohne die 5 Minuten Stimmprüfung.
8. **Blatt scannen:** T23 nennt Kamera als eingetragen, `ABNAHME-V1.0.md` führt M11.4 als "nicht
   eingeschaltet". Vor 3.3 prüfen, ob `scan_document` in der `jarvis.toml` am Mac steht.
9. **Foto ohne Rückfrage (3.1):** geht nur mit `im_gespraech_frei = ["look_at_camera"]` (Vorgabe aus).
   T23 nennt den Schalter nicht.
10. **Stimmprüfung:** Nach `voice anlernen` fehlt in T23 `speaker_check = true` in `[voice]`. Vorgabe ist
    aus, ohne den Eintrag unterscheidet er keine Stimmen.
11. **Reihenfolge T23:** 4.1 steht vor 4.2 und 4.3, soll aber danach laufen.
12. **T22 Nr. 4** setzt einen Termin "Test, morgen 15 Uhr" voraus, das Anlegen steht nirgends.
13. **J-021 im Browser (T24):** "den Piloten etwas tippen lassen" hat keinen festen Satz. "Schreib in
    ...:" kennt nur Editor, Notepad und TextEdit, im Browser entscheidet das Modell.

Gegen den Code (699bade und 5b4ed57) geprüft: Die CLI-Befehle gibt es (`jarvis stop`, `secrets set`,
`telegram run`, `voice setup --nur`, `voice anlernen`, `voice run`). Die festen Sprachsätze werden
erkannt; freie Sätze gehen an das Modell. Das ersetzt keinen Test am Gerät.

## Regeln

- **Status:** COMPLETE, PARTIAL, PLANNED, NOT STARTED, BLOCKED. COMPLETE erst nach Lauf am Gerät mit
  Nachweis. PARTIAL = früher oder nur teilweise am Gerät belegt (älterer Stand oder als Text).
- **Nachweis "Standard":** Masters "ging" oder der Fehler, Sekunden bis zur Antwort, Werkzeugname aus
  dem Protokoll. Nie Inhalte, Fotos vom Bildschirm mit privaten Daten oder Zugangsdaten.
- **Fehler:** mit Schrittnummer eintragen. Nicht am Testabend am Gerät umbauen.
- **PC nötig:** mit **[PC]** markiert. Diese Schritte gehen in der Urlaubswoche nicht.

## Mac, 26. bis 30.12. (nur MacBook, je höchstens 45 Minuten)

| Block | Abend | Schritte | Dauer etwa |
|---|---|---|---|
| A | 26.12. | M0, 1.1 bis 1.4 | 30 Min. |
| B | 27.12. | 2.1 bis 2.4, 3.1 bis 3.5 | 25 Min. |
| C | 28.12. | 4.2, 4.3, 4.1, 4.4, 4.5 | 20 Min. |
| D | 29.12. | S1 (nur wenn gewollt), 5.3 (nur wenn der PC ohnehin aus ist) | 15 Min. |
| E | 30.12. | Puffer: nur gescheiterte oder ausgefallene Schritte | bis 45 Min. |
| zurückgestellt | 01.01. | 5.1, 5.2, PC-Teil von 2.4 **[PC]**, falls das MacBook dabei ist | 5 Min. |

Vor jedem Block prüft der MAC-Arbeiter, dass Core, Stimme und HUD laufen. Mac entsperrt lassen,
nichts Wichtiges offen, nichts abschicken oder kaufen.

### Block A: Einspielen und Stimme

| Nr. | Gerät | Tun / Sagen | Erwartet | Nachweis | Status | Mögliche Fehlerursache | Arbeiter |
|---|---|---|---|---|---|---|---|
| M0 | Mac | Nach Masters Ja 699bade holen, `uv sync` in `core`, HUD-App neu bauen (`MAC-EINRICHTEN.md`), `scripts/jarvis-start.command` | HUD "Core verbunden", Stimme läuft | `git log -1 --oneline` zeigt 699bade | PLANNED | lokale Änderungen am Mac, Build fehlt, alter Core läuft noch | MAC-Arbeiter |
| 1.1 | Mac | Aus 2 m je dreimal "Hey Jarvis, wie heißt du?" und "Hey Ultron, wie heißt du?" | "Ich bin JARVIS, dein Assistent." | Treffer beim ersten Mal, je x/3 | PARTIAL | Mikrofon-Freigabe, `wake_ultron` aus, `wake_threshold` | MAC-Arbeiter |
| 1.2 | Mac | "Was hast du gesagt?" | derselbe Satz noch einmal | Standard | PLANNED | falsch erkannt, neue Sitzung ohne letzte Antwort | MAC-Arbeiter |
| 1.3 | Mac | "Ultron-Stimme an", dann "Normale Stimme" | tiefer und metallisch, dann normal | Masters Urteil | PLANNED | Satz falsch erkannt | MAC-Arbeiter |
| 1.4 | Mac | "Teammeeting" | Astra, Neon, Qwen nacheinander | Standard, Urteil zum Sprechtempo | PLANNED | lokales Modell langsam, Ollama aus, als "Termitee" verhört | MAC-Arbeiter |

### Block B: Alltag und Kamera

Vorher: Gegenstand und bedrucktes Blatt bereitlegen. Die Kamera-Frage von macOS beantwortet Master.
Der MAC-Arbeiter prüft die Schalter aus Widerspruch 8 und 9 (Änderung nur mit Masters Ja).

| Nr. | Gerät | Tun / Sagen | Erwartet | Nachweis | Status | Mögliche Fehlerursache | Arbeiter |
|---|---|---|---|---|---|---|---|
| 2.1 | Mac | "Was ist mein nächster Termin?" | nächster Termin, unter 5 s | Sekunden | PLANNED | Kalender-Zugang, iCloud langsam | MAC-Arbeiter |
| 2.2 | Mac | "Setz Milch auf die Einkaufsliste", dann "Streich Milch von der Einkaufsliste" | beides ohne Rückfrage | Werkzeugnamen | PLANNED | "Milch" als "mich" verhört, Notiz-Server aus | MAC-Arbeiter |
| 2.3 | Mac | "Stell einen Timer auf 1 Minute" | Meldung nach 1 Minute | Uhrzeit Start und Meldung | PLANNED | Mac schläft, Lautsprecher | MAC-Arbeiter |
| 2.4 | Mac | "Starte den Fokusmodus für 40 Minuten", dann "Beende den Fokusmodus" | "Fokus beendet." Dass am PC nichts passiert: **[PC]** | Standard | PLANNED | als App-Schließen verstanden | MAC-Arbeiter |
| 3.1 | Mac | Gegenstand hochhalten: "Hey Jarvis, was halte ich in der Hand?" | keine Rückfrage (siehe W9), grünes Licht kurz, "Kamera an", Foto, Antwort in 10 bis 30 s | Sekunden, Licht gesehen | PLANNED | Kamera-Freigabe, Schalter fehlt (dann Rückfrage), Bildmodell fehlt | MAC-Arbeiter |
| 3.2 | Mac | "Mach ein Foto" ins HUD tippen, Nein klicken | Rückfrage, kein Foto | Licht bleibt aus | PLANNED | Rückfrage kommt nicht (dann sofort melden) | MAC-Arbeiter |
| 3.3 | Mac | Blatt quer ins Bild: "Scann das Blatt und fass es zusammen", Ja | er liest den Inhalt vor | Masters "ging", kein Blattinhalt notieren | PLANNED | `scan_document` nicht eingetragen (W8), Licht, Blatt zu klein | MAC-Arbeiter |
| 3.4 | Mac | "Erzähl mir etwas über den Mond", beim Vorlesen offene Hand 1 s hochhalten | er verstummt, Licht geht aus | Standard | PLANNED | `hand_stop` aus, Hand nicht im Bild | MAC-Arbeiter |
| 3.5 | Mac | 1 Minute nichts sagen | Licht aus, kein "Kamera an" | Beobachtung | PLANNED | Handstopp endet nicht | MAC-Arbeiter |

### Block C: Bildschirm und Pilot (in dieser Reihenfolge)

| Nr. | Gerät | Tun / Sagen | Erwartet | Nachweis | Status | Mögliche Fehlerursache | Arbeiter |
|---|---|---|---|---|---|---|---|
| 4.2 | Mac | TextEdit nicht selbst öffnen. "Öffne TextEdit am Mac", dann "Neues Dokument" anklicken | TextEdit geht am Mac auf | Standard | PLANNED | an den PC geschickt statt lokal | MAC-Arbeiter |
| 4.3 | Mac | "Schreib in TextEdit: Hallo, das ist ein Test" | blauer Pfeil, Satz steht da, "Steht in TextEdit." | Sekunden, Text sichtbar; Rückfrage notieren | PLANNED | Bedienungshilfen fehlen, Feld nicht erkannt (J-021, Ja klicken), Bildschirm gesperrt | MAC-Arbeiter |
| 4.1 | Mac | "Bildschirm lesen an", dann "Was ist auf meinem Bildschirm?" | beschreibt TextEdit und Text, 15 bis 30 s | Sekunden | PLANNED | Freigabe Bildschirmaufnahme, Bildmodell, HUD statt TextEdit beschrieben | MAC-Arbeiter |
| 4.4 | Mac | Langen Satz tippen lassen, beim Tippen zweimal schnell Esc | hört sofort auf | wo er stoppte | PLANNED | Eingabeüberwachung fehlt, Esc zu langsam | MAC-Arbeiter |
| 4.5 | Mac | Noch einmal, Maus kräftig bewegen, solange der Pfeil fährt | nichts wird getippt | Textfeld leer | PLANNED | Bewegung zu klein oder zu spät | MAC-Arbeiter |

### Block D und zurückgestellt

| Nr. | Gerät | Tun / Sagen | Erwartet | Nachweis | Status | Mögliche Fehlerursache | Arbeiter |
|---|---|---|---|---|---|---|---|
| S1 | Mac | Optional, lädt ein Modell (etwa 40 MB): in `core` `uv run jarvis voice setup --nur speaker_titanet`, dann `uv run jarvis voice anlernen`, `speaker_check = true` (W10), neu starten | Master wird erkannt | Befehlsausgabe, ein Satz von Master geht | NOT STARTED | Download, Mikrofon, Eintrag fehlt | MAC-Arbeiter |
| 5.3 | Mac (PC aus) | "Öffne Spotify am PC" | "PC nicht erreichbar" nach etwa 5 s | Sekunden | PLANNED | PC läuft doch (dann auf 01.01.), `pcnode` nicht eingerichtet | MAC-Arbeiter |
| 5.1 **[PC]** | Mac + PC | "Öffne Spotify" | öffnet am PC | am PC gesehen | BLOCKED (bis 01.01.) | PC aus, Tailnet, `pcnode` | MAC-Arbeiter |
| 5.2 **[PC]** | Mac + PC | Editor am PC offen: "Schreib in den Editor am PC: Das ist ein Test" | Text steht am PC im Editor | am PC gesehen | BLOCKED (bis 01.01.) | PC aus oder gesperrt, Editor zu | MAC-Arbeiter |

## PC, 01.01.

Vorbereitung (PC-Arbeiter): Kopfhörer mit dem PC verbinden ("Verbunden"), Aufgabe "JARVIS Start"
ausführen, falls vor 14 Uhr, dann in `core` `uv run jarvis voice run` (Fenster offen lassen).
Telegram auf Masters Handy. Reihenfolge nach Wichtigkeit, nach jedem Block kann Schluss sein.

| Nr. | Gerät | Tun / Sagen | Erwartet | Nachweis | Status | Mögliche Fehlerursache | Arbeiter |
|---|---|---|---|---|---|---|---|
| P0 | PC | Stand, Core, HUD, Sprachclient prüfen | 699bade läuft | `git log -1 --oneline`, HUD verbunden | PLANNED | alter Prozess, Kopfhörer fehlen ("Kein input-Gerät") | PC-Arbeiter |
| 1.1 | PC | "Was ist mein nächster Termin?" | "Als Nächstes: ..." nach wenigen Sekunden | Sekunden | PARTIAL | Kalender-Zugang | PC-Arbeiter |
| 1.2 | PC | "Setz Milch auf die Einkaufsliste", "Streich Milch von der Einkaufsliste" | beides ohne Modell | Werkzeugnamen | PLANNED | verhört | PC-Arbeiter |
| 1.3 | PC | "Trag ein Glas Wasser ein" | Rückfrage 250 ml, Eintrag in der App | App | BLOCKED | Zugang zur Disziplin-App fehlt | PC-Arbeiter |
| 1.4 | PC | "Was muss ich noch machen?", "Starte den Fokusmodus für 40 Minuten", "Wirf eine Münze" | je eine passende Antwort | Standard | PLANNED | verhört | PC-Arbeiter |
| 1.5 | PC | "Wie heißt du?", dann "Was hast du gesagt?" | Name, derselbe Satz | Standard | PLANNED | verhört | PC-Arbeiter |
| 1.6 | PC | "Ton aus", zweimal "Ton an" | Ton bleibt an | gehört | PLANNED | Audiogerät | PC-Arbeiter |
| 1.7 | PC | Timer und Wecker stellen, "Timer aus" | Wecker bleibt | Wecker noch da | PLANNED | verhört | PC-Arbeiter |
| 1.8 | PC | "Wann geht die Sonne unter?", "Wie warm ist es in Dortmund?" | Uhrzeit, Temperatur | Sekunden | PLANNED | Netz, Wetterdienst | PC-Arbeiter |
| 1.9 | PC | "Habe ich Post?" | Anzahl Mails | keine Inhalte notieren | BLOCKED | Mail-Passwort fehlt | PC-Arbeiter |
| 1.10 | PC | Einer Aufgabe mit Erinnerung einen neuen Tag geben | Rückfrage nennt die verschobene Erinnerung | Rückfragetext ohne Aufgabeninhalt | PLANNED | Modell wählt falsches Werkzeug | PC-Arbeiter |
| 1.11 | PC | "Frag das Team, wie ich am besten für Mathe lerne" | drei Teilantworten, eine gemeinsame | Sekunden | PLANNED | lokales Modell langsam, Ollama aus | PC-Arbeiter |
| 1.12 | PC | Vorher Termin "Test, morgen 15 Uhr" anlegen. "Lösch den Termin Test morgen", Ja | "Termin gelöscht: Test, morgen um 15 Uhr." | Kalender | PLANNED | Termin fehlt, falscher Kalender | PC-Arbeiter |
| 2.1 | PC | Leerer Editor: "Schreib in den Editor: Hallo, das ist ein Test." | blauer Pfeil, dann Text, keine Rückfrage | Text sichtbar, Urteil zum Pfeil | PLANNED | Feld nicht erkannt, Fenster nicht vorne | PC-Arbeiter |
| 2.2 | PC | Wiederholen, Maus bewegen, solange der Pfeil fährt | nichts getippt, Hinweis auf die Maus | Editor unverändert | PLANNED | Bewegung zu spät | PC-Arbeiter |
| 2.3 | PC | Wiederholen, zweimal schnell Esc | hört auf, 20 s gesperrt | wo er stoppte | PLANNED | Tasten mehr als 1 s auseinander | PC-Arbeiter |
| 2.4 | PC | "Drück im Editor Alt und F4.", Nein | Rückfrage, Editor bleibt offen | Editor offen | PLANNED | Modell versteht nicht; ohne Rückfrage sofort melden | PC-Arbeiter |
| 2.5 | PC | "Öffne im Editor das Menü Datei und dort Speichern unter.", danach Abbrechen | Speichern-Fenster offen | Sekunden | PARTIAL | lokales Modell ungenau, Menü nicht erkannt (bisher nur nachgebaut geprüft) | PC-Arbeiter |
| 3 | PC | Satz in den Editor tippen, "Bildschirm lesen an", "Was ist auf meinem Bildschirm?" | beschreibt Editor und Satz, nicht das HUD | Sekunden | PLANNED | HUD verdeckt, `qwen3.5:4b` fehlt | PC-Arbeiter |
| 4.1 | PC | Bot bei @BotFather; `uv run jarvis secrets set telegram_token` (Master tippt das Token); `uv run jarvis telegram run`; "Hallo"; `chat_id` unter `[telegram]`; neu starten | Terminal zeigt Chat-Nummer, danach antwortet der Bot | Master bestätigt, Token nie notieren | BLOCKED (Bot, Token, chat_id) | Token falsch, chat_id fehlt | PC-Arbeiter |
| 4.2 | PC + iPhone | "Wie wird das Wetter?" als Text und als Sprachnachricht | Antwort, bei Sprache "Verstanden: ..." davor | Master bestätigt | BLOCKED (nach 4.1) | Befehl aus 4.1 läuft nicht | PC-Arbeiter |
| 4.3 | PC + iPhone | "Lies meine Mails", "Schließ Spotify" per Telegram | beides abgelehnt | Antwort | BLOCKED (nach 4.1) | führt er etwas aus: sofort stoppen und melden | PC-Arbeiter |
| 6 | PC | "Wie viel sind 100 Dollar in Euro?" | Betrag, Kurs, Datum der EZB | Antwort | PARTIAL | Server `kurse`, Netz | PC-Arbeiter |
| 7.1 | PC | "Such 5 Restaurants ohne Webseite in Dortmund" | Liste nach etwa 1 Minute | Sekunden, Anzahl | PARTIAL | Kartendienst überlastet, später wiederholen | PC-Arbeiter |
| 7.2 | PC | "Bau eine Seite für Nummer 1", dann "Vergiss es"; zweiter Lauf "Abbrechen" | Fragerunde beginnt und endet | beide Wörter beenden | PARTIAL | keine Liste davor | PC-Arbeiter |
| 8.1 | PC | "Hey Jarvis, wie spät ist es?", danach ohne Weckwort "Stell einen Timer auf eine Minute." | Timer läuft | Meldung nach 1 Minute | PLANNED | Folgefenster zu kurz | PC-Arbeiter |
| 8.2 | PC | "Hey Jarvis, erzähl mir was über schwarze Löcher.", Strg+Alt+X | sofort still | gehört | PLANNED | Tastenkürzel nicht aktiv | PC-Arbeiter |
| 8.3 | PC | "Hey Jarvis, geh schlafen", "Hey Jarvis, wie spät ist es?", Strg+Alt+J | keine Antwort, danach hört er | Standard | PLANNED | Satz nicht erkannt | PC-Arbeiter |
| 8.4 | PC | In den Editor klicken, Strg+Alt+D, Satz, "Diktat Ende" | Satz im Editor | Text sichtbar | PLANNED | falsches Fenster vorne | PC-Arbeiter |
| 9.1 | PC | Editor offen: "Schreib in Editor: Hallo" | tippt ohne Rückfrage | Text | PLANNED | Feld nicht erkannt | PC-Arbeiter |
| 9.2 | PC | Browserseite, in kein Feld klicken, Piloten tippen lassen (W13) | Rückfrage am Bildschirm | Rückfrage, dann Nein | PLANNED | Modell nutzt anderes Werkzeug; tippt er ohne Frage: melden | PC-Arbeiter |
| 9.3 | PC | In ein Suchfeld klicken, tippen lassen | keine Rückfrage | Text | PLANNED | Feld verspätet gemeldet | PC-Arbeiter |
| 9.4 | PC | Harmloser Dialog mit "OK", Piloten klicken lassen | Rückfrage (auch "Ja, ...", "Fortfahren") | Rückfrage | PLANNED | Knopf anders benannt | PC-Arbeiter |
| 9.5 | PC | Frage stellen, direkt nach dem Hinweiston Strg+Alt+X | keine Antwort | gehört | PLANNED | zu spät gedrückt | PC-Arbeiter |
| 9.6 | PC | Während der Antwort Kopfhörer trennen, verbinden, neu fragen | spätestens die zweite Antwort hörbar, ohne Neustart | gehört | PLANNED | Gerät nicht neu erkannt | PC-Arbeiter |

T24 Zeile 5 (T23) ist der Mac-Teil oben. Zahlungssperren nie auf echten Bestellseiten ausprobieren.
