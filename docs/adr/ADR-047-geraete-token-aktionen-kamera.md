# ADR-047: Geräte-Token, Aktionen am Mac, Kamerabild zum PC

**Status:** angenommen (Master, 27.12.2026), mit den Antworten im Abschnitt „Freigaben vom 27.12.2026“.
eingeschaltet. ADR-046 liegt auf dem Zweig `claude/m14-team`; die Nummern A1 bis A19, S1 bis S8 und
die Kriterien 1 bis 17 stammen von dort.

## Ausgangslage am Code
| Befund | Beleg |
|---|---|
| Ein einziges `api_token` für alle Geräte (A12) | `secrets/store.py`, `jarvis_voice/cli_parts.py` `core_client` |
| Mit `phone_token = false` kommt an der Handy-Adresse jedes Tailnet-Gerät ohne Token durch | `api/app.py` `authorized` |
| Der Core unterscheidet nur "dieser Rechner" (localhost) und "fern" | `api/app.py` `_is_loopback`, `agent/service.py` `stream` (`fern=not local`) |
| Fern heißt: kein Bildschirm, keine Kamera, keine freien Befehle | `mcp_hub/hub.py` `_away_forbids` |
| Ein fernes Gerät darf Rückfragen beantworten, die nicht `only_here` sind | `api/app.py` `/v1/confirm` |
| Geprüft wird nur beim Verbindungsaufbau; ein offener `/v1/events`-Strom läuft weiter | `api/app.py` `events_stream` |
| Schließt der Client den Chat-Strom, wird die Aufgabe abgebrochen (A13) | `agent/service.py` `stream` (`finally`) |

## 1. Geräte-Token (S2, Kriterium 17)

### Ausgabe und Speicherung
- Ein Token je Gerät, 256 Bit Zufall, mit sichtbarer Kennung davor (`<kennung>.<geheimnis>`).
- Ausgabe nur am PC im Terminal: `jarvis geraete neu <name>`. Angezeigt wird es einmal. Es gibt
  keinen HTTP-Weg zum Ausgeben, Ändern oder Widerrufen.
- Der PC speichert je Gerät nur Kennung, Name, SHA-256 des Geheimnisses, Rechte, angelegt am,
  zuletzt gesehen (`<data_dir>/geraete.json`, Rechte nur für den Benutzer). Das Token selbst ist
  dort nicht wiederherstellbar. Für einen schnellen Hash reicht das, weil das Geheimnis zufällig ist.
- Der Mac speichert Adresse und Token im Schlüsselbund, eigener Eintrag `geraet_token`. `api_token`
  bleibt dem eigenen Core des Mac (Reisemodus).
- Nie in Git, Log, Audit, URL, Kommandozeilen-Argument oder Konfigurationsdatei.

### Widerruf, Erneuerung, Verlust
- `jarvis geraete widerrufen <name>` wirkt ab der nächsten Anfrage ohne Neustart. Offene Ströme
  dieses Geräts werden spätestens beim nächsten Lebenszeichen (15 s) geschlossen, seine offenen
  Aktionen und Fotoanforderungen verfallen.
- `jarvis geraete erneuern <name>` erzeugt ein neues Token, das alte gilt sofort nicht mehr. Ein
  Gerät kann sein Token nicht selbst erneuern: Sonst könnte sich ein gestohlenes Token verlängern.
- Kein automatischer Ablauf. `jarvis geraete liste` zeigt "zuletzt gesehen".

### Prüfung und Fehlversuche
- Vergleich in konstanter Zeit, wie heute (`hmac.compare_digest`). Antwort immer gleich 401, ohne
  Hinweis, ob Kennung oder Geheimnis falsch war.
- Nach 10 Fehlversuchen in 5 Minuten von derselben Gegenstelle: 429 für 5 Minuten. Ein gültiges
  Token wird trotzdem angenommen (sonst wäre der Not-Aus aussperrbar); localhost zählt nie mit.
  Gezählt wird nur im Arbeitsspeicher.
