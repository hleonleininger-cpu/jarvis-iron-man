# Plan M5: Web und Wissen

Stand 30.11., Nachtschicht. Master hat am 30.11. um 22:05 das Go gegeben und die Pakete `pypdf` und
`youtube-transcript-api` freigegeben. Heute Nacht: M5.6, M5.4, M5.2, M5.9, M5.7, M5.3. M5.5
(Browser mit Playwright) folgt in der nächsten Nacht und braucht dann eine eigene Paket-Freigabe.
M5.1 (Websuche) und M5.8 (Wetter) stehen schon auf [~].

## 1. Grundsätze
- Alles Neue sind Werkzeuge in MCP-Servern, keine neue Schicht im Core. Policy, Audit (nur
  Werkzeugname), Not-Aus und Rückfragen bleiben, wie sie sind.
- Jeder Inhalt aus dem Netz, aus Dokumenten und aus Videos ist **Fremdinhalt** (`fremdinhalt =
  true`): danach kein Ja per Stimme und keine Netz-Werkzeuge ohne Rückfrage in derselben Anfrage
  (ADR-025, Fremdinhalt-Regel aus M4).
- Ins Netz geht nur, was Master ausgelöst oder eingerichtet hat: die Adresse, der Suchbegriff, die
  Video-Kennung. Nie Gesprächsverlauf, Namen oder Cookies.
- Neuer Server `web` (`netz = true`, `fremdinhalt = true`), standardmäßig aus wie alle M4-Server.

## 2. M5.6 Schutz für alle Webzugriffe (zuerst)
Modul `mcp_servers/netguard.py`, das jeder Abruf einer vom Modell oder von Master genannten Adresse
nutzt:
- nur `http` und `https`, keine Zugangsdaten in der Adresse, nur Ports 80 und 443;
- der Name wird einmal aufgelöst, **alle** Adressen müssen öffentlich sein (kein localhost, kein
  Heimnetz, kein Link-Local, kein Tailnet 100.64/10, keine Multicast- oder reservierten Adressen);
- verbunden wird genau mit der geprüften Adresse (gegen DNS-Rebinding), TLS prüft den echten Namen;
- Weiterleitungen höchstens 5, jede wird neu geprüft; Größe höchstens 3 MB, Zeit höchstens 15 s;
- nur Text, HTML, XML/RSS und PDF werden angenommen.
Ein Proxy wird für diese Abrufe nicht genutzt (sonst wäre die Prüfung wirkungslos); hinter einem
Pflicht-Proxy sagt JARVIS ehrlich, dass er nicht durchkommt.

## 3. M5.4 PDFs und Dokumente
- Server `files` bekommt `read_file(pfad, ab=0)`: nur in den freigegebenen Ordnern; Text, Markdown,
  CSV, JSON, PDF (`pypdf`) und Word (.docx, mit der Standardbibliothek). Höchstens 8000 Zeichen je
  Aufruf, mit `ab` geht es weiter. Verschlüsselte PDFs und Scans ohne Text sagt JARVIS ehrlich an.
- `files` ist schon `fremdinhalt = true`.
- PDFs im Netz liest `read_webpage` (Abschnitt 4) mit demselben Code.

## 4. M5.2 Tiefenrecherche
- `read_webpage(adresse)` (READ): Seite holen (netguard), Haupttext ohne Menüs, Skripte und Werbung,
  höchstens 8000 Zeichen.
- `research(frage, suchbegriffe)` (READ): bis zu 3 Suchbegriffe über DuckDuckGo, die besten 5
  verschiedenen Seiten lesen, je Seite die passendsten Absätze (höchstens 1500 Zeichen), nummeriert
  als Quellen [1] bis [5]. Das Modell schreibt daraus den Bericht und nennt die Quellen; die
  Werkzeugbeschreibung verlangt das.
- `save_report(titel, text)` (WRITE_LOCAL): Bericht als Markdown in `~/.jarvis/berichte`, nie
  überschreiben.
- Alles läuft in einem Werkzeugaufruf, damit die Fremdinhalt-Regel nicht jeden Abruf einzeln
  abfragt.

## 5. M5.9 Website-Wächter
- `watch_site(name, adresse)` und `unwatch_site(name)` (WRITE_LOCAL), `list_watches` (READ).
  Liste in `~/.jarvis/waechter.json` (lesbar, höchstens 20 Seiten).
- Ein Hintergrund-Thread im Server prüft jede Seite höchstens alle 30 Minuten (`--minuten`), vergleicht
  den Haupttext (Prüfsumme) und meldet Änderungen über die Erinnerungen (ADR-013, wie die
  Systemwarnungen): "Website-Wächter: <Name> hat sich geändert." Inhalte stehen nicht in der Meldung.
- Das interne Erinnerungs-Werkzeug `take_updates` wartet nie auf das Netz (Timer bleiben pünktlich).

