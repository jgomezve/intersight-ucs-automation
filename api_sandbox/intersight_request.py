#!/usr/bin/env python3
"""
intersight_request.py — Send authenticated requests to the Cisco Intersight API.

Usage:
    python intersight_request.py <request.yaml>

Request YAML format:
    method: GET                          # optional, default GET
    url: /compute/PhysicalSummaries      # relative path or full URL
    params:                              # optional OData query params
      $top: 25
      $select: Name,Model,Serial
      $filter: "OperPowerState eq 'on'"
    body:                                # optional, for POST/PATCH
      Name: my-profile
"""

import base64
import hashlib
import json
import re
import subprocess
import sys
from email.utils import formatdate
from urllib.parse import quote, urlparse

import requests
import yaml

# ── Credentials ────────────────────────────────────────────────────────────────
KEY_ID   = "6514bd3c7564613301ee9d9e/6a287da47564613201c2ff13/6a29c76c7564613201c410e7"
KEY_FILE = "intersight_key.pem"
BASE_URL = "https://intersight.com/api/v1"
# ───────────────────────────────────────────────────────────────────────────────


def detect_key_type(key_file: str) -> str:
    with open(key_file) as f:
        content = f.read()
    if re.search("BEGIN EC PRIVATE KEY", content):
        return "ec"
    if re.search("BEGIN RSA PRIVATE KEY|BEGIN PRIVATE KEY", content):
        return "rsa"
    sys.exit("Error: unrecognised key format in {key_file}.")


def sign(key_file: str, data: str) -> str:
    result = subprocess.run(
        ["openssl", "dgst", "-sha256", "-sign", key_file],
        input=data.encode(),
        capture_output=True,
        check=True,
    )
    return base64.b64encode(result.stdout).decode()


def build_url(url: str, params: dict) -> str:
    if not url.startswith("http"):
        url = BASE_URL.rstrip("/") + "/" + url.lstrip("/")
    if params:
        safe = ",'=@."
        qs = "&".join(f"{k}={quote(str(v), safe=safe)}" for k, v in params.items())
        url = f"{url}?{qs}"
    return url


def auth_headers(method: str, url: str, body_bytes: bytes, key_id: str, key_file: str, key_type: str) -> dict:
    parsed         = urlparse(url)
    request_target = parsed.path + (f"?{parsed.query}" if parsed.query else "")
    host           = parsed.hostname
    date           = formatdate(usegmt=True)
    digest         = "SHA-256=" + base64.b64encode(hashlib.sha256(body_bytes).digest()).decode()

    signing_string = "\n".join([
        f"(request-target): {method.lower()} {request_target}",
        f"date: {date}",
        f"host: {host}",
        f"digest: {digest}",
        "content-type: application/json",
    ])

    signature = sign(key_file, signing_string)
    algorithm = "hs2019" if key_type == "ec" else "rsa-sha256"

    return {
        "Authorization": (
            f'Signature keyId="{key_id}",algorithm="{algorithm}",'
            f'headers="(request-target) date host digest content-type",'
            f'signature="{signature}"'
        ),
        "Date":         date,
        "Digest":       digest,
        "Content-Type": "application/json",
    }


def main() -> None:
    if not KEY_ID:
        sys.exit("Error: KEY_ID is not set. Edit the Credentials section at the top of this file.")

    if len(sys.argv) < 2:
        sys.exit("Usage: python intersight_request.py <request.yaml>")

    try:
        with open(sys.argv[1]) as f:
            req_def = yaml.safe_load(f)
    except FileNotFoundError:
        sys.exit(f"Error: file not found: {sys.argv[1]}")
    except yaml.YAMLError as e:
        sys.exit(f"Error parsing YAML: {e}")

    key_type   = detect_key_type(KEY_FILE)
    method     = req_def.get("method", "GET").upper()
    url        = build_url(req_def.get("url", ""), req_def.get("params", {}))
    body       = req_def.get("body")
    body_bytes = json.dumps(body).encode() if body else b""

    headers  = auth_headers(method, url, body_bytes, KEY_ID, KEY_FILE, key_type)
    response = requests.request(method, url, headers=headers, data=body_bytes or None)

    print(f"HTTP {response.status_code} {response.reason}\n")
    try:
        print(json.dumps(response.json(), indent=2))
    except Exception:
        print(response.text)


if __name__ == "__main__":
    main()
