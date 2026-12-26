# Vorlage J-028: JARVIS erreichen, wenn PC und Mac aus sind (Alexa)

Stand 25.12.2026. Nur Vorschlag, nichts gebaut, kein Konto angelegt.

**Zu den Quellen:** „geprüft“ heißt, per Websuche in Treffern der verlinkten offiziellen Seite
gefunden. Die Seiten selbst wurden nicht geöffnet (`developer.amazon.com` und `aboutamazon.de` sind
in dieser Sitzung gesperrt). Vor einem Bau nachlesen. Alles andere ist als ungeprüft markiert.

## Kurz

Sind PC und Mac aus, läuft JARVIS nicht. Kern, Gedächtnis, Kalender-Zugang und Schlüssel liegen auf
diesen Rechnern (ADR-032). Alexa ist nur Mikrofon und Lautsprecher und ändert daran nichts.
Erreichbar wird JARVIS erst, wenn etwas dauerhaft läuft oder einen der Rechner wecken kann.

## Empfehlung

Keinen Alexa-Anschluss bauen. Stattdessen, in dieser Reihenfolge:

1. Für Wecker, Timer und Erinnerungen ohne Rechner die Bordmittel von Alexa oder iPhone nutzen.
2. Wenn JARVIS selbst gebraucht wird: den PC über den Router wecken (kein neues Gerät, keine Cloud
   mit Gesprächsinhalten) und einen iPhone-Kurzbefehl zum Fragen anlegen.
3. Ein Dauerläufer-Gerät erst, wenn sich zeigt, dass das nicht reicht. Master hat es am 12.12.
   abgelehnt (`CHECKLISTE.md`).

Vorher eine Frage an Master: Was soll gehen, wenn beide aus sind? Erinnern, etwas nachschlagen
oder den PC starten? Davon hängt alles ab.

## Was ein eigener Alexa-Skill bräuchte

