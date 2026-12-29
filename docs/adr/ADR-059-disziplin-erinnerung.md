# ADR-059: Disziplin-App in "Status" und als gesprochene Erinnerung

**Status:** gebaut, Erinnerung **ausgeschaltet** (`disziplin_stunden = 0`). Nur mit nachgestellter
App geprüft, an keinem Gerät. Setzt Masters Wunsch vom 28.12.2026 um.

## Entscheidung
- Die App bleibt die einzige Datenquelle. JARVIS liest `disziplin_lesen` (ziele) und
  `disziplin_heute` bei jedem Anlass neu und speichert keine Werte; `heartbeat.json` merkt nur,
  wann zuletzt erinnert wurde.
- "Status" nennt das Offene, sobald der Server eingerichtet ist, sonst bleibt "Status" wie bisher.
  Ist die App nicht lesbar, steht dort der Grund.
- Die Erinnerung läuft im vorhandenen Heartbeat: `[heartbeat] disziplin_stunden`, mit dessen
  Takt, Ruhezeit und Modus. Ist nichts offen oder `ziele` nicht lesbar, schweigt er.
- Sie geht nur an Sprachclients (`/v1/events?stimme=true`): nicht ans HUD, nicht ins
  Meldungsprotokoll fürs iPhone, nicht an ntfy. Ohne Zuhörer wird nichts nachgeholt.
- Offen heißt: Wasser und Lernen unter dem Ziel, Sport und Lesen nicht abgehakt, jede nicht
  erledigte Hausaufgabe (auch mit späterer Frist, höchstens drei genannt), ab 19 Uhr der
  Abendcheck.
- Hausaufgabentitel sind Fremdinhalt: nur vorgelesen und angezeigt, gekürzt, ohne Steuerzeichen.
  Ohne Modell, nicht im Gesprächsverlauf, nichts in Audit oder Log außer Werkzeugname und Ergebnis.

## Grenzen
- Ein Sprachclient mit altem Stand weist sich nicht aus und bekommt die Erinnerung nicht.
- Auch ein Sprachclient im Schlafmodus spricht sie, wie andere Meldungen (M4.13).
- "Zuhört" heißt verbunden, nicht: Master ist im Raum.
- Ist die Erinnerung an (`disziplin_stunden > 0`), entfällt der ältere Hausaufgaben-Hinweis des Heartbeats,
  auch „Neu in der Disziplin-App“. Sonst hörte Master dieselbe Aufgabe doppelt (Masters Wunsch, 28.12.).

## Nachtrag 30.12.2026: die App geht am PC mit auf
- Masters Wunsch vom 29.12.: Bei "Status" und bei der gesprochenen Erinnerung öffnet sich die App im
  Browser. `[heartbeat] disziplin_seite` nennt den Namen einer Seite des Servers `seiten`, die
  Adresse steht nur dort in `jarvis.toml`. Vorgabe leer, also aus.
- Kein neues Werkzeug und kein neues Recht: `open_site`, das auch "Öffne Netflix" nutzt. Es wird nur
  geöffnet, nichts geklickt und nichts in der App geändert.
- Die App geht bei jeder Erinnerung auf (Masters Korrektur vom 30.12.), zusammen mit "Status" aber
  höchstens alle 20 Minuten, damit sich keine Tabs stapeln. Nie in der Ruhezeit, nie nach dem Not-Aus bis zum Neustart, nie auf Anfragen vom Handy, über
  Telegram oder Discord. "Status" am Mac öffnet die App am PC, wenn dessen Core antwortet.
- Ob ein Tab schon offen ist, sieht JARVIS nicht. Nicht am Gerät geprüft.
