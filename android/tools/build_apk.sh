#!/usr/bin/env bash
# 构建 MusicSorter 安卓 APK（无 Gradle，直接调用 Android SDK build-tools）
# 需要环境变量：
#   ANDROID_SDK_ROOT（或 ANDROID_HOME）  Android SDK 路径，默认 $HOME/android-sdk
#   JAVA_HOME                            JDK 17，默认 $HOME/jdk17
#   MUSICSORTER_KEYSTORE                 签名 keystore 路径
#   MUSICSORTER_KS_PASS                  keystore 与 key 密码
# 可选环境变量：
#   ANDROID_BUILD_TOOLS                  build-tools 版本目录，默认 35.0.0
#   MUSICSORTER_KS_ALIAS                 key 别名，默认 musicsorter
#   MUSICSORTER_APK_NAME                 输出文件名，默认 MusicSorter-Android-v<版本>.apk
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SDK="${ANDROID_SDK_ROOT:-${ANDROID_HOME:-$HOME/android-sdk}}"
BT="$SDK/build-tools/${ANDROID_BUILD_TOOLS:-35.0.0}"
AJ="$SDK/platforms/android-35/android.jar"
JAVA_HOME="${JAVA_HOME:-$HOME/jdk17}"
export JAVA_HOME
export PATH="$JAVA_HOME/bin:$PATH"

: "${MUSICSORTER_KEYSTORE:?请设置 MUSICSORTER_KEYSTORE 指向签名 keystore 文件}"
: "${MUSICSORTER_KS_PASS:?请设置 MUSICSORTER_KS_PASS（keystore 与 key 密码）}"
KS_ALIAS="${MUSICSORTER_KS_ALIAS:-musicsorter}"

MANIFEST="$ROOT/app/src/main/AndroidManifest.xml"
VERSION_CODE="$(grep -o 'android:versionCode="[0-9]*"' "$MANIFEST" | grep -o '[0-9]*')"
VERSION_NAME="$(grep -o 'android:versionName="[^"]*"' "$MANIFEST" | sed 's/.*="//; s/"//')"
OUT_NAME="${MUSICSORTER_APK_NAME:-MusicSorter-Android-v${VERSION_NAME}.apk}"
BUILD="$ROOT/build"

rm -rf "$BUILD/gen" "$BUILD/classes" "$BUILD/dex" "$BUILD/res.zip" "$BUILD/unsigned.apk" "$BUILD/unaligned.apk" "$BUILD/aligned.apk" "$BUILD/$OUT_NAME"
mkdir -p "$BUILD/gen" "$BUILD/classes" "$BUILD/dex"

echo "[1/7] aapt2 compile"
"$BT/aapt2" compile --dir "$ROOT/app/src/main/res" -o "$BUILD/res.zip"

echo "[2/7] aapt2 link"
"$BT/aapt2" link \
  -I "$AJ" \
  --manifest "$MANIFEST" \
  -A "$ROOT/app/src/main/assets" \
  --min-sdk-version 26 \
  --target-sdk-version 35 \
  --version-code "$VERSION_CODE" \
  --version-name "$VERSION_NAME" \
  --java "$BUILD/gen" \
  -o "$BUILD/unsigned.apk" \
  "$BUILD/res.zip"

echo "[3/7] javac"
find "$BUILD/gen" "$ROOT/app/src/main/java" -name '*.java' > "$BUILD/sources.txt"
javac --release 8 -classpath "$AJ:$ROOT/app/libs/zxing-core-3.5.3.jar" -d "$BUILD/classes" @"$BUILD/sources.txt" 2>&1 | grep -v 'bootstrap class path' || true
if [ ! -f "$BUILD/classes/com/xmlrxxx/musicsorter/MainActivity.class" ]; then echo "javac failed"; exit 1; fi

echo "[4/7] d8"
find "$BUILD/classes" -name '*.class' > "$BUILD/classes.txt"
"$BT/d8" --release --lib "$AJ" --min-api 26 --output "$BUILD/dex" @"$BUILD/classes.txt" "$ROOT/app/libs/zxing-core-3.5.3.jar"

echo "[5/7] package dex + zipalign"
cp "$BUILD/unsigned.apk" "$BUILD/unaligned.apk"
(cd "$BUILD/dex" && zip -q -u "$BUILD/unaligned.apk" classes.dex)
"$BT/zipalign" -f -p 4 "$BUILD/unaligned.apk" "$BUILD/aligned.apk"

echo "[6/7] apksigner sign"
"$BT/apksigner" sign \
  --ks "$MUSICSORTER_KEYSTORE" \
  --ks-key-alias "$KS_ALIAS" \
  --ks-pass "pass:$MUSICSORTER_KS_PASS" \
  --key-pass "pass:$MUSICSORTER_KS_PASS" \
  --v1-signing-enabled true \
  --v2-signing-enabled true \
  --v3-signing-enabled true \
  --out "$BUILD/$OUT_NAME" \
  "$BUILD/aligned.apk"

echo "[7/7] verify"
"$BT/apksigner" verify --verbose --print-certs "$BUILD/$OUT_NAME" | head -20
"$BT/aapt2" dump badging "$BUILD/$OUT_NAME" | head -12
ls -lh "$BUILD/$OUT_NAME"
sha256sum "$BUILD/$OUT_NAME"