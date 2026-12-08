import json
import os
import secrets
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest import TestCase, skipUnless

ROOT = Path(__file__).resolve().parents[1]


@skipUnless(os.environ.get("LMS_RUN_DOCKER_TESTS") == "1", "Explicit isolated Docker test only")
class ContainerLifecycleTests(TestCase):
    def test_postgres_survives_container_recreation_and_changed_release_directory(self):
        project = "lms-volume-test-" + secrets.token_hex(6)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env_file = root / ".env"
            env_file.write_text(
                "POSTGRES_DB=lms\nPOSTGRES_USER=lms\nPOSTGRES_PASSWORD="
                + secrets.token_hex(24)
                + "\nPUBLIC_DOMAIN=lifecycle.invalid\n"
            )
            env_file.chmod(0o600)
            env = {**os.environ, "LMS_ENV_FILE": str(env_file)}
            versions = [root / "old-release", root / "new-release"]
            for version in versions:
                version.mkdir()
                shutil.copy(ROOT / "compose.yaml", version / "compose.yaml")
                shutil.copytree(ROOT / "deploy", version / "deploy")

            def compose(version, *args):
                return subprocess.run(
                    [
                        "docker",
                        "compose",
                        "--project-name",
                        project,
                        "--env-file",
                        str(env_file),
                        "-f",
                        str(version / "compose.yaml"),
                        *args,
                    ],
                    cwd=version,
                    env=env,
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=180,
                ).stdout

            def sql(version, query):
                return compose(
                    version,
                    "exec",
                    "-T",
                    "db",
                    "psql",
                    "-U",
                    "lms",
                    "-d",
                    "lms",
                    "-At",
                    "-v",
                    "ON_ERROR_STOP=1",
                    "-c",
                    query,
                ).strip()

            volume = project + "_postgres_data"
            try:
                compose(versions[0], "up", "-d", "--wait", "--wait-timeout", "120", "db")
                sql(
                    versions[0],
                    "CREATE TABLE lifecycle_probe (value text NOT NULL); "
                    "INSERT INTO lifecycle_probe VALUES ('persisted');",
                )
                old_config = json.loads(compose(versions[0], "config", "--format", "json"))
                new_config = json.loads(compose(versions[1], "config", "--format", "json"))
                self.assertEqual(old_config["volumes"]["postgres_data"]["name"], volume)
                self.assertEqual(new_config["volumes"]["postgres_data"]["name"], volume)
                compose(
                    versions[1],
                    "up",
                    "-d",
                    "--force-recreate",
                    "--wait",
                    "--wait-timeout",
                    "120",
                    "db",
                )
                self.assertEqual(sql(versions[1], "SELECT value FROM lifecycle_probe"), "persisted")
            finally:
                compose(versions[1], "down", "--remove-orphans")
                subprocess.run(
                    ["docker", "volume", "rm", volume], check=True, capture_output=True, timeout=30
                )
