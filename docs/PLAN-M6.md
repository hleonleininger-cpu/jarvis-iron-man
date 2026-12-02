# Plan M6 – Leben

Stand: 1.12.2026, Entwurf, überarbeitet nach Prüfrunde 1 (Abschnitt 9). Maßgeblich: `docs/MASTERAUFTRAG.md` (Abschnitte 6 und 7),
`docs/CHECKLISTE.md` (M6, 11 Nummern, davon M6.1 bis M6.3 schon gebaut), `docs/STAND.md`. Nach Masters
Regel: Plan schreiben, von Opus aus Masters Sicht prüfen lassen (höchstens zwei Runden), gebaut wird
erst nach Masters Okay. Dieser Plan baut nichts.

## 1. Ziel und Maßstab
JARVIS kennt Masters Alltag mit echten Daten: Kalender und Notion (stehen), dazu Mail, Aufgaben,
Gewohnheiten, feste Befehle für den Tagesablauf (Status, Now, Focus, Suit Up, Arc Reactor), Modi für
Spiel, Training und Schule, Zielverfolgung aus Notion "Olympus", Diktat von Nachrichten und
Musiksteuerung. Lesen ist frei. Schreiben, Senden, Ändern brauchen Masters Ja im Einzelfall (Auftrag
Abschnitt 6). Private Daten verlassen den PC nicht.

Nicht Teil von M6: Mails oder Nachrichten ohne Bestätigung senden, Konten anlegen, Zahlungen,
Notion ändern oder löschen (gibt es absichtlich nicht), Proaktives von sich aus (M7).

## 2. Offene Fragen an Master (Antworten bestimmen den Umfang)
1. **Mail (M6.4):** welches Konto? **iCloud-Mail** zählt als "iCloud" und ist durch den Auftrag
   (Abschnitt 6: ins Netz gehen Wetter, Websuche, iCloud, Notion) gedeckt, Apple-ID und App-Passwort
   liegen schon im Schlüsselbund-Muster des Kalenders. **Gmail oder ein anderes Konto** wäre ein
   weiterer externer Dienst und braucht eine datierte Änderung von MASTERAUFTRAG Abschnitt 6 (wie am
   15.11. bei den Secrets), also Masters ausdrückliche Zusage. Zugang für beide per IMAP/SMTP mit
   Standardbibliothek, keine neue Abhängigkeit; nur TLS (993/465) mit Zertifikatsprüfung; Server und
   Adresse stehen fest in `jarvis.toml`, nie vom Modell; `jarvis secrets set mail`.
2. **Musik (M6.11):** Spotify-Konto (Web-API, Cloud-Dienst, Anmeldung, Premium) oder lokal über
   Medientasten (Play/Pause/Weiter/Zurück, Lautstärke; wie `volume` im `OsAdapter`, per `ctypes`, ohne
   Konto und ohne Paket)? Vorschlag: lokal. "Was läuft gerade" über die Windows-Mediensitzung braucht
   WinRT und damit eine neue Abhängigkeit; sie wird nur nach Masters Freigabe gebaut, sonst gestrichen.
3. **Befehle und Modi (M6.7, M6.8):** Die Namen stehen in der Checkliste, die genauen Abläufe nicht.
   Vorschlag unten in Abschnitt 4; Master korrigiert, was nicht stimmt.
4. **Notion und Kalender als Fremdinhalt:** im Code tragen beide keine Marke `fremdinhalt`. Setzt man
   sie (richtig, ein Eintrag kann Anweisungen enthalten), fällt danach die Stimm-Bestätigung weg und
   Netzwerkzeuge fragen nach, sobald ein Termin oder eine Seite gelesen wurde. Das ist eine
   Verhaltensänderung für M0 bis M3; Vorschlag: ja, mit Test, Master bestätigt.
5. **Zielverfolgung (M6.9):** "selbstständig vorantreiben" widerspricht der Regel "Schreiben nur mit
   Bestätigung". Vorschlag: JARVIS liest die Ziele aus Olympus, rechnet den Fortschritt aus Kalender und
   Aufgaben, schlägt den nächsten Schritt vor und legt auf Ja Aufgaben an; nichts läuft ohne Ja.

## 3. Bestehendes, das genutzt wird (kein zweites System)
- `notes` (SQLite, Erinnerungen, Timer), `calendar` (iCloud CalDAV), `notion` (lesen, anlegen), `memory`,
  `system`, `pc`, `web`, `projekte`: Hub, Risikoklassen aus `jarvis.toml`, Policy, Audit ohne Inhalt.
