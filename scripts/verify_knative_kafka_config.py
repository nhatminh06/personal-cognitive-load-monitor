"""Fail closed unless the installed Knative Kafka transport uses authenticated TLS."""

from __future__ import annotations

import argparse
import base64
import json
import re
from pathlib import Path
import sys


def verify(config_path: Path, secret_path: Path | None) -> tuple[str, str]:
    config = json.loads(config_path.read_text())
    secret = json.load(sys.stdin) if secret_path is None else json.loads(secret_path.read_text())
    data = config.get("data", {})
    bootstrap = data.get("bootstrap.servers", "").strip()
    secret_name = data.get("auth.secret.ref.name", "").strip()
    secret_namespace = data.get("auth.secret.ref.namespace", "knative-eventing").strip()
    if not bootstrap or "SET_" in bootstrap or not all(
        re.fullmatch(r"[^,\s:]+:\d{1,5}", item.strip())
        for item in bootstrap.split(",")
    ):
        raise ValueError("Kafka bootstrap.servers must contain configured host:port endpoints")
    if not re.fullmatch(r"[a-z0-9]([-a-z0-9]*[a-z0-9])?", secret_name):
        raise ValueError("Kafka authentication Secret reference is missing or invalid")
    if secret.get("metadata", {}).get("name") != secret_name:
        raise ValueError("Kafka authentication Secret identity mismatch")
    if secret.get("metadata", {}).get("namespace") != secret_namespace:
        raise ValueError("Kafka authentication Secret namespace mismatch")
    values = secret.get("data", {})
    decoded = {
        key: base64.b64decode(values.get(key, ""), validate=True).decode()
        for key in ("protocol", "user", "password")
    }
    if decoded["protocol"] != "SASL_SSL" or not decoded["user"] or not decoded["password"]:
        raise ValueError("Kafka authentication Secret must provide SASL_SSL, user and password")
    return secret_namespace, secret_name


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--secret", type=Path, required=True)
    args = parser.parse_args()
    try:
        namespace, name = verify(args.config, None if str(args.secret) == "-" else args.secret)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        raise SystemExit(str(error)) from error
    print(f"Knative Kafka auth verified: {namespace}/{name}; bootstrap endpoints not emitted")


if __name__ == "__main__":
    main()
