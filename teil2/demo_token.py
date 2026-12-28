"""Stellt signierte, kurzlebige JWT ausschließlich für festgelegte lokale Demoprofile aus."""
import argparse
import base64
import hashlib
import hmac
import json
import os
import time

PROFILES = {
    "worker": ("worker", "reports.billing reports.usage.all"),
    "finanz": ("finanz", "reports.billing"),
    "person": ("P-1", "reports.usage.self"),
}


def b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def token(profile):
    tenant, role = profile.split("-", 1)
    if tenant not in ("nordlicht", "uferwerk") or role not in PROFILES:
        raise ValueError("Unbekanntes Demoprofil")
    key = base64.b64decode(os.environ["REPORT_JWT_KEY"], validate=True)
    if len(key) < 32:
        raise ValueError("REPORT_JWT_KEY benötigt mindestens 32 Zufallsbytes")
    now = int(time.time())
    subject, scopes = PROFILES[role]
    header = {"alg": "HS256", "typ": "JWT"}
    claims = {"iss": "reports-demo", "aud": "reporting-api", "tenant": tenant,
              "sub": subject, "scope": scopes, "nbf": now - 1, "exp": now + 600}
    parts = [b64url(json.dumps(item, separators=(",", ":")).encode())
             for item in (header, claims)]
    body = ".".join(parts).encode()
    return body.decode() + "." + b64url(hmac.new(key, body, hashlib.sha256).digest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=[f"{t}-{r}" for t in ("nordlicht", "uferwerk") for r in PROFILES])
    print(token(parser.parse_args().profile))
