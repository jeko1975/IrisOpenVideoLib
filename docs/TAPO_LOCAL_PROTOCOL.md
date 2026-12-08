# Tapo local protocol: TP-Link account password on ports 443 and 8800

Status: **draft driver, read-only, not yet verified on real hardware.** The driver
is `iris/tapo/local_api.py`; the field check is `tools/tapo_device_check.py`.

## Why

Tapo cameras offer two local access paths:

| Path | Credential | Ports | Iris support |
| --- | --- | --- | --- |
| RTSP + ONVIF Profile S | "Camera Account" created per camera in the Tapo app | 554, 2020 | Shared ONVIF driver and RTSP (LocalCamHub) |
| Tapo local API and media stream | User `admin` with the TP-Link account (cloud) password | 443, 8800 | This draft driver: login and device information |

On some units RTSP/ONVIF stay closed until a Camera Account exists, while 443
and 8800 answer. In a December 2026 owner LAN check a C246D, a C110 and a D235
doorbell exposed only 443 and 8800. The second path is the only local option for
them until the Camera Account is created.

## Sources

The description below is written in our own words from these projects. No code
was copied.

| Project | What it documents | License |
| --- | --- | --- |
| [pytapo](https://github.com/JurajNyiri/pytapo) | Control API: legacy and secure login, encrypted session, `getDeviceInfo` | MIT, Copyright (c) 2020 Juraj Nyíri |
| [go2rtc `pkg/tapo`](https://github.com/AlexxIT/go2rtc/tree/master/pkg/tapo) | Media stream on 8800: Digest login, key exchange, MPEG-TS | MIT, Copyright (c) 2022 Alexey Khit |
| [HomeAssistant-Tapo-Control](https://github.com/JurajNyiri/HomeAssistant-Tapo-Control), [ha-tapo](https://github.com/juju35/ha-tapo) | Prerequisites: Third-Party Compatibility, `admin` + cloud password, serialized requests | Community projects |

**Verified** below means checked only by the offline tests in
`tests/test_tapo_local.py`, which re-derive every value independently, plus the
RFC 2617 Digest example. **Reported** means taken from the sources and not yet
seen on a device.

## Prerequisites (reported)

- Tapo app → Me → **Third-Party Compatibility** enabled. Some firmware updates
  reportedly switch local access off again.
- User `admin` and the TP-Link account password, not the Camera Account.
- One request at a time: firmware drops the session on concurrent calls.

## Control API, HTTPS 443

All requests are `POST https://<camera>:443/...` with a JSON body. The camera
certificate is self-signed per device. The driver therefore does not validate
the chain. It pins the SHA-256 fingerprint when one is given, and otherwise
exposes the observed fingerprint so the caller can pin it (trust on first use).

### Secure login (encrypt_type 3, current firmware)

1. **Probe.** `login` with `encrypt_type "3"`, `username "admin"` and a client
   nonce `cnonce` (16 uppercase hex). The camera answers error `-40413` with
   `data.encrypt_type` containing `"3"`, and usually also `nonce` and
   `device_confirm`. If those two are missing, the same request is sent once more
   with a new `cnonce`.
2. **Camera proves the password first.**
   `device_confirm = SHA256(cnonce + H + nonce) + nonce + cnonce`, all uppercase
   hex. `H` is the uppercase SHA-256 of the password, or its uppercase MD5 on
   some firmware. The client tries both locally. If neither matches, the password
   is wrong: the driver stops **without sending any digest**.
3. **Digest login.** `login` with `cnonce`, `encrypt_type "3"`, `username "admin"`
   and `digest_passwd = SHA256(H + cnonce + nonce) + cnonce + nonce`. The reply
   carries `stok`, `start_seq` and `user_group` (must be `root`).
4. **Session keys.**
   - `hk = SHA256(cnonce + H + nonce)` (uppercase hex).
   - AES-128 key = first 16 bytes of the raw `SHA256("lsk" + cnonce + nonce + hk)`.
   - IV = first 16 bytes of the raw `SHA256("ivb" + cnonce + nonce + hk)`.
5. **Requests.** `POST /stok=<stok>/ds` with
   `{"method":"securePassthrough","params":{"request": base64(AES-CBC-PKCS7(json))}}`.
   - Header `Seq` carries the current sequence, starting at `start_seq` and
     incremented on every call.
   - Header `Tapo_tag = SHA256(SHA256(H + cnonce) + body + seq)`, where `body` is
     the exact JSON text sent.
   - The answer is in `result.response`, encrypted the same way. A padding error
     means the session is stale.

### Legacy login (older firmware)

If the probe does not offer `encrypt_type 3`, the driver sends one `login` with
`hashed: true`, `username "admin"` and `password = MD5(password)` (uppercase
hex). The reply carries `stok`. Requests go in clear JSON to `/stok=<stok>/ds`.

### Device information

`multipleRequest` with one `getDeviceInfo`, params `{"device_info":{"name":["basic_info"]}}`.
The driver returns only `device_type`, `device_model`, `device_alias`,
`sw_version`, `hw_version` and `mac`. The exact key set is reported, not yet
verified.

### Errors and lockout (reported)

| Code | Meaning | Driver behavior |
| --- | --- | --- |
| `-40413` on the probe | Secure login offered | Continue with the secure flow |
| `-40401`, `-40411` on login | Credentials refused | `TapoAuthError`, no retry |
| `-40404` or `data.sec_left` > 0 | Login suspended for `sec_left` seconds | `TapoLockedError(seconds)`, retryable later |
| `data.time`, `data.max_time` | Undocumented, possibly attempt counters. A C110 sent `time 9`, `max_time 10` and no `sec_left` in its first reply (December 2026). | Kept in `login_trace` for diagnosis, never read as a wait |
| `-40401` on `/ds` | Session expired | Session dropped, `RetryableRecordingError` |

Each login attempt, the probe included, reportedly counts towards the lockout.
LocalCamHub's own register (3 rejections in 30 minutes per address) must also
cover this path when it is integrated.

Newer transports seen in pytapo, **KLAP** and **TPAP** (SPAKE2+), are not
supported by this draft.

## Media stream, HTTP 8800 (helpers only, not implemented)

Reported from go2rtc:

1. **First request.** `POST http://<camera>:8800/stream` with
   `Content-Type: multipart/mixed; boundary=--client-stream-boundary--`. The
   camera answers 401 with a Digest challenge. `encrypt_type="3"` in the
   challenge selects the SHA-256 password hash; otherwise MD5 is used (uppercase hex).
2. **Digest.** An RFC 2617 MD5 Digest with `qop`, user `admin`, the password hash
   as password and method `POST`. `stream_digest_response()` matches the
   RFC 2617 example in the tests.
3. **Stream key.** The 200 answer carries a `Key-Exchange` header with a second
   nonce:
   - AES-128-CBC key = raw `MD5(nonce + ":" + hash)`;
   - IV = raw `MD5("admin:" + nonce)`;
   - the IV is reset for every part, with PKCS#7 padding.
4. **Starting the preview.** A JSON control part asks for it:
   `{"params":{"preview":{"audio":["default"],"channels":[0],"resolutions":["HD"]},"method":"get"},"seq":1,"type":"request"}`.
   `VGA` selects the substream, and the channel selects the lens on dual-lens models.
5. **Media.** `video/mp2t` parts are MPEG-TS with H.264 and Tapo PCMA audio;
   newer firmware uses PCMU at 16 kHz.

`stream_password_hash()`, `stream_digest_response()` and `stream_key_iv()` are
ready. Live video would need an MPEG-TS bridge to MediaMTX, which is not written yet.

## Risks

- **Cloud password on the server.** The TP-Link account password unlocks the
  cloud account too. Storing it in LocalCamHub would raise the impact of a server
  compromise well beyond the Camera Account. An integration should keep it in
  the protected INI, never return it, and prefer the Camera Account whenever
  RTSP/ONVIF is available.
- **Firmware changes.** TP-Link changed this protocol at least twice (legacy MD5 →
  secure → KLAP/TPAP). Any update can break the driver or switch Third-Party
  Compatibility off.
- **Lockout.** A wrong password can suspend logins for minutes. The driver never
  retries, and stops before the digest when `device_confirm` already proves the
  password wrong.
- **TLS.** The chain is not validated. Pin the fingerprint from the first
  successful check.

## Field check

```bash
python tools/tapo_device_check.py <camera-ip> --server-ip <this-pc-ip> --network <lan-cidr>
```

The password is typed at a hidden prompt. One login attempt, read-only.
`--input-only` checks locally what the prompt received (length, spaces,
symbols) without contacting any camera.

### Results, December 2026 (owner LAN)

| Unit | Ports | Secure login | Result |
| --- | --- | --- | --- |
| C110 | 443, 8800 | Offered: `-40413`, `encrypt_type ["3"]`, nonce and `device_confirm` present | `device_confirm` did not match the owner's TP-Link password (SHA-256 or MD5). `time` went from 9 to 8, `max_time` 10. |
| C246D | 443, 8800 | Same reply shape | Same result, `time` 9, `max_time` 10 |

What is ruled out:
- the hashing: our check matches pytapo's code, quoted verbatim;
- the terminal input: `--input-only` received the expected length and characters;
- Third-Party Compatibility: the cameras answer the secure handshake.

The cameras therefore hold a different password. The likely causes, both reported
by Home Assistant Tapo Control and not yet confirmed here:
- the camera is owned by, or was added under, another account;
- the stored password predates a password change. A reboot or a password reset
  re-syncs it.

`time`/`max_time` behave as an attempt counter. Each probe consumes one attempt.