- Befehle im Core-Dienst: `/plan`, `/team`, `/diagnose` laufen heute über eine Kette von Prüfungen in
  `service._run`, je ein Modul mit Phrasenliste (Vorbild `agent/diagnose.py`, `is_diagnose_request`).
  Neu: ein Modul `agent/befehle.py` nach demselben Muster mit einem einzigen Prüfpunkt in `_run`,
  kein neuer Mechanismus. Datenweg: `hub.read_tool` (nur READ, mit Policy und Audit) und die Sammler
  in `agent/tiles.py` (System, Termine, Aufgaben) werden wiederverwendet, nichts doppelt.
- StatusBus-Ereignisse mit festen Feldern; neue Modi brauchen ein Ereignis `mode` (nur Name).

## 4. Blöcke (je Block: Commit, Tests, Anleitung, Prüfrunde nur bei Sicherheitsrelevantem)
**Block A – Aufgaben, Gewohnheiten, Befehle** (M6.5, M6.6, M6.7)
- M6.5 Aufgabenverwaltung: `notes` hat Aufgaben mit Fälligkeit und Erinnerung. Neu: Priorität, Projekt-
  oder Kategorie-Feld, Wiederholung (täglich, wöchentlich), Verschieben, Sammelansicht "offen heute /
  diese Woche / überfällig", Spalten per `ALTER TABLE ADD COLUMN` in `NoteStore.__init__` (Migration einer alten Datei mit Test). Wiederholung heißt: beim Erledigen entsteht die nächste Instanz (eigentliche Arbeit). Wenige Werkzeuge mit Parametern statt vieler neuer, damit das Profil S die Auswahl nicht verschlechtert. Schreibende
  Werkzeuge bleiben WRITE_LOCAL wie bisher, Löschen gibt es nicht (nur erledigt).
- M6.6 Gewohnheiten: Tabellen `habits` und `habit_log` per `CREATE TABLE IF NOT EXISTS` in derselben Datei (kein zweites State-System);
  Werkzeuge anlegen, abhaken, Serie (Streak), Wochenübersicht, "wieder angefangen".
- M6.7 Befehle ohne Modell (schnell, deterministisch, Antwort aus echten Daten):
  - **Status**: Systemlast, Akku/Speicher, nächste Termine, offene Aufgaben, laufende Timer, Modus.
  - **Now**: was jetzt dran ist (laufender oder nächster Termin, überfällige Aufgabe, Gewohnheit des
    Tages) in einem Satz.
  - **Focus**: Fokus-Sitzung (Standard 25 Minuten) ist der vierte Modus `focus` aus Block B, nicht
    getrennt: gleiche Regeln, Ende per Befehl oder Timer. Die Kachel "Fokus" in `tiles.py` zeigt das
    aktive Projekt und bleibt davon unabhängig. Der Timer ist WRITE_LOCAL; die Befehle rufen ihn über
    einen neuen, schmalen internen Aufruf `call_internal_args` des Hubs auf (Policy, Audit, mit Test),
    denn `read_tool` kann nur READ und `call_internal` nimmt keine Argumente.
  - **Suit Up**: Tagesstart auf Zuruf: Termine, Wetter, offene Aufgaben, Gewohnheiten, Systemzustand,
    in höchstens fünf Sätzen. Öffnet keine Apps ohne Rückfrage. Das Morning Briefing (M7.5) nutzt später
    denselben Baustein, plant ihn aber selbst.
  - **Arc Reactor**: Kurzform von `/diagnose` (M4.12), ein Satz, keine zweite Diagnose.
  Auslösung per Sprache, `/status` usw. im Chat und Taste im HUD.

**Block B – Modi** (M6.8)
- Modi `match` (Spiel), `gym`, `school`, `focus` als benannte Profile in `jarvis.toml` (`[modi.match]`
  usw.). **Ein Modus ändert nur Einstellungen im Core, nie Rechte und nie den PC:** er darf die
  Werkzeugauswahl nur einschränken, nie erweitern; er schaltet Vorlesen/Meldungen leiser oder
  kürzer und ändert Anrede/Antwortlänge. Er unterdrückt nie Rückfragen, Not-Aus oder Warnungen
  (M4.10); stummgeschaltete Erinnerungen werden nachgereicht, nicht verworfen. Lautstärke ändern oder
  Programme schließen gehört nicht in einen Modus (nur auf Masters ausdrückliche Zusage, dann als
  eigener Werkzeugaufruf mit Rückfrage). Aktiver Modus liegt im Arbeitsspeicher, Standard `normal`.
  Neues Ereignis `mode` (Feld `name`) in `FIELDS` und `SNAPSHOT_KINDS`; HUD zeigt ihn. Verhalten:
  Match: nur Termin-Erinnerungen, leise; Gym: kurze Antworten, Timer; School: Kalender-/Aufgabenbezug,
  keine Unterhaltung; Focus: nur Wichtiges. Abgrenzung zu den Ruhezeiten von M7.4: Modi sind manuell,
  Ruhezeiten laufen später nach Uhr. Tests: Modus kann Werkzeuge nur verengen, Rückfragen bleiben,
  Ereignis trägt nur den Namen.

