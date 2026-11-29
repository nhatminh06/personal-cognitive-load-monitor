"""TLS gateway entrypoint for a private, single-host sidecar deployment candidate."""

from __future__ import annotations

import json
import os
import signal
import ssl
import stat
import threading
from contextlib import contextmanager
from pathlib import Path

from .kafka_gateway import KafkaGateway


@contextmanager
def private_file(path: Path):
    """Pin one private regular file; reject symlinks and unsafe replacement."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or not info.st_size or info.st_size > 65536
                or not info.st_mode & stat.S_IRUSR
                or info.st_mode & 0o177 or info.st_uid not in {0, os.geteuid()}):
            raise ValueError("invalid private gateway file")
        yield fd
    except OSError:
        raise ValueError("invalid private gateway file") from None
    finally:
        if "fd" in locals():
            os.close(fd)


def main():
    cert = Path(os.environ["GATEWAY_TLS_CERT_FILE"])
    key = Path(os.environ["GATEWAY_TLS_KEY_FILE"])
    secret_file = Path(os.environ["GATEWAY_SECRETS_FILE"])
    with private_file(secret_file) as fd:
        try:
            secrets = json.loads(os.read(fd, 65537))
        except (ValueError, UnicodeDecodeError):
            raise ValueError("invalid secret file") from None
    if (not isinstance(secrets, dict) or not secrets or
            any(not isinstance(k, str) or not isinstance(v, str) or len(v) < 32
                for k, v in secrets.items())):
        raise ValueError("invalid secret file")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    with private_file(key) as fd:
        context.load_cert_chain(cert, f"/proc/self/fd/{fd}")
    mode = os.environ["GATEWAY_KAFKA_MODE"]
    behavioral_topic = os.environ.get("GATEWAY_BEHAVIORAL_TOPIC") or None
    kafka_transport = {
        "mode": mode,
        "allow_remote": os.environ.get("GATEWAY_ALLOW_REMOTE_BROKER") == "true",
        "approved_topics": tuple(t for t in os.environ.get("GATEWAY_KAFKA_APPROVED_TOPICS", "").split(",") if t),
        "ca_file": os.environ.get("GATEWAY_KAFKA_CA_FILE"),
        "cert_file": os.environ.get("GATEWAY_KAFKA_CLIENT_CERT_FILE"),
        "key_file": os.environ.get("GATEWAY_KAFKA_CLIENT_KEY_FILE"),
        "username_file": os.environ.get("GATEWAY_KAFKA_USERNAME_FILE"),
        "password_file": os.environ.get("GATEWAY_KAFKA_PASSWORD_FILE"),
        "mechanism": os.environ.get("GATEWAY_KAFKA_SASL_MECHANISM"),
    }
    gateway = KafkaGateway(secret=next(iter(secrets.values())), secrets=secrets,
                           broker=os.environ["GATEWAY_KAFKA_BROKER"],
                           topic=os.environ["GATEWAY_KAFKA_TOPIC"],
                           behavioral_topic=behavioral_topic,
                           database=Path(os.environ["GATEWAY_DATABASE_FILE"]),
                           tls_context=context, kafka_transport=kafka_transport).start()
    done = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: done.set())
    signal.signal(signal.SIGINT, lambda *_: done.set())
    try:
        done.wait()
    finally:
        gateway.close()


if __name__ == "__main__":
    main()
