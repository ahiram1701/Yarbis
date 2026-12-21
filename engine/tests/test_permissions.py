from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from yarbis.permissions import Mode, PathOutsideWorkspaceError, PermissionPolicy, Risk, Rule, WorkspaceGuard


class TestRules:
    def test_parse_with_subject(self):
        rule = Rule.parse("allow", "shell(git status*)")
        assert (rule.tool, rule.subject) == ("shell", "git status*")
        assert rule.matches("shell", "git status --short")
        assert not rule.matches("shell", "git push")

    def test_parse_without_subject_matches_any(self):
        rule = Rule.parse("deny", "web_*")
        assert rule.matches("web_fetch", "https://x")
        assert rule.matches("web_fetch", None)

    def test_path_subject_normalizes_backslashes(self):
        rule = Rule.parse("allow", "edit_file(src/**)")
        assert rule.matches("edit_file", "src\\pkg\\mod.py")

    def test_invalid_rule(self):
        with pytest.raises(ValueError, match="invalida"):
            Rule.parse("allow", "shell(")


class TestPolicy:
    @pytest.mark.parametrize(
        ("mode", "risk", "inside", "expected"),
        [
            (Mode.PLAN, Risk.READ, True, "allow"),
            (Mode.PLAN, Risk.WRITE, True, "deny"),
            (Mode.ASK, Risk.READ, True, "allow"),
            (Mode.ASK, Risk.READ, False, "ask"),
            (Mode.ASK, Risk.WRITE, True, "ask"),
            (Mode.ACCEPT_EDITS, Risk.WRITE, True, "allow"),
            (Mode.ACCEPT_EDITS, Risk.WRITE, False, "ask"),
            (Mode.ACCEPT_EDITS, Risk.EXECUTE, True, "ask"),
            (Mode.AUTO, Risk.EXECUTE, True, "allow"),
            (Mode.AUTO, Risk.EXTERNAL, True, "ask"),
            (Mode.AUTO, Risk.CRITICAL, True, "ask"),
            (Mode.PROACTIVE, Risk.WRITE, True, "ask"),
            (Mode.FULL, Risk.READ, False, "allow"),
            (Mode.FULL, Risk.WRITE, False, "allow"),
            (Mode.FULL, Risk.EXECUTE, True, "allow"),
            (Mode.FULL, Risk.EXTERNAL, True, "allow"),
            (Mode.FULL, Risk.CRITICAL, True, "allow"),
        ],
    )
    def test_mode_defaults(self, mode, risk, inside, expected):
        assert PermissionPolicy(mode=mode).decide("t", risk, inside_workspace=inside).action == expected

    def test_deny_rule_beats_allow_rule(self):
        policy = PermissionPolicy(
            mode=Mode.AUTO,
            rules=[Rule.parse("allow", "shell"), Rule.parse("deny", "shell(rm *)")],
        )
        assert policy.decide("shell", Risk.EXECUTE, "rm -rf /").action == "deny"
        assert policy.decide("shell", Risk.EXECUTE, "ls").action == "allow"

    def test_full_mode_still_obeys_deny_and_ask_rules(self):
        policy = PermissionPolicy(
            mode=Mode.FULL,
            rules=[Rule.parse("deny", "shell(rm *)"), Rule.parse("ask", "computer_type")],
        )
        assert policy.decide("shell", Risk.EXECUTE, "rm -rf x").action == "deny"
        assert policy.decide("computer_type", Risk.CRITICAL).action == "ask"
        assert policy.decide("shell", Risk.EXECUTE, "ls").action == "allow"

    def test_url_rule_covers_the_whole_site(self):
        rule = Rule.for_url("allow", "web_fetch", "https://example.com/a/b?q=1")
        assert rule is not None and str(rule) == "web_fetch(https://example.com/*)"
        reparsed = Rule.parse("allow", str(rule))
        assert reparsed.matches("web_fetch", "https://example.com/otra")
        assert not reparsed.matches("web_fetch", "https://example.com.evil.net/x")
        assert not reparsed.matches("web_fetch", "http://example.com/x")
        assert not reparsed.matches("web_fetch", "https://otro.com/")
        # Los dominios no distinguen mayusculas.
        upper = Rule.for_url("allow", "web_fetch", "https://Example.COM/a")
        assert str(upper) == "web_fetch(https://example.com/*)"
        # Sin esquema http(s) claro: regla exacta.
        assert str(Rule.for_url("allow", "web_fetch", "example.com/*")) == "web_fetch(example.com/[*])"

    def test_allow_rule_overrides_mode(self):
        policy = PermissionPolicy(mode=Mode.ASK, rules=[Rule.parse("allow", "shell(git status*)")])
        assert policy.decide("shell", Risk.EXECUTE, "git status").action == "allow"
        assert policy.decide("shell", Risk.EXECUTE, "git push").action == "ask"


class TestWorkspaceGuard:
    def test_relative_paths_resolve_inside(self, workspace: Path):
        guard = WorkspaceGuard(workspace)
        assert guard.resolve("a/b.txt") == Path(os.path.realpath(workspace / "a" / "b.txt"))

    @pytest.mark.parametrize("raw", ["../fuera.txt", "a/../../fuera.txt", "/etc/passwd"])
    def test_rejects_escapes(self, workspace: Path, raw: str):
        with pytest.raises(PathOutsideWorkspaceError):
            WorkspaceGuard(workspace).resolve(raw)

    @pytest.mark.parametrize("raw", ["\\\\?\\C:\\Windows", "//./pipe/x", "a\x00b", ""])
    def test_rejects_device_null_and_empty(self, workspace: Path, raw: str):
        with pytest.raises(PathOutsideWorkspaceError):
            WorkspaceGuard(workspace).resolve(raw)

    @pytest.mark.skipif(sys.platform != "win32", reason="ADS solo en Windows")
    def test_rejects_alternate_data_streams(self, workspace: Path):
        with pytest.raises(PathOutsideWorkspaceError, match="alternativos"):
            WorkspaceGuard(workspace).resolve("nota.txt:oculto")

    def test_rejects_symlink_pointing_outside(self, workspace: Path, tmp_path: Path):
        outside = tmp_path / "fuera"
        outside.mkdir()
        link = workspace / "enlace"
        try:
            link.symlink_to(outside, target_is_directory=True)
        except OSError:
            pytest.skip("sin permiso para crear symlinks")
        with pytest.raises(PathOutsideWorkspaceError):
            WorkspaceGuard(workspace).resolve("enlace/secreto.txt")

    def test_multiple_roots(self, workspace: Path, tmp_path: Path):
        other = tmp_path / "otro"
        other.mkdir()
        guard = WorkspaceGuard([workspace, other])
        assert guard.contains(other / "x.txt")
        assert not guard.contains(tmp_path / "x.txt")
