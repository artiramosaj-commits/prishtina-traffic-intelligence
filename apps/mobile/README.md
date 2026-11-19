# Trafiku GPS Collector — v0.6.0

A minimal Expo / React Native foreground GPS collector that sends real, user-consented trip samples to the existing Prishtina Traffic Intelligence API.

## Important scope limits

- This is a **foreground-only development collector**. Keep it open with the screen awake during a test trip.
- `Location.watchPositionAsync` pauses when the app is backgrounded. Background collection is not included in v0.6.0.
- Do not operate the phone while driving. Start the trip before moving and stop it only when safely parked.
- A trip sends real GPS coordinates, speed, heading, accuracy and timestamps to the configured development server. Accepted samples are permanently stored in the local PostGIS database.
- Use only your own phone, with your informed consent. Do not test with passengers' or other people's devices without their explicit consent.
- Pending batches are held in memory only. If the app is closed before they upload, they may be lost.
- The app receives a **scoped mobile ingest key**, not the full administrative API key. The key is kept in SecureStore, but this remains a local-development security design, not production authentication.

## Requirements

- Node.js 22.13 or newer (Expo SDK 58 baseline).
- npm.
- Expo Go on the physical iPhone for the foreground-only test.
- The PC and phone on the same trusted private Wi-Fi.
- The v0.6.0 backend's optional `api-lan` service running on the PC.

Expo SDK 58 currently targets React Native 0.88 and React 19.3. Expo's current documentation lists SDK 58 as the latest stable SDK and includes the required `expo-location`, `expo-secure-store`, and `expo-crypto` packages. See:

- https://expo.dev/sdk
- https://docs.expo.dev/versions/v58.0.0/sdk/location/
- https://docs.expo.dev/versions/v58.0.0/sdk/securestore/
- https://docs.expo.dev/versions/v58.0.0/sdk/crypto/

## 1. Start the mobile API listener on the PC

From the repository root (`prishtina-routing-poc`), open PowerShell and run:

```powershell
Set-ExecutionPolicy -Scope Process Bypass -Force
.\scripts\start-mobile-api.ps1
```

This script:

1. Creates a random `MOBILE_INGEST_KEY` in `.env` if one is not already configured.
2. Starts an optional API container using the `mobile-lan` Compose profile.
3. Exposes that API on the configured LAN port (default `8091`).
4. Checks the local health endpoint.
5. Prints the PC's private IPv4 address candidates and the scoped ingest key.

The regular API remains bound to `127.0.0.1:8080`. PostGIS remains bound to loopback. The `api-lan` profile is intentionally opt-in.

If Windows Firewall blocks access, create a Private-profile-only rule from an elevated PowerShell window (replace the port if changed):

```powershell
New-NetFirewallRule -DisplayName 'Prishtina Traffic Mobile API' -Direction Inbound -Protocol TCP -LocalPort 8091 -Action Allow -Profile Private
```

Only do this on a trusted private network. Do not use guest/public Wi-Fi, router port forwarding, or expose the service to the internet. Disable the rule and stop the LAN API when finished:

```powershell
docker compose --profile mobile-lan stop api-lan
```

## 2. Start the Expo app

Open a **second** PowerShell window:

```powershell
cd apps/mobile
node -v
npm install
npx expo install --check
npx expo start --lan
```

The Node version should be 22.13 or newer. Scan the QR code with Expo Go on the iPhone. Allow camera access to Expo Go if requested.

If Expo reports package-version mismatches, run:

```powershell
npx expo install --fix
```

Then restart `npx expo start --lan`.

## 3. Configure the iPhone app

In the app's **Server connection** section:

- API address: enter the PC's private LAN address printed by `start-mobile-api.ps1`, for example `http://192.168.1.25:8091`.
- Mobile ingest key: paste the `MOBILE_INGEST_KEY` printed by the script.
- Tap **Save settings & test connection**.

The app stores the URL and scoped key in `expo-secure-store`. The contributor token is a random opaque token stored separately in SecureStore. A new random trip token is generated for each trip. No IMEI, Apple ID, device serial number or advertising identifier is sent.

If the health check fails:

1. Verify the phone and PC use the same non-guest Wi-Fi network.
2. On the PC, run `scripts/check-mobile-api.ps1`.
3. Confirm the URL uses the correct private IPv4 address and port `8091`.
4. Check the Private Windows Firewall rule.
5. Check iOS Settings → Privacy & Security → Local Network and ensure Expo Go has local-network permission, if shown.
6. If iOS blocks a plain-HTTP local connection due to transport-security policy, do not weaken production security. The next option is a signed development build with explicit local-network/ATS configuration or a temporary HTTPS development endpoint.

## 4. Record a short test trip

1. Configure and test the server.
2. Read the privacy notice in the app.
3. Tick the explicit consent checkbox.
4. Park safely before tapping **Start GPS trip**.
5. Keep the application open and screen awake while the phone moves. Do not interact with the phone while driving.
6. Observe the captured, uploaded and pending counters.
7. Stop only when safely parked.
8. Wait for pending batches to upload. If needed, use **Retry upload** while the app remains open.

The app uploads batches of up to eight observations. It sends the API:

- `X-Ingest-Key`: scoped to `POST /v1/observations/batch` only.
- `X-Contributor-Token`: random installation token, transformed by the server into a rotating daily pseudonym.
- `trip_token`: newly generated random token for that trip.

The server still validates timestamps, GPS accuracy, heading, road matching and duplicate sample IDs. The app skips points when it cannot establish a usable course/heading, because the current backend requires a direction to select a directed segment. A short recent heading is reused briefly while stopped at a signal; this is only a first-pass heuristic.

## 5. Verify stored observations on the PC

From the repository root:

```powershell
.\scripts\check-traffic-data.ps1
```

The diagnostics endpoint returns counts and recent traffic snapshots, not individual coordinates. To aggregate observations from the preceding five-minute window:

```powershell
.\scripts\aggregate-traffic.ps1
```

Only run aggregation after deliberately collecting real samples. One contributor alone produces a low-confidence snapshot and is not sufficient evidence of city-wide traffic.

## Why this build is foreground-only

Expo documents that `watchPositionAsync` receives updates only while the application is in the foreground. Background location requires `startLocationUpdatesAsync`, a top-level TaskManager task, native permissions and a development build; background location is not supported in Expo Go. We intentionally defer it until the foreground pipeline is verified on a physical iPhone.

Background-location documentation:
https://docs.expo.dev/versions/v58.0.0/sdk/location/

For iOS physical-device development builds, Expo's current setup requires Apple signing credentials and a registered device for ad-hoc installation. This can involve an Apple Developer Program membership. We do not require that for the initial Expo Go foreground test.

https://docs.expo.dev/tutorial/eas/ios-development-build-for-devices/

## Troubleshooting

- **`Network request failed`:** most commonly wrong PC IP, firewall, guest Wi-Fi/client isolation, local-network permission, or iOS transport-security blocking plain HTTP.
- **Server connected, but all samples unmatched:** confirm GPS accuracy is under 50 m, course/heading is present, and the road graph covers the location. The matcher is still first-pass nearest-directed-edge matching, not sequence-based map matching.
- **Samples captured but pending increases:** the server could be unreachable or reject the batch. Keep the app open and use Retry Upload after resolving the connection.
- **Captured > uploaded:** normal if the last batch has fewer than eight samples; the app flushes every 15 seconds and when stopped.
- **No samples when stationary at the start:** the API requires a direction. The app waits until GPS supplies a course or movement allows a bearing to be calculated.


## v0.6.2 Expo SDK 58 setup notes

This release targets Expo SDK 58 because the installed Expo Go on the test iPhone reports SDK 58. The mobile package keeps the SDK 58-compatible Expo modules and React Native versions.

From this directory on Windows PowerShell:

```powershell
npm install
npx expo install --check
npx expo-doctor@latest
npx expo start --lan --port 8085 --clear
```

Use a private network where the iPhone can reach the PC (the PC-created Windows Mobile Hotspot worked for device-to-device connectivity). Expo's Metro server uses port 8085. The mobile GPS API is separate and uses port 8091; configure its reachable PC address in the app. A tunnel to Metro does not automatically tunnel the GPS API.
