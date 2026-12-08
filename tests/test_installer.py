import hashlib
import importlib.util
import io
import json
import os
import stat
import subprocess
import tarfile
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("lms_installer", ROOT / "scripts/installer.py")
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


def archive(path, malicious=None):
    with tarfile.open(path, "w:gz") as tar:
        for name, content in [
            ("compose.yaml", b"services: {}"),
            ("manage.py", b""),
            ("Dockerfile", b"FROM scratch"),
            ("VERSION", b"0.3.0-alpha.1"),
        ]:
            info = tarfile.TarInfo("enterprise-lms/" + name)
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
        if malicious:
            tar.addfile(
                malicious, io.BytesIO(b"x" * malicious.size) if malicious.isfile() else None
            )


class InstallerTests(TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.ui = Mock()
        self.ui.confirm.return_value = True
        self.ui.tty = None

    def managed(self, current="v0.2.0-alpha.1"):
        registry = self.root / "registry.json"
        registry.write_text(
            json.dumps(
                {
                    "root": str(self.root),
                    "project": "enterprise-lms",
                    "current": current,
                    "pending": None,
                }
            )
        )
        with patch.object(installer, "secure_path"):
            obj = installer.Installer(self.ui, registry=registry)
        obj.save = Mock()
        obj.compose = Mock(return_value=SimpleNamespace(returncode=0))
        obj.backup = Mock(return_value="original-backup.dump")
        obj.point_current = Mock()
        obj.verify_data_layout = Mock()
        return obj

    def release(self, tag, complete=True, **kwargs):
        names = [f"enterprise-lms-{tag}.tar.gz", "bootstrap.sh", "SHA256SUMS"]
        if complete:
            names.append("setup.sh")
        return {
            "tag_name": tag,
            **kwargs,
            "assets": [
                {
                    "name": name,
                    "browser_download_url": f"https://github.com/{installer.REPO}/releases/download/{tag}/{name}",
                }
                for name in names
            ],
        }

    def test_latest_preview_is_semver_not_api_order_and_skips_incomplete(self):
        batch = [
            self.release("v0.3.0-alpha.2"),
            self.release("v0.3.0-alpha.10"),
            self.release("v0.4.0-alpha.1", complete=False),
            self.release("v0.5.0", draft=True),
        ]

        def download(url, target, limit):
            target.write_text(json.dumps(batch))

        self.assertEqual(installer.select_release(download=download)["tag_name"], "v0.3.0-alpha.10")

    def test_stable_channel_never_selects_prerelease(self):
        batch = [
            self.release("v0.3.0", prerelease=False),
            self.release("v0.4.0-alpha.1", prerelease=True),
        ]

        def download(url, target, limit):
            target.write_text(json.dumps(batch))

        self.assertEqual(
            installer.select_release("stable", download=download)["tag_name"], "v0.3.0"
        )

    def test_exact_version_missing_or_incomplete_fails_closed(self):
        batch = [self.release("v0.3.0-alpha.2"), self.release("v0.3.0-alpha.1", complete=False)]

        def download(url, target, limit):
            target.write_text(json.dumps(batch))

        for version in ("v0.3.0-alpha.1", "v0.9.0"):
            with self.assertRaises(installer.InstallerError):
                installer.select_release(version=version, download=download)

    def test_launcher_verifies_bootstrap_before_running_exact_selected_version(self):
        batch = [self.release("v0.3.0-alpha.2")]
        payload = b"#!/bin/bash\nexit 0\n"

        def download(url, target, limit):
            if target.name == "releases.json":
                target.write_text(json.dumps(batch))
            elif target.name == "bootstrap.sh":
                target.write_bytes(payload)
            else:
                target.write_text(hashlib.sha256(payload).hexdigest() + "  bootstrap.sh\n")

        runner = Mock(return_value=SimpleNamespace(returncode=0))
        installer.launch_release("apply", "preview", None, download, runner)
        self.assertEqual(
            runner.call_args.args[0][2:],
            ["apply", "--channel", "preview", "--version", "v0.3.0-alpha.2"],
        )
        batch[0]["assets"][1]["digest"] = "sha256:" + "0" * 64
        runner.reset_mock()
        with self.assertRaises(installer.InstallerError):
            installer.launch_release("apply", "preview", None, download, runner)
        runner.assert_not_called()

    def test_apply_installs_when_no_state_and_does_not_reinstall_managed_host(self):
        obj = installer.Installer(self.ui, registry=self.root / "absent.json")
        obj.install = Mock()
        obj.dispatch("apply")
        obj.install.assert_called_once()
        obj = self.managed("v0.3.0-alpha.2")
        obj.selected_release = Mock(return_value=self.release("v0.3.0-alpha.2"))
        obj.install = Mock()
        obj.dispatch("apply")
        obj.install.assert_not_called()
        obj.compose.assert_not_called()
        obj.backup.assert_not_called()

    def test_apply_updates_automatically_without_version_menu(self):
        obj = self.managed("v0.3.0-alpha.1")
        obj.selected_release = Mock(return_value=self.release("v0.3.0-alpha.2"))
        obj.stage = Mock(return_value="v0.3.0-alpha.2")
        obj.dispatch("apply")
        self.assertEqual(obj.state["current"], "v0.3.0-alpha.2")
        self.ui.choose.assert_not_called()
        self.ui.confirm.assert_not_called()
        obj.backup.assert_called_once()

    def test_volume_or_postgres_major_change_aborts_before_build_and_backup(self):
        for old_layout, old_major in (
            ({"db": "other_volume"}, "17"),
            ({"db": "same_volume"}, "18"),
        ):
            obj = self.managed()
            obj.verify_data_layout = installer.Installer.verify_data_layout.__get__(obj)
            obj.data_layout = Mock(
                side_effect=[({"db": "same_volume"}, "17"), (old_layout, old_major)]
            )
            with self.assertRaises(installer.InstallerError):
                obj.deploy("v0.3.0-alpha.2")
            obj.backup.assert_not_called()
            self.assertEqual([call.args[1] for call in obj.compose.call_args_list], ["config"])

    def test_missing_existing_volume_aborts_and_new_install_rejects_orphans(self):
        for previous, status in (("v0.3.0-alpha.1", 1), (None, 0)):
            obj = self.managed()
            obj.verify_data_layout = installer.Installer.verify_data_layout.__get__(obj)
            obj.data_layout = Mock(return_value=({"db": "enterprise-lms_postgres_data"}, "17"))
            obj.runner = Mock(return_value=SimpleNamespace(returncode=status))
            with self.assertRaises(installer.InstallerError):
                obj.verify_data_layout(previous, "v0.3.0-alpha.2")

    def test_data_layout_reads_resolved_named_volumes_and_rejects_bind_database(self):
        obj = self.managed()
        config = {"services": {}, "volumes": {}}
        for service, target, volume in (
            ("db", "/var/lib/postgresql/data", "postgres_data"),
            ("api", "/app/staticfiles", "static_files"),
            ("proxy", "/data", "caddy_data"),
            ("proxy", "/config", "caddy_config"),
        ):
            config["services"].setdefault(service, {"volumes": []})["volumes"].append(
                {"type": "volume", "target": target, "source": volume}
            )
            config["volumes"][volume] = {"name": "enterprise-lms_" + volume}
        config["services"]["db"]["image"] = "postgres:17-alpine"
        obj.compose = Mock(return_value=SimpleNamespace(stdout=json.dumps(config)))
        layout, major = obj.data_layout("v0.3.0-alpha.2")
        self.assertEqual(major, "17")
        self.assertEqual(layout["db:/var/lib/postgresql/data"], "enterprise-lms_postgres_data")
        config["services"]["db"]["volumes"][0]["type"] = "bind"
        obj.compose.return_value.stdout = json.dumps(config)
        with self.assertRaises(installer.InstallerError):
            obj.data_layout("v0.3.0-alpha.2")

    def test_checksum_exact_match_and_mismatch(self):
        target = self.root / "release.tar.gz"
        target.write_bytes(b"archive")
        sums = self.root / "SHA256SUMS"
        line = hashlib.sha256(b"archive").hexdigest() + "  release.tar.gz\n"
        sums.write_text(line)
        installer.verify_checksum(target, sums)
        for value in [
            line * 2,
            "0" * 64 + "  release.tar.gz\n",
            line.replace("release.tar.gz", "other"),
        ]:
            sums.write_text(value)
            with self.assertRaises(installer.InstallerError):
                installer.verify_checksum(target, sums)

    def test_archive_extracts_and_requires_files(self):
        target = self.root / "release.tar.gz"
        archive(target)
        output = self.root / "code"
        output.mkdir()
        installer.safe_extract(target, output)
        self.assertEqual((output / "VERSION").read_text(), "0.3.0-alpha.1")
        self.assertEqual((output / "manage.py").stat().st_mode & 0o777, 0o644)

    def test_archive_rejects_traversal_links_reserved_duplicate_special_files(self):
        for name, kind in [
            ("enterprise-lms/../escape", tarfile.REGTYPE),
            ("/etc/escape", tarfile.REGTYPE),
            ("enterprise-lms/.env", tarfile.REGTYPE),
            ("enterprise-lms/.git/config", tarfile.REGTYPE),
            ("enterprise-lms/compose.yaml", tarfile.REGTYPE),
            ("enterprise-lms/link", tarfile.SYMTYPE),
            ("enterprise-lms/hard", tarfile.LNKTYPE),
            ("enterprise-lms/fifo", tarfile.FIFOTYPE),
        ]:
            malicious = tarfile.TarInfo(name)
            malicious.type, malicious.linkname = kind, "/etc/passwd"
            target = self.root / "bad.tar.gz"
            archive(target, malicious)
            with tempfile.TemporaryDirectory(dir=self.root) as directory:
                with self.assertRaises(installer.InstallerError):
                    installer.safe_extract(target, Path(directory))
                self.assertFalse(list(Path(directory).iterdir()))

    def test_new_env_private_and_never_overwrites(self):
        target = self.root / ".env"
        installer.new_env(target, "training.example.org")
        before = target.read_bytes()
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(FileExistsError):
            installer.new_env(target, "other.example.org")
        self.assertEqual(target.read_bytes(), before)
        for domain in [
            "example.org;id",
            "https://example.org",
            "localhost",
            "a..org",
            "example.org:443",
        ]:
            with self.assertRaises(installer.InstallerError):
                installer.new_env(self.root / "invalid", domain)

    def test_env_rejects_substitution_duplicate_missing_and_insecure_mode(self):
        target = self.root / ".env"
        installer.new_env(target, "training.example.org")
        valid = target.read_text()
        fake_stat = SimpleNamespace(st_uid=0, st_mode=stat.S_IFREG | 0o600)
        with patch.object(Path, "stat", return_value=fake_stat):
            self.assertEqual(installer.read_env(target)["PUBLIC_DOMAIN"], "training.example.org")
            for value in [
                valid + "EXTRA=$(id)\n",
                valid + "PUBLIC_DOMAIN=duplicate\n",
                "PUBLIC_DOMAIN=example.org\n",
            ]:
                target.write_text(value)
                with self.assertRaises(installer.InstallerError):
                    installer.read_env(target)
        target.chmod(0o644)
        with self.assertRaises(installer.InstallerError):
            installer.read_env(target)

    def test_release_selection_excludes_prereleases_unless_opted_in(self):
        def download(url, target, limit):
            target.write_text(
                json.dumps(
                    [
                        {"tag_name": "v0.3.0-alpha.1", "prerelease": True},
                        {"tag_name": "v0.2.0", "prerelease": False},
                        {"tag_name": "v0.4.0", "draft": True},
                    ]
                )
            )

        self.assertEqual(
            [r["tag_name"] for r in installer.release_list(False, download)], ["v0.2.0"]
        )
        self.assertEqual(len(installer.release_list(True, download)), 2)

    def test_successful_upgrade_backup_before_stop_and_same_project(self):
        obj = self.managed()
        events = []
        obj.backup.side_effect = lambda: events.append("backup") or "original.dump"
        obj.compose.side_effect = lambda tag, *args, **kwargs: events.append(args[0])
        obj.deploy("v0.3.0-alpha.1")
        self.assertLess(events.index("backup"), events.index("stop"))
        self.assertEqual(obj.state["project"], "enterprise-lms")
        self.assertEqual(obj.state["current"], "v0.3.0-alpha.1")
        self.assertIsNone(obj.state["pending"])

    def test_backup_failure_does_not_stop_or_migrate(self):
        obj = self.managed()
        obj.backup.side_effect = installer.InstallerError("backup failed")
        with self.assertRaises(installer.InstallerError):
            obj.deploy("v0.3.0-alpha.1")
        self.assertEqual([c.args[1] for c in obj.compose.call_args_list], ["config", "build"])
        self.assertEqual(obj.state["current"], "v0.2.0-alpha.1")

    def test_pre_migration_failure_restarts_previous_code_only(self):
        obj = self.managed()

        def compose(tag, *args, **kwargs):
            if tag == "v0.3.0-alpha.1" and args[-1] == "db":
                raise installer.InstallerError("db unavailable")

        obj.compose.side_effect = compose
        with self.assertRaises(installer.InstallerError):
            obj.deploy("v0.3.0-alpha.1")
        self.assertFalse(obj.state["recovery_required"])
        self.assertTrue(
            any(c.args[:2] == ("v0.2.0-alpha.1", "up") for c in obj.compose.call_args_list)
        )

    def test_post_migration_failure_retains_db_and_leaves_app_stopped(self):
        obj = self.managed()

        def compose(tag, *args, **kwargs):
            if "migrate" in args:
                raise installer.InstallerError("migration failure")

        obj.compose.side_effect = compose
        with self.assertRaises(installer.InstallerError):
            obj.deploy("v0.3.0-alpha.1")
        self.assertTrue(obj.state["recovery_required"])
        self.assertEqual(obj.state["backup"], "original-backup.dump")
        self.assertFalse(
            any(c.args[:2] == ("v0.2.0-alpha.1", "up") for c in obj.compose.call_args_list)
        )
        self.assertFalse(
            any("down" in c.args or "pg_restore" in c.args for c in obj.compose.call_args_list)
        )

    def test_recovery_retries_new_release_preserving_original_backup(self):
        obj = self.managed()
        obj.state.update(failed="v0.3.0-alpha.1", recovery_required=True, backup="original.dump")
        (self.root / "releases" / "v0.3.0-alpha.1").mkdir(parents=True)
        obj.dispatch("recover")
        obj.backup.assert_not_called()
        self.assertEqual(obj.state["backup"], "original.dump")
        self.assertEqual(obj.state["current"], "v0.3.0-alpha.1")

    def test_pending_state_blocks_mutation_but_status_available(self):
        obj = self.managed()
        obj.state["pending"] = "v0.3.0-alpha.1"
        with self.assertRaises(installer.InstallerError):
            obj.dispatch("restart")
        obj.dispatch("status")
        obj.compose.assert_called_once_with("v0.3.0-alpha.1", "ps", display=True)

    def test_build_failure_recovery_takes_backup_before_new_migration(self):
        obj = self.managed()
        obj.state["staged"] = "v0.3.0-alpha.1"
        (self.root / "releases" / "v0.3.0-alpha.1").mkdir(parents=True)
        obj.dispatch("recover")
        obj.backup.assert_called_once()
        self.assertEqual(obj.state["current"], "v0.3.0-alpha.1")
        self.assertIsNone(obj.state["staged"])

    def test_reinstall_and_downgrade_forbidden(self):
        obj = self.managed(current="v0.3.0-alpha.1")
        with self.assertRaises(installer.InstallerError):
            obj.install()
        obj.selected_release = Mock(return_value={"tag_name": "v0.2.0-alpha.1"})
        with self.assertRaises(installer.InstallerError):
            obj.dispatch("update")

    def test_version_order(self):
        versions = [
            "v0.2.0",
            "v0.3.0-alpha.2",
            "v0.3.0-alpha.10",
            "v0.3.0-beta.1",
            "v0.3.0-rc.1",
            "v0.3.0",
            "v0.10.0",
        ]
        self.assertEqual(sorted(versions, key=installer.version_key), versions)

    def test_compose_scrubs_env_keeps_project_and_redacts_logs(self):
        self.assertTrue(installer.source_version_matches("v0.3.0", "0.3.0-alpha.1"))
        self.assertFalse(installer.source_version_matches("v0.3.0", "0.2.0-alpha.1"))
        self.assertFalse(installer.source_version_matches("v0.3.0-alpha.2", "0.3.0-alpha.1"))
        obj = self.managed()
        obj.compose = installer.Installer.compose.__get__(obj)
        obj.runner = Mock(
            return_value=SimpleNamespace(returncode=0, stdout="password-is-private", stderr="")
        )
        with patch.object(
            installer, "read_env", return_value={"POSTGRES_PASSWORD": "password-is-private"}
        ):
            obj.compose("v0.3.0-alpha.1", "logs", display=True)
        call = obj.runner.call_args
        self.assertIn("--project-name", call.args[0])
        self.assertEqual(call.args[0][3], "enterprise-lms")
        self.assertNotIn("DOCKER_HOST", call.kwargs["env"])
        self.assertNotIn("password-is-private", str(self.ui.say.call_args))

    def test_bootstrap_generated_exactly_and_shell_syntax_valid(self):
        before = (ROOT / "scripts/bootstrap.sh").read_bytes()
        launcher_before = (ROOT / "scripts/setup.sh").read_bytes()
        subprocess.run(["python3", str(ROOT / "scripts/build-bootstrap.py")], check=True)
        self.assertEqual(before, (ROOT / "scripts/bootstrap.sh").read_bytes())
        self.assertEqual(launcher_before, (ROOT / "scripts/setup.sh").read_bytes())
        subprocess.run(["bash", "-n", str(ROOT / "scripts/setup.sh")], check=True)
        subprocess.run(["bash", "-n", str(ROOT / "scripts/bootstrap.sh")], check=True)
        text = before.decode()
        self.assertLess(text.index("apt-get install"), text.index("python3 - --lock-fd"))
        self.assertIn("/dev/tty", text)
        self.assertIn("flock -n", text)

    def test_real_nonseekable_pseudoterminal_prompt(self):
        master, slave = os.openpty()
        try:
            terminal = installer.Terminal(os.ttyname(slave))
            try:
                terminal.say("prompt")
                self.assertIn(b"prompt", os.read(master, 1024))
                os.write(master, b"quit\n")
                self.assertEqual(terminal.ask("choice?"), "quit")
            finally:
                terminal.tty.close()
        finally:
            os.close(master)
            os.close(slave)
