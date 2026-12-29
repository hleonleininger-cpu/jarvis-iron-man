# ADR-003: Nur localhost und Tailnet

**Status:** akzeptiert. "Keine Cloud-Modelle, keine API-Schlüssel" ist durch ADR-021 und ADR-035
geändert (Cloud-Hauptmodell mit Schlüssel im Schlüsselbund, Mail bleibt lokal). Bindung und Zugang
bleiben wie unten.

## Kontext
Der Core läuft auf dem Windows-PC, kein Gerät im Dauerbetrieb. Das iPhone soll später zugreifen
können, der Core darf aber nie offen im Internet oder im Heimnetz stehen.

## Entscheidung
- Standardbindung ist `127.0.0.1`.
- Zugriff von außen nur über ein privates Tailnet (Tailscale), indem der Server an die konkrete
  Tailnet-Adresse gebunden wird.
- Der Server lauscht nur auf localhost oder im Tailnet (`100.64.0.0/10`, `fd7a:115c:a1e0::/48`,
  Namen auf `.ts.net`). Die Konfigurationsprüfung lehnt bei `host` und `phone_host` alles andere ab:
  Wildcard-Adressen (`0.0.0.0`, `::`, `*`, leer), Heimnetz-Adressen (`192.168.x.x`, `10.x.x.x`,
  `.local`) und Rechnernamen ohne Domain (verschärft am 25.12.2026, Masters Freigabe).
  `phone_host` nimmt nur eine Tailscale-IP.
- Der Server beantwortet nur Anfragen, deren Host-Header die eigene Adresse nennt (127.0.0.1,
  localhost oder die konfigurierte Tailnet-Adresse). Das verhindert, dass eine fremde Webseite
  per DNS-Rebinding im Browser des Nutzers mit dem Core spricht.
- Keine Cloud-Modelle, keine API-Schlüssel; Ollama läuft lokal. Die Konfiguration lehnt eine
  `ollama_base_url` ab, die nicht auf diesen Rechner, das Heimnetz (private Adressen, `.local`,
  Rechnernamen ohne Domain) oder das Tailnet (`100.64.0.0/10`, `.ts.net`) zeigt. Anfragen an
  Ollama ignorieren System-Proxys (HTTP_PROXY), damit Gesprächsinhalte das Netz nicht verlassen.
- Ollama reicht manche Modelle auch über die lokale Adresse an seine Cloud weiter. Namen mit dem
  Tag `cloud` oder `…-cloud` werden deshalb überall abgelehnt, wo ein lokales Modell erwartet wird
  (27.12.2026). Ein umbenanntes oder kopiertes Cloud-Modell erkennt diese Namensregel nicht: beim
  Ollama-Server zusätzlich `OLLAMA_NO_CLOUD=1` setzen.

## Konsequenzen
- Kein Port-Forwarding, keine öffentliche Angriffsfläche.
- Zugriffe über das Tailnet brauchen das Zugangstoken (ADR-011). Einzige Ausnahme ist Masters
  Schalter `phone_token = false` für die Handy-Adresse.
- Der Core ist nur erreichbar, solange der PC läuft.

## Ergänzung 29.12.2026: ein Wecksignal ins Heimnetz (Vorgabe aus)

**Freigabe:** Entscheidung des Nutzers vom 29.12., dem Umsetzer über den auftraggebenden Agenten
weitergegeben, nicht direkt geprüft. Ausgeschaltet, bis Master selbst die Werte einträgt.

Der Mac darf ein Wake-on-LAN-Paket an den PC senden. Das ist die einzige Ausnahme:

- nur als lokaler Rundruf (`255.255.255.255`, Port 9), nur an `[voice] pc_wecken_mac`;
- nur, wenn der Router die Gerätenummer `pc_wecken_router` hat (also zu Hause);
- nur durch die Geste "Doppelklatschen, dann Hey Jarvis/Ultron" (`klatsch_start`), nur wenn der PC
  gar nicht antwortet (eine Absage heißt: er ist an), höchstens alle 5 Minuten;
- danach bis 3 Minuten Warten im Hintergrund, dann das vorhandene `/v1/hud/open`. "Stopp", Not-Aus
  (auch vom HUD), Schlafmodus und Beenden brechen ab;
- Gerätenummern und Adressen stehen nie in Ausgaben, Logs oder Audit (Audit: nur `pc_wecken`).

Es wird nichts empfangen und kein Dienst im Heimnetz geöffnet. Nicht gebaut: automatische Anmeldung
am PC.
