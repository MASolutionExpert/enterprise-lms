#!/usr/bin/env python3
from pathlib import Path

root = Path(__file__).resolve().parent
header = """#!/usr/bin/env bash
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
   ! grep -Eq '^VERSION_ID="?24\\.04"?$' /etc/os-release; then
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
"""
target = root / "bootstrap.sh"
target.write_text(header + (root / "installer.py").read_text() + "\nENTERPRISE_LMS_PYTHON\n")
target.chmod(0o755)
launcher_header = """#!/usr/bin/env bash
set -euo pipefail
set +x
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
unset BASH_ENV ENV CDPATH DOCKER_HOST DOCKER_CONTEXT COMPOSE_FILE COMPOSE_PROJECT_NAME
if [[ $(id -u) != 0 ]]; then echo 'Run with sudo on Ubuntu 24.04.' >&2; exit 1; fi
if ! { exec 8<>/dev/tty; } 2>/dev/null; then
    echo 'An interactive terminal is required.' >&2; exit 1
fi
if ! grep -qx 'ID=ubuntu' /etc/os-release ||
   ! grep -Eq '^VERSION_ID="?24\\.04"?$' /etc/os-release; then
    echo 'Only Ubuntu 24.04 is supported.' >&2; exit 1
fi
packages=()
command -v python3 >/dev/null || packages+=(python3)
command -v curl >/dev/null || packages+=(curl)
if ! dpkg-query -W -f='${Status}' ca-certificates 2>/dev/null |
     grep -q 'install ok installed'; then packages+=(ca-certificates); fi
if ((${#packages[@]})); then
    apt-get update </dev/null >&8 2>&8
    DEBIAN_FRONTEND=noninteractive apt-get install -y "${packages[@]}" </dev/null >&8 2>&8
fi
python3 - --launch "$@" <<'ENTERPRISE_LMS_PYTHON'
"""
launcher = root / "setup.sh"
launcher.write_text(
    launcher_header + (root / "installer.py").read_text() + "\nENTERPRISE_LMS_PYTHON\n"
)
launcher.chmod(0o755)
