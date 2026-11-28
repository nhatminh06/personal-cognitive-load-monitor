"""Validated producer transport settings for the local HTTPS gateway."""

from __future__ import annotations

import ipaddress
import re
import ssl
from pathlib import Path


def _file(path: str | None, *, private: bool = False) -> Path:
    if not path:
        raise ValueError("missing Kafka transport file")
    candidate = Path(path)
    try:
        stat = candidate.stat()
        if not candidate.is_file() or stat.st_size == 0 or (private and stat.st_mode & 0o077):
            raise ValueError("invalid Kafka transport file")
    except OSError:
        raise ValueError("invalid Kafka transport file") from None
    return candidate


def _secret(path: str | None) -> str:
    value = _file(path, private=True).read_text().strip()
    if not value or len(value) > 1024 or any(ord(ch) < 33 or ord(ch) > 126 for ch in value):
        raise ValueError("invalid Kafka credential")
    return value


def producer_transport(*, mode: str, broker: str, topics: tuple[str, ...],
                       approved_topics: tuple[str, ...] = (), allow_remote: bool = False,
                       ca_file: str | None = None, cert_file: str | None = None,
                       key_file: str | None = None, username_file: str | None = None,
                       password_file: str | None = None, mechanism: str | None = None) -> dict:
    """Reject incomplete or downgraded settings before constructing a Producer."""
    if mode not in {"LOCAL_PLAINTEXT", "SSL", "SASL_SSL"}:
        raise ValueError("unsupported Kafka transport mode")
    if not isinstance(broker, str) or broker.count(":") != 1 or "," in broker:
        raise ValueError("invalid Kafka broker")
    host, port = broker.rsplit(":", 1)
    if not re.fullmatch(r"[A-Za-z0-9.-]+", host) or not port.isdecimal() or not 1 <= int(port) <= 65535:
        raise ValueError("invalid Kafka broker")
    try:
        address = ipaddress.ip_address(host)
        loopback = address.is_loopback
    except ValueError:
        loopback = host == "localhost"
    if not loopback and (not allow_remote or mode == "LOCAL_PLAINTEXT"):
        raise ValueError("remote Kafka broker is not authorized")
    if not topics or any(not re.fullmatch(r"[A-Za-z0-9._-]{1,249}", t) for t in topics):
        raise ValueError("invalid Kafka topic")
    if mode == "LOCAL_PLAINTEXT":
        if any((ca_file, cert_file, key_file, username_file, password_file, mechanism, approved_topics)):
            raise ValueError("plaintext Kafka downgrade rejected")
        if any(not t.startswith("g1b4-") and t != "cogniflow.behavioral-activity.v1" for t in topics):
            raise ValueError("unapproved local Kafka topic")
        return {"security.protocol": "PLAINTEXT"}
    if not approved_topics or any(t not in approved_topics for t in topics):
        raise ValueError("unapproved Kafka topic")
    ca = _file(ca_file)
    try:
        ssl.create_default_context(cafile=str(ca))
    except (OSError, ssl.SSLError, ValueError):
        raise ValueError("invalid Kafka CA") from None
    config = {"security.protocol": mode, "ssl.ca.location": str(ca),
              "enable.ssl.certificate.verification": True,
              "ssl.endpoint.identification.algorithm": "https"}
    if (cert_file is None) != (key_file is None):
        raise ValueError("incomplete Kafka client certificate")
    if cert_file:
        cert, key = _file(cert_file), _file(key_file, private=True)
        try:
            ssl.create_default_context().load_cert_chain(str(cert), str(key))
        except (OSError, ssl.SSLError, ValueError):
            raise ValueError("invalid Kafka client certificate") from None
        config.update({"ssl.certificate.location": str(cert), "ssl.key.location": str(key)})
    if mode == "SSL":
        if not cert_file or any((username_file, password_file, mechanism)):
            raise ValueError("invalid Kafka SSL authentication")
    else:
        if mechanism not in {"SCRAM-SHA-256", "SCRAM-SHA-512"} or not username_file or not password_file:
            raise ValueError("invalid Kafka SASL authentication")
        config.update({"sasl.mechanism": mechanism, "sasl.username": _secret(username_file),
                       "sasl.password": _secret(password_file)})
    return config