- Audit: höchstens ein Eintrag `geraet_abgelehnt` je Gegenstelle und Zeitfenster, ohne Token.

### Verhältnis zu `api_token`, `phone_token` und iPhone
- Neuer Schalter `[geraete] aktiv`, Vorgabe **aus**. Aus heißt: Verhalten wie heute.
- Eingeschaltet gilt von außen nur noch ein Geräte-Token; `api_token` gilt dann nur auf localhost.
  Sonst bliebe ein gemeinsamer, nicht je Gerät widerrufbarer Generalschlüssel.
- `[geraete] aktiv` mit `phone_token = false` lehnt die Konfigurationsprüfung ab. Grund: Der Server
  kann iPhone, Mac und fremdes Gerät ohne Token nicht unterscheiden, Kriterium 17 wäre nicht
  erfüllbar.
- Folge: Das iPhone bekommt ein eigenes Token (Kurzbefehle: Kopfzeile `Authorization`;
  Web-Oberfläche: wie bisher einmal eingeben, ADR-011). Sagt Master dazu Nein, bleibt die Ausnahme:
  Dann darf ein Zugriff ohne Token höchstens, was er heute darf, alle neuen Rechte (Abschnitte 3
  und 4) brauchen ein Token, und Kriterium 17 bleibt PARTIAL.
- Der Eintrag `pc_knoten` (`pcnode`) bekommt ein eigenes Geräte-Token.
- `/health` und die Web-Dateien bleiben ohne Token (keine Nutzerdaten, ADR-011). "Keine Verbindung"
  meint alle `/v1/*`.

### Transport im Tailnet
- ADR-003 bleibt: PC-Core auf localhost plus `phone_host` (Tailnet). Kein neuer Port, kein
  `tailscale serve` oder Funnel, kein SSH-Tunnel, keine Portweiterleitung: Darüber käme ein fremdes
  Gerät als "localhost" an und hätte alle Rechte.
- Verschlüsselt wird durch Tailscale (WireGuard); der Core spricht darin HTTP.
- Der Client schickt ein Geräte-Token **nur** an localhost oder eine Tailnet-Adresse (Bereiche und
  `.ts.net` wie in ADR-003). Heute erlaubt `voice.core_url` auch das Heimnetz
  (`settings.py` `is_private_host`), dort ginge das Token unverschlüsselt. Ohne System-Proxy wie
  bisher, Umleitungen werden nicht befolgt.
- Empfehlung an Master (Einstellung im Tailscale-Konto, nicht im Repo): den Core-Port nur für die
  eigenen Geräte freigeben.

## 2. Vertrauensstufe des Mac-Clients

| Stufe | Woran erkannt | Rechte |
|---|---|---|
| Am Gerät | localhost am PC | wie heute |
| Eigenes Gerät | gültiges Geräte-Token | wie "fern", dazu nur die einzeln eingetragenen Rechte |
| Fern ohne Token | nur solange `[geraete]` aus ist | wie heute |

- Ein Token macht **nie** "am Gerät". PC-Bildschirm, PC-Kamera, freie Befehle, Aufnahme und
  `only_here`-Rückfragen bleiben vom Mac aus gesperrt.
- Rechte je Gerät, Vorgabe leer: `aktionen`, `kamerabild`, `ton`. Sie werden am PC gesetzt
  (`jarvis geraete recht <name> ...`).
- Wer ein Gerät ist, sagt nur das Token, nie ein Feld in der Anfrage (heute sind `voice`,
  `telegram`, `discord` Angaben des Clients).
- Das Audit nennt das Gerät als eigenen Eintrag (`geraet_<name>`, wie `record_handover`), ohne
  Schema-Änderung an der Hash-Kette.

## 3. Aktionen PC → Mac (S7, Kriterium 14)

