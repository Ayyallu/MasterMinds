# Releasing the mobile app (US-103)

The app is in `mobile/`. This page lists what a store release needs. Everything marked "owner" needs an account, a key or a phone that is not in this repository.

## What is supported

- Android 7.0 (API 24) or newer, iOS 15 or newer. Both come from Flutter 3.50.4 and `mobile/ios/Runner.xcodeproj`.
- Phones from 360 dp wide, text up to twice its normal size.

## 1. Accounts and names (owner)

- Google Play developer account and Apple Developer Program membership.
- Application ID: `com.masterminds.app` on both systems. It cannot be changed after publishing.
- The app icon is still Flutter's default and has to be replaced.

## 2. Signing for Android (owner)

Create the upload key on your own computer and keep a copy in a safe place.

```bash
keytool -genkey -v -keystore ~/masterminds-upload.jks -keyalg RSA -keysize 2048 -validity 10000 -alias upload
```

Then create `mobile/android/key.properties`. Git ignores it. Never commit it, send it in a chat or put it in an issue.

```
storeFile=/full/path/to/masterminds-upload.jks
storePassword=...
keyAlias=upload
keyPassword=...
```

With this file the release build uses your key. Without it the build uses the debug key, which anyone has: such a build is only for trying out, and Google Play refuses it.

iOS is signed in Xcode with your Apple team (Runner, Signing & Capabilities).

## 3. Build

Raise `version` in `mobile/pubspec.yaml` and `appVersion` in `mobile/lib/core/api_client.dart` together; a test compares them. The number after `+` must go up with every upload.

```bash
flutter build appbundle --release --dart-define=API_BASE_URL=https://YOUR-WEBSITE/api
```

```bash
flutter build ipa --release --dart-define=API_BASE_URL=https://YOUR-WEBSITE/api
```

### Links in emails open the app (US-69, owner)

Without this step the links keep opening the website.

1. Android: copy the SHA-256 fingerprint of the app signing key from Play Console (Test and release, App integrity). For builds that you install yourself, add the one of the upload key from `keytool -list -v -keystore ~/masterminds-upload.jks -alias upload`. Fingerprints are public.
2. iPhone: turn on "Associated Domains" for the app in the Apple developer account, copy `mobile/ios/Flutter/Links.example.xcconfig` to `Links.xcconfig` and set the website's host. Android takes the host from `API_BASE_URL`.
3. Website (Cloudflare, variables of the worker): `ANDROID_APP_FINGERPRINTS` (several with commas) and `IOS_APP_ID` (Apple team id, a dot, `com.masterminds.app`).
4. Check that `/.well-known/assetlinks.json` and `/.well-known/apple-app-site-association` of the website answer with JSON, then install the app again: phones read the files at installation.

## 4. Check on real phones (owner)

Use a synthetic college, one Android phone (if possible with 3 GB of memory) and one iPhone.

1. Sign in, start an exam with 100 questions, move through them: each opens at once and scrolls smoothly.
2. Answer a question, turn on flight mode, answer two more. The note says that they are saved on this device.
3. Close the app completely, open it again, still in flight mode: the exam continues with all answers and the right time.
4. Turn flight mode off: the note changes to "Saved" and the college sees all answers.
5. Lock the phone for 10 seconds: the integrity timeline of the attempt shows it once, with the app as the device.
6. Let the time run out once with and once without a connection.
7. The app switcher shows no picture of the exam.
8. Turn on TalkBack or VoiceOver and answer one question of each type.
9. Turn on reminders with an exam that starts in 20 minutes, and restart the phone: the reminder comes 5 minutes later, shows the title and start time on the locked phone, and opens the app when tapped. On Android 14 or newer, try it with and without "Alarms & reminders" allowed.
10. Tap the link of a password email: the app opens "Set your password" with the code filled in. In the app, "Open the website" on an exam opens the browser, not the app again.

## 5. What the stores ask

Answers for Google's "Data safety" and Apple's "App Privacy", as the app is today. Check them again when a story adds data.

| Question | Answer |
|---|---|
| Data collected | Name, email (if there is one), roll number, exam answers and results. Questions to the chatbot, where the college uses it. During an exam: IP address, app version and system, and when the student left the app |
| Linked to the person | Yes |
| Used for | Running the app only. No advertising, no analytics, no tracking |
| Shared with others | Only the chatbot: the question, the latest ones of the same chat and pages of the college's material go from our server to the AI company named in the app, after the student agreed. No name, roll number or email. The app itself has no third-party services |
| Encrypted on the way | Yes, HTTPS only |
| Permissions | Internet. For exam reminders only: notifications (asked when the student turns reminders on), vibration, start after a restart, and exact alarms (Google Play may ask why: an exam reminder is useless after the start) |
| Account deletion | In the app: Profile (staff: Settings) -> Delete my account. On the web, also without the app: `https://<website>/delete-account`. The college decides about each request; what it keeps is listed on both pages |
| Access for reviewers | A synthetic test college with a student account, an open exam and a faculty account. Enter the sign-in details in the store's form, never here |

The privacy policy needs a public web page (owner).

## 6. Oldest version that may still be used

Set these on the backend when an old version must stop:

- `MOBILE_MIN_VERSION`, for example `1.2.0`. Empty means that every version may be used.
- `MOBILE_ANDROID_URL` and `MOBILE_IOS_URL`: the app's pages in the stores (`https://`).

Older versions then ask for an update and start no new exam. An attempt in progress can always be finished. The app reads this from `GET /public/app`; without an answer nobody is stopped. Publish the new version first, and wait until both stores offer it.
