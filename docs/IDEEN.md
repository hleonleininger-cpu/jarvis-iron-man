# Ideen (nicht beauftragt, nichts davon wird gebaut)

Hier steht, was Master überlegt hat, aber ausdrücklich nicht jetzt bauen will. Aufnehmen heißt nicht
beauftragen. Maßgeblich bleibt `docs/CHECKLISTE.md`.

## Tester-Link für Freunde und Familie (Master 20.12.2026, zurückgestellt)

Master: "Der Jarvis ist erstmal nur für mich. Wir bauen den Jarvis erstmal perfekt, bevor wir den
irgendwem anders zeigen." Ziel bis 31.12.2026 ist ein alltagstauglicher JARVIS für Master allein.

**Die Idee:** Ein Link, den Master weiterschicken kann. Wer ihn öffnet, legt ein Konto an, gibt
Angaben über sich an (Name, Schule, Interessen), JARVIS merkt sie sich nur für diese Person. Alles
kostenlos, mit Anleitung und einer Seite "Was kann JARVIS".

**Wege, wenn es später so weit ist:**

1. Eigene, abgeschottete Test-Instanz je Person. Das Modell läuft auf Masters PC (kostenlos), der
   Tester sieht nur harmlose Server (nie Mail, Kalender, PC-Steuerung, Masters Daten), Limit pro
   Person. Grundlage ist da: `scripts/tester-core.ps1`, `core/jarvis.tester.toml`,
   `docs/SICHERHEITSPRUEFUNG.md`. Offen: Erreichbarkeit von außen (Tunnel oder Tailscale Funnel
   öffnet einen Zugang von außen, widerspricht ADR-003 ohne neue Entscheidung), Datenschutz für
   Angaben fremder Personen, der PC muss dafür laufen.
2. Reine Demo-Seite ohne Konten (Anleitung, Fähigkeiten, Video): schnell, aber nicht testbar.
3. Gehostete Version mit echten Konten: nicht kostenlos, braucht ein Cloud-Modell (ADR-003 und
   ADR-028 stehen dagegen) und Datenschutzpflichten.

**Vor dem Bauen nötig:** ein ADR zu Zugang von außen und Datenschutz, von Master gelesen und
freigegeben. Empfehlung bei Wiederaufnahme: Weg 1.
