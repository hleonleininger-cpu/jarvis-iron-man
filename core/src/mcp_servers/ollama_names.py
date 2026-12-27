"""Welche Modellnamen Ollama an seine Cloud weiterreicht (ADR-003). Solche Modelle laufen über
dieselbe lokale Adresse, die Daten verlassen dabei das Gerät.

Die Regel folgt Ollamas eigener (`internal/modelref/modelref.go`, Stand fc2281e vom 27.12.2026):
maßgeblich ist, was nach dem letzten ":" steht: "cloud" oder ein Tag, das auf "-cloud" endet.

Grenze: Ein umbenanntes oder kopiertes Cloud-Modell trägt keines davon. Ollama erkennt es an
seinem Manifest (`remote_host`); davor schützt nur `OLLAMA_NO_CLOUD=1` beim Ollama-Server.
"""


def is_cloud_model(name: str) -> bool:
    _, colon, tag = name.strip().rpartition(":")
    tag = tag.strip().lower()
    return bool(colon) and (tag == "cloud" or ("/" not in tag and tag.endswith("-cloud")))


def cloud_refusal(name: str) -> str:
    return (
        f"'{name}' ist ein Cloud-Modell von Ollama. Hier sind nur lokale Modelle erlaubt "
        "(ADR-003): die Daten würden das Gerät verlassen."
    )
