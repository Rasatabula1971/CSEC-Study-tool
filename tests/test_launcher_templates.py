"""
tests/test_launcher_templates.py
================================
Structural guards for the SSD launcher scripts (backend/launch_templates).

The Desktop icon on the student's PC must keep working when the SSD comes back as a
different drive letter, so it points at a small finder script copied to the PC
(find_and_launch.bat) rather than at a fixed E:\\ path. These tests pin that design;
the batch files themselves are exercised by hand (they start Ollama / the server).

Run: pytest tests/test_launcher_templates.py -v
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "backend" / "launch_templates"


def _text(name: str) -> str:
    return (TEMPLATES / name).read_text(encoding="utf-8")


def test_finder_scans_drive_letters_for_the_study_folder():
    src = _text("find_and_launch.bat")
    assert r":\CSEC_AI_STUDY_PARTNER\Install Study Tutor.bat" in src
    assert "for %%D in (" in src and "call " in src
    for letter in "DEFG":                       # a real range of letters, not just E:
        assert f" {letter} " in src or f"({letter} " in src
    assert "not plugged in" in src               # friendly message when no drive found


def test_finder_does_not_hardcode_a_drive_letter():
    import re
    src = _text("find_and_launch.bat")
    code = "\n".join(ln for ln in src.splitlines() if not ln.strip().upper().startswith("REM"))
    # A literal "X:\" is a hardcoded drive; "%%D:\" (the loop variable) is not.
    assert not re.search(r"(?<![%A-Za-z])[A-Za-z]:\\", code)


def test_launch_installs_a_local_finder_and_a_desktop_shortcut():
    src = _text("launch.bat")
    assert r"%LOCALAPPDATA%\CSEC Study" in src
    assert "find_and_launch.bat" in src
    assert "Open Study Tutor.bat" in src
    assert "GetFolderPath('Desktop')" in src     # real Desktop (OneDrive-redirected too)
    assert "Rylee Study Tutor.lnk" in src


def test_embedded_shortcut_powershell_parses():
    # The shortcut step is best-effort (try/catch + 2>nul), so a syntax slip would fail
    # SILENTLY and no icon would ever appear. Parse the embedded command to catch that.
    import re
    import shutil
    import subprocess

    import pytest

    ps = shutil.which("powershell") or shutil.which("pwsh")
    if not ps:
        pytest.skip("PowerShell not available")
    line = next(ln for ln in _text("launch.bat").splitlines() if "GetFolderPath" in ln)
    cmd = re.search(r'-Command "(.*)" 2>nul\s*$', line).group(1)
    script = (
        "$e=$null; [void][System.Management.Automation.Language.Parser]::ParseInput("
        "[Console]::In.ReadToEnd(),[ref]$null,[ref]$e); exit $e.Count"
    )
    res = subprocess.run([ps, "-NoProfile", "-Command", script], input=cmd,
                         text=True, capture_output=True)
    assert res.returncode == 0, f"embedded PowerShell has {res.returncode} parse error(s)"


def test_launch_does_not_depend_on_wmic():
    src = _text("launch.bat")
    code_lines = [ln for ln in src.splitlines() if not ln.strip().upper().startswith("REM")]
    assert not any("wmic" in ln.lower() for ln in code_lines)


def test_manual_backup_script_does_not_depend_on_wmic():
    # launch\backup.bat is the hand-run backup; wmic is gone from current Windows 11,
    # which left the date empty and the backup file mis-named.
    src = (ROOT / "launch" / "backup.bat").read_text(encoding="utf-8")
    code_lines = [ln for ln in src.splitlines() if not ln.strip().upper().startswith("REM")]
    assert not any("wmic" in ln.lower() for ln in code_lines)
    assert "Get-Date -Format yyyyMMdd" in src


def test_first_run_uses_the_real_desktop_folder():
    src = _text("first_run.bat")
    assert "GetFolderPath('Desktop')" in src
    assert "USERPROFILE\\Desktop" not in src


def test_build_script_ships_the_finder_to_00_launch():
    ps = (ROOT / "tools" / "build_ssd.ps1").read_text(encoding="utf-8")
    assert "'find_and_launch.bat'" in ps


def test_batch_templates_use_crlf_line_endings():
    # LF-only batch files can break labels/goto on some Windows builds.
    for name in ("launch.bat", "find_and_launch.bat", "first_run.bat"):
        data = (TEMPLATES / name).read_bytes()
        assert b"\n" in data
        assert data.count(b"\n") == data.count(b"\r\n"), f"{name} has bare LF line endings"