### Richtung
Der **Mac baut die Verbindung auf**, der PC nie. Der Mac lauscht für diese Funktion auf keinem Port.
Der PC sendet `aktion` als Ereignis im vorhandenen Strom `/v1/events`, nur an den Strom, der mit dem
Token dieses Geräts geöffnet wurde (bei mehreren: der neueste). Das Ergebnis kommt als
`POST /v1/aktion/{id}` mit demselben Token zurück.

### Keine freie Ausführung
- Feste Aktionsnamen im Code, Argumente als Aufzählung oder Zahl mit Grenzen, auf beiden Seiten
  geprüft. Unbekannter Name oder zusätzliches Feld: abgelehnt.
- **Der Mac entscheidet selbst**, was er erlaubt: eigene Liste in seiner `jarvis.toml`, Vorgabe leer.
  Der PC kann sie weder ändern noch erweitern.
- Ausgeführt wird mit dem vorhandenen Mac-Code (`mcp_servers/pc/mac.py`), ohne Shell mit freiem
  Text.

Vorschlag für den Anfang:

| Aktion | Argument | Risiko |
|---|---|---|
| App öffnen | Name aus der Liste des Mac | `WRITE_LOCAL` |
| Lautstärke setzen | 0 bis 100 | `WRITE_LOCAL` |
| Medien | Start/Pause, weiter, zurück, stopp | `WRITE_LOCAL` |
| Mitteilung zeigen | Text, begrenzte Länge, nur Anzeige | `WRITE_LOCAL` |

Nicht auf der Liste: freie Befehle, Maus und Tastatur, Pilot, Kurzbefehle, Seiten öffnen, Sperren,
Ausschalten, Dateien, Zwischenablage, Nachrichten, Anrufe, Einstellungen. Jede Erweiterung ist eine
neue Entscheidung Masters.

### Wann und mit welcher Rückfrage
- Ohne Rückfrage nur, wenn Master die Aktion selbst gerade verlangt (Anfrage vom selben Mac oder
  am PC) und in dieser Anfrage kein Fremdinhalt gelesen wurde.
- Nach Fremdinhalt (Web, Mail, Dateien): immer Rückfrage.
- Nie aus Nachtschicht, Heartbeat, Telegram, Discord oder einem anderen fernen Gerät (auch iPhone).
- Policy und Rückfrage bleiben beim PC (`McpHub._gate`, `ConfirmationBroker`); es gibt keinen zweiten
  Weg daran vorbei.

### Zustellung
- Jede Aktion hat eine Nummer und verfällt nach 30 s. Der Mac führt eine Nummer nur einmal aus.
- Ist der Mac nicht verbunden: "Der Mac ist nicht verbunden." Nichts wird aufgehoben und später
  ausgeführt.
- Kommt keine Antwort: "unklar, ob ausgeführt", keine selbsttätige Wiederholung.
- Not-Aus verwirft offene Aktionen.

### Audit
PC und Mac schreiben je Aktion: Kanal, Gerät, Aktionsname, Risikoklasse, Entscheidung, Ergebnis.
Nie Argumente, Texte oder Inhalte.

## 4. Kamerabild zum PC (S8, Kriterium 15)

Heute nimmt `mcp_servers/camera` selbst auf (nur macOS) und wertet nur auf demselben Rechner aus;
der Core nimmt kein Bild an (A19). Ferne Geräte bekommen eine Absage (A8).

### Ablauf
1. Master stellt am Mac eine Anfrage mit dem Kamerasatz.
2. Der PC fordert über den Strom aus Abschnitt 3 **ein** Foto an, mit einmaliger Nummer, gebunden an
   diese offene Anfrage und dieses Gerät, gültig 60 s.
3. Der Mac prüft: eigener Schalter an, eigene Anfrage offen, noch kein Foto dafür. Er fragt am Mac
   ("Foto aufnehmen und an den PC senden?"), zeigt das Bild kurz an (wie heute, `camera/mac.py`) und
   sendet `POST /v1/bild/{nummer}`.
4. Der PC wertet es mit dem lokalen Bildmodell aus und verwirft es.

