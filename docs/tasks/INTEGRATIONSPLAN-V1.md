# Integrationsplan Version 1.0 (26.12.2026)

Kandidat: `claude/v1-kandidat`. `claude/m14-team` bekommt bis zur Abnahme nur Dokumentation.

## Abgleich am 26.12.
- Alle alten Feature-Zweige sind im Kandidaten enthalten. Drei Reste sind überholt und werden nicht
  übernommen: ein verworfener Entwurf (`youthful-ramanujan`), eine Checklistenzeile
  (`m17-sprachen`), `mac-sperre-folgefrage` (unfertig, durch `v1-iphone-sperre` ersetzt).
- Im Kandidaten: `pc-v1`, `v1-netz`, `v1-iphone-sperre`, `v1-buchsaetze`, `v1-neustart`,
  `v1-abnahme`, `v1-vorlagen`, `v1-review-funktionen`, `v1-testdoku`, `m17-mac`.

## Noch zu übernehmen, je nach grüner CI und Durchsicht
| Zweig | Inhalt | In 1.0 |
|---|---|---|
| `claude/v1-j020` | Erinnerung geht nicht verloren | ja |
| `claude/v1-satzrunde` | Core erfährt vom Abbruch der Satzrunde | ja, wenn nachgestellt |
| `claude/b2-mac-ansicht` | Mac zeigt nur das Gehirn | nein, Vorgabe aus, nach 1.0 |
| P1 bis P5 | Selbstverbesserung | nur, was bis 03.01. stabil ist, sonst nach 1.0 |

## Noch zu prüfen bis 31.12.
| Thema | Stand |
|---|---|
| Sicherheit Sperre und Netzgrenze | Review ohne Fund |
| Sicherheit Pilot, Guardian, Bestätigungen als Ganzes | offen |
| Verbindungsabbrüche PC und Mac, Neustartverhalten | offen |
| Versions- und Konfigurationsverträglichkeit (alte `jarvis.toml`, alte Datenbanken) | offen |
| CI Linux und Windows | grün; macOS nur von Hand am Mac |
| Gerätetests | BLOCKED, außer N1 und N2 am Mac |
