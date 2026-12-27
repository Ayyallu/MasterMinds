# MasterMinds for Android and iOS

One Flutter app on the existing API. Stories: `specs/masterminds_mobile_app_user_stories.md`. Built so far: US-66 (sign in), US-67 (staying signed in), US-68 (passwords), US-72 (language and theme), US-73 (home) and US-102 (data on the phone).

## Run it

Needs Flutter 3.50.4, plus Android Studio for Android, or a Mac with Xcode for iOS.

```bash
cd mobile
flutter pub get
flutter run --dart-define=API_BASE_URL=https://YOUR-WEBSITE/api
```

`API_BASE_URL` is the website's `/api` address, not the backend's own address. It must be `https://`. Only a development build may use `http://`, and only for this machine: `http://localhost:3000/api`, or `http://10.0.2.2:3000/api` from the Android emulator.

## Check it

```bash
flutter analyze && flutter test
```

`.github/workflows/mobile.yml` does the same and builds both apps.

## Rules

- Tokens are only in the Keychain or Keystore (`SecureTokenStore`). Never log requests, tokens or answers.
- Requests of a signed-in user go through `sessionApiProvider`, never straight to `ApiClient`: it refreshes the session once for all of them.
- The app never repeats a request by itself unless its story says so.
- Texts are the website's: use its key with `context.tr('...')` in widgets (`tr` elsewhere), then run `dart run tool/messages.dart`, which copies the texts of all languages from `frontend/messages` into `lib/core/messages.g.dart`. A test fails when that file is out of date. Texts that only the app has are in `lib/core/app_messages.dart` in four languages, and their keys start with `app.`.
- What the phone keeps about a person goes into `UserStore` (encrypted, one person at a time, deleted at sign-out). Settings hold only the last college, language and theme.
- No new permission, crash service or secret without changing `test/privacy_test.dart` and `tool/check_apk.sh` on purpose.
- Tests use `test/support.dart`: a fake API with synthetic data and the server's real messages.

## Before the first store release (US-103)

- The application ID is `com.masterminds.app`. It cannot be changed after publishing.
- The release build is still signed with the debug key, and the icon is Flutter's default. Do not hand out that build: anyone can sign an app with the debug key.
- Check on real phones that the app switcher shows no picture of the app.