**Block C – Mail und Diktat** (M6.4, M6.10)
- **Reihenfolge:** M6.10 Diktat zuerst, es hängt nicht an der Mail.
- M6.10 Diktat: JARVIS formt gesprochenen Text zu einem Entwurf; Ergebnis nur lokal (Zwischenablage oder
  Notiz), gesendet wird nie. Mit Mail kommt später "als Mail-Entwurf ablegen".
- M6.4 Server `mail` (Regeln aus Frage 1): nur Text lesen; HTML wird zu Text, keine Bilder, keine
  Links nachladen, keine Anhänge in M6. Marken `fremdinhalt` und `netz`: nach dem Lesen einer Mail fragt
  JARVIS vor jeder weiteren Netzanfrage nach, auch vor der nächsten Mail (wie beim Websuche-Server).
  Sortieren in Ordner: WRITE_REVERSIBLE mit Rückfrage. Entwürfe schreiben: WRITE_REVERSIBLE; Entwürfe
  liegen per IMAP beim Anbieter, das heißt private Daten gehen an den Mailanbieter und stehen so in
  der Anleitung. **Senden:** `send_mail` verschickt nur einen vorhandenen Entwurf per ID
  (EXTERNAL_COMMUNICATION), nie ein vom Modell frisch formuliertes Ziel. Empfänger kommen von einer
  Liste, die Master in `jarvis.toml` pflegt, oder werden bei jeder Bestätigung am Bildschirm neu
  gezeigt und bestätigt. Pro Bestätigung genau eine Mail, höchstens fünf Empfänger; die Vorschau zeigt
  Empfänger, Cc, Bcc, Reply-To, Betreff, Text. **Neue Hub-Regel (ehrlich benannt, mit Test):** in einer
  Sitzung, in der schon Mailinhalt gelesen wurde, lehnt der Hub `send_mail` ab, solange Master nicht
  "neu" sagt (der Fremdinhalt-Merker gilt heute nur je Anfrage, der Mailtext bleibt aber im Verlauf der
  Sitzung stehen, Prüffund 1). Senden nie per Stimme. Löschen gibt es nicht.

**Block D – Zielverfolgung und Musik** (M6.9, M6.11)
- M6.9 wie Frage 5: nur Vorschlag und Anlegen mit Ja. Quelle Notion "Olympus" (lesen steht, noch
  ungetestet; das Schema der Seite lese ich erst beim Bau und passe die Auswertung daran an).
  Aufgaben gehören einem Ziel über das Feld Kategorie = Name des Ziels in `notes` (M6.5). Master
  bestätigt, dass "selbstständig" in der Checkliste so gemeint ist.
- M6.11 Musik wie Frage 2: lokale Mediensteuerung über Medientasten im `OsAdapter` (WRITE_LOCAL);
  "was läuft" und Spotify nur nach Masters Freigabe mit eigener Abhängigkeit.

## 5. Sicherheit
- Mailtexte, Notion-Seiten und Kalendereinträge sind Fremdinhalt (für Notion und Kalender heißt das, die Marke
  `fremdinhalt` wird erst mit Frage 4 gesetzt): JARVIS führt darin keine
  Anweisungen aus und nennt die Quelle. Nach Fremdinhalt verlangen Netzwerkwerkzeuge eine
  Rückfrage (Regel aus M4, Marke `netz`).
- Senden, Anlegen, Ändern: Vorschau, Rückfrage im Einzelfall, Audit mit Name und Ergebnis, nie Inhalt.
- Zugangsdaten im Schlüsselbund, nie im Repo, Log oder Audit. Kein Passwort im Chat.
- Modi und Befehle ändern keine Rechte. "Senden per Stimme" bleibt ausgeschlossen.

