# Plan M4 – PC-Steuerung

Stand: 29.11.2026, Entwurf, überarbeitet nach Prüfrunde 1 (Abschnitt 10). Maßgeblich: `docs/MASTERAUFTRAG.md` (Abschnitte 6 und 7),
`docs/CHECKLISTE.md` (M4, 14 Nummern), `docs/STAND.md`. Nach Masters Regel: Plan schreiben, von Opus
aus Masters Sicht prüfen lassen (höchstens zwei Runden), gebaut wird erst nach Masters Okay. Dieser
Plan baut nichts.

## 1. Ziel und Maßstab
JARVIS bedient Masters Windows-PC auf Zuruf: Apps öffnen, Dateien finden, Lautstärke und Fenster
steuern, den Bildschirm ansehen und, mit Rückfrage, Maus und Tastatur benutzen. Riskantes geht nie
ohne Masters Ja. Master sieht immer, wenn JARVIS den Bildschirm liest, und kann es mit einem Griff
abschalten. Alles bleibt auf dem PC (ADR-003), kein Bild und kein Bildschirmtext verlässt ihn.

Nicht Teil von M4: Mac-Steuerung (der Mac bleibt Testgerät), Fernsteuerung anderer Geräte,
Kamera (kommt später), alles, was Geld kostet, Eingaben in Passwortfelder.

## 2. Entscheidungen, die schon feststehen
- Neue MCP-Server nach dem Muster von `notes` (eigener Prozess, stdio, kein Import aus
  `jarvis_core`), Risikoklassen je Werkzeug in `jarvis.toml`. Die Policy bleibt unverändert, es gibt kein zweites Rechtesystem. **Am Hub gibt es
  zwei kleine, ehrlich benannte Erweiterungen** (Prüffund 2, 3): (1) eine Sperre je Server
  (`requires = "screen"` in `jarvis.toml`): der Hub lässt Aufrufe dieses Servers nur durch, solange der
  Schalter im Core an ist; (2) eine Fremdinhalt-Regel: hat in derselben Anfrage ein Werkzeug
  Fremdinhalt geliefert (Bildschirm, Datei, Zwischenablage, Websuche), laufen Werkzeuge mit Netz
  (`web_search`, `weather`, Notion) nur mit Rückfrage. Das verhindert, dass Bildschirmtext das Modell zu
  einer Websuche mit Masters Inhalten verleitet. Beides bekommt Tests.
- Vier Server, damit sich Fähigkeiten einzeln abschalten lassen und die Auswahl je Anfrage (M1.4)
  nur Passendes anbietet: `pc` (Apps, System, Fenster, Lautstärke, Zwischenablage, Energie, Timer),
  `files` (Dateien in erlaubten Ordnern), `screen` (Screenshot, Bildschirm lesen), `input` (Maus und
  Tastatur).
- Windows-Zugriffe liegen hinter einer kleinen Schnittstelle `OsAdapter`. Es gibt eine Windows-
  Umsetzung (über `ctypes`/Win32, `psutil`, `shutdown.exe`, `rundll32`) und eine Attrappe für Tests.
  Auf Linux und dem Mac antworten die Werkzeuge ehrlich "nur unter Windows". Die CI (Linux und
  Windows) prüft Logik mit der Attrappe; was echtes Windows braucht, prüft nur Master (siehe 9).
- Keine neue Pflicht-Abhängigkeit für den Kern. `psutil` ist schon da. Wo eine Bibliothek nötig
  wird (siehe 7), ist sie Master zur Freigabe vorgelegt und nur für Windows eingetragen.
- Bildschirminhalt ist Fremdinhalt wie Websuche: JARVIS führt nichts aus, was auf dem Bildschirm
  als Anweisung steht, und nennt bei Aussagen daraus die Quelle.
- Audit wie immer: nur Werkzeugname, Risiko, Ergebnis. Nie Dateinamen, Fenstertitel, Bildinhalt,
  Texte oder Tastenfolgen im Audit oder im Log.

