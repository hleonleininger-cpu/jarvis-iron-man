# ADR-035: Cloud-Modell von NVIDIA als Hauptmodell, lokal als Rückfall

**Status:** akzeptiert (Masters Entscheidung vom 23.12.2026). Ändert ADR-003 ("Keine
Cloud-Modelle") und ADR-021 (Cloud nur je Aufgabe und ohne private Daten), beide nur für den Fall
`[cloud] main = true`.

## Kontext
Freie Fragen ans lokale 4B-Modell mit Werkzeugen dauern auf dem PC 30 bis 50 s, und die Antworten
sind oft schwach. Master will ein Modell über `https://integrate.api.nvidia.com/v1`
(`nvidia/nemotron-3.5-lightning-30b-a3b`, laut Anbieter Deutsch und Werkzeugaufrufe).

Masters Entscheidung: Alles darf an NVIDIA, auch Kalender, Notizen, Gedächtnis und Verlauf; er
weiß, dass der kostenlose Testzugang Eingaben und Antworten speichert. Nachtrag vom selben Tag,
auf Vorschlag: **Mail-Inhalte bleiben lokal.** Die Testbedingungen von NVIDIA (Stand 23.12.)
verlangen Volljährigkeit, untersagen personenbezogene und vertrauliche Daten, erlauben die Nutzung
der Inhalte zur Verbesserung der Modelle und schließen Produktivbetrieb aus. Konto und Schlüssel
legt deshalb eine volljährige Person an.

## Entscheidung
- Aus, solange `[cloud] enabled = true`, `main = true`, `provider`, `model`, `base_url` (nur
  https) und der Schlüssel im Schlüsselbund nicht alle vorliegen. Schlüssel nur per
  `jarvis secrets set cloud_api_key`, nie in Datei, Chat oder Log.
- Das Cloud-Modell beantwortet Gespräche aus HUD, Sprache, Kommandozeile und iPhone, mit
  Werkzeugen und Verlauf. Feste Befehle laufen weiter ohne Modell. Evals, Nachtschicht, Planer und
  Sub-Agenten bleiben lokal.
- **Rückfall:** Antwortet der Anbieter nicht (Fehler, 30 s Zeit), übernimmt das lokale Modell;
  Master bekommt das einmal gesagt.
- **Mail bleibt lokal**, abgesichert durch den Aufbau:
  - Fragen mit Mail-Bezug und Folgefragen in den 5 Minuten danach beantwortet das lokale Modell.
  - Dem Cloud-Modell werden Mail-Werkzeuge nicht angeboten, und der Hub lehnt ihren Aufruf ab.
  - Mail-Runden werden nie in den Verlauf für das Cloud-Modell gelegt.
- Rückfragen, Zahlungssperre, Not-Aus, Audit ohne Inhalt und "Fremdtext ist nie ein Befehl"
  gelten unverändert. `/cloud <Frage>` bleibt, wie in ADR-021 beschrieben.
- Sichtbar: HUD, Web-Oberfläche und Kommandozeile zeigen, welches Modell geantwortet hat; das
  Audit nennt es je Anfrage.

## Folgen und Grenzen
- Gespräche verlassen das Gerät. Ohne Internet antwortet das lokale Modell.
- Die Mail-Regel erkennt Mail-Werkzeuge und Mail-Fragen, keine Mail-Texte auf anderem Weg: eine
  im Browser oder auf dem Bildschirm offene Webmail, oder etwas, das Master aus einer Mail ins
  Gedächtnis oder in den Kalender übernehmen lässt, geht mit an den Anbieter.
- Anders als bei `/cloud` geht auch Gesprochenes an den Anbieter; fremdes Audio kann Befehle
  tragen. Schreibende Werkzeuge fragen weiter nach.

## Nachtrag 23.12.2026: Bildschirminhalt

Auf dem Bildschirm, in der Zwischenablage und in Fenstertiteln kann eine Mail stehen. Die Werkzeuge
`read_screen`, `read_clipboard` und `list_windows` gibt es deshalb nur für das lokale Modell, und
Fragen nach Bildschirm, Ablage oder Fenstern gehen direkt dorthin.