- Einen HTTPS-Dienst, der aus dem Internet erreichbar ist, und die Prüfung, dass Anfragen wirklich
  von Alexa kommen (geprüft:
  [Host a Custom Skill as a Web Service](https://developer.amazon.com/docs/custom-skills/host-a-custom-skill-as-a-web-service.html)).
  Oder eine AWS-Lambda-Funktion. Ein Skill bei Amazon gehostet bekommt Lambda und Speicher in
  festen Grenzen (geprüft:
  [Usage Limits](https://developer.amazon.com/en-US/docs/alexa/hosted-skills/usage-limits.html)).
- Zum Testen auf den eigenen Geräten keine Zertifizierung: gleiches Konto wie das
  Entwicklerkonto, passende Sprache (geprüft:
  [Test and Debug](https://developer.amazon.com/pt-BR/docs/alexa/test/test-your-skill-overview.html)).
- Der Aufruf wäre „Alexa, frag … “. Freie Fragen gehen nur eingeschränkt über den Slot-Typ
  `AMAZON.SearchQuery` mit festen Einleitungswörtern (geprüft:
  [Slot Type Reference](https://developer.amazon.com/en-US/docs/alexa/custom-skills/slot-type-reference.html)).
- Zugriff auf die Alexa-Einkaufs- und To-do-Listen haben Skills seit 1.7.2024 nicht mehr (geprüft:
  [Deprecated Features](https://developer.amazon.com/en-US/docs/alexa/ask-overviews/deprecated-features.html)).

Entscheidend: Der Dienst hinter dem Skill kann einen ausgeschalteten Rechner nicht fragen. Er
könnte nur selbst antworten, also ein zweites, kleineres JARVIS in der Cloud mit eigenen Daten.
Das widerspricht „keine parallelen State-Systeme“ und ADR-003.

## Welche Daten das Haus verlassen würden

| Weg | Was extern ist |
|---|---|
| Alexa selbst | Gesprochenes wird in Amazons Cloud verarbeitet. Aufnahmen lassen sich löschen, automatisch nach 3 oder 18 Monaten entfernen oder gar nicht speichern (geprüft: [Amazon-Hilfe](https://www.amazon.de/gp/help/customer/display.html?nodeId=GHXNJNLTRWCTBBGW)) |
| Eigener Skill | Zusätzlich Kennung des Kontos und der erkannte Inhalt an den Dienst dahinter (geprüft: [JSON-Referenz](https://developer.amazon.com/en-US/docs/alexa/custom-skills/request-and-response-json-reference.html)). Was der Skill speichert, wird beim Löschen der Aufnahmen nicht mitgelöscht |
| Cloud-Ersatz für JARVIS | Gedächtnis, Notizen, Kalenderzugang und Schlüssel lägen bei AWS oder einem anderen Anbieter |

Mail dürfte auf keinem dieser Wege vorkommen (ADR-035).

## Kosten und Abhängigkeiten

- Skill in Amazons Hosting: nach den genannten Grenzen ohne Gebühr (Vermutung für ein privates
  Projekt mit wenig Nutzung). Eigenes AWS: Konto mit Zahlungsmittel, Freikontingente ungeprüft.
- Alexa+ (Amazons neuer Assistent, nicht nötig für einen Skill): in Deutschland seit 7.5.2026 im
  kostenlosen Early Access, danach in Prime enthalten, sonst 22,99 € im Monat (geprüft:
  [aboutamazon.de](https://www.aboutamazon.de/news/amazon-devices-und-services/alexa-plus-deutschland-start),
  [amazon.de](https://www.amazon.de/neuealexa/dp/B0FKNF7SQ6)). Ob klassische Skills unter Alexa+
  unverändert laufen: ungeprüft.
- Abhängig von Amazons Konto, Regeln und Diensten. Funktionen fallen weg, siehe Listen.
- Arbeit (Schätzung): einfacher Skill zum Wecken oder für eine feste Antwort 6 bis 10 h;
  Cloud-Ersatz mit Daten 30 h und mehr, plus Pflege.

## Alternativen

| Weg | Geht, wenn beide aus? | Extern | Kosten | Bewertung |
|---|---|---|---|---|
| Alexa-Erinnerungen, Routinen, Timer ([Hilfe](https://www.amazon.de/gp/help/customer/display.html?nodeId=G2PYLKJN3XVZ55EQ), geprüft) | ja, ohne JARVIS | wie Alexa | keine | sofort nutzbar; Einträge sieht JARVIS nicht |
| iPhone-Erinnerungen und Siri (ungeprüft) | ja, ohne JARVIS | Apple | keine | gut, falls Master den Apple-Kalender ohnehin nutzt |
| Router weckt den PC: FRITZ!Box „Wake on LAN“ ([AVM](https://fritz.com/service/wissensdatenbank/dok/FRITZ-Box-6690-Cable/36_Netzwerkgerat-uber-das-Internet-starten-Wake-on-LAN/), geprüft) | ja, JARVIS startet | Fernzugang des Routers | keine | nur mit FRITZ!Box (ungeprüft, welcher Router da steht), PC am LAN-Kabel, BIOS-Einstellung |
| Alexa weckt den PC: `WakeOnLANController` ([Amazon](https://developer.amazon.com/en-US/docs/alexa/device-apis/alexa-wakeonlancontroller.html), geprüft) | ja, ein Echo im selben Netz sendet das Signal | Amazon und Lambda, kein Gesprächsinhalt | vermutlich keine | eigener Smart-Home-Skill samt Kontoverknüpfung; nur sinnvoll, wenn „Alexa, PC an“ gewünscht ist |
| iPhone-Kurzbefehl auf `/v1/chat` über Tailscale ([Apple](https://support.apple.com/en-au/guide/shortcuts/apd58d46713f/2.0/ios), [Tailscale-Aktionen](https://tailscale.com/docs/features/mac-ios-shortcuts), geprüft) | nein, erst nach dem Wecken | nichts Neues | keine | guter Zugang zum Fragen, auch „Hey Siri“ |
| Kleines Gerät im Tailnet (Raspberry Pi oder alter Rechner) | ja | nur das bisherige Cloud-Modell (ADR-035) | Gerät grob 100 bis 200 € (Schätzung), Strom; Tailscale Personal ist kostenlos ([Preise](https://tailscale.com/pricing), geprüft) | einziger Weg zu JARVIS rund um die Uhr ohne neuen Anbieter; lokales Modell dort kaum brauchbar (Vermutung), Daten müssten dorthin umziehen |

Nicht empfohlen: Tailscale Funnel oder eine Portfreigabe, damit Alexa den Core direkt erreicht. Das
stellt JARVIS ins öffentliche Internet
([Funnel](https://tailscale.com/docs/features/tailscale-funnel), geprüft) und bricht ADR-003. Bei
ausgeschalteten Rechnern hilft es ohnehin nicht.

Der Mac: Ein zugeklapptes oder ausgeschaltetes MacBook lässt sich vermutlich nicht verlässlich
wecken (ungeprüft). Der Weckweg zielt deshalb auf den PC; der Sprachzugang läuft dann über das
iPhone.

## Offene Punkte und Freigaben

1. Was soll unterwegs oder bei ausgeschalteten Rechnern gehen?
2. Router-Modell; PC per Kabel angeschlossen?
3. Fernzugang am Router einschalten: ändert eine Sicherheitsgrenze, braucht Masters Ja.
4. Jeder Alexa-Skill: neuer Cloud-Dienst, Entwicklerkonto, eventuell AWS mit Kosten. Nur mit Ja,
   und das Konto legt eine volljährige Person an.
5. Dauerläufer-Gerät: nur, wenn Master die Entscheidung vom 12.12. ändert.