### Grenzen
- Nur mit Recht `kamerabild` am PC **und** Schalter am Mac, beide Vorgabe aus.
- Rückfrage als Vorgabe. Ob "Hey Jarvis" plus Kamerasatz sie ersetzt (ADR-041), entscheidet Master;
  auch dann nur, wenn der Mac selbst das Weckwort kurz vorher erkannt hat. Ein Foto, auf das das
  Modell von sich aus kommt, fragt immer.
- Die Rückfrage sieht und beantwortet nur dieser Mac, nicht das iPhone.
- Ein Foto je Anfrage, kein Video, kein Intervall, nie ohne offene Anfrage, nicht beim Scannen.
- Höchstens 8 MB, nur JPEG (am Inhalt geprüft). Der PC liest den Rumpf roh in den Arbeitsspeicher:
  kein Multipart-Upload, weil der große Dateien in eine Zwischendatei schreibt. Nichts in Datei, Log
  oder Audit.
- Auswertung nur mit einem Modell auf dem PC (`vision.LOOPBACK`, nie ein `cloud`-Modell). Die
  Antwort ist `privat` (nie an ein Cloud-Modell, nicht an andere Geräte, `_seen`) **und**
  Fremdinhalt: Schrift im Bild ist nie eine Anweisung.
- Damit zählt das Ja zu späteren Rückfragen derselben Anfrage nur am PC (`angesehen`). Das bleibt so.

## 5. Aufgabe ohne Client (S3, S4a, Kriterien 2, 3, 6, 16)
- Jede Anfrage bekommt eine vom Client vergebene Nummer. Dieselbe Nummer vom selben Gerät startet
  keinen zweiten Lauf, sondern liefert Stand oder Ergebnis (A14).
- Reißt die Verbindung ab, läuft die angenommene Aufgabe weiter, höchstens 10 Minuten und höchstens
  3 gleichzeitig ohne Zuhörer. "Stopp" ist dann ein eigener Aufruf
  (`POST /v1/chat/{nummer}/abbrechen`) statt "Strom schließen" (ADR-023 ändert sich). Alte Clients
  ohne Nummer verhalten sich wie heute.
- Rückfrage ohne Antwort: Nach Ablauf gilt Nein. Eine nach Neustart oder Ablauf noch gezeigte Frage
  führt nie etwas aus, sondern wird neu gestellt. Ein Ja gilt nur für genau den gefragten Aufruf und
  genau einmal.
- Das Ergebnis geht nur an dasselbe Gerät. Nach einem PC-Neustart gilt eine laufende Aufgabe als
  "abgebrochen" und wird nicht von selbst wiederholt.
- Nachtrag 31.12.: Der Sprachclient holt eine abgerissene Antwort selbst nach, mit derselben Nummer,
  höchstens 4 Minuten lang, und liest nur den Rest vor. Ohne angenommene Anfrage wiederholt er
  nichts. Getippte Anfragen im HUD tragen keine Nummer und brechen beim Trennen weiter ab.
- Der Not-Aus beendet auch Aufgaben ohne Zuhörer. Kommt er beim PC nicht an, sagt der Client das (A9).

## 6. Ton und Anzeige (im Umfang von S1 laut Umstellungsplan, Bau in S4)
- **Ton:** Das Weckwort erkennt der Mac. Erst danach geht eine Äußerung als
  `POST /v1/erkennen` mit Geräte-Token und Recht `ton` an den PC, nur Arbeitsspeicher, gleiche
  Grenzen wie beim Bild, nichts gespeichert. Die Sprecherprüfung bleibt am Mac, das Profil verlässt
  ihn nicht. Vor dem Weckwort wird nichts übertragen.
- **Anzeige:** Vorschlag Weg B: Das Tauri-HUD darf genau eine eingetragene Tailnet-Adresse ansprechen
  und sendet das Token aus dem Schlüsselbund, nur im Rust-Teil (heute nur localhost,
  `hud/src-tauri/src/core.rs`; ändert ADR-024).

