# PC aufwecken mit der Klatsch-Geste

Stand 29.12.2026: nur mit Attrappen geprüft, an keinem Gerät. Regeln: ADR-003, Ergänzung.

## Was geht und was nicht

| PC vorher | Wecksignal | HUD am PC |
|---|---|---|
| Energiesparen oder Ruhezustand, du warst angemeldet | weckt | JARVIS läuft weiter; das HUD ist nach dem Entsperren zu sehen |
| Heruntergefahren | weckt nur mit passendem BIOS und Windows | erst **nach deiner Anmeldung** |

- Der Sperrbildschirm bleibt. Vor der Anmeldung startet JARVIS nicht und kein HUD kann darüber
  erscheinen. Eine automatische Anmeldung ist nicht gebaut.
- Der Autostart (`scripts/jarvis-start-pc.ps1 -Einrichten`) gehört zu deinem Benutzer und startet
  JARVIS nur **zwischen 14:00 und 22:30**. Außerhalb bleibt JARVIS nach dem Hochfahren aus.
  `jarvis wache` startet nur nach Abstürzen neu, es ist kein Autostart.
- Der Mac wartet 3 Minuten. Meldest du dich später an, öffnet der Autostart das HUD selbst
  (im Zeitfenster).
- Weckt Windows nur durch das Netz, kann es nach etwa 2 Minuten ohne Eingabe wieder schlafen.

**Ohne Wecken (PC aus):** Ansicht und Startlied laufen trotzdem am Mac. Dafür braucht die
`jarvis.toml` am Mac selbst `[startmusik] ohne_rueckfrage = true` und `SPOTIFY_MAC_DEVICE`.

## 1. Am PC

1. **Netzwerkkabel** an PC und Router. Über WLAN nicht vorgesehen.
2. **BIOS/UEFI** (beim Start meist Entf oder F2): "Wake on LAN" einschalten (heißt auch "Power On By
   PCI-E" oder "Resume by LAN"). "ErP" oder "Deep Sleep" ausschalten.
3. **Geräte-Manager**, Netzwerkadapter, dein Kabeladapter, Eigenschaften:
   - "Erweitert": "Wake on Magic Packet" auf "Aktiviert".
   - "Energieverwaltung": "Gerät kann den Computer aus dem Ruhezustand aktivieren" und "Nur Magic
     Packet ..." anhaken.
4. **Schnellstart aus:** Systemsteuerung, Energieoptionen, "Auswählen, was beim Drücken von
   Netzschaltern geschehen soll", "Schnellstart aktivieren" abhaken.
5. **Gerätenummer (MAC) finden:** in PowerShell `getmac /v` oder `ipconfig /all`, beim
   Kabeladapter "Physische Adresse".

## 2. Am Mac

1. Geste und PC müssen schon eingerichtet sein: `[voice] klatsch_start = true` und der Eintrag
   `pc_knoten` (siehe ANLEITUNG-GERAETE.md).
2. Zu Hause die Gerätenummer des Routers finden: `route -n get default` zeigt "gateway", dann
   `arp -n <diese Adresse>`.
3. In der `jarvis.toml` am Mac (nie ins Repository):

   ```toml
   [voice]
   pc_wecken_mac = "..."     # vom PC
   pc_wecken_router = "..."  # vom Router
   ```

4. JARVIS neu starten. Fragt macOS nach dem Zugriff auf das lokale Netzwerk, erlauben
   (Systemeinstellungen, Datenschutz, Lokales Netzwerk).

## 3. Test

1. PC in den Energiesparmodus, Mac im selben Heimnetz.
2. Zweimal klatschen, dann "Hey Jarvis". Der Mac öffnet sofort.
3. In `~/.jarvis/logs/voice.log` steht "Wecksignal an den PC geschickt." Der PC geht an; nach dem
   Entsperren ist das HUD zu sehen.
4. Danach dasselbe nach "Herunterfahren". Bleibt der PC aus: Punkte 2 bis 4 am PC prüfen.

Zwischen zwei Wecksignalen liegen mindestens 5 Minuten. "Stopp" oder Not-Aus beendet das Warten.
