# ADR-043: ATHENA, Recherche mit geprüften Belegen

**Status:** vorgeschlagen (Grundlage für Board P1, standardmäßig aus)

## Kontext
Der Server `web` kann suchen, lesen (`research`, `read_webpage`), YouTube-Untertitel holen und
Berichte speichern. Heraus kommt freier Text des Modells: ohne Trennung zwischen belegt und
behauptet, ohne feste Angaben zu Kosten, Lizenz, Datenschutz und Nutzen, und ohne Struktur, aus der
die Aufgabenablage (P3) lesen kann.

## Entscheidung
- **Kein neuer Agent und Server:** zwei Werkzeuge im Server `web` (Logik in `web/athena.py`), damit
  Adressschutz (`netguard`), Fremdinhalt- und Netz-Regel des Hubs und die Berichtsablage gelten.
  - `athena_sources` (READ): bis zu 5 Quellen aus Webseiten, Dokumentation, GitHub (öffentliche
    Schnittstelle ohne Schlüssel: Lizenz, Sprache, letzter Push, README) und YouTube-Untertiteln.
  - `athena_report` (WRITE_LOCAL): prüft die Befunde und schreibt Bericht (`.md`) und Struktur
    (`.json`, Schema `athena/1`) in den Ordner für Berichte. Keine Aufgaben, kein zweiter Zustand.
- **Belege prüft der Code:** Jedes Zitat (ab 4 Wörtern und 20 Zeichen) wird im gelesenen Text
  gesucht. `belegt` = gefunden bei zwei verschiedenen Herkünften (Hauptdomain oder GitHub-Besitzer,
  Videos zählen nicht), `behauptet` = an einer Stelle, `unbelegt` = nirgends. Die Plausibilität ist
  danach gedeckelt (mittel bei `behauptet`, niedrig bei `unbelegt`).
- **Kein bloßes Zusammenfassen:** ohne Nutzen (ja, nein, unklar) und "wie oder warum nicht" wird
  kein Befund gespeichert.
- **Grenzen:** nur ohne Anmeldung lesbare Seiten; robots.txt gilt; 401, 402, 403, 429 und
  Prüfseiten werden genannt, nie umgangen oder wiederholt; Anmelde- und Kontoseiten sowie Adressen
  mit Schlüsseln werden abgelehnt; keine Konten, keine Cookies.
- **Aus:** ohne die zwei Zeilen in `[mcp_servers.web.tools]` bekommt kein Modell die Werkzeuge,
  auch wenn `web` an ist. Nachts laufen sie nicht (Netz-Server), in Simulationen wird
  `athena_sources` nicht angeboten. Cloud: nur nach ADR-035, nichts Neues.

- **Mail:** nach gelesener Mail sind beide Werkzeuge bis "/neu" gesperrt, fest im Hub.
- **Fehlschlag:** nennt die Fehlermeldung Adressen nach einer Suche, gilt die Anfrage als
  Fremdinhalt.

## Folgen und Grenzen
- `belegt` heißt: zweimal wörtlich zu lesen, nicht: wahr. Abgeschriebene Pressetexte zählen
  doppelt, und ob ein Zitat die Aussage wirklich stützt, urteilt das Modell. Ausprobiert wird nichts.
- Bezahlschranken, die mit Status 200 einen Anriss liefern, werden nicht erkannt (gelesen wird nur,
  was ohnehin offen ausgeliefert wird).
- robots.txt prüft nur ATHENA; `research` und `read_webpage` bleiben wie bisher. Bei einer
  Weiterleitung wird das Ziel erst nach dem Abruf geprüft und dann verworfen.
- Untertitel holt weiter `youtube-transcript-api`, eine inoffizielle Schnittstelle von YouTube. Ob
  das zu den Plattformregeln passt, ist Masters Entscheidung; ohne sie keine Videoadressen nennen.
- GitHub ohne Schlüssel erlaubt 60 Abrufe je Stunde (je Projekt zwei).
- Die Werkzeuge halten die Quellen nur im laufenden Prozess: Sammeln und Berichten gehören in
  dieselbe Anfrage. Nach dem Sammeln fragt der Hub vor dem Speichern nach (Fremdinhalt).
