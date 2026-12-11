"""Tests of the files shipped to the consumers of the action (``dev/check_export.sh``)."""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import pytest

from tests.helpers import ROOT_PATH

if TYPE_CHECKING:
    from pathlib import Path

SCRIPT_PATH = ROOT_PATH / "dev" / "check_export.sh"
GIT = ["git", "-c", "user.name=test", "-c", "user.email=test@example.com"]


def make_repository(path: Path, *, attributes: str, extra_files: tuple[str, ...] = ()) -> None:
    """Commit a minimal action in ``path`` with the given ``.gitattributes`` and extra files."""
    for name in (
        "CODEOWNERS",
        "LICENSE",
        "README.md",
        "SECURITY.md",
        "action.yaml",
        "scripts/run.sh",
        "scripts/extract_metadata.py",
        "src/extract_pyproject_metadata/__init__.py",
        "src/extract_pyproject_metadata/_vendor/licenses/LICENSE",
        *extra_files,
    ):
        file = path / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("x\n", encoding="utf-8")
    (path / ".gitattributes").write_text(attributes, encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    subprocess.run([*GIT, "add", "-A"], cwd=path, check=True)
    subprocess.run([*GIT, "commit", "-q", "-m", "init"], cwd=path, check=True)


def run_check(cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run the export check in ``cwd``."""
    return subprocess.run(
        ["bash", str(SCRIPT_PATH)], cwd=cwd, capture_output=True, text=True, check=False
    )


# The rules of this repository: the tests append one line to them (the last match wins).
ATTRIBUTES = (ROOT_PATH / ".gitattributes").read_text(encoding="utf-8")


def test_the_archive_of_this_repository_passes_the_check() -> None:
    result = run_check(ROOT_PATH)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "✅ The archive has the required files" in result.stdout


@pytest.mark.parametrize("name", ["CONTRIBUTING.md", ".python-version", "new-file.txt"])
def test_a_new_file_at_the_root_is_exported(tmp_path: Path, name: str) -> None:
    make_repository(tmp_path, attributes=ATTRIBUTES, extra_files=(name,))

    result = run_check(tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    assert name in result.stdout.splitlines()


@pytest.mark.parametrize(
    "name",
    ["README.md", "action.yaml", "scripts/run.sh", "src/extract_pyproject_metadata/__init__.py"],
)
def test_the_check_fails_when_a_required_file_is_not_exported(tmp_path: Path, name: str) -> None:
    make_repository(tmp_path, attributes=f"{ATTRIBUTES}/{name} export-ignore\n")

    result = run_check(tmp_path)

    assert result.returncode == 1
    assert f"::error::{name} is needed but is not exported" in result.stdout


@pytest.mark.parametrize("directory", [".make", "dev", "review", "test-data", "tests"])
def test_the_check_fails_when_an_ignored_directory_is_exported(
    tmp_path: Path, directory: str
) -> None:
    make_repository(
        tmp_path,
        attributes=f"{ATTRIBUTES}/{directory}/ -export-ignore\n",
        extra_files=(f"{directory}/file",),
    )

    result = run_check(tmp_path)

    assert result.returncode == 1
    assert f"::error::{directory}/ is exported but must be ignored" in result.stdout


def test_the_check_fails_when_the_archive_is_too_big(tmp_path: Path) -> None:
    make_repository(tmp_path, attributes=ATTRIBUTES)
    (tmp_path / "big.bin").write_bytes(b"0" * 3_000_000)
    subprocess.run([*GIT, "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run([*GIT, "commit", "-q", "-m", "big"], cwd=tmp_path, check=True)

    result = run_check(tmp_path)

    assert result.returncode == 1
    assert "bytes, more than" in result.stdout


STAGE_PATH = ROOT_PATH / "scripts" / "stage-action.sh"


def test_stage_action_puts_the_exported_files_of_a_ref_in_a_directory(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    make_repository(repository, attributes=ATTRIBUTES)
    target = tmp_path / ".action"

    subprocess.run(["bash", str(STAGE_PATH), "HEAD", str(target)], cwd=repository, check=True)

    assert sorted(p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file()) == [
        ".gitattributes",
        "CODEOWNERS",
        "LICENSE",
        "README.md",
        "SECURITY.md",
        "action.yaml",
        "scripts/extract_metadata.py",
        "scripts/run.sh",
        "src/extract_pyproject_metadata/__init__.py",
        "src/extract_pyproject_metadata/_vendor/licenses/LICENSE",
    ]


@pytest.mark.parametrize("arguments", [[], ["HEAD"], ["", "dir"], ["HEAD", "dir", "extra"]])
def test_stage_action_rejects_a_wrong_usage(tmp_path: Path, arguments: list[str]) -> None:
    result = subprocess.run(
        ["bash", str(STAGE_PATH), *arguments],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 2
    assert "usage: stage-action.sh <ref> <dir>" in result.stderr
