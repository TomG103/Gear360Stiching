"""Security, safety limits, and public-release privacy audit tests."""

from __future__ import annotations

from pathlib import Path
import re
import pytest

from opengear360.cli import resolve_output_path
from opengear360.core.stitcher import MAX_IMAGE_FILE_BYTES, load_dual_fisheye_image


def test_rejects_oversized_file_without_reading(tmp_path: Path) -> None:
    big = tmp_path / "huge.jpg"
    # Sparse file larger than MAX_IMAGE_FILE_BYTES
    with big.open("wb") as fh:
        fh.seek(MAX_IMAGE_FILE_BYTES + 1024)
        fh.write(b"\x00")

    with pytest.raises(ValueError, match="exceeds maximum allowed size"):
        load_dual_fisheye_image(big)


def test_resolve_output_path_never_clobbers_source(tmp_path: Path) -> None:
    src = tmp_path / "photo.jpg"
    src.write_bytes(b"dummy")

    out1 = resolve_output_path(src, src, multi_file=False, target_ext=".jpg", overwrite=True)
    assert out1.resolve() != src.resolve()

    existing = tmp_path / "photo_stitched.jpg"
    existing.write_bytes(b"old")
    out2 = resolve_output_path(src, None, multi_file=False, target_ext=".jpg", overwrite=False)
    assert out2.name == "photo_stitched_1.jpg"


def test_no_personal_info_or_secrets_in_repo() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    forbidden_literals = [
        "tc" + "gratton",
        "TomG" + "103",
        "/home/" + "tc",
        "AIza" + "Sy",
        "ghp" + "_",
        "sk-" + "proj",
    ]
    email_re = re.compile(r"[A-Za-z0-9._%+-]+@(?!example\.com|fsf\.org|adobe\.com|google\.com)[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

    scan_dirs = ["src", "tests", "packaging", ".github", "assets"]
    files_to_scan: list[Path] = []
    for d in scan_dirs:
        p = repo_root / d
        if p.exists():
            files_to_scan.extend(f for f in p.rglob("*") if f.is_file())
    for top in ("pyproject.toml", "README.md", "CHANGELOG.md", "SECURITY.md", "requirements.txt", "requirements-dev.txt"):
        tp = repo_root / top
        if tp.is_file():
            files_to_scan.append(tp)

    text_exts = {".py", ".toml", ".md", ".txt", ".yml", ".yaml", ".sh", ".ps1", ".spec", ".desktop", ".xml", ".svg", ""}
    for file_path in files_to_scan:
        if file_path.suffix.lower() not in text_exts and file_path.name != "PKGBUILD":
            continue
        content = file_path.read_text(encoding="utf-8", errors="ignore")
        for needle in forbidden_literals:
            assert needle not in content, f"Forbidden literal {needle!r} found in {file_path}"
        matches = email_re.findall(content)
        assert not matches, f"Unexpected email address {matches} found in {file_path}"
