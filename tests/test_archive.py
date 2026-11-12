
import io
import stat
import tarfile
import zipfile
from pathlib import Path

import pytest

from app.utils.file_utils import (
    ArchiveError,
    ExtractionLimits,
    safe_extract_archive,
    safe_member_path,
)


LIMITS = ExtractionLimits(max_bytes=10 * 1024 * 1024, max_files=100, max_compression_ratio=100)


def make_zip(path: Path, entries: dict[str, bytes], symlinks=()):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as bundle:
        for name, data in entries.items():
            bundle.writestr(name, data)
        for name, target in symlinks:
            info = zipfile.ZipInfo(name)
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            bundle.writestr(info, target)
    return path


def make_tar(path: Path, entries: dict[str, bytes], symlinks=(), hardlinks=()):
    with tarfile.open(path, "w:gz") as bundle:
        for name, data in entries.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            bundle.addfile(info, io.BytesIO(data))
        for name, target in symlinks:
            info = tarfile.TarInfo(name)
            info.type = tarfile.SYMTYPE
            info.linkname = target
            bundle.addfile(info)
        for name, target in hardlinks:
            info = tarfile.TarInfo(name)
            info.type = tarfile.LNKTYPE
            info.linkname = target
            bundle.addfile(info)
    return path


def test_zip_with_single_top_folder(tmp_path):

    archive = make_zip(tmp_path / "a.zip", {
        "myapp/main.py": b"print(1)",
        "myapp/requirements.txt": b"flask",
        "__MACOSX/myapp/._main.py": b"junk",
    })

    summary = safe_extract_archive(archive, tmp_path / "out", LIMITS)

    assert summary.file_count == 2
    assert summary.project_root == tmp_path / "out" / "myapp"
    assert (summary.project_root / "main.py").read_text() == "print(1)"
    assert not (tmp_path / "out" / "__MACOSX").exists()


def test_tar_gz_extraction(tmp_path):

    archive = make_tar(tmp_path / "a.tar.gz", {"main.py": b"x", "pkg/mod.py": b"y"})

    summary = safe_extract_archive(archive, tmp_path / "out", LIMITS)

    assert summary.project_root == tmp_path / "out"
    assert (tmp_path / "out" / "pkg" / "mod.py").exists()


@pytest.mark.parametrize(
    "name",
    ["../evil.py", "a/../../evil.py", "/etc/passwd", "C:/Windows/x", "..\\evil.py"],
)
def test_unsafe_member_names(name):

    with pytest.raises(ArchiveError):
        safe_member_path(name)


def test_zip_traversal_rejected_and_cleaned_up(tmp_path):

    archive = make_zip(tmp_path / "a.zip", {"ok.py": b"x", "../escape.py": b"x"})

    with pytest.raises(ArchiveError, match="traversal"):
        safe_extract_archive(archive, tmp_path / "out", LIMITS)

    assert not (tmp_path / "escape.py").exists()
    assert not (tmp_path / "out").exists()


def test_zip_symlink_rejected(tmp_path):

    archive = make_zip(tmp_path / "a.zip", {"ok.py": b"x"}, symlinks=[("link", "/etc/passwd")])

    with pytest.raises(ArchiveError, match="Symbolic links"):
        safe_extract_archive(archive, tmp_path / "out", LIMITS)


def test_tar_links_rejected(tmp_path):

    symlink = make_tar(tmp_path / "s.tar.gz", {"a.py": b"x"}, symlinks=[("link", "/etc/passwd")])
    hardlink = make_tar(tmp_path / "h.tar.gz", {"a.py": b"x"}, hardlinks=[("link", "a.py")])

    with pytest.raises(ArchiveError, match="Links"):
        safe_extract_archive(symlink, tmp_path / "out1", LIMITS)

    with pytest.raises(ArchiveError, match="Links"):
        safe_extract_archive(hardlink, tmp_path / "out2", LIMITS)


def test_tar_traversal_rejected(tmp_path):

    archive = make_tar(tmp_path / "a.tar.gz", {"../../evil.sh": b"x"})

    with pytest.raises(ArchiveError):
        safe_extract_archive(archive, tmp_path / "out", LIMITS)


def test_zip_bomb_ratio_rejected(tmp_path):

    archive = make_zip(tmp_path / "bomb.zip", {"zeros.txt": b"\0" * (5 * 1024 * 1024)})

    with pytest.raises(ArchiveError, match="compression ratio"):
        safe_extract_archive(archive, tmp_path / "out", LIMITS)


def test_tar_bomb_ratio_rejected(tmp_path):

    archive = make_tar(tmp_path / "bomb.tar.gz", {"zeros.txt": b"\0" * (5 * 1024 * 1024)})

    with pytest.raises(ArchiveError, match="compression ratio"):
        safe_extract_archive(archive, tmp_path / "out", LIMITS)


def test_size_and_file_count_limits(tmp_path):

    archive = make_zip(tmp_path / "a.zip", {f"f{i}.py": b"x" for i in range(5)})

    with pytest.raises(ArchiveError, match="more than 3 files"):
        safe_extract_archive(
            archive, tmp_path / "out", ExtractionLimits(10**7, 3, 100)
        )

    big = make_zip(tmp_path / "b.zip", {"big.bin": bytes(range(256)) * 1000})

    with pytest.raises(ArchiveError):
        safe_extract_archive(big, tmp_path / "out2", ExtractionLimits(1000, 10, 1000))


def test_non_archive_and_empty_archive(tmp_path):

    text = tmp_path / "x.txt"
    text.write_text("not an archive")

    with pytest.raises(ArchiveError, match="Unsupported"):
        safe_extract_archive(text, tmp_path / "out", LIMITS)

    empty = make_zip(tmp_path / "empty.zip", {})

    with pytest.raises(ArchiveError, match="no files"):
        safe_extract_archive(empty, tmp_path / "out2", LIMITS)


def test_corrupt_archive(tmp_path):

    archive = make_zip(tmp_path / "a.zip", {"main.py": b"x" * 1000})
    data = bytearray(archive.read_bytes())
    data[40:80] = b"\xff" * 40
    archive.write_bytes(bytes(data))

    with pytest.raises(ArchiveError):
        safe_extract_archive(archive, tmp_path / "out", LIMITS)


def test_extracted_files_have_safe_permissions(tmp_path):

    path = tmp_path / "a.zip"
    with zipfile.ZipFile(path, "w") as bundle:
        info = zipfile.ZipInfo("run.sh")
        info.external_attr = (stat.S_IFREG | 0o4777) << 16
        bundle.writestr(info, "#!/bin/sh")

    safe_extract_archive(path, tmp_path / "out", LIMITS)

    mode = stat.S_IMODE((tmp_path / "out" / "run.sh").stat().st_mode)

    assert mode == 0o755
