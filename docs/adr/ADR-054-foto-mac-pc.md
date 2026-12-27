# ADR-054: Foto vom Mac zum PC (ADR-047 Abschnitt 4, S8)

**Status:** gebaut, **ausgeschaltet**. Freigegeben: ADR-047, Freigaben vom 27.12.2026, Frage 6.
Frage 7 ist Nein: es wird **immer** gefragt. Geprüft mit echtem Server und Client; Kamera, Dialog
und Bildmodell waren Attrappen. An keinem Gerät.

## Entscheidung
- Braucht alles: `[geraete]` an, Recht `kamerabild`, `[geraete] bildmodell` (lokal, Ollama auf
  127.0.0.1) am PC und `[voice] kamera_an_pc` am Mac.
- Auslöser ist der Kamerasatz als Anfrage **vom Mac selbst**. Vom PC, iPhone, Telegram oder Discord
  wird nichts angefordert. Sätze mit "am PC" meinen weiter die PC-Kamera.
- Der PC fordert über den Strom aus ADR-053 genau ein Foto an: einmalige Nummer, an Gerät und
  `request_id` gebunden, 60 s. Der Mac prüft eigenen Schalter, eigene offene Anfrage und "noch kein
  Foto", fragt in einem Fenster (Vorgabe Nein, nicht per Stimme) und prüft danach erneut.
- `POST /v1/bild/{nummer}`: nur angefordert, nur dieses Gerät, einmal, höchstens 8 MB, nur JPEG
  (Anfangsbytes). Roher Body in den Arbeitsspeicher, keine Datei. `DELETE` heißt "Nein".
- Die Antwort geht nur an diese Anfrage: nicht in den Verlauf, an kein Gesprächsmodell, nie in die
  Cloud. Schrift im Bild löst nichts aus. Not-Aus und Widerruf beenden offene Anforderungen.
- Audit: `mac_foto`, Gerät, Entscheidung, Ergebnis. Nie Bild oder Antwort.

## Grenzen
- Das Fenster kommt vom Sprachclient; ohne ihn gibt es kein Foto.
- Nur der Kamerasatz, nicht "Blatt scannen" und nicht vom Modell selbst.
- Die Antwort steht wie jede Antwort kurz im Speicher für "Was hast du gesagt?" (nur am PC).
- Eine schon begonnene Aufnahme (etwa 1 s) läuft nach "Stopp" zu Ende; der PC weist sie ab.
