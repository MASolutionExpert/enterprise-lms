#!/usr/bin/env bash
set -euo pipefail
set +x
umask 077
if [[ $(id -u) != 0 ]]; then
    echo 'Run with sudo on the target Ubuntu 24.04 host.' >&2
    exit 1
fi
if ! { exec 8<>/dev/tty; } 2>/dev/null; then
    echo 'An interactive terminal is required, including for curl | sudo bash.' >&2
    exit 1
fi
if [[ ! -r /etc/os-release ]]; then exit 1; fi
if ! grep -qx 'ID=ubuntu' /etc/os-release ||
   ! grep -Eq '^VERSION_ID="?24\.04"?$' /etc/os-release; then
    echo 'Only Ubuntu 24.04 is supported.' >&2
    exit 1
fi
unset BASH_ENV ENV CDPATH DOCKER_HOST DOCKER_CONTEXT COMPOSE_FILE COMPOSE_PROJECT_NAME
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
command -v flock >/dev/null || { echo 'Ubuntu util-linux/flock is required.' >&2; exit 1; }
if [[ -L /run/enterprise-lms ]]; then echo 'Unsafe lock directory.' >&2; exit 1; fi
mkdir -p -m 700 /run/enterprise-lms
if [[ $(stat -c '%u:%a' /run/enterprise-lms) != 0:700 ]]; then
    echo 'Lock directory must be root-owned with mode 700.' >&2; exit 1
fi
if [[ -L /run/enterprise-lms/installer.lock ]]; then exit 1; fi
exec 9>/run/enterprise-lms/installer.lock
flock -n 9 || { echo 'Another installer is running.' >&2; exit 1; }
echo 'Preparing Ubuntu dependencies before opening the menu.' >&8
packages=()
for pair in 'python3:python3' 'curl:curl' 'whiptail:whiptail'; do
    command -v "${pair%%:*}" >/dev/null || packages+=("${pair#*:}")
done
if ! dpkg-query -W -f='${Status}' ca-certificates 2>/dev/null |
     grep -q 'install ok installed'; then packages+=(ca-certificates); fi
