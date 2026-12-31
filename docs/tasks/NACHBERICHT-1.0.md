# Nachbericht zur Architektenentscheidung (31.12.2026)

Stand: `claude/v1-zentrale`, c801029. `main` unverändert, kein Tag.

## Auftrag 1: PC-Unabhängigkeit – noch offen (Gerätetest fehlt)

Vor dem Test zwei Lücken gefunden:

1. `aufgabe_ohne_client` steht nicht in der jarvis.toml des PCs (Vorbelegung aus): Eine Aufgabe
   bräche beim Trennen ab. Einschalten braucht Masters Ja.
2. Der Sprachclient holte das Ergebnis nach einer Trennung nie ab. Behoben (c801029): gleiche
   Anfrage-Nummer, höchstens 4 Minuten, nur der Rest wird vorgelesen; ohne angenommene Anfrage wird
   nichts wiederholt. Beleg: `tests/test_antwort_nachholen.py`.

Gilt nur für gesprochene Anfragen. Getippte Anfragen im HUD brechen beim Trennen weiter ab (1.1).

**Berichtigung zum ersten Bericht.** Berichtigt 31.12., 15 Uhr: Am Mac lief die ganze Zeit dd4c3e0, das Wecken per Name (e6d1655) war nicht eingespielt. "Vier Namen wecken" war damit nicht belegt.
Ein WLAN-Test mit langer Aufgabe hat noch nicht stattgefunden.

## Schlussstand 31.12., nach den Versuchen am Gerät

Master meldet alle Tests als gemacht. Die Protokolle belegen das nicht (Mac 15:10, PC ab 15:07):

| Test | Meldung Master | Protokoll |
|---|---|---|
| Aufgabe läuft ohne Mac (Auftrag 1) | gemacht | **nicht belegt**: seit 15:01 keine WLAN-Trennung, ein Gespräch ohne Fehler |
| Stimmprofil und Sprecherprüfung | gemacht | **nicht belegt**: kein Profil gespeichert, `speaker_check` aus |
| Vier Namen wecken | gemacht | **nicht belegt**: ein Aufruf |
| Fremde Stimme | gemacht | **nicht möglich** ohne Profil |

Damit reagiert der Mac derzeit auf jede Stimme (siehe Restrisiko unten).

## Auftrag 2: Sprecherprüfung und Berechtigungen

**Aktionen mit Rückfrage: PASS laut Code und Tests.** Ohne Sprecherprüfung beantwortet der
Sprachclient keine Rückfrage per Stimme; sie geht nur am Bildschirm
(`test_no_voice_confirmation_without_speaker_check_or_when_off`,
`test_confirmation_by_a_foreign_voice_is_ignored`). Zahlungen sind gesperrt. Ausnahme nach Masters
Entscheidung: das Startlied. Am Gerät mit fremder Stimme nicht geprüft.

**Restrisiko: nicht ausreichend geschützt.** Eine fremde Stimme kann ohne Rückfrage (aus Code und
Konfiguration, nicht am Gerät probiert):

- Privates vorlesen lassen: Termine, Notizen, Gewohnheiten, Gedächtnis, Journal, Kunden,
  Disziplin-App, Schulmaterial, offene Tabs.
- Ändern: Notizen, Timer, Wecker, Gedächtnis, Kunden, Lernkarten.
- Den PC bedienen: Programme öffnen, sperren, Lautstärke, Helligkeit, Maus und Tastatur
  (`pilot_steps`).

Gesperrt sind vom Mac aus Bildschirm, Fenster lesen, Kamera und freie Befehle.

**Vorschlag:** Sprecherprüfung am Mac einschalten (Master nimmt sein Stimmprofil auf,
`speaker_check = true`), danach Test mit einer zweiten Person: wecken, "Was steht morgen an?",
"Trag mir einen Termin ein". Erwartet: keine Antwort. Grenze: Gegen eine Aufnahme von Masters Stimme
schützt die Prüfung nicht sicher.
