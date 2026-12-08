# Copyright (C) 2026 IrisOpenVideoLib contributors; SPDX-License-Identifier: Apache-2.0
"""Field check of the shared ONVIF driver on real cameras, one camera at a time.

Read-only by default: clock, services, device information, profiles and lenses, stream
URIs, PTZ capabilities, presets and a JPEG snapshot. With --ptz it also moves the camera,
reversibly: it saves a temporary preset at the current position, sends short pan pulses
with a stop, returns to the temporary preset and removes it.

Cameras are read from an INI in the LocalCamHub format ([camera:<id>] host, onvif_port,
username, password, provider). Passwords are never printed or written to the report.

    python tools/onvif_field_check.py --ini ip_cameras.ini --report report.json [--ptz] [--ids a b]
"""
import argparse
import configparser
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from iris.core.errors import RecordingError, RetryableRecordingError  # noqa: E402
from iris.onvif import snapshot  # noqa: E402
from iris.onvif.device import Onvif  # noqa: E402
from xml.sax.saxutils import escape  # noqa: E402

TEMP_PRESET = 'iris-field-check'


def load_rows(path, ids=None):
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(path, encoding='utf-8-sig')
    rows = {}
    for section in parser.sections():
        if not section.startswith('camera:'):
            continue
        key = section[7:]
        if ids and key not in ids:
            continue
        row = dict(parser[section])
        if row.get('host') and row.get('username') and row.get('password'):
            rows[key] = row
    return rows


def step(report, name, action):
    """Run one check; record ok/value or the error class and message (never secrets)."""
    started = time.monotonic()
    try:
        value = action()
        report[name] = {'ok': True, 'value': value}
    except (RecordingError, RetryableRecordingError, OSError, ValueError, KeyError) as error:
        report[name] = {'ok': False, 'error': type(error).__name__, 'message': str(error)[:200]}
        value = None
    report[name]['ms'] = round((time.monotonic() - started) * 1000)
    return value


def device_information(device):
    tree = device.call('device', 'GetDeviceInformation')
    return {key: tree.findtext('.//{*}' + key) for key in ('Manufacturer', 'Model', 'FirmwareVersion', 'HardwareId')}


def media_profiles(device):
    tree = device.call('media', 'GetProfiles'); result = []
    for profile in tree.findall('.//{*}Profiles'):
        result.append({'token': profile.get('token'),
                       'source': profile.findtext('{*}VideoSourceConfiguration/{*}SourceToken'),
                       'encoding': profile.findtext('{*}VideoEncoderConfiguration/{*}Encoding'),
                       'width': profile.findtext('{*}VideoEncoderConfiguration/{*}Resolution/{*}Width'),
                       'height': profile.findtext('{*}VideoEncoderConfiguration/{*}Resolution/{*}Height'),
                       'ptz': profile.find('{*}PTZConfiguration') is not None})
    return result


def stream_uri(device, token):
    content = ('<t:StreamSetup><tt:Stream>RTP-Unicast</tt:Stream><tt:Transport><tt:Protocol>RTSP</tt:Protocol></tt:Transport></t:StreamSetup>'
               '<t:ProfileToken>' + escape(token) + '</t:ProfileToken>')
    uri = device.call('media', 'GetStreamUri', content).findtext('.//{*}Uri') or ''
    return uri.split('@')[-1]  # Never keep credentials a camera might embed.


def ptz_round_trip(device, lens, report):
    """Temporary preset, short pulses, return, remove: the camera ends where it started."""
    before = {p['id'] for p in device.capabilities(lens)['presets']}
    device.cached.pop(str(lens), None)
    step(report, 'ptz_set_temp_preset', lambda: device.preset(lens, 'set', name=TEMP_PRESET))
    device.cached.pop(str(lens), None)
    created = [p for p in device.capabilities(lens)['presets'] if p['id'] not in before]
    report['ptz_temp_preset_listed'] = {'ok': bool(created), 'value': [p['label'] for p in created]}
    if len(created) != 1:
        # Without exactly one new preset we could not return to the starting view: do not move.
        report['ptz_motion_skipped'] = {'ok': False, 'message': 'Preset temporaneo non creato (elenco pieno?): nessun movimento eseguito.'}
        return
    step(report, 'ptz_pulse_left', lambda: device.move(lens, 'left', 0.5, 0.4) and None)
    step(report, 'ptz_pulse_right', lambda: device.move(lens, 'right', 0.5, 0.4) and None)
    step(report, 'ptz_pulse_up', lambda: device.move(lens, 'up', 0.5, 0.3) and None)
    step(report, 'ptz_pulse_down', lambda: device.move(lens, 'down', 0.5, 0.3) and None)
    if created:
        step(report, 'ptz_goto_temp_preset', lambda: device.preset(lens, 'goto', created[0]['id']))
        time.sleep(3)
        step(report, 'ptz_remove_temp_preset', lambda: device.preset(lens, 'remove', created[0]['id']))
        device.cached.pop(str(lens), None)
        after = {p['id'] for p in device.capabilities(lens)['presets']}
        report['ptz_presets_restored'] = {'ok': after == before, 'value': len(after)}


def check(key, row, ptz):
    report = {'camera': key, 'label': row.get('label', key), 'model': row.get('model', '')}
    device = Onvif(row)
    step(report, 'clock', lambda: device.call('device', 'GetSystemDateAndTime', auth=False) is not None)
    if step(report, 'discover', lambda: device.discover() and {'services': sorted(device.paths), 'ptz_lenses': [p['lens'] for p in device.profiles]}) is None:
        return report
    report['clock_skew_s'] = round(device.skew, 1)
    step(report, 'device_information', lambda: device_information(device))
    profiles = step(report, 'media_profiles', lambda: media_profiles(device)) or []
    report['stream_uris'] = {}
    for profile in profiles[:6]:
        step(report['stream_uris'], profile['token'], lambda token=profile['token']: stream_uri(device, token))
    sources = []
    for profile in profiles:
        if profile['source'] not in sources:
            sources.append(profile['source'])
    report['lenses'] = len(sources)
    for lens in range(1, len(sources) + 1):
        step(report, f'snapshot_lens{lens}', lambda lens=lens: len(snapshot.capture(row, lens, _device=device)))
    for lens in sorted({p['lens'] for p in device.profiles}):
        cap = step(report, f'ptz_capabilities_lens{lens}', lambda lens=lens: device.capabilities(lens))
        if ptz and cap and cap.get('pan_tilt'):
            lens_report = report.setdefault(f'ptz_motion_lens{lens}', {})
            ptz_round_trip(device, lens, lens_report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description='ONVIF field check (read-only unless --ptz).')
    parser.add_argument('--ini', required=True, type=Path)
    parser.add_argument('--report', required=True, type=Path)
    parser.add_argument('--ids', nargs='*')
    parser.add_argument('--ptz', action='store_true', help='Also move PTZ cameras, reversibly')
    args = parser.parse_args(argv)
    rows = load_rows(args.ini, args.ids)
    results = []
    for key, row in rows.items():
        print(f'{row.get("label", key)} ...', flush=True)
        results.append(check(key, row, args.ptz))
        row['password'] = ''
    args.report.write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding='utf-8')
    print('Rapporto:', args.report)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
