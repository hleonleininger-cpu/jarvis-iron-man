# Stand für den Architekten, 28.12.2026 (abends)

## Kurz
Version 1.0 mit dem Umbau auf die PC-Zentrale, Ziel **31.12.** (Master, 28.12.; vorher 06.01.). Umbau
gebaut auf `claude/v1-zentrale` (34d6341), GitHub grün. Tag 1 am Gerät weitgehend bestanden.

## Am Gerät bestanden
- PC auf dem Umbaustand: Status, Wissensfrage, Erinnerung, Not-Aus.
- Schlüsselpflicht am PC: ohne oder mit falschem Schlüssel 401.
- Mac als Client: Sprachfrage vom PC beantwortet (erste nach rund 35 s).
- Gesprochener Not-Aus vom Mac bricht ab; Not-Aus aus dem Mac-HUD kommt am PC an.

## Gebaut, am Gerät noch nicht geprüft
Anzeige am Mac zeigt den PC, Mac-Aktionen, Sprache zum PC, Foto zum PC, Datenumzug, Reisemodus,
Abgleich (nur teilweise), Disziplin-App in „Status“ samt Erinnerung alle zwei Stunden.

## Entscheidungen von Master seit dem letzten Stand
- Geräteschlüssel, Mac-Aktionen ohne Rückfrage bei eigener Forderung, Foto mit Rückfrage (ADR-047).
- Disziplin-App und JARVIS sind eins; JARVIS darf sie auf Masters Auftrag ändern und ohne Rückfrage
  veröffentlichen (ADR-060). Das Bauen und Veröffentlichen ist noch nicht begonnen.
- Cloud-Modell im Reisemodus bleibt aus.

## Plan
29.12. Tag 2 und Disziplin-App; 30.12. Abbrüche, Reisemodus, Umzug als Probe, Foto; 31.12. höchstens
zwei kleine Wünsche und Abnahme. Was nicht am Gerät lief, gilt als PARTIAL.

## Offen und Risiken
- iPhone-Kurzbefehle zeigen noch auf den Mac; Not-Aus vom iPhone zum PC ungetestet.
- Core vor Tailscale gestartet: Zugang von außen fehlt bis zum Neustart. Behebung in Arbeit.
- Schlüssel eintippen war mühsam; falscher Schlüssel meldet „nicht erreichbar“.
- Alte Funktionen ohne Gerätetest bleiben PARTIAL. Mission-Control-Panels und Agentenrollen: nicht in 1.0.

## Fragen an den Architekten
1. Ist der 31.12. mit diesem Umfang vertretbar, oder was gehört aus 1.0 heraus?
2. ADR-060: Welche Schutzmaßnahmen braucht das Veröffentlichen ohne Rückfrage, bevor es gebaut wird?
3. Welche Geräteprüfung darf für die Abnahme am 31.12. nicht fehlen?

Einzelheiten: `BERICHT-2026-12-27.md`, `TESTPLAN-30-MIN.md`, `../adr/ADR-046`, `047`, `060`.

## Nachtrag 28.12.: Aufträge 1 bis 3
1. ADR-060 um den Veröffentlichungsprozess ergänzt (nichts aktiviert).
2. Abgleich mit Konfliktverfahren (ADR-061) und Tests, in `claude/v1-zentrale`; 4220 bestanden, 54
   übersprungen. Am Gerät nicht geprüft. Grenzen stehen im ADR.
3. `TESTPLAN-ABNAHME.md`: neun Prüfungen aus ADR-046 (von Master bestätigt).

## Vorgemerkt für nach Version 1.0 (Master, 29.12.)
- Am Bildschirm einkreisen, wo geklickt werden muss.
- Den Bildschirm fortlaufend mitverfolgen statt einzelner Aufnahmen (vorher klären: lokal oder Cloud,
  Kosten, Datenschutz).

## Masters Wünsche für 1.0 (Zweig `claude/v1-kern-ansicht`, aus, nicht am Gerät geprüft)
1. Ansicht „Kern mit Team“ mit Startlied, ohne Rückfrage nur für diesen Titel am Mac (Master, 29.12.).
2. Doppelklatschen und „Hey Jarvis“ öffnet alles.
