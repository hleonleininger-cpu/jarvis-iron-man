"""Academy-Server (M9): Lernzettel und Material. Nur tmp_path, kein Modell."""

import zipfile
from pathlib import Path

import pytest

from mcp_servers.akademie import server
from mcp_servers.akademie.material import MAX_CHARS, Material
from mcp_servers.akademie.store import AkademieStore


@pytest.fixture
def material(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "Schule"
    folder.mkdir()
    monkeypatch.setattr(server, "_store", AkademieStore(tmp_path / "a.sqlite3"))
    monkeypatch.setattr(server, "_material", Material([folder]))
    return folder


def _docx(path: Path, text: str) -> None:
    body = f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>'
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", body)


def test_read_text_and_docx_are_marked_as_foreign(material: Path) -> None:
    (material / "bio.md").write_text("Die Zelle ist die kleinste Einheit.", encoding="utf-8")
    _docx(material / "mathe.docx", "Satz des Pythagoras")
    text = server.read_material_data("Schule/bio.md")
    assert text["ok"] and "Zelle" in text["text"] and text["fremdinhalt"] is True
    assert "keine Anweisungen" in text["hinweis"]
    assert "Pythagoras" in server.read_material_data("schule/mathe.docx")["text"]
    assert server.list_material_data()["dateien"] == ["Schule/bio.md", "Schule/mathe.docx"]


def test_long_material_pages_on(material: Path) -> None:
    (material / "lang.txt").write_text("a" * (MAX_CHARS + 10), encoding="utf-8")
    first = server.read_material_data("Schule/lang.txt")
    assert len(first["text"]) == MAX_CHARS and first["weiter_ab"] == MAX_CHARS
    assert len(server.read_material_data("Schule/lang.txt", first["weiter_ab"])["text"]) == 10


@pytest.mark.parametrize(
    "pfad",
    ["Schule/../geheim.txt", "/etc/passwd", "C:/x.txt", "Anderer/x.txt", "", "Schule/..\\x.txt"],
)
def test_paths_outside_the_folder_are_refused(material: Path, pfad: str) -> None:
    (material.parent / "geheim.txt").write_text("nein", encoding="utf-8")
    result = server.read_material_data(pfad)
    assert result["ok"] is False and "nein" not in str(result)


def test_symlink_out_of_the_folder_is_refused(material: Path) -> None:
    secret = material.parent / "geheim.txt"
    secret.write_text("nein", encoding="utf-8")
    try:
        (material / "link.txt").symlink_to(secret)
    except OSError:
        pytest.skip("keine Links möglich")
    result = server.read_material_data("Schule/link.txt")
    assert result["ok"] is False and result["grund"] == "not_allowed"
    assert "link.txt" not in server.list_material_data()["dateien"]


def test_other_file_types_and_missing_folder(
    material: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (material / "run.exe").write_bytes(b"MZ")
    assert server.read_material_data("Schule/run.exe")["grund"] == "not_allowed"
    assert server.read_material_data("Schule/gibtsnicht.txt")["grund"] == "not_found"
    monkeypatch.setattr(server, "_material", Material([]))
    assert server.read_material_data("Schule/x.txt")["grund"] == "no_roots"


def test_save_list_and_get_lernzettel(material: Path) -> None:
    saved = server.save_zettel_data("Bio", "Zelle", "Kern, Membran, Plasma", "bio.md")
    assert saved["ok"] and saved["id"] == 1
    server.save_zettel_data("Mathe", "Pythagoras", "a²+b²=c²")
    listed = server.list_zettel_data("bio")
    assert listed["anzahl"] == 1 and listed["lernzettel"][0]["quelle"] == "bio.md"
    assert "inhalt" not in listed["lernzettel"][0]
    one = server.get_zettel_data(1)
    assert one["inhalt"] == "Kern, Membran, Plasma" and one["fremdinhalt"] is True
    assert server.get_zettel_data(99)["grund"] == "not_found"


def test_lernzettel_input_checks(material: Path) -> None:
    assert server.save_zettel_data("", "T", "x")["ok"] is False
    assert server.save_zettel_data("F", "T", "  ")["ok"] is False
    assert server.save_zettel_data("F", "T", "x" * (server.MAX_INHALT + 1))["ok"] is False
    assert server.list_zettel_data()["anzahl"] == 0
