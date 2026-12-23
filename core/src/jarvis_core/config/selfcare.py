"""Konfiguration der Selbstpflege (M13): Backups und PC-Wächter. Beides standardmäßig aus."""

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field


class BackupConfig(BaseModel):
    """Automatische Backups (M13.3, [backup] in jarvis.toml). Nur lokal, nie ins Netz."""

    model_config = ConfigDict(extra="forbid")

    aktiv: bool = False
    # Ziel; ohne Angabe <data_dir>/backups. Besser ein anderes Laufwerk (Schutz vor Plattenausfall).
    ordner: Path | None = None
    intervall_stunden: int = Field(default=24, ge=1, le=168)
    behalten: int = Field(default=14, ge=1, le=365)  # so viele neueste Backups bleiben


class WatchdogConfig(BaseModel):
    """PC-Wächter (M13.9, [waechter] in jarvis.toml): meldet Auffälliges, sonst Stille."""

    model_config = ConfigDict(extra="forbid")

    aktiv: bool = False
    minuten: int = Field(default=5, ge=1, le=60)
    cpu_prozent: int = Field(default=90, ge=50, le=100)  # Last, die ...
    cpu_messungen: int = Field(default=3, ge=2, le=20)  # ... so oft hintereinander anliegt
    prozess_ram_gb: float = Field(default=4.0, ge=0.5, le=512.0)  # ein einzelner Prozess
    heimnetz: bool = False  # neue Geräte im eigenen Netz melden (M12.4), nur mitlesen
    ruhe_von: str = Field(default="22:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    ruhe_bis: str = Field(default="07:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
