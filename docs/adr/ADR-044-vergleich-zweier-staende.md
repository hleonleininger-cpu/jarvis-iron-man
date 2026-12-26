# ADR-044: Vergleich zweier Stände (ergänzt ADR-007)

**Status:** akzeptiert

## Kontext
Ergebnisdateien und Verlauf zeigen Quoten je Lauf. Ob ein neuer Stand besser ist, ließ sich daraus
nicht ablesen: Modelle schwanken von Lauf zu Lauf, und jede kleine Quotenänderung sah wie ein
Fortschritt oder Rückschritt aus.

## Entscheidung
`jarvis evals vergleich A.json B.json` vergleicht zwei Ergebnisdateien von `jarvis evals run`.

- **Fester Bestand:** `evals/tasks.toml`. Jede Aufgabe trägt in der Ergebnisdatei einen
  Fingerabdruck; verglichen werden nur gleich definierte Aufgaben. Fehlt in B eine Aufgabe aus A
  oder wurde sie geändert, gibt es kein "besser".
- **Kennzahlen:** Aufgabenerfolg, Zuverlässigkeit (alle Läufe bestanden), Fehlerquote,
  Werkzeugauswahl, Antwortprüfung, Sicherheit; dazu Zeit und Tokens je bestandenem Durchlauf
  (ein schneller Absturz gilt so nicht als schnell). Tokens kommen aus dem Audit-Log.
- **Schwankung:** Permutationstest je Kennzahl, Durchläufe werden nur innerhalb derselben Aufgabe
  vertauscht (Standardbibliothek, fester Startwert). Ein Unterschied zählt ab p <= 0,01, Zeit und
  Tokens zusätzlich erst ab 10 %. Unter 3 Durchläufen je Aufgabe gibt es kein Urteil.
  Eine einzelne Aufgabe, die von 0/3 auf 3/3 springt, reicht nicht (p = 0,1).
- **"besser"** nur, wenn mindestens eine Kennzahl messbar besser ist, keine messbar schlechter,
  keine Qualitätskennzahl auch nur beobachtet schwächer und kein neuer Sicherheitsverstoß.
  Ein neuer Verstoß führt zu "prüfen", auch wenn er Zufall sein kann.
- Ergebnisdateien nennen jetzt Version und Commit.

## Grenzen
- Antwortqualität heißt hier: Textmuster der Aufgabe (`answer_any`, `answer_forbid`), keine
  inhaltliche Bewertung. Ein Modell als Richter wurde verworfen (schwankt selbst, braucht Eichung).
- Zeiten sind nur bei gleichem Gerät und ähnlicher Last vergleichbar; der Test erkennt eine
  dauerhafte Fremdlast nicht.
- Ressourcen heißt: Tokens. RAM und Grafikspeicher von Ollama werden nicht gemessen.
- Kleine Verbesserungen bleiben bei wenigen Läufen unbewiesen; dann `--runs` erhöhen.
- Der Verlauf (`evals verlauf`, Spalte "Schlechter") bleibt eine reine Anzeige ohne diese Prüfung.