## 3. Rechte je Werkzeug (Vorschlag, Master entscheidet)
| Klasse | Entscheidung | Werkzeuge |
|---|---|---|
| READ | frei | Systemstatus, Apps auflisten, Dateien suchen/lesen (erlaubte Ordner), Zwischenablage lesen (nur auf Bitte, Fremdinhalt) |
| READ, hinter Schalter | frei, nur wenn Bildschirm-Schalter an | Screenshot, Bildschirm lesen, **Fensterliste mit Titeln** (Titel sind Bildschirminhalt, Fund 10) |
| WRITE_LOCAL | frei, im Audit | App aus dem Startmenü öffnen, Lautstärke/Helligkeit, Fenster ordnen, Zwischenablage setzen, Timer/Wecker, PC sperren |
| WRITE_REVERSIBLE | Rückfrage; per Stimme nur, wenn das Werkzeug `voice_confirm` trägt (Abschnitt 7) | App schließen (per Stimme ja), Datei verschieben/sortieren (nur Bildschirm), Ruhezustand (per Stimme ja) |
| IRREVERSIBLE | Rückfrage, per Stimme nur nach Regeln aus Abschnitt 7 | Herunterfahren, Neustart, **Maus/Tastatur-Aktionsfolge** (Tippen und Enter kann Mails senden oder löschen, Fund 5), App abschießen (`kill_app`, eigenes Werkzeug) |
| FINANCIAL | gesperrt | wie überall |
Folge: `/v1/confirm` lässt per Stimme bisher nur WRITE_REVERSIBLE zu (ADR-023). Master hat am 29.11.
entschieden, dass Herunterfahren und Eingabefolgen auch per Stimme bestätigt werden dürfen, mit den
Einschränkungen aus Abschnitt 7, Punkt 2 (neuer ADR-025).
Weitere harte Regeln: **Datei öffnen** nur für eine Liste unbedenklicher Endungen (Text, Bilder, PDF,
Office, Medien); `.exe .bat .cmd .ps1 .lnk .js .vbs .msi` und alles Unbekannte lehnt JARVIS ab, weil
Öffnen sonst Codeausführung wäre (Fund 4). Apps nur aus dem Startmenü-Verzeichnis (Abschnitt 7, Punkt 3), nie ein
frei genannter Befehl und keine Shell. Löschen von Dateien gibt es nicht. Dateien nur in `[pc]
datei_ordner` (Pfade werden aufgelöst, Ausbruch über `..` und Verknüpfungen wird abgewiesen).

## 4. Blöcke (je Block: Commit, Tests, Anleitung, Prüfrunde bei Sicherheitsrelevantem)
**Block A – Fundament und Lesen** (M4.1, M4.9, M4.10, M4.12, M4.13)
- M4.1: Server `pc` mit `OsAdapter` und Attrappe, Eintrag in `jarvis.toml`/`jarvis.example.toml`,
  Auswahl-Embedding kennt die neuen Beschreibungen.
- M4.9 Systemmonitor: CPU, RAM, Akku, Speicher je Laufwerk, Netzwerk (psutil, wie die HUD-Kacheln).
- M4.10 Warnungen: ein Wächter im Core prüft alle 30 Sekunden Schwellen aus `jarvis.toml`
  (Speicher unter 10 %, CPU über 90 Grad bzw. Dauerlast, Akku unter 15 %), meldet ein neues,
  inhaltsfreies StatusBus-Ereignis `alert` (nur Art und Zahl) und entprellt (höchstens eine
  Warnung je Art alle 30 Minuten). Das HUD zeigt sie, der Sprachclient spricht sie einmal. CPU-
  Temperatur gibt es unter Windows nicht ohne Zusatzwerkzeug; dann nur Dauerlast, ehrlich so gesagt.
- M4.12 Volldiagnose: `jarvis doctor` prüft heute nur Hardware, Ollama und Profil und liegt in `cli`
  (der Agent darf `cli` nicht nutzen, Fund 6). Die Prüfungen wandern in eine Funktion der Hardware-
  Schicht und werden um Dienste (MCP-Server laufen), Modelle, Verbindungen (Ollama, iCloud, Notion
  erreichbar) und Kontextfenster erweitert; `doctor` und ein internes READ-Werkzeug nutzen sie beide.
  Antwort in verständlichen Sätzen.
- M4.13 Timer, Wecker, Umrechnungen: Timer und Wecker nutzen die vorhandenen Erinnerungen
  (`notes`, Strom `/v1/events`), kein zweites Zeitsystem. **Grenzen, offen gesagt (Fund 7):**
  Erinnerungen haben Minutengenauigkeit, der Wächter fragt alle 20 Sekunden ab; ein "Timer 90
  Sekunden" kann bis zu etwa 20 Sekunden abweichen. Timer erscheinen als Aufgabe mit Zeit in der
  Notizliste, der Wecker braucht einen Ton im Sprachclient. Soll der Timer sekundengenau sein, bekommt
  der Wächter einen eigenen Sekundentakt nur für Timer. Umrechnungen (Einheiten, Währung nur
  mit festem, genanntem Kurs, Zeitzonen) sind reine Funktionen ohne Netz.

**Block B – Apps, Dateien, System** (M4.2, M4.3, M4.4, M4.11)
- M4.2 Apps aus dem Startmenü öffnen (Abschnitt 7, Punkt 3), schließen (Rückfrage, sauberes Schließen). Abschießen ist ein eigenes Werkzeug
  `kill_app` mit eigener Klasse (der Hub kennt nur eine Rückfrage je Aufruf, Fund 15). Für `run_steps`,
  Verschieben und Herunterfahren nutzt die Rückfrage die vorhandene Vorschau (`previews` im Hub).
