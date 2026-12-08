#!/usr/bin/env python3
"""FenixRemote custom.txt üretici.

RustDesk istemcisi açılışta exe'nin yanındaki (macOS: Contents/Resources) `custom.txt`
dosyasını okur (src/common.rs -> read_custom_client). İçerik:

    base64( ed25519_signature(64 bayt) || json )

İmza, src/common.rs içindeki KEY sabitiyle (FenixRemote açık anahtarı) doğrulanır.

Kullanım:
    # 1) Anahtar çifti (bir kez)
    python3 gen_custom.py keygen --out ~/.fenixremote/custom-sign.key
    # 2) custom.txt
    python3 gen_custom.py sign --key ~/.fenixremote/custom-sign.key \
        --config ../brand/custom-config.json --out custom.txt
    # 3) Doğrulama
    python3 gen_custom.py verify --pub <BASE64_PUB> --file custom.txt

CI'da anahtar dosyası yerine FENIX_CUSTOM_SIGN_KEY ortam değişkeni (base64 seed) kullanılabilir.
Gerekli paket: cryptography (pip install cryptography)
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import pathlib
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

RAW = serialization.Encoding.Raw


def _pub_b64(sk: Ed25519PrivateKey) -> str:
    return base64.b64encode(
        sk.public_key().public_bytes(RAW, serialization.PublicFormat.Raw)
    ).decode()


def _load_key(path: str | None) -> Ed25519PrivateKey:
    seed_b64 = os.environ.get("FENIX_CUSTOM_SIGN_KEY")
    if not seed_b64:
        if not path:
            sys.exit("--key veya FENIX_CUSTOM_SIGN_KEY gerekli")
        seed_b64 = pathlib.Path(path).expanduser().read_text().strip()
    seed = base64.b64decode(seed_b64)
    if len(seed) != 32:
        sys.exit("Gizli anahtar 32 baytlık base64 seed olmalı")
    return Ed25519PrivateKey.from_private_bytes(seed)


def cmd_keygen(a):
    out = pathlib.Path(a.out).expanduser()
    if out.exists():
        sys.exit(f"{out} zaten var, üzerine yazılmadı")
    out.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    sk = Ed25519PrivateKey.generate()
    seed = sk.private_bytes(RAW, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    out.write_text(base64.b64encode(seed).decode() + "\n")
    out.chmod(0o600)
    print(f"Gizli anahtar: {out}  (PAYLAŞMAYIN, YEDEKLEYİN)")
    print(f"Açık anahtar (src/common.rs KEY): {_pub_b64(sk)}")


def cmd_pub(a):
    print(_pub_b64(_load_key(a.key)))


def cmd_sign(a):
    sk = _load_key(a.key)
    cfg = json.loads(pathlib.Path(a.config).read_text())
    cfg.pop("_comment", None)
    payload = json.dumps(cfg, ensure_ascii=False, separators=(",", ":")).encode()
    signed = sk.sign(payload) + payload  # libsodium "combined" biçimi
    pathlib.Path(a.out).write_text(base64.b64encode(signed).decode())
    print(f"{a.out} yazıldı ({len(payload)} bayt JSON). Açık anahtar: {_pub_b64(sk)}")


def cmd_verify(a):
    data = base64.b64decode(pathlib.Path(a.file).read_text().strip())
    sig, msg = data[:64], data[64:]
    pk = Ed25519PublicKey.from_public_bytes(base64.b64decode(a.pub))
    pk.verify(sig, msg)  # geçersizse InvalidSignature fırlatır
    print("İmza geçerli. İçerik:")
    print(json.dumps(json.loads(msg), ensure_ascii=False, indent=2))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(required=True)
    k = s.add_parser("keygen"); k.add_argument("--out", required=True); k.set_defaults(f=cmd_keygen)
    u = s.add_parser("pub"); u.add_argument("--key"); u.set_defaults(f=cmd_pub)
    g = s.add_parser("sign")
    g.add_argument("--key"); g.add_argument("--config", required=True); g.add_argument("--out", default="custom.txt")
    g.set_defaults(f=cmd_sign)
    v = s.add_parser("verify"); v.add_argument("--pub", required=True); v.add_argument("--file", required=True)
    v.set_defaults(f=cmd_verify)
    a = p.parse_args(); a.f(a)


if __name__ == "__main__":
    main()
