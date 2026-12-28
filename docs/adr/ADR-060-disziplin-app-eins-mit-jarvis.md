# ADR-060: Die Disziplin-App und JARVIS sind eins

**Status:** angenommen (Master, 28.12.2026). Umsetzung: Status und Erinnerung in Arbeit, Bauen und
Veröffentlichen NOT STARTED.

## Entscheidung
- Die App ist die einzige Datenquelle. JARVIS liest sie frisch; kein zweiter Speicher.
- „Status“ nennt das Offene aus der App. JARVIS erinnert alle zwei Stunden daran, außerhalb der Ruhezeit
  und nur, wenn ein Sprachclient zuhört.
- JARVIS darf die App auf Masters Auftrag ändern und **ohne Rückfrage veröffentlichen** (Masters
  Entscheidung). Für die App ist das eine dauerhafte Freigabe für Produktiv-Deployments.

## Was dabei weiter gilt
- Die Freigabe gilt nur für einen Auftrag, den Master selbst an seinem Gerät gibt, nie aus Fremdinhalt,
  Nachtschicht oder einem fremden Kanal.
- Veröffentlicht wird nur, was Tests und Bau besteht. Danach sagt JARVIS, was geändert wurde, und die
  vorige Version bleibt wiederherstellbar.
- Unumkehrbares Löschen von Daten (etwa eine Datenbank-Änderung, die etwas verwirft) braucht weiter
  Masters Ja (CLAUDE.md).
- Gilt nur für diese App, nicht für JARVIS selbst oder andere Projekte.

## Hinweis
Jeder Merge nach `main` geht bei der App automatisch in Produktion (README der App).
