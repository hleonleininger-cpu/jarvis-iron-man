# Bericht und Fragen an den Architekten (26.12.2026)

Unterlagen: Zweig `claude/architektur` (Architektur, `docs/decisions/`, `docs/tasks/`).

## Stand
- **Kandidat V1.0** (`claude/v1-kandidat`, a6c96e5): alle fertigen Zweige verbunden. CI grün,
  Sicherheitsreview ohne Fund, zwei Fehler aus dem Funktionsreview behoben. Am Mac eingespielt, dort
  Core, HUD und Rust grün.
- **Gerätetest:** nur Netzgrenze N1 und N2 bestanden. Alles Weitere am Mac ruht, bis Master "Test" sagt.
  Am PC ist vor dem 31.12. nichts möglich.
- **Seit dem Kandidaten, nicht darin:** J-020 verlorene Erinnerung (`claude/v1-j020`, 2f961ba, CI läuft),
  Mac-Ansicht B2 (`claude/b2-mac-ansicht`, 48fd832, nicht am Gerät gesehen), Fehler in der
  Buchsatz-Runde (in Arbeit).

## Fragen
1. Was soll bis zum 06.01. als Nächstes gebaut werden, mit Abnahmekriterien? Ohne neuen Auftrag folgen
   die Grundlagen F1 bis F5 aus dem Arbeitsplan.
2. Abnahme am 06.01.: Wie soll sie aussehen, wenn die Gerätetests erst spät oder nur teilweise laufen?
   Vorschlag: nichts als COMPLETE führen, was nicht am Gerät geprüft ist, notfalls Termin verschieben.
3. J-020 noch in V1.0? Vorschlag: ja, B2 nein.
4. E1 bis E4 in `docs/decisions/ARCHITECTURE-DECISIONS.md`: Bestätigt der Architekt die Empfehlungen?
   Entschieden wird von Master. E5 ist entschieden (ja) und gebaut.
5. Hat Master mit dem Architekten etwas vereinbart, das hier fehlt? Bitte als Auftrag mit Nummer und
   Abnahmekriterium formulieren.
