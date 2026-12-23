#!/bin/sh
# Yerel derlemeler için sabit, kendinden imzalı kod imzası kimliğinin SHA-1'ini yazar; ilk kullanımda oluşturur.
#
# Neden: ad-hoc imza her derlemede değişir. macOS, Ekran Kaydı / Erişilebilirlik / Mikrofon izinlerini imzaya
# bağladığı için her derlemede izinler sessizce düşer. Sabit sertifikayla kimlik "paket adı + sertifika" olur ve
# izinler derlemeler arasında korunur. (Yöntem: vendor/freefall/app/scripts/local-identity.sh)
#
# Kimlik kendi anahtar zincirinde durur, oturum açma zincirine dokunmaz ve bu Mac'ten çıkmaz. Kaldırmak için:
#   security delete-keychain ~/Library/Keychains/alterego-imza.keychain-db && rm runtime/private/imza.pass
set -eu
umask 077

AD="AlterEgo Yerel İmza"
KOK="$(cd "$(dirname "$0")/../.." && pwd)"
KC="$HOME/Library/Keychains/alterego-imza.keychain-db"
PAROLA="$KOK/runtime/private/imza.pass"

kimlik() { security find-certificate -a -Z "$KC" 2>/dev/null | awk '/SHA-1/{print $3; exit}'; }

if [ -f "$KC" ] && [ -f "$PAROLA" ]; then
  security unlock-keychain -p "$(cat "$PAROLA")" "$KC"
  id="$(kimlik)"
  if [ -n "$id" ]; then echo "$id"; exit 0; fi
fi
[ ! -f "$KC" ] || { echo "hata: $KC var ama parolası ya da kimliği eksik; silip yeniden deneyin" >&2; exit 1; }

IS="$(mktemp -d)"
trap 'rm -rf "$IS"' EXIT
cat > "$IS/cs.cnf" <<CNF
[req]
distinguished_name=dn
x509_extensions=ext
prompt=no
string_mask=utf8only
utf8=yes
[dn]
CN=$AD
[ext]
basicConstraints=critical,CA:false
keyUsage=critical,digitalSignature
extendedKeyUsage=critical,codeSigning
CNF
/usr/bin/openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -config "$IS/cs.cnf" \
  -keyout "$IS/key.pem" -out "$IS/cert.pem" 2>/dev/null
P12_DOSYA="$IS/p12.pass"
(umask 077 && /usr/bin/openssl rand -hex 16 > "$P12_DOSYA")
chmod 600 "$P12_DOSYA"
P12="$(cat "$P12_DOSYA")"
/usr/bin/openssl pkcs12 -export -inkey "$IS/key.pem" -in "$IS/cert.pem" -name "AlterEgo" -out "$IS/id.p12" -passout "file:$P12_DOSYA"
rm -f "$P12_DOSYA"

mkdir -p "$(dirname "$PAROLA")"
/usr/bin/openssl rand -hex 24 > "$PAROLA"
KCP="$(cat "$PAROLA")"
security create-keychain -p "$KCP" "$KC"
security set-keychain-settings "$KC"
security unlock-keychain -p "$KCP" "$KC"
security import "$IS/id.p12" -k "$KC" -P "$P12" -T /usr/bin/codesign >/dev/null
security set-key-partition-list -S apple-tool:,apple: -s -k "$KCP" "$KC" >/dev/null
echo "==> yerel imza kimliği oluşturuldu: $KC" >&2
kimlik