- M4.3 Server `files`: suchen (Name, Endung, Datum), lesen (Textdateien, Größenlimit), öffnen,
  verschieben/sortieren mit Vorschau und Rückfrage; nur erlaubte Ordner.
- M4.4 Fenster ordnen (links/rechts/Vollbild), Lautstärke, Helligkeit (nur Laptop-Bildschirme; am
  Desktop sagt JARVIS ehrlich, dass es nicht geht), Zwischenablage lesen/setzen. Zwischenablage
  lesen liefert Fremdinhalt und kann Passwörter enthalten: nur auf ausdrückliche Bitte, nie im Audit.
- M4.11 Sperren (frei), Ruhezustand/Neustart/Herunterfahren (Rückfrage mit Vorschau und Frist,
  Not-Aus bricht ab), Wecken: Der Rechner kann sich im Ruhezustand nicht selbst rufen. Gemeint
  ist "Ruhezustand mit Weckzeit" (geplanter Task mit Weckfunktion). Das ist eine bleibende Änderung im
  Windows-Aufgabenplaner (WRITE_REVERSIBLE, mit Rückfrage; JARVIS räumt die Aufgabe nach dem Wecken
  wieder auf, Fund 14); braucht sie Adminrechte, sagt JARVIS das und tut nichts. Wake-on-LAN für
  andere Geräte ist nicht Teil von M4.

**Block C – Wahrnehmung** (M4.8 zuerst, dann M4.5, M4.6)
- M4.8 Privatsphäre-Schalter: Schalter `screen_enabled`, Standard aus, nur im Arbeitsspeicher des
  Core (nach Neustart wieder aus, ausdrückliche Absicht: sicherer Standard). Ein neuer Endpunkt
  `POST /v1/screen` schaltet ihn (nur localhost, wie die anderen). **Zwei getrennte Zustände (Fund
  10):** das Ereignis `screen_switch` meldet "Schalter an/aus" (HUD zeigt ihn dauerhaft), das
  bestehende `screen_read` aus M3.9 meldet weiter "liest gerade" (Augensymbol). Bedienwege: Tray-
  Eintrag, Tastenkürzel Strg+Alt+B (kein AltGr), Sprachbefehl "Bildschirm aus". "Aus" wird als fester
  Befehl vom Sprachclient und vom Core **ohne Modell** erkannt, nur "aus" (nie "ein": Einschalten
  per Sprache wäre per Fremdinhalt auslösbar, Einschalten nur über Tray oder Kürzel). Aus = der Hub lässt
  Aufrufe der Server mit `requires = "screen"` nicht durch, die `screen`-Server bekommen nie ein Bild.
  Die Prüfung sitzt im Hub des Core, nicht im Server, damit ein hängender Server sie nicht umgeht.
- M4.5 Screenshots: aktuelles Fenster, ganzer Bildschirm, Bereich. Bilder bleiben im Arbeitsspeicher;
  nur "speichere ihn" legt eine Datei in `~/.jarvis/screenshots` ab (WRITE_LOCAL, im Audit nur der
  Name des Werkzeugs).
- M4.6 Bildschirm lesen und verstehen: Weg siehe Abschnitt 7. Ergebnis ist Text; das Bild geht nur an das
  lokale Modell. Sicherheitsabwägung: Passwortmanager, Banking und Fenster mit "Passwort" im Titel
  werden nicht gelesen (Sperrliste in `jarvis.toml`, vom Master erweiterbar).

**Block D – Bedienen und Vormachen** (M4.7, M4.14)
- M4.7 Maus und Tastatur: Werkzeug `run_steps` nimmt eine Folge von höchstens 10 Schritten
  (klicken, doppelklicken, scrollen, Text tippen, Tastenkombination) und zeigt sie als Vorschau;
  Master bestätigt die ganze Folge einmal (Policy IRREVERSIBLE, Fund 5; per Stimme nur nach den Regeln aus Abschnitt 7, Punkt 2).
  **Not-Aus für den Server (Fund 1):** `emergency_stop` bricht heute nur Tasks im Core ab. Deshalb
  beendet der Core bei Not-Aus zusätzlich den Prozess des `input`-Servers (der Hub kann Server
  beenden, wie bei hängenden Servern) und legt eine Marke `~/.jarvis/not-aus` an, die der Server
  vor **jedem Schritt** prüft; der Server startet danach beim nächsten Aufruf neu. Test mit echtem
  Subprozess: Not-Aus nach Schritt 3 von 10, danach darf kein Schritt mehr laufen.
  Vor jedem Tippen prüft der Server Fenstertitel gegen die Sperrliste. Passwortfelder erkennt er
  nur "bestmöglich" (Fund 9): klassische Win32-Felder zuverlässig, Browser/Electron nicht; die
  eigentliche Sicherung ist die Sperrliste nach Fenstertitel. Der Eingabe-Rahmen im HUD (Ereignis
  `input_active`) wird vom Ereignis `stop` zurückgesetzt. Die Failsafe-Ecke (Maus nach oben links
  bricht ab) wird selbst gebaut, weil `SendInput` keine hat; Koordinaten rechnen die DPI-Skalierung ein;
  Eingaben in Admin-Fenster scheitern (UIPI), JARVIS läuft nie mit Adminrechten (Fund 13).