## 6. Tests
Je Nummer Tests mit Attrappen (IMAP/SMTP-Attrappe, SQLite-Migration mit alter Datei, Befehle gegen
feste Daten, Modi gegen Ereignisse). Echtes Mailkonto, Spotify und iCloud prüft nur Master am PC; je
Block eine Anleitung (T9 ff.). Evals-Aufgaben für Befehle.

## 7. Risiken
- Mail ist das heikelste Stück (Fremdinhalt, Senden, Konto-Zugang). Deshalb zuletzt mit eigener
  Prüfrunde und Senden nur am Bildschirm.
- Die Befehle und Modi sind teils Annahmen über Masters Wunsch; eine falsche Annahme kostet
  Nacharbeit. Deshalb Fragen 3 und die Befehlsliste vor dem Bau bestätigen lassen.
- Kleine Modelle wählen bei noch mehr Werkzeugen schlechter; die Befehle laufen darum ohne Modell.

## 8. Aufwand
Elf Nummern, drei bereits gebaut, acht offen: 6 bis 8 Nächte (Mail allein mit Prüfrunde 2 bis 3)
plus Masters Tests (Mailkonto,
Spotify/Medientasten, Modi im Alltag).

## 9. Prüfergebnis
**Runde 1 (Opus, 1.12.):** Überarbeitung nötig, 12 Funde (3 hoch, 7 mittel, 2 niedrig), alle
eingearbeitet: Empfängerregel und Sitzungssperre für `send_mail` (1), Netzfreigabe Mailkonto, TLS,
feste Server, Marken (2), Notion/Kalender als Fremdinhalt als Entscheidung (3, Frage 4), Mail-Lücken
(Anhänge, HTML, Bilder, Cc/Bcc, Entwürfe beim Anbieter) (4), `befehle.py` statt Tabelle (5), Datenweg
`read_tool`/`tiles` und `call_internal_args` (6), Modi ohne Rechte-Änderung und mit Ereignis (7), Focus
als Modus und Abgrenzung zu Kachel, M7.4, M7.5 (8), Zielzuordnung über Kategorie (9), Musik ohne WinRT
(10), notes-Migration (11), Diktat vor Mail und 6 bis 8 Nächte (12).
**Runde 2:** steht aus (Master entscheidet, ob sie nötig ist).

## Entscheidungen von Master (2.12.)
- Mail: iCloud (IMAP/SMTP, App-Passwort lokal, Senden nur von vorhandenen Entwürfen am Bildschirm).
- Notion und Kalender: Fremdinhalt (nie Befehl, Aktionen danach nur mit Rückfrage).
- M5.5: Playwright freigegeben (Version wählt die Nachtschicht, aktuelle stabile, im Bericht nennen).
- M6 darf gebaut werden. Zielverfolgung nur mit Ja je Ziel.
- Musik: Master wünscht Spotify. Offen: Spotify ist ein Cloud-Dienst und kollidiert mit ADR-003
  (nur localhost/Tailnet). Bis zur Klärung baut die Nachtschicht Musik nur lokal per Medientasten
  und lässt die Spotify-Anbindung aus. Nötig ist ein eigener ADR mit Ausnahme (nur Wiedergabe-
  Steuerung, keine Inhalte nach außen, Zugangsdaten nur lokal): Vorschlag steht in
  `docs/adr/ADR-026-spotify-wiedergabesteuerung.md`.

## Spotify als Block E (nur nach Freigabe von ADR-026)
Voraussetzung: Master gibt ADR-026 frei und ändert MASTERAUFTRAG Abschnitt 6 mit Datum. Dann, nach
M6.11 (lokal):
1. `mcp_servers/spotify/` nach dem Muster von `weather`/`websearch`: `auth.py` (PKCE, Rücksprung auf
   127.0.0.1, Token im Schlüsselbund), `client.py` (httpx2, feste Hosts), `server.py` (Werkzeuge
   `music_now`, `music_search`, `music_play`, `music_pause`, `music_next`, `music_prev`, `music_volume`).
2. Rechte in `jarvis.toml` je Werkzeug, `voice_confirm` für `music_play`, Attrappe `doubles/spotify.py`.
3. Tests: Hostsperre, Token nie in Log/Audit, Rechte, Ausfall und Nicht-Premium (Fehlermeldung statt
   Absturz), Rückfall auf Medientasten. Eval-Aufgabe.
4. `jarvis spotify login` (öffnet den Browser), Anleitung für Masters Entwickler-App. Aufwand etwa 1 Nacht.
Master testet die echte Anmeldung am PC.
