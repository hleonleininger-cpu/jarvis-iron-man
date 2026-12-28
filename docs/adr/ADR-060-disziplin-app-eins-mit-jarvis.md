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

## Veröffentlichungsprozess (Auftrag des Architekten, 28.12.2026)
Dokumentiert, **nicht gebaut und nicht aktiviert**. Es gibt weder einen Schalter noch einen Auftrag, der
heute etwas in der App veröffentlichen kann. Die Entscheidung „ohne Rückfrage“ bleibt; die Stufen unten
sind Prüfungen, die JARVIS selbst bestehen muss, keine zusätzlichen Nachfragen.

### Ablauf, jede Stufe muss bestehen, sonst Abbruch mit Meldung
1. **Auftrag:** nur von Master an seinem Gerät. Ausschalter in `jarvis.toml`, Vorgabe aus.
2. **Zweig:** nie direkt auf `main`.
3. **Tests:** `npm test` und `npm run build`; bei Änderungen an der Oberfläche auch `npm run e2e`.
   Kein vorhandener Test darf gelöscht, übersprungen oder abgeschwächt werden.
4. **Änderungsprüfung:** Ein zweiter, unabhängiger Lauf liest den Diff gegen den Auftrag und gegen die
   Freigabegrenzen. Passt etwas nicht, wird nicht veröffentlicht.
5. **Sicherung:** Vorher Export der App-Daten (die App hat Export und tägliche Stände) und Notieren der
   laufenden Version. Ohne gelungene Sicherung keine Veröffentlichung.
6. **Veröffentlichen:** Merge nach `main` (geht bei Vercel sofort online).
7. **Nachprüfung:** Seite lädt, Stand entspricht dem Merge. Sonst sofort Rückweg.
8. **Bericht:** Was geändert wurde, Version davor und danach.

### Rückweg
- Sofort die vorige Vercel-Version wieder ausliefern, danach den Merge auf `main` rückgängig machen
  (neuer Commit, kein Force-Push).
- Der Rückweg stellt nur den Code wieder her, nicht die Daten. Deshalb sind Datenänderungen ausgenommen.

### Freigabegrenzen: nie ohne Masters ausdrückliches Ja
Datenbank-Migrationen und alles, was Daten ändert oder löscht; Edge Functions; Anmeldung,
Zugriffsregeln (RLS) und Push; Geheimnisse und Umgebungsvariablen; neue Abhängigkeiten; neue Kosten oder
Dienste; Änderungen an den Tests oder an diesem Prozess selbst.
