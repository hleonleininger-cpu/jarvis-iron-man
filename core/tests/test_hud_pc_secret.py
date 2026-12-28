"""Die Adresse des PCs fürs Mac-HUD (ADR-055) ist ein eigener Schlüsselbund-Eintrag."""

from jarvis_core.secrets import store


def test_hud_pc_is_an_entry_with_only_the_address() -> None:
    spec = store.SECRETS["hud_pc"]
    assert [field.key for field in spec.fields] == ["url"]
    assert "hud_pc" not in store.GENERATABLE
