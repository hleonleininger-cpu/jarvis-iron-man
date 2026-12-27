# ADR-049: Offene Rückfragen überdauern einen Neustart, Anfragen haben eine Nummer

**Status:** gebaut als Schritt S3 aus ADR-046 (Kriterien 6 und 16, Befunde A14 und A17).
Nur automatisch geprüft, an keinem Gerät. ADR-046 liegt auf `claude/m14-team`.

## Entscheidung
Alles hier ist nur strenger als vorher. Nichts läuft ohne Client weiter, nichts wird nachgeholt.

- Speicher: eine Datei `<data_dir>/rueckfragen.json`, atomar geschrieben wie `heartbeat.json`.
  Kein zweites State-System: Die offene Frage selbst bleibt der `ConfirmationBroker`; die Datei hält
  nur fest, was war. Aus ihr wird nie etwas ausgeführt.
- Inhalt: ID, Werkzeugname, Risikoklasse, "nur am Gerät", Zeit, Stand. Nie Vorschau, Frage,
  Argumente oder Nachrichtentext. Anfrage-Nummern stehen nur als SHA-256 darin.
- Nur der Server nutzt sie. `jarvis chat` fragt wie bisher im Arbeitsspeicher.
- Stand: `offen`, `beantwortet`, `abgelaufen` (Zeitgrenze), `abgebrochen` (Verbindung weg, Stopp,
  Not-Aus, sauberes Ende des Servers), `neustart` (beim Laden noch offen).
- Ein Ja auf eine verfallene Frage führt nichts aus: `410` mit dem Satz, dass nichts ausgeführt
  wurde. Zusätzlich zur Zeitgrenze des Zeitgebers gilt die Wanduhr: Nach einem Ruhezustand zählt
  ein spätes Ja nicht.
- Sichtbarkeit: `GET /v1/confirm` liefert offene und erledigte Fragen mit `antwort_noetig`. Ein neu
  verbundener Zuhörer an `/v1/events` bekommt für Fragen, die in der letzten Stunde verfallen sind,
  `confirm_done` mit `veraltet`; die Web-Oberfläche sagt das dazu. Fragen mit Bildschirm- oder
  Kamerabezug sieht nur das Gerät selbst.
- Anfrage-Nummer: `request_id` (8 bis 64 Zeichen, `A-Za-z0-9_-`) in `/v1/chat` und `/v1/ask`,
  freiwillig. Dieselbe Nummer läuft nur einmal, auch nach einem Neustart; die Wiederholung bekommt
  einen festen Satz und `doppelt`. Die Nummer wird gespeichert, bevor etwas läuft. Klappt das nicht,
  antwortet der Core mit `503` und führt nichts aus. Auch eine abgebrochene oder fehlgeschlagene
  Anfrage läuft unter derselben Nummer nicht noch einmal (ein Teil kann schon geschehen sein).

## Grenzen
- Kein Client schickt heute eine Nummer (Sprache, HUD, Web, Telegram, Discord, Kurzbefehle). Der
  Schutz wirkt erst, wenn S4 oder ein Client sie setzt.
- Nach einem Neustart ist der Wortlaut der Frage weg; man sieht nur, welches Werkzeug betroffen war.
  Ihn zu speichern hieße, Mail- oder Bildschirminhalt auf die Platte zu legen.
- Nummern werden 24 Stunden und höchstens 1000 Stück behalten, Fragen 24 Stunden und höchstens 50.
  Danach liefe eine Wiederholung wieder.
- Ein `beantwortet` sagt nicht, ob die Aktion nach dem Ja noch ganz ausgeführt wurde.
- HUD und Sprachclient zeigen den Hinweis "veraltet" nicht: Das HUD schließt die Karte, der
  Sprachclient sagt wie bisher "bitte am Bildschirm".
- Gesprächsverlauf bleibt im Arbeitsspeicher (ADR-009); Kriterium 5 ist damit nur teilweise bedient.
- Die Datei ist nicht Teil der Sicherung.