command -v docker >/dev/null || packages+=(docker.io)
docker compose version >/dev/null 2>&1 || packages+=(docker-compose-v2)
if ((${#packages[@]})); then
    apt-get update </dev/null >&8 2>&8
    DEBIAN_FRONTEND=noninteractive apt-get install -y "${packages[@]}" </dev/null >&8 2>&8
fi
systemctl enable --now docker </dev/null >&8 2>&8
docker compose version >/dev/null
python3 - --lock-fd 9 "$@" <<'ENTERPRISE_LMS_PYTHON'
#!/usr/bin/env python3
import argparse
import base64
import fcntl
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import tarfile
import tempfile
import urllib.parse
from pathlib import Path, PurePosixPath

REPO = "MASolutionExpert/enterprise-lms"
API = f"https://api.github.com/repos/{REPO}/releases"
REGISTRY = Path("/var/lib/enterprise-lms/installation.json")
LOCK = Path("/run/enterprise-lms/installer.lock")
TAG = re.compile(r"v\d+\.\d+\.\d+(?:-(?:alpha|beta|rc)\.\d+)?")
ACTIONS = (
    "apply",
    "menu",
    "install",
    "update",
    "status",
    "logs",
    "doctor",
    "backup",
    "restart",
    "superadmin",
    "recover",
    "quit",
)


class InstallerError(Exception):
    pass


def version_key(tag):
    if not TAG.fullmatch(tag):
        raise InstallerError("Invalid release version.")
    core, _, pre = tag[1:].partition("-")
    major = tuple(int(v) for v in core.split("."))
    if not pre:
        return (*major, 3, 0)
    label, number = pre.split(".")
    return (*major, {"alpha": 0, "beta": 1, "rc": 2}[label], int(number))


def source_version_matches(tag, embedded):
    if not TAG.fullmatch("v" + embedded):
        return False
    if "-" in tag:
        return embedded == tag[1:]
    return embedded.split("-", 1)[0] == tag[1:]


def atomic_json(path, value):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".state-")
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(value, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def secure_path(path):
    if not path.is_absolute() or ".." in path.parts or path == Path("/"):
        raise InstallerError("Use a dedicated absolute installation path.")
    for part in (path, *path.parents):
        if part.is_symlink():
            raise InstallerError("Symlink installation paths are not allowed.")
        if part.exists() and (part.stat().st_uid != 0 or part.stat().st_mode & 0o022):
            raise InstallerError(
                "Installation paths must be root-owned and not group/world writable."
            )


def read_env(path):
    if path.is_symlink() or not path.is_file():
        raise InstallerError("A regular, private .env is required.")
    if path.stat().st_mode & 0o077 or path.stat().st_uid != 0:
        raise InstallerError(".env must be root-owned with mode 600.")
    values = {}
    for line in path.read_text().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if not sep or not re.fullmatch(r"[A-Z][A-Z0-9_]*", key) or key in values:
            raise InstallerError("Invalid or duplicate .env key.")
        if any(token in value for token in ("$", "`", "\x00")):
            raise InstallerError("Shell/Compose substitution in .env is forbidden.")
        if value.startswith(("'", '"')):
            if len(value) < 2 or value[-1] != value[0]:
                raise InstallerError("Invalid .env quoting.")
            value = value[1:-1]
        values[key] = value
    required = (
        "DJANGO_SECRET_KEY",
        "POSTGRES_PASSWORD",
        "POSTGRES_DB",
        "POSTGRES_USER",
        "PUBLIC_DOMAIN",
        "LMS_ENCRYPTION_KEYS",
    )
    if any(not values.get(key) or values[key].startswith("REPLACE_") for key in required):
        raise InstallerError(
            "Required .env configuration is missing; do not regenerate existing secrets."
        )
    return values


def new_env(path, domain):
    if (
        not re.fullmatch(
            r"(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}", domain
        )
        or len(domain) > 253
    ):
        raise InstallerError("Enter a valid public DNS domain, without scheme or port.")
    values = {
        "DJANGO_SECRET_KEY": secrets.token_urlsafe(64),
        "POSTGRES_PASSWORD": secrets.token_urlsafe(48),
        "LMS_ENCRYPTION_KEYS": base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
        "POSTGRES_DB": "lms",
        "POSTGRES_USER": "lms",
        "DB_HOST": "db",
        "DB_PORT": "5432",
        "PUBLIC_DOMAIN": domain,
        "DJANGO_ALLOWED_HOSTS": domain,
        "DJANGO_CSRF_TRUSTED_ORIGINS": "https://" + domain,
        "DJANGO_SECURE_SSL_REDIRECT": "true",
        "DJANGO_SESSION_COOKIE_SECURE": "true",
        "DJANGO_CSRF_COOKIE_SECURE": "true",
    }
    with path.open("x") as stream:
        stream.write("".join(f"{key}={value}\n" for key, value in values.items()))
    path.chmod(0o600)


def fetch(url, target, limit):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.netloc not in ("api.github.com", "github.com"):
        raise InstallerError("Untrusted download URL.")
    result = subprocess.run(
        [
            "curl",
            "--fail",
            "--silent",
            "--show-error",
            "--location",
            "--proto",
            "=https",
            "--proto-redir",
            "=https",
            "--connect-timeout",
            "15",
            "--max-time",
            "600",
            "--retry",
            "2",
            "--max-filesize",
            str(limit),
            "--output",
            str(target),
            url,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if result.returncode or target.stat().st_size > limit:
        raise InstallerError("GitHub download failed (network, rate limit, or oversized asset).")


def release_list(include_prerelease, download=fetch):
    releases = []
    with tempfile.TemporaryDirectory() as directory:
        target = Path(directory) / "releases.json"
        for page in range(1, 11):
            download(f"{API}?per_page=100&page={page}", target, 8 * 1024 * 1024)
            batch = json.loads(target.read_text())
            if not isinstance(batch, list):
                raise InstallerError("Invalid release API response.")
            for release in batch:
                tag = release.get("tag_name", "")
                is_pre = release.get("prerelease") or "-" in tag
                if (
                    not release.get("draft")
                    and TAG.fullmatch(tag)
                    and (include_prerelease or not is_pre)
                ):
                    releases.append(release)
            if len(batch) < 100:
                break
    return releases


def select_release(channel="preview", version=None, download=fetch):
    releases = release_list(channel == "preview", download)
    eligible = []
    for release in releases:
        tag = release["tag_name"]
        names = [asset.get("name") for asset in release.get("assets", [])]
        required = (f"enterprise-lms-{tag}.tar.gz", "bootstrap.sh", "setup.sh", "SHA256SUMS")
        if all(names.count(name) == 1 for name in required):
            eligible.append(release)
    if version:
        eligible = [release for release in eligible if release["tag_name"] == version]
    if not eligible:
        raise InstallerError("No complete published release matches the requested channel/version.")
    return max(eligible, key=lambda release: version_key(release["tag_name"]))


def launch_release(action, channel, version, download=fetch, runner=subprocess.run):
    release = select_release(channel, version, download)
    tag = release["tag_name"]
    with tempfile.TemporaryDirectory(prefix="enterprise-lms-launch-") as directory:
        directory = Path(directory)
        for name in ("bootstrap.sh", "SHA256SUMS"):
            asset = next(asset for asset in release["assets"] if asset["name"] == name)
            url = asset["browser_download_url"]
            if not url.startswith(f"https://github.com/{REPO}/releases/download/{tag}/"):
                raise InstallerError("Untrusted bootstrap release asset.")
            target = directory / name
            download(url, target, 2 * 1024 * 1024)
            digest = asset.get("digest")
            if digest and digest != "sha256:" + hashlib.sha256(target.read_bytes()).hexdigest():
                raise InstallerError("Bootstrap asset does not match GitHub digest.")
        verify_checksum(directory / "bootstrap.sh", directory / "SHA256SUMS")
        result = runner(
            [
                "bash",
                str(directory / "bootstrap.sh"),
                action,
                "--channel",
                channel,
                "--version",
                tag,
            ],
            stdin=subprocess.DEVNULL,
        )
        if result.returncode:
            raise InstallerError("Released installer failed; no automatic downgrade or DB restore.")


def verify_checksum(archive, checksums):
    matches = []
    for line in checksums.read_text().splitlines():
        match = re.fullmatch(r"([a-fA-F0-9]{64}) [ *](.+)", line)
        if match and match[2] == archive.name:
            matches.append(match[1].lower())
    if len(matches) != 1:
        raise InstallerError("Exactly one SHA256SUMS entry is required for the published asset.")
    digest = hashlib.sha256()
    with archive.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != matches[0]:
        raise InstallerError("SHA256 verification failed; nothing was deployed.")


def safe_extract(archive, destination):
    with tarfile.open(archive, "r:gz") as tar:
        members = tar.getmembers()
        if len(members) > 50000 or sum(m.size for m in members) > 1024 * 1024 * 1024:
            raise InstallerError("Release exceeds extraction limits.")
        seen = set()
        for member in members:
            name = member.name.rstrip("/")
            path = PurePosixPath(name)
            if (
                path.is_absolute()
                or ".." in path.parts
                or "\\" in name
                or str(path) != name
                or not path.parts
                or path.parts[0] != "enterprise-lms"
                or not (member.isfile() or member.isdir())
                or name in seen
            ):
                raise InstallerError(
                    "Unsafe archive: links, special files, traversal or duplicates."
                )
            if any(
                p in (".env", "backups", ".git", ".installer-compose.json")
                or p.startswith(".env.")
                and p != ".env.example"
                for p in path.parts
            ):
                raise InstallerError("Release contains reserved installation state or secrets.")
            seen.add(name)
        for member in members:
            target = destination.joinpath(*PurePosixPath(member.name).parts[1:])
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True, mode=0o755)
            else:
                target.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
                with tar.extractfile(member) as source, target.open("xb") as output:
                    shutil.copyfileobj(source, output)
                target.chmod(0o755 if member.mode & 0o111 else 0o644)
    for name in ("compose.yaml", "manage.py", "Dockerfile", "VERSION"):
        if not (destination / name).is_file():
            raise InstallerError("Release is missing required application files.")


class Terminal:
    def __init__(self, path="/dev/tty"):
        try:
            self.tty = io.TextIOWrapper(
                open(path, "r+b", buffering=0), encoding="utf-8", write_through=True
            )
        except OSError as exc:
            raise InstallerError(
                "Interactive terminal required; curl | sudo bash must run from a terminal."
            ) from exc
        self.rich = shutil.which("whiptail") and os.environ.get("TERM", "dumb") != "dumb"

    def say(self, message):
        self.tty.write(message + "\n")
        self.tty.flush()

    def ask(self, message):
        self.say(message)
        answer = self.tty.readline()
        if not answer:
            raise InstallerError("Terminal closed.")
        return answer.strip()

    def choose(self, title, choices):
        if self.rich:
            command = ["whiptail", "--title", "Enterprise LMS", "--menu", title, "22", "78", "12"]
            for key, label in choices:
                command.extend([key, label])
            result = subprocess.run(
                command, stdin=self.tty, stdout=self.tty, stderr=subprocess.PIPE, text=True
            )
            if result.returncode == 0:
                return result.stderr.strip()
            if result.returncode in (1, 255):
                return "quit"
            self.rich = False
        self.say(title)
        for key, label in choices:
            self.say(f"  {key}: {label}")
        answer = self.ask("Choice (blank cancels):")
        if not answer:
            return "quit"
        if answer not in dict(choices):
            raise InstallerError("Unknown menu choice.")
        return answer

    def confirm(self, message):
        return self.ask(message + " Type YES to proceed:") == "YES"


class Installer:
    def __init__(
        self,
        terminal,
        registry=REGISTRY,
        runner=subprocess.run,
        download=fetch,
        channel="preview",
        version=None,
    ):
        self.ui, self.registry, self.runner, self.download = terminal, registry, runner, download
        self.channel, self.version = channel, version
        self.state = json.loads(registry.read_text()) if registry.exists() else None
        if self.state:
            root = Path(self.state["root"])
            secure_path(root)
            if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", self.state["project"]):
                raise InstallerError("Invalid persisted Compose project.")
            for key in ("current", "pending", "staged", "failed"):
                if self.state.get(key) and not TAG.fullmatch(self.state[key]):
                    raise InstallerError("Invalid persisted version.")

    @property
    def root(self):
        return Path(self.state["root"])

    def save(self):
        self.registry.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        secure_path(self.registry.parent)
        atomic_json(self.registry, self.state)

    def selected_release(self):
        release = select_release(self.channel, self.version, self.download)
        self.ui.say(f"Selected {release['tag_name']} from {self.channel} channel.")
        return release

    def stage(self, release):
        tag = release["tag_name"]
        target = self.root / "releases" / tag
        if target.exists():
            secure_path(target)
            if (
                source_version_matches(tag, (target / "VERSION").read_text().strip())
                and (target / ".installer-compose.json").is_file()
            ):
                self.ui.say("Reusing verified staged release; no files overwritten.")
                self.state["staged"] = tag
                self.save()
                return tag
            raise InstallerError("Incomplete staged release; no files overwritten.")
        filename = f"enterprise-lms-{tag}.tar.gz"
        assets = release.get("assets", [])
        chosen = {}
        for name in (filename, "SHA256SUMS"):
            found = [a for a in assets if a.get("name") == name]
            if len(found) != 1:
                raise InstallerError("Published tar.gz and SHA256SUMS assets are required.")
            url = found[0]["browser_download_url"]
            if not url.startswith(f"https://github.com/{REPO}/releases/download/{tag}/"):
                raise InstallerError("Asset does not belong to the selected fixed repository/tag.")
            chosen[name] = url
        self.root.joinpath("releases").mkdir(exist_ok=True, mode=0o700)
        with tempfile.TemporaryDirectory(prefix=".stage-", dir=self.root / "releases") as directory:
            directory = Path(directory)
            archive, sums = directory / filename, directory / "SHA256SUMS"
            self.download(chosen[filename], archive, 256 * 1024 * 1024)
            self.download(chosen["SHA256SUMS"], sums, 1024 * 1024)
            verify_checksum(archive, sums)
            code = directory / "code"
            code.mkdir()
            safe_extract(archive, code)
            if not source_version_matches(tag, (code / "VERSION").read_text().strip()):
                raise InstallerError("VERSION does not match selected release.")
            atomic_json(
                code / ".installer-compose.json",
                {
                    "services": {
                        service: {
                            "image": "enterprise-lms:" + tag,
                            "environment": {"LMS_DEPLOYMENT_VERSION": tag[1:]},
                        }
                        for service in ("api", "worker")
                    }
                },
            )
            os.rename(code, target)
        self.state["staged"] = tag
        self.save()
        return tag

    def compose(self, version, *args, display=False, interactive=False):
        values = read_env(self.root / ".env")
        code = self.root / "releases" / version
        env = {
            "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
            "HOME": "/root",
            "LANG": "C.UTF-8",
            "LMS_ENV_FILE": str(self.root / ".env"),
        }
        command = [
            "docker",
            "compose",
            "--project-name",
            self.state["project"],
            "--project-directory",
            str(code),
            "--env-file",
            str(self.root / ".env"),
            "-f",
            str(code / "compose.yaml"),
            "-f",
            str(code / ".installer-compose.json"),
            *args,
        ]
        kwargs = {"cwd": code, "env": env, "text": True}
        if interactive:
            kwargs.update(stdin=self.ui.tty, stdout=self.ui.tty, stderr=self.ui.tty)
        else:
            kwargs.update(stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
        result = self.runner(command, **kwargs)
        if display:
            output = (result.stdout or "") + (result.stderr or "")
            for key, value in values.items():
                if (
                    "SECRET" in key or "PASSWORD" in key or "KEY" in key or "TOKEN" in key
                ) and value:
                    output = output.replace(value, "[REDACTED]")
            self.ui.say(output)
        if result.returncode:
            raise InstallerError(
                "Compose operation failed: " + args[0] + ". Configuration/secrets are not printed."
            )
        return result

    def require_install(self):
        if not self.state or not self.state.get("current"):
            raise InstallerError(
                "No managed installation. Legacy installations are not auto-adopted."
            )
        if self.state.get("pending"):
            raise InstallerError(
                "Interrupted operation. Use recovery; do not restart incompatible code."
            )

    def point_current(self, tag):
        link = self.root / ".current-next"
        link.unlink(missing_ok=True)
        link.symlink_to("releases/" + tag)
        os.replace(link, self.root / "current")

    def backup(self):
        version = self.state["current"]
        directory = self.root / "backups"
        directory.mkdir(exist_ok=True, mode=0o700)
        target = directory / ("lms-" + secrets.token_hex(12) + ".dump")
        partial = target.with_suffix(".partial")
        read_env(self.root / ".env")
        code = self.root / "releases" / version
        command = [
            "docker",
            "compose",
            "--project-name",
            self.state["project"],
            "--project-directory",
            str(code),
            "--env-file",
            str(self.root / ".env"),
            "-f",
            str(code / "compose.yaml"),
            "-f",
            str(code / ".installer-compose.json"),
            "exec",
            "-T",
            "db",
            "sh",
            "-c",
            'pg_dump --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc',
        ]
        try:
            with partial.open("xb") as stream:
                result = self.runner(
                    command,
                    stdout=stream,
                    stderr=subprocess.DEVNULL,
                    stdin=subprocess.DEVNULL,
                    env={
                        "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                        "LMS_ENV_FILE": str(self.root / ".env"),
                    },
                    cwd=code,
                )
            if result.returncode or not partial.stat().st_size:
                raise InstallerError(
                    "Database backup failed; upgrade aborted before application stop."
                )
            partial.chmod(0o600)
            os.replace(partial, target)
        finally:
            partial.unlink(missing_ok=True)
        self.ui.say(
            "Database backup created. Keep backups and .env securely off-server. "
            "Dumps do not include uploaded files."
        )
        return str(target)

    def data_layout(self, tag):
        config = json.loads(self.compose(tag, "config", "--format", "json").stdout)
        layout = {}
        for service, target in (
            ("db", "/var/lib/postgresql/data"),
            ("api", "/app/staticfiles"),
            ("proxy", "/data"),
            ("proxy", "/config"),
        ):
            mounts = [
                mount
                for mount in config["services"][service].get("volumes", [])
                if mount["target"] == target and mount["type"] == "volume"
            ]
            if len(mounts) != 1:
                raise InstallerError("Persistent named-volume mount missing or changed.")
            layout[service + ":" + target] = config["volumes"][mounts[0]["source"]]["name"]
        image = config["services"]["db"]["image"]
        major = re.fullmatch(r"postgres:(\d+)(?:[.\d]*)(?:-[\w.]+)?(?:@sha256:[a-f0-9]+)?", image)
        if not major:
            raise InstallerError("Unsupported PostgreSQL image; manual migration review required.")
        return layout, major[1]

    def verify_data_layout(self, previous, tag):
        layout, major = self.data_layout(tag)
        if previous:
            old_layout, old_major = self.data_layout(previous)
            if layout != old_layout or major != old_major:
                raise InstallerError("Volume layout or PostgreSQL major changed; update refused.")
        for name in set(layout.values()):
            result = self.runner(
                ["docker", "volume", "inspect", name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if previous and result.returncode:
                raise InstallerError("Existing persistent volume missing; update refused.")
            if not previous and not result.returncode:
                raise InstallerError("Existing project volume found; initial install refused.")

    def deploy(self, tag, recovering=False):
        previous = self.state.get("current")
        self.compose(tag, "config", "--quiet")
        if previous or self.state.get("data_layout_verified") != tag:
            self.verify_data_layout(previous, tag)
            self.state["data_layout_verified"] = tag
            self.save()
        self.ui.say("Building release image; this may take several minutes.")
        self.compose(tag, "build", "--pull")
        preserve_backup = (
            recovering
            and self.state.get("backup")
            and (self.state.get("failed") == tag or self.state.get("pending") == tag)
        )
        backup = self.state["backup"] if preserve_backup else self.backup() if previous else None
        self.state.update(pending=tag, backup=backup, migration_started=False)
        self.save()
        try:
            if previous:
                self.compose(previous, "stop", "api", "worker", "proxy")
            self.compose(tag, "up", "-d", "--wait", "--wait-timeout", "300", "db")
            self.state["migration_started"] = True
            self.save()
            for action in ("migrate", "seed_access", "collectstatic"):
                args = ("--noinput",) if action != "seed_access" else ()
                self.compose(tag, "run", "--rm", "api", "python", "manage.py", action, *args)
            self.compose(tag, "up", "-d", "--wait", "--wait-timeout", "300")
            self.point_current(tag)
            self.state.update(
                current=tag,
                previous=previous,
                pending=None,
                migration_started=False,
                recovery_required=False,
                failed=None,
                staged=None,
            )
            self.save()
        except (InstallerError, KeyboardInterrupt):
            migrated = self.state["migration_started"]
            try:
                self.compose(tag, "stop", "api", "worker", "proxy")
                if previous:
                    self.point_current(previous)
                    if not migrated:
                        self.compose(previous, "up", "-d", "--wait", "--wait-timeout", "300")
            except InstallerError:
                self.ui.say("Application stop/recovery failed; manual inspection required.")
            self.state.update(
                current=previous, failed=tag, pending=None, recovery_required=migrated
            )
            self.save()
            self.ui.say(
                "Previous code and DB volumes retained; no automatic DB restore. "
                "After migration begins, app stays stopped. Use recovery to retry new code."
            )
            raise
        self.ui.say(
            "Release installed. Verify DNS/TLS and server acceptance. "
            "Use the superadmin menu to create the administrator."
        )

    def install(self):
        if self.state or self.registry.exists():
            raise InstallerError(
                "Installation exists. Reinstall is forbidden; use update or recovery."
            )
        release = self.selected_release()
        root = Path(
            self.ui.ask("Dedicated installation directory [/opt/enterprise-lms]:")
            or "/opt/enterprise-lms"
        )
        secure_path(root)
        if root.exists() and any(root.iterdir()):
            raise InstallerError(
                "Directory is not empty. Existing code/.env/volumes are never overwritten."
            )
        domain = self.ui.ask(
            "Public DNS domain (manually point A/AAAA records and allow TCP 80/443 first):"
        )
        if not self.ui.confirm(
            "Install on THIS host? DNS/firewall are your responsibility; Caddy obtains HTTPS."
        ):
            return
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        new_env(root / ".env", domain)
        self.state = {
            "root": str(root),
            "project": "enterprise-lms",
            "current": None,
            "pending": None,
        }
        self.save()
        tag = self.stage(release)
        self.deploy(tag)
        if self.ui.confirm("Create the first superadmin now (password hidden)?"):
            self.compose(
                tag, "exec", "api", "python", "manage.py", "createsuperuser", interactive=True
            )

    def dispatch(self, action):
        if action == "apply":
            action = "update" if self.state else "install"
        if action == "install":
            return self.install()
        if not self.state:
            raise InstallerError("No managed installation on this host.")
        if action == "recover":
            tag = self.state.get("pending") or self.state.get("failed") or self.state.get("staged")
            if not tag or not (self.root / "releases" / tag).is_dir():
                raise InstallerError("No staged failed/interrupted release available.")
            if self.ui.confirm(
                "Retry NEW release migrations? DB retained; no downgrade or restore."
            ):
                return self.deploy(tag, recovering=True)
            return
        if action not in ("status", "logs", "doctor"):
            self.require_install()
        version = (
            self.state.get("pending")
            or self.state.get("current")
            or self.state.get("failed")
            or self.state.get("staged")
        )
        if not version:
            raise InstallerError("No staged release. Installation failed before staging.")
        if self.state.get("recovery_required") and action in ("update", "restart", "superadmin"):
            raise InstallerError(
                "Migration failure: use recovery to retry new code before restart/update."
            )
        if action == "update":
            release = self.selected_release()
            if release["tag_name"] == version:
                self.ui.say(f"Already up to date: {version}. No build, migration or restart.")
                return
            if version_key(release["tag_name"]) < version_key(version):
                raise InstallerError("Update requires a newer version; DB downgrade is forbidden.")
            self.ui.say("Updating with DB backup before stop; all persistent data retained.")
            self.deploy(self.stage(release))
        elif action == "backup":
            self.backup()
        elif action == "status":
            self.ui.say(
                f"Version {version}; path {self.root}; project {self.state['project']}; "
                f"recovery required: {self.state.get('recovery_required', False)}"
            )
            self.compose(version, "ps", display=True)
        elif action == "logs":
            self.compose(version, "logs", "--no-color", "--tail", "100", display=True)
        elif action == "doctor":
            disk = shutil.disk_usage(self.root)
            self.ui.say(f"Free disk: {disk.free // (1024 * 1024)} MiB")
            if disk.free < 1024 * 1024 * 1024:
                raise InstallerError("Less than 1 GiB free disk; resolve before updating.")
            self.compose(version, "config", "--quiet")
            self.compose(version, "ps", display=True)
            self.compose(
                version,
                "exec",
                "-T",
                "api",
                "python",
                "manage.py",
                "check",
                "--deploy",
                "--fail-level",
                "WARNING",
            )
            domain = read_env(self.root / ".env")["PUBLIC_DOMAIN"]
            if not re.fullmatch(r"[A-Za-z0-9.-]+", domain):
                raise InstallerError("Invalid PUBLIC_DOMAIN.")
            try:
                addresses = sorted(
                    {v[4][0] for v in socket.getaddrinfo(domain, 443, type=socket.SOCK_STREAM)}
                )
            except socket.gaierror as exc:
                raise InstallerError("Domain DNS does not resolve. Check A/AAAA records.") from exc
            self.ui.say("DNS addresses: " + ", ".join(addresses))
            result = self.runner(
                [
                    "curl",
                    "--fail",
                    "--silent",
                    "--show-error",
                    "--max-time",
                    "20",
                    "--proto",
                    "=https",
                    "--output",
                    "/dev/null",
                    "https://" + domain + "/health/",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if result.returncode:
                raise InstallerError(
                    "HTTPS health failed. Check A/AAAA DNS, TCP 80/443 and certificates."
                )
            self.ui.say(
                "Host checks passed; external reachability and server acceptance "
                "still require operator verification."
            )
        elif action == "restart":
            if self.ui.confirm("Restart application services on this host?"):
                self.compose(version, "restart", "api", "worker", "proxy")
                self.compose(version, "up", "-d", "--wait", "--wait-timeout", "300")
        elif action == "superadmin":
            self.compose(
                version, "exec", "api", "python", "manage.py", "createsuperuser", interactive=True
            )
        else:
            raise InstallerError("Unknown action.")


def main():
    parser = argparse.ArgumentParser(description="Local Ubuntu 24.04 LMS installer")
    parser.add_argument("action", nargs="?", choices=ACTIONS, default="apply")
    parser.add_argument("--lock-fd", type=int)
    parser.add_argument("--channel", choices=("preview", "stable"), default="preview")
    parser.add_argument("--version")
    parser.add_argument("--launch", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise InstallerError("Run with sudo on the target Ubuntu 24.04 host.")
    if args.action == "quit":
        return
    if args.version and not TAG.fullmatch(args.version):
        raise InstallerError("Invalid requested release version.")
    if args.launch:
        return launch_release(args.action, args.channel, args.version)
    LOCK.parent.mkdir(exist_ok=True, mode=0o700)
    secure_path(LOCK.parent)
    if LOCK.is_symlink():
        raise InstallerError("Symlink lock is forbidden.")
    if args.lock_fd is not None:
        lock = os.fdopen(os.dup(args.lock_fd), "a")
        actual, expected = os.fstat(lock.fileno()), LOCK.stat()
        if (actual.st_ino, actual.st_dev) != (expected.st_ino, expected.st_dev):
            raise InstallerError("Invalid bootstrap lock.")
    else:
        lock = LOCK.open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        raise InstallerError("Another installer is running.") from exc
    ui = Terminal()
    installer = Installer(ui, channel=args.channel, version=args.version)
    if args.action != "menu":
        installer.dispatch(args.action)
        return
    while True:
        try:
            action = ui.choose(
                "Local server operations",
                [(action, action.title()) for action in ACTIONS if action not in ("apply", "menu")],
            )
            if action == "quit":
                return
            installer.dispatch(action)
        except InstallerError as exc:
            ui.say(str(exc))


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except (InstallerError, OSError, ValueError, KeyError, tarfile.TarError) as exc:
        if isinstance(exc, InstallerError):
            print(str(exc))
        else:
            print("Installer failed; inspect state. No secrets printed, no volumes removed.")
        raise SystemExit(1)
    except KeyboardInterrupt:
        print("Interrupted; review installation state before retrying.")
        raise SystemExit(130)

ENTERPRISE_LMS_PYTHON