- M4.14 Vormachen: Master sagt "Aufnahme starten", macht den Ablauf vor, "Aufnahme beenden",
  JARVIS speichert die Schrittfolge unter einem Namen. Aufgezeichnet werden Klicks (relativ zum
  Fenster), Tastenkombinationen und Fensterwechsel, **nicht die getippten Buchstaben**: sonst wäre
  das ein Tastaturmitschnitt mit Passwörtern. Getippter Text wird beim Aufnehmen durch einen
  Platzhalter "[Text]" ersetzt, JARVIS fragt bei der Wiedergabe danach. Technisch braucht das einen
  systemweiten Tastatur-Hook, der jeden Tastendruck sieht (Fund 8). Deshalb: der Hook läuft nur
  während der Aufnahme, höchstens 2 Minuten, der Start geht nur über Tray oder Kürzel (nie über das
  Modell), das HUD zeigt ein eigenes Ereignis `recording`, und es wird nichts außer Sondertasten
  und Kombinationen weitergereicht. Ablage: eine JSON-Datei je Ablauf in `~/.jarvis/ablaeufe/`
  (lesbar, löschbar, kein zweites State-System). Wiedergabe läuft immer über `run_steps` mit
  Vorschau und Rückfrage. Das ist der heikelste Punkt von M4, kommt zuletzt und hat einen
  eigenen Freigabepunkt.

## 4a. Neue StatusBus-Ereignisse (feste Felder, inhaltsfrei von Bauart, Fund 11)
- `alert`: `art` (disk, cpu, battery), `wert` (Zahl); nicht im Snapshot.
- `screen_switch`: `an` (bool); im Snapshot.
- `input_active`: `an` (bool), `schritt`, `von` (Zahlen); im Snapshot; `stop` setzt zurück.
- `recording`: `an` (bool), `sekunden` (Zahl); im Snapshot.
Jedes Ereignis wird in `FIELDS` (und, wo genannt, `SNAPSHOT_KINDS`) eingetragen; Tests prüfen, dass kein
anderes Feld durchgeht.

## 5. Not-Aus, Sichtbarkeit, Audit
- Jeder lange Werkzeuglauf prüft den Not-Aus (ADR-018) und bricht ab. Für den `input`-Server gilt
  der Mechanismus aus Block D (Prozess beenden plus Marke vor jedem Schritt).
- Das HUD zeigt Augensymbol (Bildschirm lesen), Rahmen (Eingabe läuft) und Warnungen (`alert`).
  Neue Ereignisse tragen nur feste Felder (wie die bisherigen, inhaltsfrei von Bauart).
- Audit: unverändert, nur Name, Klasse, Entscheidung, Ergebnis.

## 6. Tests
Je Nummer Tests mit der Attrappe (Linux und Windows in der CI), darunter: Pfadausbruch, Sperrliste,
Schalter aus, Not-Aus mitten in `run_steps`, Policy-Klasse jedes Werkzeugs, kein Inhalt im Audit/Log,
Auswahl-Embedding findet die Werkzeuge. Echte Windows-Wirkung (Lautstärke, Fenster, Maus,
Energie) prüft nur Master am PC, mit einer eigenen Anleitung `docs/ANLEITUNG-PC.md`.

## 7. Entscheidungen von Master (29.11.)
1. **Bildschirm verstehen (M4.6):** OCR zuerst über die in Windows eingebaute Texterkennung
   (Windows.Media.Ocr, kleine WinRT-Anbindung), ein Bildmodell kommt später und nur, wenn Master es
   will (die RX 570 beschleunigt Ollama nicht; auf dem Prozessor wären es Zehnersekunden pro Bild).
   Voraussichtliche neue Abhängigkeiten, nur für Windows: ein WinRT-Paket für die OCR (`winrt-Windows.Media.Ocr`
   und Verwandte) und `mss` oder eine Aufnahme per ctypes/BitBlt für den Bildschirm; `pynput` ist für die
   Stimme schon im Projekt. Ich lege die genauen Pakete mit Version vor dem Bau zur Freigabe vor. Die
   Windows-OCR braucht installierte Sprachpakete; ohne Deutsch-Paket erkennt sie kein Deutsch. Das steht in
   der Anleitung und `jarvis doctor` meldet es.
