import io
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import updater


def _release(tag, prerelease=False, draft=False, body="notas"):
    return {
        "tag_name": tag,
        "prerelease": prerelease,
        "draft": draft,
        "html_url": f"https://github.com/o/r/releases/tag/{tag}",
        "body": body,
        "published_at": "2026-12-01T00:00:00Z",
    }


class _FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def _opener(releases):
    calls = []

    def open_url(request, timeout=None):
        calls.append(request.full_url)
        return _FakeResponse(json.dumps(releases).encode("utf-8"))

    open_url.calls = calls
    return open_url


class VersionTests(unittest.TestCase):
    def test_parse_accepts_prefixed_and_prerelease(self):
        self.assertEqual(str(updater.parse_version("v1.2.3")), "1.2.3")
        self.assertEqual(str(updater.parse_version("0.3.0-beta.2")), "0.3.0-beta.2")
        self.assertIsNone(updater.parse_version("latest"))
        self.assertIsNone(updater.parse_version("v1.2"))

    def test_semver_ordering(self):
        ordered = ["0.2.0-beta.1", "0.2.0-beta.2", "0.2.0-beta.10", "0.2.0-rc1", "0.2.0", "0.2.1", "1.0.0"]
        parsed = [updater.parse_version(v) for v in ordered]
        self.assertEqual(sorted(parsed, key=updater.Version.sort_key), parsed)
        self.assertGreater(updater.parse_version("0.2.0"), updater.parse_version("0.2.0-rc1"))


class PickReleaseTests(unittest.TestCase):
    releases = [
        _release("v0.1.0"),
        _release("v0.3.0-beta.1", prerelease=True),
        _release("v0.2.0"),
        _release("v0.4.0", draft=True),
        _release("nightly"),
    ]

    def test_stable_ignores_prereleases_drafts_and_invalid_tags(self):
        latest = updater.pick_latest_release(self.releases, "stable")
        self.assertEqual(latest.tag, "v0.2.0")
        self.assertFalse(latest.prerelease)

    def test_beta_includes_prereleases(self):
        latest = updater.pick_latest_release(self.releases, "beta")
        self.assertEqual(latest.tag, "v0.3.0-beta.1")
        self.assertTrue(latest.prerelease)

    def test_prerelease_tag_without_flag_is_still_prerelease(self):
        latest = updater.pick_latest_release([_release("v0.1.0"), _release("v0.2.0-rc1")], "stable")
        self.assertEqual(latest.tag, "v0.1.0")

    def test_empty(self):
        self.assertIsNone(updater.pick_latest_release([], "stable"))


class CheckForUpdateTests(unittest.TestCase):
    def test_update_available(self):
        opener = _opener([_release("v0.2.0"), _release("v0.1.0")])
        check = updater.check_for_update(channel="stable", repo="o/r", current="0.1.0", opener=opener)
        self.assertTrue(check.update_available)
        self.assertFalse(check.major_jump)
        self.assertEqual(check.latest.tag, "v0.2.0")
        self.assertIn("/repos/o/r/releases", opener.calls[0])

    def test_up_to_date_and_never_downgrades(self):
        opener = _opener([_release("v0.2.0")])
        check = updater.check_for_update(channel="stable", repo="o/r", current="0.3.0-beta.1", opener=opener)
        self.assertFalse(check.update_available)
        self.assertIn("al dia", updater.describe_update(check))

    def test_major_jump_is_flagged(self):
        opener = _opener([_release("v2.0.0")])
        check = updater.check_for_update(channel="stable", repo="o/r", current="0.9.0", opener=opener)
        self.assertTrue(check.update_available)
        self.assertTrue(check.major_jump)
        ok, reason = updater.can_auto_apply(check, {"mode": "on"})
        self.assertFalse(ok)
        self.assertIn("mayor", reason)


class SettingsTests(unittest.TestCase):
    def test_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = updater.get_update_settings(Path(tmp) / "missing.json", environ={})
        self.assertEqual(settings["mode"], "notify")
        self.assertEqual(settings["channel"], "stable")
        self.assertEqual(settings["interval_seconds"], 6 * 3600)
        self.assertEqual(settings["repo"], updater.DEFAULT_REPO)

    def test_file_overrides_env_and_invalid_values_fall_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config.json"
            config.write_text(json.dumps({"mode": "on", "channel": "nightly", "interval_hours": 0.01}), "utf-8")
            settings = updater.get_update_settings(
                config, environ={"YARBIS_AUTO_UPDATE": "off", "YARBIS_UPDATE_REPO": "bad repo"}
            )
        self.assertEqual(settings["mode"], "on")
        self.assertEqual(settings["channel"], "stable")
        self.assertEqual(settings["interval_hours"], updater.MIN_INTERVAL_HOURS)
        self.assertEqual(settings["repo"], updater.DEFAULT_REPO)


