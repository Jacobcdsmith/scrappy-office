#!/bin/bash
set -e
cd "$(dirname "$0")"
TC=${ANDROID_TOOLCHAIN:-$HOME/workspace/tools/android-toolchain}
# JDK 17: honour a preset JAVA_HOME, else take the first jdk-17*/ in the
# toolchain (README layout) instead of one exact point release.
if [ -z "${JAVA_HOME:-}" ] || [ ! -x "$JAVA_HOME/bin/javac" ]; then
  JAVA_HOME=""
  for d in "$TC"/jdk-17*/; do
    if [ -x "${d}bin/javac" ]; then JAVA_HOME=${d%/}; break; fi
  done
fi
if [ -z "$JAVA_HOME" ] || [ ! -x "$JAVA_HOME/bin/javac" ]; then
  echo "JDK 17 not found: set JAVA_HOME, or install one at $TC/jdk-17*/" >&2
  exit 1
fi
export JAVA_HOME
export PATH="$JAVA_HOME/bin:$PATH"
BT=$TC/sdk/build-tools/34.0.0
AJAR=$TC/sdk/platforms/android-28/android.jar
rm -rf build && mkdir -p build/classes build/dex
"$BT/aapt2" compile --dir res -o build/res.zip
"$BT/aapt2" link -o build/unsigned.apk -I "$AJAR" --manifest AndroidManifest.xml build/res.zip
"$JAVA_HOME/bin/javac" -encoding UTF-8 -source 8 -target 8 -classpath "$AJAR" -d build/classes $(find src -name '*.java') || exit 1
"$BT/d8" --lib "$AJAR" --min-api 28 --output build/dex $(find build/classes -name '*.class')
cd build/dex && zip -q ../unsigned.apk classes.dex && cd ../..
"$BT/zipalign" -f 4 build/unsigned.apk build/aligned.apk
[ -f debug.keystore ] || "$JAVA_HOME/bin/keytool" -genkeypair -keystore debug.keystore -storepass android -keypass android -alias debug -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=Scrappy Office,O=Chandlars Enterprises,C=US" >/dev/null 2>&1
"$BT/apksigner" sign --ks debug.keystore --ks-pass pass:android --key-pass pass:android --out scrappy-office.apk build/aligned.apk
"$BT/apksigner" verify scrappy-office.apk && echo BUILD_OK && ls -la scrappy-office.apk
