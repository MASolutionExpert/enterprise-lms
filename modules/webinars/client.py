import hashlib
import hmac
import ipaddress
import json
import socket
from urllib.parse import urlsplit

import certifi
import urllib3
from django.core.exceptions import ValidationError

from modules.integrations.crypto import decrypt_secret
from modules.integrations.models import validate_public_https

METHODS = {
    "/room/create",
    "/room/end",
    "/room/isRoomActive",
    "/room/getJoinToken",
    "/room/getActiveRoomInfo",
}


class WebinarUnavailable(Exception):
    def __str__(self):
        return "اتصال موتور وبینار تأیید نشد؛ تنظیمات، شبکه و وضعیت اتاق را بررسی کنید"


def public_address(host, port):
    try:
        addresses = sorted(
            {row[4][0] for row in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
        )
        if not addresses or any(
            not ipaddress.ip_address(address).is_global for address in addresses
        ):
            raise WebinarUnavailable
        return min(addresses, key=lambda address: (ipaddress.ip_address(address).version, address))
    except (OSError, ValueError):
        raise WebinarUnavailable from None


class PlugNMeetClient:
    def __init__(self, config, require_enabled=True):
        if require_enabled and not getattr(config, "enabled", True):
            raise WebinarUnavailable
        try:
            validate_public_https(config.server_url)
            parsed = urlsplit(config.server_url)
            if not parsed.hostname or parsed.path.rstrip("/") not in ("", "/auth"):
                raise WebinarUnavailable
            self.key = decrypt_secret(config.api_key_ciphertext)
            self.secret = decrypt_secret(config.api_secret_ciphertext)
            if (
                not self.key
                or len(self.secret.encode()) < 32
                or any(ord(char) < 33 or ord(char) > 126 for char in self.key)
            ):
                raise WebinarUnavailable
            self.host, self.port = parsed.hostname, parsed.port or 443
            self.authority = parsed.netloc
        except (ValidationError, ValueError):
            raise WebinarUnavailable from None

    def __repr__(self):
        return "<PlugNMeetClient credentials=redacted>"

    def call(self, method, payload):
        if method not in METHODS:
            raise WebinarUnavailable
        body = json.dumps(
            payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode()
        address = public_address(self.host, self.port)
        pool = urllib3.HTTPSConnectionPool(
            address,
            port=self.port,
            assert_hostname=self.host,
            server_hostname=self.host,
            cert_reqs="CERT_REQUIRED",
            ca_certs=certifi.where(),
            timeout=urllib3.Timeout(connect=5, read=10),
            maxsize=1,
            block=True,
        )
        response = None
        try:
            response = pool.urlopen(
                "POST",
                "/auth" + method,
                body=body,
                headers={
                    "Accept-Encoding": "identity",
                    "Host": self.authority,
                    "Content-Type": "application/json",
                    "API-KEY": self.key,
                    "HASH-SIGNATURE": hmac.new(
                        self.secret.encode(), body, hashlib.sha256
                    ).hexdigest(),
                },
                retries=False,
                redirect=False,
                preload_content=False,
            )
            if response.status != 200:
                raise WebinarUnavailable
            if response.headers.get("Content-Encoding", "identity").lower() not in ("", "identity"):
                raise WebinarUnavailable
            raw = response.read(262145)
            if len(raw) > 262144:
                raise WebinarUnavailable
            data = json.loads(raw)
            if not isinstance(data, dict) or data.get("status") is not True:
                raise WebinarUnavailable
            return data
        except (urllib3.exceptions.HTTPError, OSError, ValueError, TypeError):
            raise WebinarUnavailable from None
        finally:
            if response is not None:
                response.close()
            pool.close()