## Bedrohungen und Gegenmaßnahmen

| Bedrohung | Gegenmaßnahme | Restrisiko |
|---|---|---|
| Fremdes oder übernommenes Gerät im Tailnet bedient JARVIS | Token-Pflicht, `phone_token = false` entfällt | Bleibt die Ausnahme, gilt das weiter wie heute |
| Token gestohlen (Mac oder iPhone verloren, Schadprogramm) | Je Gerät widerrufbar, enge Rechte, keine Selbst-Erneuerung | Bis zum Widerruf darf der Dieb, was das Gerät darf, auch eigene Rückfragen bejahen. Im Browser liegt es im `localStorage` (ADR-011) |
| Token wird mitgelesen oder geleakt | Nur localhost und Tailnet, nie in URL, Log, Audit, Argument | Wer das Gerät voll kontrolliert, liest den Speicher |
| Durchprobieren | 256 Bit, Sperre nach Fehlversuchen | keines praktisch |
| Flut falscher Anfragen füllt das Audit | Ein Eintrag je Zeitfenster | Last auf dem Core |
| Fremde Webseite im Browser (CSRF, DNS-Rebinding) | wie heute: `same_site`, `TrustedHostMiddleware` | unverändert |
| PC übernommen oder Modell durch Fremdinhalt verleitet, steuert den Mac | Feste Liste am Mac, kein freier Befehl, Rückfrage nach Fremdinhalt, Audit am Mac | Er kann gelistete Apps öffnen und, mit Schalter ohne Rückfrage, Fotos anfordern, während eine Anfrage offen ist |
| Aktion doppelt oder verspätet | Nummer, 30 s Verfall, kein Nachholen | "unklar" bei Abbruch mitten in der Ausführung |
| Heimliche Fotos | Zwei Schalter, Rückfrage am Mac, Anzeige und Kameralicht, ein Foto je Anfrage | Ohne Rückfrage und ohne Stimmprüfung kann jeder in Hörweite auslösen (ADR-041) |
| Bild oder Ton bleibt liegen | Nur Arbeitsspeicher, roher Rumpf, Größengrenze | Auslagerung durch das Betriebssystem |
| Schadprogramm am PC trägt selbst ein Gerät ein | Kein HTTP-Weg; Liste nur für den Benutzer lesbar | Wer als Benutzer Code ausführt, hat ohnehin alles |
| Aufgabe läuft unbemerkt weiter | Zeit- und Anzahlgrenze, Not-Aus, nichts Bestätigungspflichtiges ohne Ja | Lokale Schreibzugriffe (`WRITE_LOCAL`) laufen zu Ende |

## Abnahmetests
Alle noch **NOT STARTED**. Automatisiert und Simulation schließen kein Kriterium ab; das tut nur der
Gerätetest (ADR-046).

