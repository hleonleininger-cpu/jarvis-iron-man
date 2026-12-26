# Sicherheit

## Ketten, die jede Aktion durchläuft
1. Netz: nur localhost und Tailnet, Token für die API (ADR-003, ADR-011).
2. Policy je Risikoklasse: READ und WRITE_LOCAL frei; umkehrbar, unumkehrbar und Außenwirkung mit
   Rückfrage; FINANCIAL gesperrt; Unbekanntes gesperrt.
3. Hub: prüft vor jedem Werkzeugaufruf, auch für feste Befehle. Eigene Sperren für Telegram,
   Discord und Nachtschicht.
4. Audit ohne Inhalte. Not-Aus (ADR-018).

Secrets liegen im Schlüsselbund (ADR-006). Kamera nur am Mac nach dem Weckwort (ADR-041). Mail geht
nie an ein Cloud-Modell (ADR-035).

## Im Zweig, noch nicht übernommen
| Zweig | Inhalt |
|---|---|
| `claude/v1-netz` (184b121) | `host` und `phone_host` nur localhost oder Tailnet |
| `claude/v1-iphone-sperre` (efb37e8) | iPhone ohne Bildschirm und Kamera, keine freien Systembefehle von fern |

## Bekannte Grenzen
- `phone_token = false` ist weiter möglich (Masters Entscheidung vom 17.12.).
- Ein erlaubter Testbefehl in einem Bauauftrag führt fremd geschriebenen Code aus (ADR-028).
- Die Mail-Regel erkennt keine Webmail auf dem Bildschirm.
- Die vorhandene Websuche ist nach gelesener Mail nicht gesperrt (Masters Entscheidung vom 26.12.2026).
- Gespeichertes trägt keine Herkunft.
- Das Repository ist öffentlich. Private Angaben, Adressen und Zeitpläne gehören nicht hinein.

## Kosten
Vor jeder Ausgabe: Was kostet es, was bringt es, was geht auch kostenlos. Dann Masters Ja. Die
Policy sperrt Zahlungen unabhängig davon.
