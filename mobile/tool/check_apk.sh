#!/usr/bin/env bash
# US-102: checks the finished Android app, plugins included.
set -euo pipefail
apk=$1
aapt=$(ls "$ANDROID_HOME"/build-tools/*/aapt2 | sort -V | tail -1)

# VIBRATE comes with flutter_local_notifications; the others are for exam
# reminders too (US-79).
# WAKE_LOCK, ACCESS_NETWORK_STATE and c2dm RECEIVE come with Firebase
# messaging (US-104).
# DYNAMIC_RECEIVER is the app's own, added by AndroidX; it asks for nothing.
extra=$("$aapt" dump permissions "$apk" | grep -oP "uses-permission: name='\K[^']+" |
  grep -vxE 'android\.permission\.(INTERNET|POST_NOTIFICATIONS|VIBRATE|RECEIVE_BOOT_COMPLETED|SCHEDULE_EXACT_ALARM|WAKE_LOCK|ACCESS_NETWORK_STATE)|com\.google\.android\.c2dm\.permission\.RECEIVE|com\.masterminds\.app\.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION' || true)
if [ -n "$extra" ]; then echo "Unexpected permissions: $extra"; exit 1; fi

manifest=$("$aapt" dump xmltree --file AndroidManifest.xml "$apk")
for flag in allowBackup usesCleartextTraffic; do
  grep -qE "$flag.*=false" <<<"$manifest" || { echo "$flag is not off"; exit 1; }
done
if grep -qE 'debuggable.*=true' <<<"$manifest"; then echo "The app is debuggable"; exit 1; fi

# Email links (US-69): only for the website of this build, never http.
grep -qF "${LINK_HOST:?the host of API_BASE_URL}" <<<"$manifest" || { echo "The app does not open the links of $LINK_HOST"; exit 1; }

dir=$(mktemp -d)
unzip -q "$apk" -d "$dir"
if grep -rlaE 'X-Proxy-Secret|X-Scheduler-Secret|JWT_SECRET|AI_KEYS_SECRET|nvapi-|sk-ant-|postgres(ql)?(\+asyncpg)?://|BEGIN [A-Z ]*PRIVATE KEY' "$dir"; then
  echo "The files above contain something that looks like a secret"; exit 1
fi
echo "Permissions, backup and secrets are as expected"