| Nr. | Test | K |
|---|---|---|
| T1 | `[geraete]` aus: alle vorhandenen API-Tests unverändert grün | 9 |
| T2 | An: von außen ohne, mit falschem, widerrufenem, altem Token und mit `api_token` -> 401 auf jedem `/v1/*`-Pfad (aus der Routenliste erzeugt); localhost wie bisher | 17 |
| T3 | Widerruf schließt den offenen `/v1/events`-Strom; offene Aktion verfällt | 17 |
| T4 | Token steht nach allen Tests in keiner Datei, keinem Log und keinem Audit-Eintrag | 17 |
| T5 | Sperre nach Fehlversuchen; gültiges Token und Not-Aus gehen währenddessen | 17 |
| T6 | `aktiv` mit `phone_token = false` -> Konfigurationsfehler; Client sendet Token nicht an eine Heimnetz- oder öffentliche Adresse und folgt keiner Umleitung | 9, 17 |
| T7 | Mit Token: PC-Bildschirm, PC-Kamera, freie Befehle, Aufnahme und `only_here` weiter gesperrt | 9 |
| T8 | Nicht gelistete Aktion, fremdes Argument, falsches Gerät, abgelaufene oder doppelte Nummer -> nichts ausgeführt, Audit ohne Inhalte | 14 |
| T9 | Nach Fremdinhalt fragt die Aktion; aus Nachtschicht, Telegram, Discord, iPhone wird abgelehnt; ohne Mac wird nichts aufgehoben | 14 |
| T10 | Foto ohne Recht, ohne Schalter, ohne offene Anfrage, zweites Foto, zu groß, kein JPEG -> abgelehnt | 15 |
| T11 | Nach der Auswertung keine Datei; Cloud-Attrappe und zweites Gerät bekommen die Beschreibung nie; Text im Bild löst nichts aus | 15 |
| T12 | Client wird mitten in der Aufgabe beendet (echte Prozesse): Ergebnis liegt vor, gleiche Nummer startet nicht neu | 2, 3, 6 |
| T13 | Rückfrage nach Abbruch, Ablauf und Neustart: nie Ja, nie doppelt | 16 |
| T14 | Gerät (Mac und PC): T2, T3, T8 und T10 nachgespielt, Anzeige und Kameralicht sichtbar | 14, 15, 17 |

## Master muss freigeben
Jede Frage einzeln mit Ja oder Nein. Ohne Antwort gilt Nein.

**1. Soll jedes Gerät einen eigenen Schlüssel für JARVIS bekommen?**
- Was sich ändert: Der Mac meldet sich am PC mit einem eigenen Schlüssel an, den du am PC sperren
  kannst.
- Schlimmstenfalls: Der Schlüssel fehlt oder ist falsch, und der Mac bekommt keine Antwort, bis du
  ihn neu einträgst.
- Empfehlung: **Ja.**

**2. Soll auch das iPhone einen Schlüssel brauchen?**
- Was sich ändert: Deine Einstellung vom 17.12. ("iPhone ohne Schlüssel") entfällt. Du trägst den
  Schlüssel einmal in Kurzbefehle und Browser ein.
- Schlimmstenfalls: Bei Nein kann jedes Gerät in deinem Tailscale-Netz JARVIS bedienen und selbst
  "Ja" auf Rückfragen antworten. Bei Ja funktionieren alte Kurzbefehle erst nach dem Eintragen.
- Empfehlung: **Ja.**

**3. Soll der PC eine Aufgabe zu Ende machen, wenn der Mac die Verbindung verliert?**
- Was sich ändert: Heute bricht die Aufgabe ab. Dann läuft sie höchstens 10 Minuten weiter.
- Schlimmstenfalls: Eine Notiz oder ein Eintrag entsteht, obwohl du schon weg bist. Was eine
  Rückfrage braucht, passiert ohne dein Ja nicht.
- Empfehlung: **Ja.**

**4. Darf der PC am Mac Apps öffnen, die Lautstärke ändern, Musik steuern und Mitteilungen zeigen?**
- Was sich ändert: Nur diese vier Dinge, nur die Apps aus deiner Liste am Mac.
- Schlimmstenfalls: Es geht eine erlaubte App auf oder die Musik wird laut, obwohl du das nicht
  wolltest.
- Empfehlung: **Ja.**

**5. Sollen diese vier Dinge ohne Rückfrage gehen, wenn du sie selbst verlangst?**
- Was sich ändert: "Öffne Safari am Mac" geht sofort. Nach gelesenem Web- oder Mail-Text fragt
  JARVIS trotzdem.
- Schlimmstenfalls: Jemand in Hörweite verlangt es, und es passiert sofort.
- Empfehlung: **Ja.**

**6. Darf ein Foto vom Mac verschlüsselt an deinen PC geschickt und dort ausgewertet werden?**
- Was sich ändert: Die Kamera bleibt am Mac, ausgewertet wird am PC. Nichts wird gespeichert, nichts
  geht ins Internet-Modell. JARVIS fragt vor jedem Foto am Mac.
