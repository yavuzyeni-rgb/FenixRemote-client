#!/usr/bin/env python3
"""Upstream .github/workflows/flutter-build.yml dosyasından FenixRemote derleme iş akışını türetir.

Sadece Windows x64 ve macOS (x86_64 + arm64) derlenir; fenix/brand/custom.txt paketlere eklenir.
Upstream dosyası değiştirilmez, upstream güncellemesinden sonra bu betik yeniden çalıştırılır:

    python3 fenix/tools/derive_workflow.py
"""
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC = ROOT / ".github/workflows/flutter-build.yml"
DST = ROOT / ".github/workflows/fenix-build.yml"

KEEP_JOBS = [
    "validate-update-metadata-keys",
    "generate-bridge",
    "build-RustDeskTempTopMostWindow",
    "build-for-windows-flutter",
    "build-for-macOS",
]

HEADER = """# OTOMATIK URETILDI: fenix/tools/derive_workflow.py (kaynak: flutter-build.yml). Elle duzenlemeyin.
name: FenixRemote build (Windows x64 + macOS, imzasiz)

on:
  workflow_dispatch:
    inputs:
      upload-tag:
        description: "GitHub release etiketi (on surum)"
        type: string
        default: "fenix-test"

permissions:
  contents: write

"""

WIN_CUSTOM = """      - name: FenixRemote custom.txt
        shell: bash
        run: |
          cp fenix/brand/custom.txt ./rustdesk/custom.txt
          ls -l ./rustdesk/custom.txt

"""

MAC_CUSTOM = """      - name: FenixRemote custom.txt
        if: env.UPLOAD_ARTIFACT == 'true'
        shell: bash
        run: |
          APP=./flutter/build/macos/Build/Products/Release/RustDesk.app
          cp fenix/brand/custom.txt "$APP/Contents/Resources/custom.txt"
          # Resources degistigi icin ad-hoc imza yenilenir (Apple Silicon imzasiz uygulamayi calistirmaz)
          if [ -z "${MACOS_P12_BASE64}" ]; then codesign --force --deep -s - "$APP"; fi

"""


def split_jobs(text: str):
    head, jobs_part = text.split("\njobs:\n", 1)
    parts = re.split(r"(?m)^(?=  [A-Za-z0-9_-]+:\s*$)", jobs_part)
    jobs = {}
    for p in parts:
        m = re.match(r"  ([A-Za-z0-9_-]+):", p)
        if m:
            jobs[m.group(1)] = p
    return head, jobs


def must_sub(pattern, repl, s, flags=0, count=0):
    new, n = re.subn(pattern, repl, s, count=count, flags=flags)
    if n == 0:
        sys.exit(f"Desen bulunamadi (upstream degismis olabilir): {pattern!r}")
    return new


def main():
    text = SRC.read_text()
    head, jobs = split_jobs(text)
    missing = [j for j in KEEP_JOBS if j not in jobs]
    if missing:
        sys.exit(f"Upstream'de bulunamayan isler: {missing}")

    env = head[head.index("\nenv:\n") + 1:]
    env = must_sub(r'TAG_NAME: "\$\{\{ inputs.upload-tag \}\}"', 'TAG_NAME: "${{ inputs.upload-tag }}"', env)
    env = must_sub(r'UPLOAD_ARTIFACT: "\$\{\{ inputs.upload-artifact \}\}"', 'UPLOAD_ARTIFACT: "true"', env)
    env = must_sub(r'PUBLISH_UPDATE_METADATA: "\$\{\{ inputs.publish-update-metadata \}\}"',
                   'PUBLISH_UPDATE_METADATA: "false"', env)

    out = []
    for name in KEEP_JOBS:
        j = jobs[name]
        j = j.replace("!inputs.upload-artifact", "false").replace("inputs.upload-artifact", "true")
        j = j.replace("inputs.publish-update-metadata", "false")
        if name == "build-RustDeskTempTopMostWindow":
            j = must_sub(r"\n\s*- \{[^}]*windows-11-arm[^}]*\}", "", j)
        if name == "build-for-windows-flutter":
            j = must_sub(r"\n\s*- \{[^}]*aarch64-pc-windows-msvc[^}]*\}", "", j)
            j = must_sub(r"(?m)^(      - name: Upload unsigned\n)", WIN_CUSTOM + r"\1", j, count=1)
        if name == "build-for-macOS":
            j = must_sub(r"(?m)^(      - name: create unsigned dmg\n)", MAC_CUSTOM + r"\1", j, count=1)
        out.append(j.rstrip() + "\n\n")

    DST.write_text(HEADER + env.rstrip() + "\n\njobs:\n" + "".join(out))
    print(f"{DST.relative_to(ROOT)} yazildi ({len(KEEP_JOBS)} is)")


if __name__ == "__main__":
    main()