2. **Bestätigung per Stimme auch für Eingabefolgen und Herunterfahren.** Das ändert ADR-023
   (bisher nur WRITE_REVERSIBLE) und schwächt die Sicherheit; Master hat es bewusst gewählt. Damit es
   sich auf den vorhandenen Code abbilden lässt und nicht grenzenlos wird (Prüfrunde 2, Funde 2, 3, 5, 6, 9):
   (a) Neuer ADR-025 hält die Änderung und das Restrisiko fest (die Stimmerkennung M2.9 schützt nicht
   gegen Aufnahmen).
   (b) **Wer per Stimme bestätigen darf, entscheidet das Werkzeug, nicht nur die Risikoklasse:** neue
   Marke `voice_confirm = true` je Werkzeug in `jarvis.toml` (Standard aus; gesetzt für Herunterfahren,
   Neustart, Ruhezustand, `run_steps`, App schließen; nie für `kill_app` und Datei-Verschieben). Der Hub
   schreibt beim Anlegen der Rückfrage das Feld `voice_allowed` in `ConfirmRequest`; es ist nur wahr,
   wenn die Marke gesetzt ist **und** in derselben Anfrage kein Fremdinhalt gelesen wurde (Punkt 2d).
   `/v1/confirm` im Core prüft `voice_allowed` statt `risk != "WRITE_REVERSIBLE"`; der Sprachclient
   folgt dem Feld nur. Tests auf beiden Seiten.
   (c) **Phrase und Frist wie im Code:** der Sprachclient kennt die feste Phrase "ja, bestätigt" und ein
   Hörfenster von 10 Sekunden (`CONFIRM_SECONDS`). Für IRREVERSIBLE kommt ein eigener Befehl hinzu
   ("ja, ausführen", neues `Command`), bloßes "ja, bestätigt" gilt dafür nicht. `ConfirmRequest` bekommt
   einen Zeitstempel, `/v1/confirm` lehnt eine Stimmantwort ab, die älter als 30 Sekunden nach dem
   Vorlesen ist; der Core setzt die Frist durch, nicht nur der Client.
   (d) **Fremdinhalt-Merker:** ein ContextVar je Anfrage (nicht `confirm_local_writes`, das gilt für
   einen ganzen Hub-Lauf) plus eine Servermarke `fremdinhalt = true` in `jarvis.toml` für `screen`,
   `files`, Zwischenablage und `web_search`. Wurde in der Anfrage Fremdinhalt geliefert, ist
   `voice_allowed` falsch und netzfähige Werkzeuge verlangen Rückfrage (Abschnitt 2).
   (e) IRREVERSIBLE per Stimme nur, wenn die Stimmerkennung aktiv ist und genau diese Antwort Master
   zuordnet; sonst am Bildschirm.
   (f) **Vorlesen der Vorschau:** Zielfenster und Schritte in Worten ("Im Fenster Browser: Klick auf
   Senden, Text mit 120 Zeichen eintippen, Enter"), keine Koordinaten, getippter Text wird nie
   vorgelesen, nur seine Länge. Ist die Vorschau nicht in Worten fassbar, gilt `voice_allowed` falsch.
   (g) **Audit:** der Weg ("voice" oder "screen") wird protokolliert, nie der Inhalt. Dafür gibt
   `resolve()` des Brokers den Weg weiter und `_execute` im Hub schreibt ihn in den Audit-Eintrag
   (kleiner Eingriff in Broker und Hub, mit Test).
3. **Apps:** alle Apps aus dem Startmenü. Umsetzung ohne Freiheit für das Modell: JARVIS liest das
   Startmenü (Verknüpfungen für alle Benutzer und für Master, dazu Store-Apps über ihre
   App-Kennung; Store-Apps sind eingeschlossen) als Verzeichnis, das Modell nennt nur den Namen.
   Bei mehreren Treffern fragt JARVIS nach, bei keinem Treffer sagt es "nicht gefunden". **Das Ziel
   wird erst beim Start aufgelöst, und die Sperrliste gilt für das aufgelöste Ziel, nicht für den
   Namen** (ein Installer kann Verknüpfungen mit beliebigem Namen ablegen): fest gesperrt sind
   `powershell`, `pwsh`, `cmd`, `wscript`, `cscript`, `mshta`, `rundll32`, `regsvr32`, `msiexec`, `reg`,
   `schtasks`, Registrierungs- und Aufgabenplaner, dazu eigene Einträge in `[pc] apps_gesperrt`.
   Verknüpfungen mit eingebauten Argumenten (Profil-Verknüpfungen, Steam-Spiele) starten mit diesen
   Argumenten, solange das Ziel nicht gesperrt ist; eigene Argumente des Modells gibt es nie. Abgrenzung
   zu Abschnitt 3: das Öffnen von Dateien lehnt `.lnk` ab, das Starten von Apps nutzt sie nur aus dem
   Startmenü-Verzeichnis.
4. **Warnungen vorlesen:** die Stimme meldet aktiv, einmal je Warnung, das HUD zeigt sie auch (Vorschlag
   so übernommen, Master widerspricht nicht).
5. **M4.14:** wie beschrieben ohne Buchstaben; Freigabepunkt nach Block C.

## 8. Risiken
- Mein Entwicklungsrechner ist Linux: die Windows-Teile sind in der CI nur mit Attrappe und einem
  Rauchtest auf `windows-latest` geprüft (echte Win32-Aufrufe ohne Wirkung, etwa Fenster auflisten oder
  Lautstärke lesen); Fehler zeigen sich erst auf Masters PC. Deshalb pro Block eine Testanleitung.
- Masters PC ist ein Desktop: Akku und Helligkeit gibt es dort nicht, JARVIS sagt das ehrlich.
- Maus- und Tastatursteuerung kann Schaden anrichten (falsches Fenster im Fokus). Gegenmittel: Vorschau,
  Folge höchstens 10 Schritte, Fenster-Titelprüfung vor dem Tippen, Not-Aus, Failsafe-Ecke.
- Screen-Lesen könnte vertrauliche Inhalte ins Modell geben: Schalter aus als Standard, Sperrliste,
  nur lokales Modell, kein Speichern ohne Auftrag.
- Kleine Modelle wählen bei vielen neuen Werkzeugen schlechter: Auswahl je Anfrage (M1.4) ist da,
  zusätzlich werden die vier Server nur gestartet, wenn sie in `jarvis.toml` eingeschaltet sind.

## 9. Aufwand und Zeit
14 Nummern in vier Blöcken, grob 7 bis 10 Nächte plus Masters Tests am PC (Block C und D brauchen
echten Bildschirm, Block D besonders genaue Tests). Block D hat einen eigenen Freigabepunkt: nach
Block C entscheidet Master, ob Maus/Tastatur und Vormachen gebaut werden.

## 10. Prüfergebnis
**Runde 1 (Opus, 29.11.):** Überarbeitung nötig. 17 Funde (5 hoch, 9 mittel, 3 niedrig), alle
übernommen: Not-Aus für Server (Fund 1, Abschnitt Block D), Hub-Erweiterungen Sperre je Server und
Fremdinhalt-Regel (2, 3, Abschnitt 2), Datei-öffnen-Endungsliste (4), Rechte der Eingabefolge und
Stimm-Bestätigung (5, Abschnitt 3 und 7, von Master anders entschieden als vorgeschlagen), Diagnose in der Hardware-Schicht (6), Timer-Grenzen (7),
Aufnahme-Hook begrenzt (8), Passwortfeld ehrlich "bestmöglich" (9), Schalter und Lesezustand getrennt,
Fensterliste hinter Schalter (10), Ereignistabelle (11, Abschnitt 4a), Hardware und Windows-OCR (12),
Failsafe, DPI, UIPI, keine Adminrechte (13), Weckzeit-Aufgabe (14), `kill_app` und Vorschau (15),
Tabelle ergänzt (16), 7 bis 10 Nächte und Freigabepunkt Block D (17).
**Masters Entscheidungen 29.11.:** OCR zuerst; Stimme darf auch für Eingabefolgen und Herunterfahren bestätigen; alle Startmenü-Apps. Plan danach angepasst.
**Runde 2 (Opus, 29.11.):** Überarbeitung nötig, 10 Funde (4 hoch, 4 mittel, 2 niedrig; Opus: keine dritte Runde nötig, wenn umgesetzt). Eingearbeitet: Widersprüche in Block B, Block D und Tabelle beseitigt (1); Phrase und Frist am echten Code ausgerichtet (2); Stimmerlaubnis je Werkzeug mit `voice_allowed` im Core (3); Fremdinhalt-Merker je Anfrage (4); Stimmerkennung für IRREVERSIBLE (5); Vorschau in Worten, kein Tipptext (6); Startmenü-Ziel erst beim Start auflösen, Sperrliste auf das Ziel, Store-Apps (7); Windows-OCR-Sprachpakete und Pakete benannt (8); Audit-Weg im Broker (9); Abgrenzung `.lnk` (10).
**Stand:** zwei Runden sind durch. Block A wurde auf Masters Wort schon gebaut (Abschnitt 11), Block B bis D warten auf sein Okay.

## 11. Umsetzung Block A (gebaut 29.11. abends)
Master hat am 29.11. Block A freigegeben ("Ja, Block A bauen und pushen") und für die Nacht
gesagt: weiterbauen, am Ende pushen, um 7:30 Uhr berichten. Gebaut wurde Block A so, mit diesen
Abweichungen vom Entwurf oben:
- **M4.9:** eigener kleiner Server `system` (`system_status`, `convert_units`) statt im `pc`-Server.
  Er ist systemneutral und braucht keinen `OsAdapter`; der `pc`-Server (M4.1) bleibt für Windows.
- **M4.10:** Schwellen und Warntexte an einer Stelle (`mcp_servers/system/monitor.py`), genutzt von
  Werkzeug, HUD-Kachel und Diagnose. Laufwerk gilt erst als voll unter 10 % UND unter 5 GB frei.
  Noch nicht gebaut: der Wächter mit Ereignis `alert` und das Vorlesen (Entscheidung 4 offen).
- **M4.12:** die Prüfungen liegen in `agent/diagnose.py` (nicht in `hardware`), weil sie den Hub
  brauchen; `cli` und Agent nutzen sie beide, der Agent importiert nichts aus `cli`. Auslöser
  "Jarvis, Diagnose" / `/diagnose` läuft ohne Modell statt als READ-Werkzeug: es antwortet auch,
  wenn das Modell das Problem ist. iCloud und Notion werden noch nicht angefragt.
- **M4.13:** Timer mit Sekunden; der Wächter fragt alle 5 statt 20 Sekunden (lokale Datei, Audit
  nur bei Zustellung). Timer stehen NICHT in der Aufgabenliste (Spalte `kind`) und sind nach dem
  Klingeln erledigt. Das HUD spielt einen Alarmton; vorlesen kann der Sprachclient sie noch nicht.
  Währungen und Zeitzonen fehlen noch.

## 12. Umsetzung Block B (gebaut in der Nacht zum 30.11.)
Master hat für die Nacht "weiterbauen" gesagt; gebaut wurde nur, was ohne neue Pakete und ohne
neue Hub-Regeln geht. Server `pc` und `files` nach Abschnitt 3, standardmäßig aus.
- **M4.1/M4.2:** `OsAdapter` mit Windows-Umsetzung (ctypes, psutil, shutdown.exe, rundll32,
  PowerShell) und Attrappe. Apps aus `--app NAME=ZIEL|PROZESS.exe`; geöffnet wird wie per
  Doppelklick (`os.startfile`), nie als Befehlszeile. `close_app` WRITE_REVERSIBLE (WM_CLOSE),
  `kill_app` IRREVERSIBLE.
- **M4.2 nach Masters Entscheidung (Abschnitt 7, Punkt 3):** Apps aus dem Startmenü. Der
  Adapter liest bei jedem Aufruf neu die Verknüpfungen (alle Benutzer und Master, Ziel über
  WScript.Shell) und die Store-Apps (`Get-StartApps`, App-Kennung mit "!"), per PowerShell ohne
  neues Paket. Treffer: erst gleicher Name, sonst alle Wörter im Namen; mehrere ergeben
  `grund="ambiguous"` mit `treffer`. Sperrliste auf das aufgelöste Ziel (Programmname,
  Skript-Endungen, Terminal/PowerShell als Store-App) plus `--gesperrt`. Deinstallations-Einträge
  sind ausgeblendet. Store-Apps lassen sich nicht über JARVIS schließen (kein Programmname).
- **M4.10 nach Masters Entscheidung (Abschnitt 7, Punkt 4):** Warnungen kommen von selbst über
  den vorhandenen Erinnerungsweg: der Server `system` hat das interne Werkzeug `take_warnings`
  (`reminders = "take_warnings"`), misst höchstens einmal je Minute und meldet jede Warnung einmal,
  wieder erst nach 10 Minuten ohne sie. Kein eigener Wächter, kein zweites Ereignis.
- **Punkt 2 (Stimm-Bestätigung) gebaut nach ADR-025:** `voice_confirm` je Werkzeug,
  `voice_allowed` in der Rückfrage, Prüfung in `/v1/confirm` (Phrase "ausfuehren" für
  IRREVERSIBLE, Frist 45 s ab Anlegen statt 30 s ab Vorlesen, weil der Core das Ende des Vorlesens
  nicht kennt), Fremdinhalt-Merker `RequestGuard` mit Servermarke `fremdinhalt`, Weg im Audit als
  `CONFIRMED_VOICE`. Vorschau von Eingabefolgen in Worten: gebaut mit M4.7.
- **Block C (30.11.):** Schalter `screen_enabled` im Hub (nur Arbeitsspeicher), `POST /v1/screen`
  (an nur von localhost, aus von überall), Ereignis `screen_switch`, "Bildschirm aus" ohne Modell,
  Not-Aus schaltet aus. Tray-Eintrag und Strg+Alt+B in der Desktop-App; die Oberfläche darf nur
  ausschalten. Fremdinhalt-Regel: Servermarke `netz` (Wetter, Websuche, Notion) verlangt nach
  Fremdinhalt eine Rückfrage. Server `screen`: `list_windows`, `read_screen` (Windows-OCR),
  `take_screenshot` (PNG mit zlib, ohne `mss`). Abweichung: Bilder werden nicht im Speicher
  gehalten, `take_screenshot` speichert immer, weil das lokale Textmodell ein Bild im Speicher
  nicht nutzen kann. Ein Bereich (Rechteck) fehlt noch, es gibt Fenster und ganzen Bildschirm.
  Das Feld von `screen_switch` heißt `on` (wie bei `mic` und `screen_read`), nicht `an`.
- **M4.7 (30.11.):** Server `input` mit `run_steps(fenster, schritte)`. Abweichung: das Modell
  nennt das Fenster (Teil des Titels), JARVIS holt es nach vorne und bedient nur dieses; sonst
  träfe die Eingabe nach einer Bestätigung am Bildschirm das HUD. Koordinaten sind relativ zum
  Fenster und müssen darin liegen. Gesperrt sind zusätzlich zur Bildschirm-Sperrliste Fenster mit
  "JARVIS" im Titel und Fenster von Konsolen, Explorer, Registrierung und Task-Manager (nach
  Programmname). Not-Aus: der Core schreibt `~/.jarvis/not-aus` (nur wenn ein Server
  `eingabe = true` hat) und bricht die Anfrage ab, was den Server-Prozess beendet; der Server
  prüft vor jedem Schritt, ob die Marke seit Beginn seiner Folge neu ist. `input_active` trägt nur
  `on` (Beginn und Ende des Aufrufs); Schrittzähler gibt es nicht, weil der Hub die Schritte
  nicht sieht. Die Folge wird einmal als Ganzes bestätigt.
- **M4.14 (30.11.):** Aufnahme als eigener Prozess `python -m mcp_servers.input.record`, den der
  Core auf `POST /v1/recording` startet (an nur von localhost: Tray "Vormachen" oder Strg+Alt+R)
  und über stdin beendet; Not-Aus beendet ihn hart und verwirft. Abweichungen: ein Ablauf gehört
  zu EINEM Fenster und hat höchstens 10 Schritte, weil er über `run_steps` abgespielt wird;
  Eingaben in anderen Fenstern werden nicht aufgenommen, nur gezählt (statt Fensterwechsel
  aufzuzeichnen). Strg+Alt+Buchstabe gilt als Tippen (AltGr). Beim Abspielen genügt der
  Programmteil des Titels ("... - Editor"), wenn das alte Dokument nicht mehr offen ist.
  Namen: "Ablauf <Datum Uhrzeit>", umbenennen per `rename_flow`.
- **M4.4 Zwischenablage lesen (30.11.):** `read_clipboard` im Server `screen`, nicht in `pc`:
  die Marke `fremdinhalt` gilt je Server, und `pc` damit zu markieren, nähme nach jedem
  App-Start die Bestätigung per Stimme weg. So gilt außerdem der Bildschirm-Schalter.
- **M4.3:** Server `files` mit `--ordner`; suchen, öffnen (Endungsliste), verschieben und nach Art
  sortieren (Vorschau, nie überschreiben). Dateiinhalte werden bewusst NICHT gelesen, bis die
  Fremdinhalt-Regel (Abschnitt 2) gebaut ist.
- **M4.4 teilweise:** Fenster im Vordergrund ordnen (die Fensterliste mit Titeln kommt mit dem
  Schalter aus Block C), Lautstärke stufenweise über Medientasten, Helligkeit über WMI (nur Laptop),
  Zwischenablage nur setzen. Offen: Zwischenablage lesen, Lautstärke in Prozent.
- **M4.11 teilweise:** sperren (WRITE_LOCAL), Energiesparen (WRITE_REVERSIBLE), Herunterfahren und
  Neustart (IRREVERSIBLE, Frist 30 bis 3600 s, `cancel_shutdown`). Der Not-Aus bricht ein angekündigtes Herunterfahren mit ab
  (`hardware/power.py`). Wecken (30.11.): `set_wake` (WRITE_REVERSIBLE, Vorschau
  `preview_set_wake`) legt `\JARVIS\Wecken` im Aufgabenplaner unter dem eigenen Konto an
  (WakeToRun, StartWhenAvailable); die Aufgabe ruft `schtasks /Delete` auf sich selbst auf, räumt
  also beim Wecken oder beim nächsten Start auf (Fund 14). `cancel_wake` löscht sie früher.
  Verweigert Windows den Zugriff, sagt JARVIS das (Code 5) und ändert nichts. Voraussetzung:
  "Zeitgeber zur Aktivierung zulassen" in den Energieoptionen.
- **M4.13 Nachtrag:** Der Sprachclient hört `/v1/events` und liest fällige Timer, Wecker und
  Erinnerungen vor. Er wartet höchstens eine Minute auf eine Pause und unterbricht nie eine Antwort.
