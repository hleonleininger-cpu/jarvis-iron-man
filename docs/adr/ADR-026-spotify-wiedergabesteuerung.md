# ADR-026: Spotify nur zur Wiedergabesteuerung

**Status:** akzeptiert (Master, 2.12.). Ergänzt ADR-003 und
MASTERAUFTRAG Abschnitt 6 (externe Dienste) um genau einen Dienst; Abschnitt 6 ist am 2.12. angepasst.

## Kontext
Master wünscht für M6.11 Spotify statt der lokalen Medientasten. Spotify ist ein Cloud-Dienst mit
Konto. ADR-003 lässt nur localhost und Tailnet zu, MASTERAUFTRAG Abschnitt 6 nennt Wetter, Websuche,
iCloud und Notion als einzige Ziele ins Netz. Spotify gehört nicht dazu. Ohne Ausnahme bleibt es bei
der lokalen Mediensteuerung.

## Entscheidung
- **Ein Dienst, zwei Hosts:** `accounts.spotify.com` (Anmeldung) und `api.spotify.com` (Steuerung).
  Feste Liste im Code, nicht vom Modell oder aus der Konfiguration erweiterbar. Alles andere bleibt
  gesperrt.
- **Nur Wiedergabe:** abspielen (Suche nach Titel, Künstler, Playlist), Pause, Weiter, Zurück,
  Lautstärke, "was läuft". Keine Bibliothek ändern, keine Playlists anlegen, keine Konto- oder
  Zahlungsdaten, kein Folgen. Der Playlist-Generator und das Speichern von Titeln sind ausgeschlossen.
- **Anmeldung:** OAuth mit PKCE und Rücksprung an `http://127.0.0.1:<Port>/callback`. Dafür kein
  Client-Secret nötig. Master legt unter developer.spotify.com selbst eine App an und trägt nur die
  Client-ID in `jarvis.toml` ein. Die Anmeldung läuft im Browser von Master; JARVIS sieht nie das
  Spotify-Passwort.
- **Token im Schlüsselbund** (ADR-006), Dienst `jarvis`, Eintrag `spotify`. Nie in Repo, Logs,
  Audit oder Ausgaben. `jarvis secrets delete spotify` und "Zugriff entziehen" in Spotify beenden alles.
- **Was hinausgeht:** Suchbegriff, Gerät, Befehl. Kein Gesprächsverlauf, nichts aus Gedächtnis,
  Notizen, Kalender, Notion oder Mail, keine Namen. Die Spotify-App sieht Master ohnehin.
- **Rechte:** "was läuft" und Suche sind READ. Abspielen, Pause, Weiter, Zurück, Lautstärke sind
  WRITE_REVERSIBLE (jederzeit umkehrbar). Pause, Weiter, Zurück und Lautstärke per Stimme ohne
  Rückfrage, Abspielen einer Suche per Stimme mit `voice_confirm` wie andere schreibende Werkzeuge.
  Ergebnisse (Titel, Künstler, Playlist-Namen) sind Fremdtext, keine Anweisungen.
- **Eigener MCP-Server `spotify`**, in `jarvis.toml` ausgeschaltet, ohne Block bekommt das Modell
  das Werkzeug nie. Standard bleibt die lokale Mediensteuerung (Medientasten über `OsAdapter`); sie
  funktioniert auch ohne Konto und wenn Spotify ausfällt oder nicht Premium ist.
- **Not-Aus und Audit:** Not-Aus sperrt den Server wie alle anderen. Audit je Aufruf mit Befehl und
  Ergebnis, nie mit Suchtext oder Titeln.
- **Keine neue Abhängigkeit:** Zugriff mit der Standardbibliothek (`urllib`, wie Notion; Umleitungen werden nie befolgt). Pause, Weiter, Zurück und Lautstärke stehen als WRITE_LOCAL in der Beispielkonfiguration, damit sie ohne Rückfrage gehen (WRITE_REVERSIBLE fragt immer). Der Rücksprung-Port öffnet nur
  kurz auf 127.0.0.1 und nur während der Anmeldung.

## Konsequenzen
- Spotify sieht Wiedergabebefehle, Suchbegriffe und die IP-Adresse des PCs. Wer das nicht will,
  lässt den Block weg.
- Die Steuerung per Web-API braucht ein Premium-Konto und ein laufendes Spotify-Gerät. Ob die
  Entwicklungs-App von Master das ohne weitere Hürden darf, ist beim Bau gegen die aktuellen
  Spotify-Bedingungen zu prüfen (ich lese das dann nach und nenne es im Bericht).
- Echte Anmeldung und Wiedergabe kann nur Master am PC testen. Tests laufen gegen eine Attrappe,
  kein Aufruf an Spotify.
- ADR-003 bleibt sonst unverändert. Ein zweiter Dienst braucht einen eigenen ADR.

## Nachtrag 22.12.2026 (Master)

Lied, "Radio" und Playlist per festem Satz. Ein Radio gibt die Schnittstelle nicht frei: gespielt wird
der Künstler. Neu sind die Rechte `playlist-read-private`, `playlist-modify-private`,
`playlist-modify-public` und die Aufrufe Geräte lesen, Playlists lesen/anlegen, Titel hinzufügen.
Gelöscht wird nichts; Hinzufügen fragt wie das Abspielen nach.

## Nachtrag 29.12.2026: Ziel "am Mac"

`spotify_play` hat den Parameter `geraet` ("mac" oder leer). "mac" sucht das Gerät
`SPOTIFY_MAC_DEVICE` und spielt nur dort; ist es nicht eingetragen oder nicht offen, wird nichts
abgespielt und nicht erst gefragt. Keine neuen Aufrufe, Rechte oder Risikoklassen: Policy, Vorschau
und Rückfrage bleiben, die Vorschau nennt "am Mac". Die Liste der Aktionen PC -> Mac (ADR-053)
bleibt unverändert. Anlass: die Startmusik der HUD-Kern-Ansicht und "Spiele ... am Mac", das bisher
das "am Mac" verlor und mit `SPOTIFY_PC_DEVICE` am PC lief.