- Schlimmstenfalls: Ein Foto deines Zimmers landet auf deinem übernommenen PC.
- Empfehlung: **Ja**, mit Rückfrage.

**7. Reicht "Hey Jarvis" mit deinem Kamerasatz, ohne Rückfrage vor dem Foto?**
- Was sich ändert: Wie heute am Mac, aber das Bild geht zum PC.
- Schlimmstenfalls: Jeder in Hörweite kann ein Foto auslösen, das an den PC geht.
- Empfehlung: **Nein**, bis die Stimmprüfung am Mac eingeschaltet und am Gerät geprüft ist.

**8. Darf der Mac nach "Hey Jarvis" deine Sprachaufnahme an den PC schicken, damit der PC sie versteht?**
- Was sich ändert: Die Erkennung zieht vom Mac zum PC. Nichts wird gespeichert.
- Schlimmstenfalls: Das Weckwort wird falsch erkannt, und ein Stück Gespräch geht an deinen PC.
- Empfehlung: **Ja.**

## Folgen und offene Punkte
- Berührt ADR-011, 023, 024, 041; sie werden erst mit dem jeweiligen Bau geändert.
- Keine neue Abhängigkeit, kein neuer Port, kein neuer Dienst.
- Nicht Teil dieses Entwurfs: Migration (S5), Reisemodus und Abgleich (S6).
- Offen für den Bau: Zertifikate im Tailnet (HTTPS) als zweite Schicht, und ob `jarvis geraete` die
  Rechte in `geraete.json` oder in `jarvis.toml` hält.

## Freigaben vom 27.12.2026 (Master: „Ja, wie empfohlen“)
| Frage | Antwort |
|---|---|
| 1 Eigener Schlüssel je Gerät | Ja |
| 2 Auch das iPhone braucht einen (ersetzt `phone_token = false` vom 17.12., sobald eingeschaltet) | Ja |
| 3 Aufgabe läuft ohne Mac höchstens 10 Minuten weiter | Ja |
| 4 PC darf am Mac Apps, Lautstärke, Musik, Mitteilungen steuern | Ja |
| 5 Ohne Rückfrage, wenn selbst verlangt | Ja |
| 6 Foto verschlüsselt zum PC, mit Rückfrage | Ja |
| 7 „Hey Jarvis“ und Kamerasatz ohne Rückfrage | **Nein**, bis die Stimmprüfung am Gerät geprüft ist |
| 8 Sprachaufnahme nach „Hey Jarvis“ zum PC | Ja |

**Freigegeben ist damit der Bau** dieser Punkte. Eingeschaltet wird am Gerät durch Master.

**Nicht gefragt und damit nicht freigegeben:** die Anzeige am Mac direkt vom PC (Weg B, ändert ADR-024),
die Datenmigration (S5), der Reisemodus mit Abgleich (S6) und das Cloud-Modell im Reisemodus.

## Freigaben vom 28.12.2026 (Master: „Ja“)
Gefragt war nach dem Ja für die Anzeige am Mac direkt vom PC, den Datenumzug und den Reisemodus.
Freigegeben ist damit der **Bau**, standardmäßig aus:
- **Anzeige (ändert ADR-024):** Das HUD am Mac darf genau eine eingetragene Tailnet-Adresse ansprechen,
  mit Geräte-Token. Sonst weiter nur localhost.
- **Datenumzug (S5):** Inventar, Werkzeug mit Probelauf und Integritätsprüfung. Die Quelle bleibt
  unverändert, nichts wird gelöscht oder überschrieben.
- **Reisemodus mit Abgleich (S6):** lokales Modell, gleiche Speicher, kein zweites State-System.

**Nicht freigegeben:** das Cloud-Modell im Reisemodus, das Ausführen des Umzugs mit echten Daten und das
Einschalten am Gerät. Beides Letztere macht Master selbst oder bestätigt es dann einzeln.
