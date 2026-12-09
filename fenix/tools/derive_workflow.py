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
name: FenixRemote build (Windows x64 + macOS)

on:
  workflow_dispatch:
    inputs:
      upload-tag:
        description: "GitHub release etiketi (on surum)"
        type: string
        default: "fenix-test"
      sign:
        description: "Windows dosyalarini EV sertifikasiyla imzala (SSL.com eSigner; derleme basina 3 imza kotadan duser)"
        type: boolean
        default: false
      platform:
        description: "Derlenecek platform (secilmeyenin release dosyalari oldugu gibi kalir)"
        type: choice
        options: [hepsi, windows, mac]
        default: hepsi
      cache:
        description: "vcpkg/bridge onbellegini kullan (hizli). Kapatilirsa her sey sifirdan derlenir."
        type: boolean
        default: true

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
          APP=./flutter/build/macos/Build/Products/Release/FenixRemote.app
          cp fenix/brand/custom.txt "$APP/Contents/Resources/custom.txt"
          # Resources degistigi icin ad-hoc imza yenilenir (Apple Silicon imzasiz uygulamayi calistirmaz)
          if [ -z "${MACOS_P12_BASE64}" ]; then codesign --force --deep -s - "$APP"; fi

"""


WIN_SIGN_INNER = """      - name: FenixRemote EV imza (uygulama)
        if: inputs.sign
        shell: pwsh
        env:
          ESIGNER_USERNAME: ${{ secrets.ESIGNER_USERNAME }}
          ESIGNER_PASSWORD: ${{ secrets.ESIGNER_PASSWORD }}
          ESIGNER_CREDENTIAL_ID: ${{ secrets.ESIGNER_CREDENTIAL_ID }}
          ESIGNER_TOTP_SECRET: ${{ secrets.ESIGNER_TOTP_SECRET }}
        run: ./fenix/tools/sign-windows.ps1 ./rustdesk/rustdesk.exe

"""

WIN_SIGN_OUTER = """      - name: FenixRemote EV imza (kurulum dosyalari)
        if: inputs.sign
        shell: pwsh
        env:
          ESIGNER_USERNAME: ${{ secrets.ESIGNER_USERNAME }}
          ESIGNER_PASSWORD: ${{ secrets.ESIGNER_PASSWORD }}
          ESIGNER_CREDENTIAL_ID: ${{ secrets.ESIGNER_CREDENTIAL_ID }}
          ESIGNER_TOTP_SECRET: ${{ secrets.ESIGNER_TOTP_SECRET }}
        run: |
          Get-ChildItem ./SignOutput -Include *.exe, *.msi -Recurse | ForEach-Object { ./fenix/tools/sign-windows.ps1 $_.FullName }

"""


# rcodesign "unified api key" private_key alanini base64 DER bekler; secret PEM (.p8 metni)
# tutuyor (fenix-check-signing.yml ve notarytool icin). Burada DER'e cevrilir.
MAC_NOTARY_KEY = """      - name: FenixRemote notary anahtarini rcodesign bicimine cevir
        if: env.MACOS_P12_BASE64 != null
        shell: bash
        run: |
          python3 - <<'PY'
          import base64, json
          p = "${{ github.workspace }}/rustdesk.json"
          d = json.load(open(p))
          k = d["private_key"]
          if "BEGIN" in k:
              body = "".join(l.strip() for l in k.splitlines() if l.strip() and not l.startswith("-----"))
              d["private_key"] = base64.b64encode(base64.b64decode(body)).decode()
              json.dump(d, open(p, "w"))
          print("notary anahtari hazir")
          PY

"""


def mac_rename(j: str) -> str:
    """macOS paketi FenixRemote.app adıyla üretilir (AppInfo.xcconfig PRODUCT_NAME)."""
    j = must_sub(r"RustDesk\.app/Contents/MacOS/RustDesk ", "FenixRemote.app/Contents/MacOS/FenixRemote ", j)
    j = must_sub(r"RustDesk\.app", "FenixRemote.app", j)
    j = must_sub(r"create-dmg --icon", 'create-dmg --volname "FenixRemote" --icon', j)
    return j


# Upstream, yayin derlemelerinde (upload-artifact) onbellegi kapatir: baska bir is akisinin
# yazdigi onbellek yayinlanan dosyaya karismasin diye. Bu depoda is akislarini yalnizca biz
# calistiriyoruz ve onbellek sadece master'da kaydediliyor; bu yuzden onbellek "cache"
# girdisine baglanir. Testler (upload-artifact'a bagli diger kosullar) kapali kalir.
CACHE_STEP = re.compile(r"(?ms)^      - name: [^\n]*[Cc]ache[^\n]*\n.*?(?=^      - name: |\Z)")


def wire_cache(j: str) -> str:
    j = j.replace("use-cache: ${{ !inputs.upload-artifact }}", "use-cache: ${{ inputs.cache }}")
    j = j.replace("doNotCache: ${{ inputs.upload-artifact }}", "doNotCache: ${{ !inputs.cache }}")
    return CACHE_STEP.sub(lambda m: m.group(0).replace("!inputs.upload-artifact", "inputs.cache"), j)


def gate_platform(j: str, cond: str) -> str:
    return must_sub(r"(?m)^(    needs: \[[^\]]*\]\n)", r"\1    if: ${{ " + cond + " }}\n", j, count=1)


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
        j = wire_cache(jobs[name])
        j = j.replace("!inputs.upload-artifact", "false").replace("inputs.upload-artifact", "true")
        j = j.replace("inputs.publish-update-metadata", "false")
        if name == "build-RustDeskTempTopMostWindow":
            j = must_sub(r"\n\s*- \{[^}]*windows-11-arm[^}]*\}", "", j)
            j = gate_platform(j, "inputs.platform != 'mac'")
        if name == "build-for-windows-flutter":
            j = must_sub(r"\n\s*- \{[^}]*aarch64-pc-windows-msvc[^}]*\}", "", j)
            j = gate_platform(j, "inputs.platform != 'mac'")
            j = must_sub(r"(?m)^(      - name: Upload unsigned\n)", WIN_CUSTOM + WIN_SIGN_INNER + r"\1", j, count=1)
            j = must_sub(r"(?m)^(      - name: Sign rustdesk self-extracted file\n)", WIN_SIGN_OUTER + r"\1", j, count=1)
        if name == "build-for-macOS":
            j = must_sub(r"(?m)^(      - name: create unsigned dmg\n)", MAC_CUSTOM + r"\1", j, count=1)
            j = must_sub(r"(?m)^(      - name: Install rcodesign tool\n)", MAC_NOTARY_KEY + r"\1", j, count=1)
            j = mac_rename(j)
            j = gate_platform(j, "inputs.platform != 'windows'")
        out.append(j.rstrip() + "\n\n")

    DST.write_text(HEADER + env.rstrip() + "\n\njobs:\n" + "".join(out))
    print(f"{DST.relative_to(ROOT)} yazildi ({len(KEEP_JOBS)} is)")


if __name__ == "__main__":
    main()