class AutoApplyTests(unittest.TestCase):
    def _check(self, update=True):
        latest = updater.ReleaseInfo("v0.2.0", "0.2.0", False, "u", "", "")
        return updater.UpdateCheck("0.1.0", "stable", latest, update, False)

    def test_requires_mode_on(self):
        ok, _ = updater.can_auto_apply(self._check(), {"mode": "notify"})
        self.assertFalse(ok)

    def test_requires_git_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            ok, reason = updater.can_auto_apply(self._check(), {"mode": "on"}, repo_root=Path(tmp))
            self.assertFalse(ok)
            self.assertIn("git", reason)
            (Path(tmp) / ".git").mkdir()
            ok, _ = updater.can_auto_apply(self._check(), {"mode": "on"}, repo_root=Path(tmp))
            self.assertTrue(ok)

    def test_notify_once_per_tag(self):
        check = self._check()
        self.assertTrue(updater.should_notify(check, {}))
        self.assertFalse(updater.should_notify(check, {"notified_tag": "v0.2.0"}))
        self.assertFalse(updater.should_notify(self._check(update=False), {}))

    def test_status_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "status.json"
            updater.save_status({"notified_tag": "v0.2.0"}, path)
            self.assertEqual(updater.load_status(path), {"notified_tag": "v0.2.0"})


class CommandTests(unittest.TestCase):
    def test_windows_command(self):
        cmd = updater.build_update_command("v0.2.0", "beta", platform="win32", repo_root=Path("C:/y"))
        self.assertEqual(cmd[0], "powershell.exe")
        self.assertEqual(cmd[-4:], ["-Channel", "beta", "-Tag", "v0.2.0"])

    def test_posix_command(self):
        cmd = updater.build_update_command("v0.2.0", "stable", platform="linux", repo_root=Path("/y"))
        self.assertEqual(cmd[0], "bash")
        self.assertEqual(cmd[-4:], ["--channel", "stable", "--tag", "v0.2.0"])

    def test_launch_rejects_bad_input(self):
        with self.assertRaises(ValueError):
            updater.launch_detached_update("v0.2.0; rm -rf /", "stable")
        with self.assertRaises(ValueError):
            updater.launch_detached_update("v0.2.0", "nightly")

    def test_windows_launcher_uses_native_quoting(self):
        command = ["powershell.exe", "-File", r"C:\Program Files\Y\update.ps1", "-Tag", "v1.0.0"]
        launcher = updater.build_windows_launcher(command, Path(r"C:\tmp\u.log"))
        self.assertIn(r"""-ArgumentList '-File "C:\Program Files\Y\update.ps1" -Tag v1.0.0'""", launcher)
        self.assertNotIn("'-File'", launcher)

    @unittest.skipUnless(sys.platform == "win32", "Start-Process solo existe en Windows")
    def test_windows_launcher_runs_child_with_arguments(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "child.log"
            command = ["powershell.exe", "-NoProfile", "-Command", "Write-Output 'hola mundo'"]
            launcher = updater.build_windows_launcher(command, log, wait=True)
            subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", launcher],
                check=True,
                timeout=60,
            )
            self.assertEqual(log.read_text(errors="replace").strip(), "hola mundo")

    @unittest.skipUnless(sys.platform == "win32", "lanzamiento desacoplado de Windows")
    def test_launch_detached_update_runs_script_with_arguments(self):
        # El proceso desacoplado puede seguir con update.err.log abierto un
        # instante tras escribir el log: no fallar por limpiar la carpeta.
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            (root / "scripts" / "update.ps1").write_text(
                'param($Channel, $Tag)\n"canal=$Channel tag=$Tag"\n', encoding="utf-8"
            )
            log = root / "update.log"
            with mock.patch.object(updater, "REPO_ROOT", root):
                command = updater.build_update_command("v1.2.3-beta.1", "beta")
                self.assertTrue(command[5].startswith(str(root)), command)  # nunca el repo real
                updater.launch_detached_update("v1.2.3-beta.1", "beta", log_file=log)
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                if log.exists() and "canal=" in log.read_text(errors="replace"):
                    break
                time.sleep(0.5)
            self.assertIn("canal=beta tag=v1.2.3-beta.1", log.read_text(errors="replace"))

    def test_current_version_prefers_newest_of_tag_and_pyproject(self):
        with mock.patch.object(updater, "pyproject_version", return_value="0.2.0"), mock.patch.object(
            updater, "_git", return_value="v0.3.0-beta.1"
        ):
            self.assertEqual(updater.current_version(), "0.3.0-beta.1")
        with mock.patch.object(updater, "pyproject_version", return_value="0.2.0"), mock.patch.object(
            updater, "_git", return_value=""
        ):
            self.assertEqual(updater.current_version(), "0.2.0")


class CliTests(unittest.TestCase):
    def _run(self, releases, *argv, current="0.1.0"):
        out = io.StringIO()
        with mock.patch.object(updater, "fetch_releases", return_value=releases), mock.patch.object(
            updater, "current_version", return_value=current
        ), mock.patch("sys.stdout", out):
            code = updater.main(list(argv))
        return code, out.getvalue().strip()

    def test_latest_tag_prints_only_when_newer(self):
        self.assertEqual(self._run([_release("v0.2.0")], "latest-tag"), (0, "v0.2.0"))
        self.assertEqual(self._run([_release("v0.1.0")], "latest-tag"), (0, ""))

    def test_latest_tag_skips_major_jump_unless_allowed(self):
        self.assertEqual(self._run([_release("v1.0.0")], "latest-tag"), (0, ""))
        self.assertEqual(self._run([_release("v1.0.0")], "latest-tag", "--allow-major"), (0, "v1.0.0"))

    def test_check_prints_json(self):
        code, out = self._run([_release("v0.2.0")], "check")
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out)["update_available"])


if __name__ == "__main__":
    unittest.main()
