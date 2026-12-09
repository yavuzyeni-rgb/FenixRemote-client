#!/usr/bin/env bash
# macOS imza/onay (notarization) GitHub secret'larini guvenli bicimde ayarlar.
# Kullanim:
#   fenix/tools/set-mac-secrets.sh <sertifika.p12> <AuthKey_XXXX.p8> <KEY_ID> <ISSUER_ID>
# .p12 sifresi ekrana yazilmadan sorulur. Hicbir gizli deger ekrana basilmaz.
# Dosya bulunamaz veya sifre yanlissa HICBIR secret degistirilmez.
set -euo pipefail

REPO="yavuzyeni-rgb/FenixRemote-client"
# Kabul edilen Developer ID Application sertifikalari (ekip L4RW7C39B6).
# Isim yerine SHA-1 kullaniliyor: Turkce karakter/bosluk is akisinda sorun cikarmaz.
#   9E47CD24... Tahir Gencoçlu  (2031-09-17'ye kadar)
#   578C09E4... Tahir GENCOGLU  (2027-11-24'e kadar)
ALLOWED="9E47CD24A17A5493A9F119F16034ACE3FEB94E44 578C09E4B98CDCF1244771566DFE1EB45CEA146A"

die() { echo "HATA: $*" >&2; exit 1; }

[ $# -eq 4 ] || die "kullanim: $0 <sertifika.p12> <AuthKey_XXXX.p8> <KEY_ID> <ISSUER_ID>"
P12="$1"; P8="$2"; KEY_ID="$3"; ISSUER="$4"

[ -s "$P12" ] || die ".p12 dosyasi yok veya bos: $P12"
[ -s "$P8" ]  || die ".p8 dosyasi yok veya bos: $P8"
grep -q "BEGIN PRIVATE KEY" "$P8" || die "$P8 bir App Store Connect .p8 anahtari gibi gorunmuyor"
[[ "$KEY_ID" =~ ^[A-Z0-9]{10}$ ]] || die "KEY_ID 10 karakter olmali (or. 2X9R4HXF34)"
[[ "$ISSUER" =~ ^[0-9a-f-]{36}$ ]] || die "ISSUER_ID bir UUID olmali (or. 57246542-96fe-1a63-e053-0824d011072a)"

read -r -s -p ".p12 sifresi: " PASS; echo
[ -n "$PASS" ] || die "sifre bos olamaz"
[[ "$PASS" =~ ^[A-Za-z0-9._-]+$ ]] || die "sifrede sadece harf, rakam, . _ - kullanin (is akisi sifreyi tirnaksiz kullaniyor). .p12'yi bu kurala uyan bir sifreyle yeniden disa aktarin."

# Sifre ve sertifika dogru mu? Icinde beklenen kimlik var mi?
CERT_SHA1=$(printf '%s' "$PASS" | openssl pkcs12 -in "$P12" -passin stdin -nokeys -clcerts 2>/dev/null \
  | openssl x509 -noout -fingerprint -sha1 2>/dev/null | sed 's/.*=//; s/://g') \
  || true
if [ -z "$CERT_SHA1" ]; then
  CERT_SHA1=$(printf '%s' "$PASS" | openssl pkcs12 -legacy -in "$P12" -passin stdin -nokeys -clcerts 2>/dev/null \
    | openssl x509 -noout -fingerprint -sha1 2>/dev/null | sed 's/.*=//; s/://g') || true
fi
[ -n "$CERT_SHA1" ] || die ".p12 acilamadi: sifre yanlis olabilir"
case " $ALLOWED " in *" $CERT_SHA1 "*) ;; *) die ".p12 icindeki sertifika FenixRemote icin tanimli Developer ID degil ($CERT_SHA1)." ;; esac
IDENTITY="$CERT_SHA1"
[ "$IDENTITY" = "578C09E4B98CDCF1244771566DFE1EB45CEA146A" ] && echo "Not: bu sertifika 24 Kasim 2027'de doluyor; o tarihten once yenilenmeli."
printf '%s' "$PASS" | openssl pkcs12 -in "$P12" -passin stdin -nocerts -nodes 2>/dev/null | grep -q "PRIVATE KEY" \
  || printf '%s' "$PASS" | openssl pkcs12 -legacy -in "$P12" -passin stdin -nocerts -nodes 2>/dev/null | grep -q "PRIVATE KEY" \
  || die ".p12 icinde ozel anahtar yok: Anahtar Zinciri'nde sertifikanin altindaki anahtarla birlikte disa aktarin"

NOTARY_B64=$(KEY_ID="$KEY_ID" ISSUER="$ISSUER" python3 -I -c '
import json, os, sys
print(json.dumps({"issuer_id": os.environ["ISSUER"], "key_id": os.environ["KEY_ID"],
                  "private_key": open(sys.argv[1]).read()}))' "$P8" | base64 | tr -d '\n')
P12_B64=$(base64 < "$P12" | tr -d '\n')
[ -n "$NOTARY_B64" ] && [ -n "$P12_B64" ] || die "kodlama basarisiz"

printf '%s' "$P12_B64"    | gh secret set MACOS_P12_BASE64        -R "$REPO"
printf '%s' "$PASS"       | gh secret set MACOS_P12_PASSWORD      -R "$REPO"
printf '%s' "$IDENTITY"   | gh secret set MACOS_CODESIGN_IDENTITY -R "$REPO"
printf '%s' "$NOTARY_B64" | gh secret set MACOS_NOTARIZE_JSON     -R "$REPO"
unset PASS P12_B64 NOTARY_B64
echo "Tamam: 4 macOS secret'i ayarlandi. Simdi kontrol is akisini calistirin:"
echo "  gh workflow run fenix-check-signing.yml -R $REPO"
