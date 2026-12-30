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

## Nachtrag 29.12.2026: Startlied ohne Rückfrage (Ausnahme, Vorgabe aus)

**Freigabe:** Entscheidung des Nutzers vom 29.12., dem Umsetzer über den auftraggebenden Agenten
weitergegeben, nicht direkt geprüft. Deshalb ist die Ausnahme ausgeschaltet und wirkt erst, wenn
Master selbst `[startmusik] ohne_rueckfrage = true` in `jarvis.toml` setzt.

**Umfang:** ohne Rückfrage nur genau `spotify_play` mit Back in Black, AC/DC, Art Titel, Gerät Mac
(`START_SONG_ARGS` in `policy/engine.py`). Ein Cover oder ein anderer Titel wird nie gespielt, läuft
der Titel schon, wird er nicht neu gestartet. Der Hub lässt die Rückfrage nur weg, wenn zusätzlich
der Aufruf aus `POST /v1/startmusik` stammt. Alle Verbote davor (Reise, Nacht, Fernkanal, DENY)
gelten weiter, Audit-Entscheidung `ALLOW_STARTSONG`, ohne Titel. Chat, Sprache, Modell, Aufgaben,
Nachtschicht, Telegram und Discord fragen wie bisher, auch für dasselbe Lied.

**Schutz gegen Fälschen:** die Route nimmt keine Parameter. Ohne Token zählt sie nur an einem Core,
der selbst auf einem Mac läuft; sonst braucht das Gerät sein eigenes Token mit dem neuen Recht
`startmusik` (keines hat es von selbst; `api_token` und das iPhone-Token reichen nicht). Nach einem
Treffer 10 Minuten keines mehr (nach Fehlern 20 Sekunden), im Speicher des Core: ein Neustart des
Core setzt die Pause zurück. "Nur beim HUD-Start" stellt das HUD sicher, nicht der Core: ein Gerät
mit dem Recht, oder ein Programm auf dem Mac, kann genau dieses eine Lied höchstens in diesem Takt
auslösen.

**Not-Aus:** bricht den wartenden oder laufenden Aufruf ab. Ein Befehl, der schon bei Spotify ist,
lässt sich nicht zurückholen.

## Nachtrag 29.12.2026: Doppelklatschen und "Hey Jarvis" (Vorgabe aus)

`[voice] klatsch_start` (nur Mac): Doppelklatschen, dann binnen 5 Sekunden "Hey Jarvis". Klatschen
allein startet dann nichts (auch nicht mit `clap_wake`), "Hey Jarvis" allein bleibt wie bisher. Mit
Sprecherprüfung wird das Gehörte nach dem Klatschen (höchstens 2 Sekunden) erst geprüft; eine fremde
Stimme bekommt nur das Zuhören. Ohne Sprecherprüfung gilt wie bisher bei "Hey Jarvis" jede Stimme.
Bei Stummschaltung ist das Mikrofon zu; nach "Gute Nacht" bleibt es mit diesem
Schalter fürs Klatschen offen (ADR-023, Ergänzung). Geöffnet wird nur über Vorhandenes: die App "JARVIS HUD" unter
/Applications, `POST /v1/startmusik` (die Ausnahme oben samt Pause; ist sie aus, spielt die Geste
nichts) und am PC `/v1/hud/open` mit dem vorhandenen Eintrag `pc_knoten` und Recht `pc_anzeige`. Kein
Wecken des PC, keine neuen Rechte.

## Nachtrag 30.12.2026: Anflug, Kern-Ansicht und "PC aus"

**Anzeige:** Die Geste legt am Mac (und über `/v1/hud/open?geste=true` am PC) die leere Marke
`~/.jarvis/geste` ab; der PC meldet zusätzlich das Ereignis `geste`. Das HUD zeigt dann die
Kern-Ansicht (ohne die Einstellung zu ändern).

**Öffnungs-Sequenz** (ersetzt Anflug und Rüstungsflug): exakt 10,0 s (`INTRO_SECONDS` in
`hud/src/intro.ts`), echte 3D-Geometrie, vollständig in Code (`flug.ts` Bahnen und Kamera, `waechter.ts`
Figur, `introWorld.ts` Bild), ohne Dateien und ohne neue Abhängigkeit. Sie läuft bei der Geste und einmal
je Programmstart in der Kern-Ansicht. Eigene Figur: ein gesichtsloser Wächter aus Obsidian und Platin
mit einer senkrechten Lichtnaht. Am PC setzen ihn heranfliegende Platten bis 2,5 s zusammen, 1 s Stille,
Zündung bei 3,5 s, Vorbeiflug, Rolle durch die Messringe, bei 6,8 s Abgang nach rechts, danach öffnet
sich die normale Ansicht. Am Mac kommt er bei 6,9 s von links, landet bei 7,8 s, löst sich ab 8,35 s in
Licht auf und wird zum Kern; bei 10,0 s stehen Kern und alle drei Agenten, danach nur noch
Grundbewegung. Ist der Mac beim Öffnen (bis 0,8 s danach) nicht mit dem PC verbunden, spielt er die
ganze Sequenz allein, ebenfalls 10,0 s. Klick oder Escape überspringt nur das Bild; die Zeitmarke für
Lied und Sprache bleibt. Rückfrage, Not-Aus und Eingabe bleiben bedienbar. Ohne WebGL2 blendet das
ruhige Ersatzbild ein; bei reduzierter Bewegung und im Overlay gibt es keine Sequenz. Sinkt die
Bildrate, werden Auflösung, Kantenglättung und Leuchten stufenweise verringert; danach wird der
Grafikspeicher der Sequenz freigegeben.
Grenzen: PC und Mac sprechen sich nicht ab. Angenommen ist, dass der Mac rechts vom PC steht. Gezählt
wird ab dem Zeitpunkt, an dem das jeweilige HUD die Geste bekommt: muss es erst starten, verschiebt
sich die Übergabe. Flüssigkeit auf echter Grafik ist ungeprüft (nur ohne GPU gerendert).

