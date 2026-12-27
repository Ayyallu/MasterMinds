# MasterMinds for Android and iOS

One Flutter app on the existing API. Stories: `specs/masterminds_mobile_app_user_stories.md`. Built so far: US-66 (sign in), US-67 (staying signed in) and US-68 (passwords).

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
- Texts are in `lib/core/strings.dart`, with the website's keys and texts; a test compares them. App-only keys start with `app.`.
- Tests use `test/support.dart`: a fake API with synthetic data and the server's real messages.

## Before the first store release (US-103)

- The application ID is `com.masterminds.app`. It cannot be changed after publishing.
- The release build is still signed with the debug key, and the icon is Flutter's default.