## 6. M5.7 Tägliches News-Briefing
- Quellen sind RSS-Feeds aus `jarvis.toml` (`--feed NAME=ADRESSE`), Beispiel: Tagesschau, heise.
  Themen mit Suchwörtern (`--thema "KI=KI,künstliche Intelligenz,OpenAI"`), vorerst KI, Technik,
  Dortmund. Nur die Feed-Adressen gehen ins Netz, nie die Themen.
- `news_briefing(thema="")` (READ): die neuesten passenden Schlagzeilen je Thema mit Quelle.
- Täglich zur Uhrzeit `--briefing 07:00`: Erinnerung "News-Briefing: ..." mit höchstens 5
  Schlagzeilen (HUD und Stimme).
- RSS wird ohne DTD gelesen (Schutz gegen XML-Bomben).

## 7. M5.3 YouTube
- `youtube_summary_source(adresse)` (READ): Video-Kennung aus der Adresse, Untertitel über
  `youtube-transcript-api` (Deutsch, sonst Englisch, auch automatische), höchstens 12000 Zeichen.
  Das Modell fasst zusammen.
- Ohne Untertitel sagt JARVIS das ehrlich. Der Weg über Whisper braucht das Herunterladen der Tonspur
  (`yt-dlp`, nicht freigegeben) und kommt nur nach Masters Entscheidung.

## 8. Tests und Abschluss
Je Nummer Tests mit Attrappen (kein echtes Netz in den Tests), dazu die SSRF-Fälle (localhost,
10.x, 169.254.169.254, 100.64.x, IPv6 ::1 und fc00::, Weiterleitung nach innen, Rebinding).
Danach pytest, ruff, pyright, Testanleitung T9, Bericht an Master um 7:30.

## 9. Selbstprüfung (30.11., 22:20)
- Risiko Fremdinhalt: `research` bündelt Abrufe in einem Aufruf; das umgeht die Rückfrage nicht,
  weil die Suchbegriffe vom Modell VOR dem ersten Fremdinhalt der Anfrage kommen. Ein zweiter
  `research`-Aufruf nach Fremdinhalt fragt wie jedes Netz-Werkzeug nach.
- Risiko Wächter und Briefing: sie gehen ohne Anfrage ins Netz. Das ist gewollt (Master richtet sie
  ein), es gehen nur die eingetragenen Adressen raus, und beides ist aus, bis Master den Server
  einschaltet.
- Risiko Größe und Zeit: alle Abrufe mit Zeit- und Größengrenze; Hintergrundarbeit blockiert den
  Core nie.
- Offen für Master: Whisper-Weg für YouTube (Paket `yt-dlp`), M5.5 Playwright, SearXNG statt
  DuckDuckGo (M5.1).

## 10. Umsetzung (Nacht zum 1.12.)
- Abweichung: der Schutz liegt in `mcp_servers/web/netguard.py` (nicht direkt unter
  `mcp_servers/`), die Texterkennung für HTML, PDF und Word in `mcp_servers/web/text.py`; `files`
  nutzt dieselben Funktionen. Feeds in `web/feeds.py`, YouTube in `web/youtube.py`.
- `research` sucht und liest parallel und bleibt unter 70 s (der Core wartet höchstens 90 s).
  Seiten mit weniger als 80 Zeichen passendem Text zählen nicht als Quelle.
- Wächter vergleichen eine Prüfsumme des Haupttexts ohne Uhrzeiten, damit Nachrichtenseiten nicht
  bei jeder Prüfung als geändert gelten. Gespeichert wird nur die Prüfsumme, kein Seiteninhalt.
  Bleibt eine Seite unruhig (Werbung, wechselnde Zahlen), meldet sie öfter: dann Wächter entfernen.
- Das Briefing kommt einmal am Tag, nur in den 4 Stunden ab der eingestellten Uhrzeit; das Datum
  steht in `waechter.json`, ein Neustart schickt es nicht doppelt. Je Thema eine Meldung,
  zusammen höchstens 5 Schlagzeilen (eine Meldung darf höchstens 300 Zeichen haben).
- `research`, `read_webpage` und `youtube_summary_source` stehen in `NO_SIMULATION`: Simulationen
  (nur lesend) bieten sie nie an, wie schon `web_search`.
- Beispiel-Feeds: Tagesschau, heise, WDR Ruhrgebiet; Themen KI, Technik, Dortmund.
- Der Hintergrund-Thread startet erst mit dem ersten `take_updates`. So prüft nur der Prozess, den
  der Core für die Erinnerungen dauerhaft offen hält; die kurzlebigen Prozesse einzelner Anfragen
  prüfen nie (ihre Meldungen gingen sonst verloren).
- Der Vault (M1.10) indexiert jetzt auch PDFs und Word-Dateien (bis 20 MB), mit denselben Funktionen.