**PC aus:** Liegt `voice.core_url` auf einem anderen Rechner und ist `klatsch_start` an, fragt der
Sprachclient ihn 2 Sekunden lang (`/health`). Antwortet er nicht, geht das Startlied an den Core auf
diesem Mac (`127.0.0.1`, nur `api_token`, nie das Geräte-Token). Dort gelten dessen eigene Schalter
(`[startmusik] ohne_rueckfrage`, `SPOTIFY_MAC_DEVICE`); ein Cloud-Modell ist nicht beteiligt. Lehnt
der PC dagegen ab oder hat er das Lied ausgeschaltet, wird er nicht umgangen. Not-Aus per Stimme und
das Ausblenden bei "Gute Nacht" gehen dann an beide. Das HUD mit `hud_pc` zeigt "Getrennt vom PC."
(Kern-Ansicht sichtbar, Gespräch nicht möglich), mit `[reise] aktiv = true` am Mac den Reise-Core.

## Nachtrag 30.12.2026: ein Takt für Lied, Bilder und Begrüßung

Ersetzt aus dem vorigen Nachtrag die Aufteilung Senden/Empfangen und die Zeitmarken. Anlass: Lauf an
den Geräten. Gemessen: Lied 6,0 s nach der Anfrage, Ausblenden 11 s statt 3 s, am PC kein Flug.

**Lied:** Beim Doppelklatschen ruft der Sprachclient `POST /v1/startmusik/vorbereiten` (gleiche
Prüfung und gleiches Recht wie `/v1/startmusik`, nur bei eingeschalteter Ausnahme). Der Core startet
dafür nur den Spotify-Server (`agent/startlied.py`), meldet sich an und liest Gerät, laufenden Titel
und Suchtreffer gleichzeitig; gespielt wird nichts. Der Server bleibt 15 s offen, nach dem Start bis
zum Ausblenden (höchstens 30 s), und wartet nicht mehr auf andere Anfragen. Die Ausnahme von der
Rückfrage ist unverändert. Welcher Core spielt, steht beim Klatschen fest, es spielt immer nur einer.
Ein unklar beantworteter Startbefehl wird nicht wiederholt. Der Mac-Core spielt weiter nur bei
ausgeschaltetem PC: der Umweg kostet nur einen Aufruf im Tailnet, zwei Wege gefährdeten "nie doppelt".
Der Titel wird nicht auf Platte gemerkt: eine geänderte Datei könnte sonst ein anderes Lied ohne
Rückfrage starten.

**Nullpunkt:** der Tonbeginn, gerechnet aus `is_playing` und `progress_ms` des Players (höchstens 3 s
gewartet, sonst die Annahme des Befehls). Weitergegeben wird nur vergangene Zeit (`vor_ms`), nie eine
Uhrzeit. Das Ereignis `takt` und der Stand beim Verbinden bringen ihn zu den HUDs. Ausgeblendet wird
10,0 s danach, bei langsamem Netz mit weniger Stufen und nach etwa 4 s; ohne Lied 10 s ab der Geste.

**Bild:** Beide Bildschirme zeigen Zusammenbau, Zündung, Vorbeiflug und Jagd; der PC endet mit dem
Abgang, der Mac mit Rückkehr, Landung und Kern. Die Uhr des Bildes beginnt beim ersten gezeichneten
Bild und nähert sich dem Takt durch Tempo 0,65 bis 1,3, nie durch einen Sprung; verdeckt steht sie
still. Vor dem ersten Bild steht ein Vorspann aus CSS, die Grafikprogramme werden 2,5 s nach dem
HUD-Start vorgewärmt. In den ersten 1,5 s überspringt nichts. Bei reduzierter Bewegung steht die Figur
still. Wer mehr als 15 s zu spät davon erfährt, sieht keine Sequenz.

**Shader:** `pow()` mit negativer Basis ergibt auf Direct3D NaN, der Leuchthof machte daraus ein
schwarzes oder weißes Vollbild. Jede Basis ist geschützt, Leuchthof und Schlussbild prüfen jeden Wert
(`test/shader.test.js`). Software-Rendering zeigt den Fehler nicht.

**Protokoll:** eine Zeile je Sequenz in `~/.jarvis/sequenz.log` (Start, Versatz, Dauer, Bildraten,
Qualitätsstufe, Grund; höchstens etwa 64 KB, nur lokal). Prüfstand ohne Core: `npm run dev` in `hud/`,
dann `http://127.0.0.1:5173/?demo=flug&seite=pc` (oder `mac`).

**Zweite Marke:** Jede erkannte Geste legte eine neue Marke ab. Eine zweite Geste binnen 15 s gilt jetzt
als dieselbe Öffnung, außer nach Abbruch oder Not-Aus. Solange die Oberfläche noch lädt, bleibt die
Marke liegen, statt als Meldung verloren zu gehen.
