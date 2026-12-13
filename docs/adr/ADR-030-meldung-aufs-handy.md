# ADR-030: Meldung aufs Handy über ntfy (Ausnahme von ADR-003)

**Status:** angenommen (Master, 13.12.2026). Ausnahme von ADR-003 (nur localhost und Tailnet).

## Kontext
Master will, dass JARVIS ihn von sich aus erreicht, etwa wenn er in der Disziplin-App etwas
eingetragen und vergessen hat. Ein kostenloser echter Telefonanruf ist ohne Anbieter nicht
zuverlässig möglich; eine selbst betriebene Telefonanlage klingelt auf dem iPhone nur bei offener App.

## Entscheidung
- Der Heartbeat schickt eine Benachrichtigung über ntfy (Standard `https://ntfy.sh`, in der
  kostenlosen iPhone-App abonniert). Das ist der einzige Weg aus dem Tailnet hinaus.
- Der Text ist immer neutral ("JARVIS hat etwas für dich."). Keine Inhalte, keine Titel, keine
  Aufgaben verlassen den Rechner. Der Inhalt steht erst auf der JARVIS-Seite, die ein Tipp auf die
  Meldung über das Tailnet öffnet (Header `Click`, nur Tailnet-Adresse erlaubt).
- Das Thema ist ein Zufallsname im Schlüsselbund (`jarvis secrets generate ntfy`), nie im Repo,
  in Logs oder Audit. Standardmäßig aus (`[push] aktiv = false`).
- Es gilt dieselbe Ruhezeit und derselbe Modus "stumm" wie beim Heartbeat; jede Meldung kommt je
  Anlass nur einmal. Neue und fällige Hausaufgaben der Disziplin-App sind Anlässe (M16.5).
- Der Rechner mit dem Core muss laufen; sonst gibt es keine Meldung.

## Folgen
Wer das Thema kennt, könnte Meldungen mitlesen oder einschleusen: sie enthalten nur den neutralen
Satz. Fällt ntfy aus, bleibt die Meldung am Mac/HUD wie bisher.
