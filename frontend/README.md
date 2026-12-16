# Rent IO — Flutter app

Rental marketplace for residential and commercial property in Pakistan: search with filters and saved requirements (exact / partial matches), listings with photos and video, visits, boosts, in-app chat, and a monthly rent record shared by landlord and tenant.

## Run it

This folder holds `lib/`, `assets/`, `test/` and the security-relevant Android/iOS files. Generate the rest of the platform folders once, then copy these files back in:

```bash
flutter create --org pk.rentio --project-name rent_io --platforms android,ios .
# keep the files from this package when asked to overwrite:
#   android/app/src/main/AndroidManifest.xml
#   android/app/src/main/kotlin/pk/rentio/rent_io/MainActivity.kt
#   android/app/src/main/res/xml/network_security_config.xml
#   android/app/src/main/res/xml/data_extraction_rules.xml
# merge ios/Runner/Info.plist.additions.xml into ios/Runner/Info.plist
flutter pub get
flutter test
flutter run                       # mock backend, demo OTP is 123456
```

Android: set `minSdkVersion 23` in `android/app/build.gradle` (needed by secure storage).

### Against the Django API

```bash
flutter run --dart-define=USE_MOCK=false \
  --dart-define=API_BASE_URL=https://api.rentio.pk/api/v1 \
  --dart-define=CERT_PINS=<sha256 of server cert>,<sha256 of backup cert> \
  --dart-define=PAYMENT_HOSTS=checkout.rentio.pk
```

Get a pin with:
`openssl s_client -connect api.rentio.pk:443 </dev/null | openssl x509 -outform DER | openssl dgst -sha256`
Always ship a backup pin (the next certificate) so a renewal does not lock users out.

### Release build

```bash
flutter build appbundle --release --obfuscate --split-debug-info=build/symbols \
  --dart-define=USE_MOCK=false --dart-define=API_BASE_URL=... --dart-define=CERT_PINS=...
```
Keep `build/symbols` private (needed to read crash stack traces).

## Structure

```
lib/
  main.dart                 zone + error handling, release error screen
  app/                      theme (yellow / grey / white), router (auth guard), app
  core/
    config/env.dart         dart-define config, refuses non-HTTPS API
    network/                Dio client: pinning, token refresh, error mapping
    security/               validators, token store, file checks, screenshot block
    widgets/                buttons, inputs, selectors, cards, media, bottom nav
  domain/                   immutable models + post-property draft
  data/                     repository contracts, Django API and mock implementations
  features/                 auth, properties, listings (post / boost / mark rented),
                            visits, requirements, rent, chat, notifications, profile
```

State: Riverpod. Every screen handles loading, error with retry, empty and data states; lists support pull-to-refresh; actions show a spinner and disable their button until done; favourites, requirement switches and notification settings update instantly and roll back if the server refuses.

## Security (client side)

| Risk | What the app does |
|---|---|
| Token theft from storage or backups | Tokens only in Keystore/Keychain (`flutter_secure_storage`), `allowBackup=false`, backup/transfer exclusion rules; wiped on logout and when refresh fails |
| Network interception | HTTPS only (Dart check + Android `cleartextTrafficPermitted=false` + iOS ATS), user-installed CAs not trusted in release, certificate pinning, no redirects followed |
| Session handling | Short-lived access token, single queued refresh, one retry, then forced logout; server-side refresh blacklist on logout |
| OTP brute force | 6-digit only input, 5 attempts then 5-minute lock, resend cooldown, screenshots blocked on OTP screen (server must also rate-limit) |
| Double charges / duplicate listings | Buttons disabled while busy; `Idempotency-Key` header on payments, listings and rent payments |
| Payment data | Never entered in the app: server returns a hosted checkout URL, opened only if it is HTTPS on an allow-listed host; result confirmed by polling the server |
| Malicious uploads | Extension allow-list, real type checked from file bytes, size limits (photos 5 MB, video 50 MB, max 10 photos); images re-encoded by the picker |
| Injection via links / notifications | Every id put in a URL or route must match `^[A-Za-z0-9_-]{1,64}$`; unknown notification types open nothing |
| Spoofed text | Control and bidi-override characters stripped from all input; length limits on every field; chat shown as plain text only |
| Privacy | Landlord phone hidden until "Show number" (server can log and rate-limit); phone/email masked on screen; screenshots blocked on payment, rent and OTP screens (Android) |
| Information leaks | No logging in release builds, generic error messages, no red error screen in release, obfuscated release builds |

### Must be enforced by the Django API (the app cannot guarantee these)

- Authorisation on every endpoint: only the tenant can pay a month, only the landlord can confirm/reject it, only the owner can edit/boost/mark rented, only listing owners see visit requests.
- Rate limits: OTP send/verify, reveal-phone, chat messages, reports.
- Re-validate every field and file; re-encode images and strip EXIF; virus-scan videos; private storage with signed URLs for receipts.
- Payment confirmation only from gateway webhooks with signature checks; honour `Idempotency-Key`.
- Google Play billing for boosts / listing fees bought inside the Android app if Play policy requires it.

## API contract (summary)

Auth `POST /auth/signup/`, `/auth/otp/send/`, `/auth/otp/verify/` → `{access, refresh, user}`, `/auth/token/refresh/`, `/auth/logout/` ·
Me `GET|PATCH /me/`, `POST /me/contact/`, `/me/contact/verify/`, `/me/avatar/` ·
Properties `GET /properties/?category&type&q&city&area&size_min_sqft&rent_min&…&ordering&page`, `GET /properties/{id}/`, `POST /properties/{id}/reveal-phone/`, `POST|DELETE /properties/{id}/favourite/` ·
Listings `GET|POST /me/listings/` (multipart: `data` JSON + `photos[]` + `video`), `PATCH /me/listings/{id}/`, `GET /me/listings/quote/`, `POST /me/listings/{id}/availability/`, `GET /me/listings/{id}/tenant-candidates/`, `POST /me/listings/{id}/rent-out/` ·
Boost & payments `GET /boost-packages/`, `POST /payments/` → `{payment_id, checkout_url?}`, `GET /payments/{id}/` ·
Requirements `GET|POST /me/requirements/`, `PATCH|DELETE /me/requirements/{id}/` ·
Visits `POST /properties/{id}/visits/`, `GET /properties/{id}/visits/mine/`, `GET /me/listings/{id}/visits/`, `POST /visits/{id}/schedule|decline|cancel/` ·
Rent `GET /me/rentals/`, `GET /me/rentals/{id}/`, `POST /me/rentals/{id}/payments/`, `/confirm/`, `/reject/`, `/remind/` ·
Chat `GET /chats/`, `GET /chats/{id}/`, `GET|POST /chats/{id}/messages/`, `POST /properties/{id}/chat/` ·
Notifications `GET /me/notifications/`, `POST /me/notifications/{id}/read/` · Reports `POST /reports/`.
