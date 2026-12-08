# IrisOpenVideoLib

<img src="assets/brand/iris-logo.png" alt="IrisOpenVideoLib logo" width="420">

[![Iris CI status on main](https://github.com/jeko1975/IrisOpenVideoLib/actions/workflows/tests.yml/badge.svg?branch=main&event=push)](https://github.com/jeko1975/IrisOpenVideoLib/actions/workflows/tests.yml)

[Project icon](assets/brand/iris-icon.png)

*One eye on every camera.* The iris is the part of the eye that turns what
comes through the lens into a clear view. IrisOpenVideoLib does the same for IP cameras:
one open Python library to discover, watch, control and maintain cameras of
different brands on your own network, with no cloud account in between.

> **Status: pre-release (0.1).** The code was extracted from
> [LocalCamHub](https://github.com/jeko1975/LocalCamHub), where it runs today. Interfaces may
> still change before 1.0; messages are partly in Italian.

[Features](#what-it-does) · [Verification by model](#verified-cameras) · [Offline examples](#try-it-with-synthetic-data)

## Help test more cameras

If you have an IP camera you can test on your own network, we welcome reports
from different brands, models, and firmware versions. You can also help with
drivers, tests, or documentation.

Pull requests from forks are welcome. Before a pull request can be merged into
`main`, the automated tests must pass and the repository owner (`@jeko1975`)
must approve it.

- [Submit a camera test](https://github.com/jeko1975/IrisOpenVideoLib/issues/new?template=camera-test.yml)
- [Propose a collaboration](https://github.com/jeko1975/IrisOpenVideoLib/issues/new?template=collaboration.yml)
- [Read the contribution guide](CONTRIBUTING.md)

## What it does

Iris discovers cameras and exposes protocol operations for applications running
on the local network. The ONVIF driver can be used across brands. Native
Hikvision/EZVIZ functions depend on the command, model, firmware and lens.

| Feature | What the published library provides |
| --- | --- |
| LAN discovery | ONVIF WS-Discovery and Hikvision/EZVIZ SADP on IPv4, plus optional bounded TCP checks. Returns device and connection hints, including lens counts when reported and conventional stream paths for recognized families. [Discovery](iris/discovery.py) |
| ONVIF profiles and snapshots | Discover device, media and PTZ services. Group profiles by video source to select a lens. The JPEG helper accepts Digest-authenticated snapshots on the same IPv4 host over HTTP port 80, checks the response size and validates the image. [ONVIF device](iris/onvif/device.py) · [JPEG snapshots](iris/onvif/snapshot.py) |
| Pan, tilt and zoom | ONVIF movement with a timed stop and preset or home operations when supported by the selected profile. Separate native helpers cover selected position, motion and preset commands with bench evidence. [ONVIF controls](iris/onvif/device.py) · [Native PTZ](iris/hikvision/ptz_api.py) |
| Native sessions and ISAPI | Python implementation of measured Hikvision/EZVIZ login and session exchanges, device ability probes and selected ISAPI operations through the native tunnel, commonly on TCP port 8000. An optional TLS transport has separate bench coverage. [Native sessions](iris/hikvision/native.py) · [Device abilities](iris/hikvision/ability.py) · [ISAPI tunnel](iris/hikvision/stdxml.py) · [TLS](iris/hikvision/session_tls.py) |
| Native preview and media | Main and substream preview helpers with channel selection and selected callbacks. Media components parse stream headers and RTP, handle H.264/H.265 payloads and process MPEG program streams. Native preview and native JPEG capture have bench evidence. [Preview](iris/hikvision/preview.py) · [RTP](iris/hikvision/rtp.py) · [Program streams](iris/hikvision/stream_remux.py) |
| Per-lens settings | Read supported image and night-vision controls, on-screen display (OSD), motion detection, encoding, speaker volume and microSD schedules. The grouped interface supports targeted updates, revision checks and readback. [Settings groups](iris/hikvision/settings_groups.py) |
| microSD search, playback and download | Search recording intervals and open measured playback or download paths by time or filename. Helpers handle completion and media validation for supported download workflows. [Playback sessions](iris/hikvision/playback_session.py) · [Download by time](iris/hikvision/sd_by_time.py) · [Download by name](iris/hikvision/sd_by_name.py) |
| Alarms and events | Native alarm subscription and listener candidates, configuration and decoding of selected notification payloads. The published evidence covers specific messages and callbacks on the bench. [Alarms](iris/hikvision/alarm.py) · [Alarm configuration](iris/hikvision/alarm_config.py) |
| Audio and talk | G.711 and G.726 codecs, AAC-LC helpers using FFmpeg, and G.722.1 framing with an optional external codec. Selected native two-way audio sessions and audio file transfer have bench coverage. [G.711](iris/hikvision/audio.py) · [G.726](iris/hikvision/g726.py) · [AAC](iris/hikvision/aac_stream.py) · [G.722.1](iris/hikvision/g7221_external.py) · [Talk](iris/hikvision/voicetalk.py) · [Audio files](iris/hikvision/audio_files.py) |
| Diagnostics and maintenance | Selected device, disk, channel, network and time reads, with helpers for logs, Wi-Fi and guarded maintenance commands such as reboot. The matrix below identifies the hardware evidence. [Diagnostics](iris/hikvision/diagnostics.py) · [Logs](iris/hikvision/fn_logs.py) · [Network](iris/hikvision/network.py) · [Wi-Fi](iris/hikvision/wifi.py) · [Maintenance](iris/hikvision/maintenance.py) |

[LocalCamHub](https://github.com/jeko1975/LocalCamHub) combines Iris with a
camera dashboard, guided enrollment, managed RTSP streaming and recording,
and automated plate recognition.

## Verified cameras

Physical results apply to the tested units, firmware and lenses. The
November 2026 enrollment check found all 11 EZVIZ units available to the
owner across the C6N, H8c and C90 families using ONVIF and SADP. Native
device and disk information, basic capabilities and microSD search/download
were also checked on these families. [Enrollment check][enrollment] · [Native integration audit][server-audit]

| Brand and tested model | Discovery, media and PTZ | Native settings tested on the device |
| --- | --- | --- |
| **EZVIZ C6N**, `CS-C6N-R200-1Q5WFL` (5.3.9), lens 1 | LAN discovery, guided substream check and closed microSD clips verified at C6N family level. The public PTZ and JPEG audit anonymizes its single-lens samples. | Brightness, speaker volume and OSD weekday. This firmware cleared the motion-to-recording link during the OSD write, so this combination is guarded. [Write audit][write-audit] |
| **EZVIZ C6N**, `CS-C6N-R200-8H8WFL` (5.3.8), lens 1 | The same C6N family-level discovery and media evidence applies. | Substream bitrate, pre-record duration and motion sensitivity. [Motion write audit][motion-audit] |
| **EZVIZ H8c**, `CS-H8c-R200-8H8WKFL` (5.3.8), lens 1 | LAN discovery and microSD verified. The native search matched all nine SDK entries. Three of four compared downloads matched byte for byte. The fourth ran longer, and the request window was adjusted after the test. Named JPEG and PTZ results are pending. | Native reads and sample writes for brightness, OSD weekday, motion sensitivity, substream bitrate, speaker volume and pre-record duration. |
| **EZVIZ C90**, `CS-C90-R100-8H44WKFL` (5.3.8), lens 1 | Guided substream check, ONVIF JPEG and closed microSD search/download verified. The PTZ capability check identified a fixed lens. | Reads and sample writes for brightness, OSD weekday, substream bitrate and speaker volume. The recording configuration read was unavailable with both the native path and the SDK. |
| **EZVIZ C90**, same model and firmware, lens 2 | Guided substream check, ONVIF JPEG with a distinct URI and closed microSD search/download verified. The PTZ capability query succeeded. Physical movement and preset recall for this lens are pending. | Brightness and substream bitrate read and written. OSD and speaker volume reads compared with the SDK. The recording configuration read was unavailable, and the motion settings group was unavailable on both C90 lenses. |

For all three families, selected network, clock, audio configuration and
diagnostic reads were compared against the SDK on hardware. Compared C6N and
C90 microSD downloads matched the SDK byte for byte. Settings writes above
cover specific fields, with the full read and write results in the audits.
[Settings read audit][read-audit] · [Native integration audit][server-audit] · [C90 lens 2 brightness write][lens2-audit]

The separate physical PTZ audit observed ONVIF movement and verified
creating, listing and removing a temporary preset on one anonymized device.
Preset recall got an acknowledgement. Movement to that preset remains
unverified. [JPEG and PTZ audit][ptz-audit] · [C90 lens capabilities][c90-ptz]

| Other brands or devices | Evidence to date |
| --- | --- |
| **Hikvision-branded devices** | The native driver has comparisons against the Hikvision SDK for measured commands. Physical results for named Hikvision-branded models are pending. [SDK coverage][sdk-coverage] |
| **TP-Link Tapo** | December 2026 field check on 9 units (C310, C200, C100, C110, C246D, D235): discovery, ONVIF authentication, device information, profiles and stream URIs verified. Reversible PTZ round trip verified on a C246D. All units refuse ONVIF JPEG snapshots, and a full C200 preset list is now refused before saving. Local API with the TP-Link password: draft. [Tapo integration][tapo] · [Local protocol](docs/TAPO_LOCAL_PROTOCOL.md) |
| **Other ONVIF brands and models** | Shared service discovery, profile selection, PTZ and snapshot paths have synthetic evidence. Physical compatibility can be recorded by model, firmware and operation. [Submit a camera test](https://github.com/jeko1975/IrisOpenVideoLib/issues/new?template=camera-test.yml) |

**How to read the evidence.** `verified_physical` means the listed result
was observed on hardware. `sdk_compared` means a specific exchange, payload
or result was compared with the vendor SDK. `implemented_loopback` means it
was exercised with a simulated device. The native preview, proprietary PTZ,
two-way talk, alarm callbacks and maintenance writes have bench coverage
for selected operations. [Detailed SDK coverage][sdk-coverage]

## Principles

- **Local connections.** Iris talks directly to cameras on the LAN without a
  cloud account. The Python drivers run independently of the vendor SDK,
  which serves as a reference for selected tests.
- **Measured protocol support.** Native helpers validate the reply shapes
  they handle. Guarded operations can report an uncertain result when a
  command may already have reached the camera.
- **Caller authorization.** Integrations control who can operate each
  camera. Specific native helpers require explicit opt-in for sensitive
  operations such as movement, writes, destructive actions or audio output.

## Adding a brand

1. Check discovery, profiles and the ONVIF operations the device advertises.
2. Extend a brand driver for additional protocol operations.
3. Implement against a fake device first, with tests that never touch a
   real camera.
4. Record the model, firmware, lens, operation and outcome for each hardware test.
5. Keep vendor names, structures and SDKs inside the brand driver.

## Try it with synthetic data

After installing Iris as shown in [Development](#development), run each
example independently. They use fictional camera replies or generated samples
and run entirely offline.

### Parse a discovery reply

Feed a simulated WS-Discovery response to Iris. It checks that the reply
matches the probe and that the advertised service belongs to the sender before
returning a camera suggestion.

```python
from iris.discovery import ADDRESS, DISCOVERY, SOAP, parse_reply

probe_id = "urn:uuid:00000000-0000-4000-8000-000000000001"
reply = f"""<s:Envelope xmlns:s="{SOAP}" xmlns:a="{ADDRESS}" xmlns:d="{DISCOVERY}"
    xmlns:dn="http://www.onvif.org/ver10/network/wsdl">
  <s:Header><a:RelatesTo>{probe_id}</a:RelatesTo></s:Header>
  <s:Body><d:ProbeMatches><d:ProbeMatch>
    <d:Types>dn:NetworkVideoTransmitter</d:Types>
    <d:XAddrs>http://192.0.2.40:8080/onvif/device_service</d:XAddrs>
    <d:Scopes>onvif://www.onvif.org/hardware/DemoCam</d:Scopes>
  </d:ProbeMatch></d:ProbeMatches></s:Body>
</s:Envelope>""".encode("utf-8")

network = {"lan_network": "192.0.2.0/24", "ip": "192.0.2.1"}
camera, = parse_reply(reply, "192.0.2.40", network, {probe_id})
print(f"{camera['model']} at {camera['host']} (ONVIF port {camera['onvif_port']})")
```

```text
DemoCam at 192.0.2.40 (ONVIF port 8080)
```

### Group ONVIF profiles by lens

Supply synthetic media replies to the ONVIF driver. The main and substream
profiles share the same source token, so Iris selects one profile for that lens.

```python
from xml.etree import ElementTree as ET
from iris.onvif.device import Onvif


def profile(token, sensor):
    return f"""<Profiles token="{token}">
      <VideoSourceConfiguration><SourceToken>{sensor}</SourceToken></VideoSourceConfiguration>
      <PTZConfiguration token="ptz-{sensor}" />
    </Profiles>"""


class DemoOnvif(Onvif):
    def call(self, service, method, content="", auth=True):
        replies = {
            "GetSystemDateAndTime": "<Response />",
            "GetCapabilities": """<Capabilities>
              <Media><XAddr>http://192.0.2.40/onvif/media</XAddr></Media>
              <PTZ><XAddr>http://192.0.2.40/onvif/ptz</XAddr></PTZ>
            </Capabilities>""",
            "GetProfiles": "<Response>" + "".join([
                profile("front-main", "front"), profile("front-sub", "front"),
                profile("rear-main", "rear"),
            ]) + "</Response>",
        }
        return ET.fromstring(replies[method])


device = DemoOnvif({"host": "192.0.2.40"}).discover()
for lens in (1, 2):
    print(f"Lens {lens} uses profile {device.profile(lens)['token']}")
```

```text
Lens 1 uses profile front-main
Lens 2 uses profile rear-main
```

### Decode a native diagnostics reply

Build a fictional Hikvision-compatible device-information reply in memory.
Iris extracts the model, firmware version, and channel count from the expected
layout and rejects a truncated reply.

```python
from struct import pack_into
from iris.core.errors import RecordingError
from iris.hikvision.diagnostics import device_info

reply = bytearray(180)
pack_into("!I", reply, 0, len(reply))
pack_into("!I", reply, 92, 0x01020003)  # Fictional firmware 1.2.3
reply[131] = 2  # IP channel count
model = b"DemoCam Native"
reply[140:140 + len(model)] = model

info = device_info(bytes(reply))
print(f"{info['model']} | firmware {info['firmware_version']} | {info['ip_channel_count']} IP channels")

try:
    device_info(bytes(reply[:-1]))
except RecordingError:
    print("Truncated diagnostics reply rejected")
```

```text
DemoCam Native | firmware 1.2.3 | 2 IP channels
Truncated diagnostics reply rejected
```

### Encode and decode camera audio

Use the G.711 codec with four generated PCM samples. G.711 quantizes the
samples, so decoded values can differ slightly from the input.

```python
from struct import pack, unpack
from iris.hikvision.audio import decode_pcm16, encode_pcm16

pcm = pack("<4h", 0, 1000, -1000, 0)
encoded = encode_pcm16(pcm, law="mulaw")
print(f"{len(pcm)} PCM bytes become {len(encoded)} G.711 bytes")
print(unpack("<4h", decode_pcm16(encoded, law="mulaw")))
```

```text
8 PCM bytes become 4 G.711 bytes
(0, 988, -988, 0)
```

## Requirements

Iris requires Python 3.12 or later and installs `cryptography` with the core.
Install the `snapshot` extra (`python -m pip install -e ".[snapshot]"` from
this checkout) for Pillow-backed ONVIF JPEG validation. Selected media and
AAC helpers use FFmpeg. The Windows workflows for validated microSD export
also use FFprobe and pywin32 with callbacks supplied by the caller.

## Development

```
python -m pip install -e ".[test]"
python -m unittest discover -s tests
```

The test suite uses fake devices and recorded replies and runs without a camera.

## License

Apache License 2.0: see [LICENSE](LICENSE) and [NOTICE](NOTICE). Some helpers are
adapted from pyEzvizApi (Apache-2.0); attribution in
[third_party/pyezvizapi/NOTICE](third_party/pyezvizapi/NOTICE).

IrisOpenVideoLib is an independent project and is not affiliated with or endorsed by
any camera manufacturer. Brand names are used only to state compatibility.

[enrollment]: https://github.com/jeko1975/LocalCamHub/blob/main/docs/CAMERA_ENROLLMENT.it.md#verifica
[server-audit]: https://github.com/jeko1975/LocalCamHub/blob/main/docs/SERVER_SDK_SURFACE.md
[read-audit]: https://github.com/jeko1975/LocalCamHub/blob/main/docs/native-physical-read-audit-2026-11-27.json
[write-audit]: https://github.com/jeko1975/LocalCamHub/blob/main/docs/native-physical-check-2026-11-27b.json
[motion-audit]: https://github.com/jeko1975/LocalCamHub/blob/main/docs/native-physical-check-2026-11-30-motion.json
[lens2-audit]: https://github.com/jeko1975/LocalCamHub/blob/main/docs/native-physical-check-2026-11-30-image-lens2.json
[ptz-audit]: https://github.com/jeko1975/LocalCamHub/blob/main/docs/ptz-snapshot-audit.json
[c90-ptz]: https://github.com/jeko1975/LocalCamHub/blob/main/docs/pyezvizapi-physical-audit-2026-11-27.json
[sdk-coverage]: https://github.com/jeko1975/LocalCamHub/blob/main/docs/SDK_COVERAGE.md
[tapo]: https://github.com/jeko1975/LocalCamHub/blob/main/docs/TAPO_SUPPORT.md
