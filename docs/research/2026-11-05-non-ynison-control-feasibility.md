# Non-Ynison control of Music Assistant from Yandex Music Android

Date: 2026-11-05.
Device: Pixel 8, Android 17; `ru.yandex.music` 2026.09.5 #167.1gpr.
Constraints: no Ynison, no root, no system CA, no impersonation of the official
application, only reversible account changes.

## Question

Can the official Yandex Music Android app control playback in Music Assistant
without Ynison, for example by making Music Assistant look like a Yandex
Station?

## Answer

No direct path was found. The only non-Ynison protocol through which the app
controls a player is Glagol (Yandex Station), and a fake Station is filtered out
unless it is already present in the account's Yandex cloud device list, presents
the certificate stored for that cloud record, and obtains a per-device token.
No device-registration endpoint was found in the app or in the existing Station
provider.

## Facts

### Glagol / Yandex Station

- The app discovers Stations via mDNS `_yandexio._tcp.` with names prefixed
  `YandexIOReceiver-` and via `GET https://quasar.yandex.net/muspult/device_list`.
- Discovery is account-filtered (`filterAccountDevices=true`): an mDNS result is
  accepted only when its device id matches a cloud record.
- The TLS certificate comes from `device.glagol.security.serverCertificate` in
  the cloud record, not from mDNS. `strictSSLDisabled=false`.
- Authentication uses
  `GET https://quasar.yandex.net/glagol/token?device_id=...&platform=...` with
  the user's music OAuth token; the result is sent as `conversationToken` in
  the JSON WebSocket messages.
- No endpoint for registering or pairing a new device was found. The existing
  `ma-provider-yandex-station` provider only reads
  `iot.quasar.yandex.ru/m/v3/user/devices`,
  `.../devices/<id>/configuration`, and
  `quasar.yandex.net/glagol/device_list`, then opens an outbound
  `wss://<host>:<port>` connection. It has no listening server and no
  registration call.
- The Station provider is a `PlayerProvider`: MA sends commands to a real
  Station. A fake Station would need the opposite direction (a server that the
  app connects to), plus cloud identity, certificate and JWT that the account
  does not have for a non-existent device.

### RelayService

`ru.yandex.music.relay.service.RelayService` is an exported Binder service
running a gRPC-over-Binder server. Each call checks the caller UID's package
signing certificate against two Yandex-controlled SHA-256 hashes. There is no
listening TCP port. A third-party app or LAN host cannot use it without root or
a Yandex-signed package.

### Chromecast

The app supports generic Chromecast hardware for music, but filters routes by
Yandex receiver application id `F3514B38`. Implementing this path requires both
a Cast receiver and the Yandex receiver application/custom messages, and the
Cast receiver itself is gated by Google-issued device authentication. This is
not a viable product path.

### DLNA / AirPlay / DIAL

The app's music cast modes are `GLAGOL`, `CHROME`, `YNISON`, and `NONE`. The
bundled ConnectSDK classes for DLNA, AirPlay, Roku, and Netcast are not
registered in the music cast path. DIAL and WebOS services are used only by the
bundled Kinopoisk EasyLogin TV flow. The app therefore does not discover a
generic DLNA renderer for music.

### Kinopoisk EasyLogin

- `ru.kinopoisk.sdk.easylogin.internal.H5` registers `WebOSTVService` with
  `SSDPDiscoveryProvider` and starts ConnectSDK discovery.
- `ru.kinopoisk.sdk.easylogin.internal.C1272w5` calls
  `DIALService.registerApp(...)` and drives an LG Cast device manager.
- This is a TV authorization and application-launch flow for Kinopoisk/LG TVs.
  It does not expose music transport commands to the Yandex Music player and is
  not reachable from the music cast picker.
- The `Yandex Music on Kinopoisk` entry in the device picker is a separate
  cloud device; no local MA-controllable protocol was observed for it.

### MA side

- MA has no Cast or DLNA receiver. `chromecast`, `dlna`, and `airplay` are
  sender providers.
- `dlna_receiver` (provider 1.3.0, upstream PR 3611) exposes MA players as
  UPnP/DLNA MediaRenderers via `AudioSource` with `allow_external_trigger=True`.
  The architecture is reusable for a future receiver, but the Yandex Music app
  does not speak DLNA for music.
- MA's JSON-RPC API and WebSocket API can already play a Yandex track by URI
  (`player_queues/play_media` with `yandex_music://track/<id>`) and control
  transport/volume. The missing piece is an app-facing protocol, not MA
  control.

## Rejected paths

| Path | Reason |
|---|---|
| RelayService over Binder | Binder-only, signer-certificate allowlist, no LAN port |
| Fake Station via mDNS/WSS | Cloud-filtered discovery, cloud certificate, per-device JWT, no registration endpoint |
| Station firmware/QEMU emulation | Full firmware/keys, account binding unconfirmed, out of scope |
| Chromecast receiver | Yandex receiver app plus Google Cast device authentication |
| DLNA/UPnP renderer | App does not use DLNA for music |
| AirPlay/DIAL | Not in the music cast path; DIAL only Kinopoisk TV login |
| Bluetooth AVRCP/A2DP | Phone-local audio sink, not MA control |
| MediaSession/MediaBrowserService | Caller-allowlisted phone-local control |
| Cloud HTTP/WS APIs | Catalog/streaming/device-list reads; EOV is inside Ynison; no external device registration |
| Yandex Smart Home/Alice | Voice control, not the app cast UI |

## Decision

Do not implement a fake Station in the Station provider or in the Ynison
provider under the current constraints. It cannot be discovered by the official
app without a cloud-registered device identity, certificate and JWT that no
observed API can create.

If an indirect scenario is acceptable, the only implementable path is to use a
**real** Yandex Station as the playback endpoint: MA streams to the Station via
the existing Glagol provider, the app controls the Station, and MA mirrors the
observed state. This controls the Station, not MA's native queue, and must be
validated for concurrent Glagol clients and bypass-stream limitations.

## Revisit conditions

1. A supported Yandex cloud endpoint for registering a third-party device is
   discovered or provided.
2. The app adds a generic DLNA/Cast target that accepts a Music Assistant
   renderer without Yandex-specific receiver material.
3. Ynison starts accepting this account again, which is outside this decision.

No provider code was changed by this investigation.
