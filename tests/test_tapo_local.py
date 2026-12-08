# Copyright (C) 2026 IrisOpenVideoLib contributors
# SPDX-License-Identifier: Apache-2.0
"""Tapo local API driver: a synthetic camera, no network. The fake re-derives every
value with its own code so the tests do not just echo the driver's helpers."""
import base64
import hashlib
import json
import threading
import time
import unittest
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from iris.core.errors import RetryableRecordingError
from iris.tapo import local_api as tapo

CONFIG = {'ip': '192.0.2.1', 'lan_network': '192.0.2.0/24'}
PASSWORD = 'fixture-cloud-password'
NONCE = 'A1B2C3D4E5F60718'


def up_sha(text): return hashlib.sha256(text.encode()).hexdigest().upper()
def up_md5(text): return hashlib.md5(text.encode()).hexdigest().upper()


def aes(key, iv, data, decrypt=False):
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv))
    if decrypt:
        dec = cipher.decryptor(); raw = dec.update(data) + dec.finalize()
        unpad = padding.PKCS7(128).unpadder(); return unpad.update(raw) + unpad.finalize()
    pad = padding.PKCS7(128).padder(); enc = cipher.encryptor()
    return enc.update(pad.update(data) + pad.finalize()) + enc.finalize()


class FakeTapo:
    """mode: 'sha' / 'md5' secure login, 'legacy' old firmware."""
    def __init__(self, password=PASSWORD, mode='sha', sec_left=0, challenge_in_probe=True, info=None):
        self.password = password; self.mode = mode; self.sec_left = sec_left; self.challenge_in_probe = challenge_in_probe
        self.calls = []; self.active = 0; self.overlap = False; self.expire_next = False
        self.info = info or {'device_type': 'SMART.IPCAMERA', 'device_model': 'C310', 'sw_version': '1.3.0', 'hw_version': '2.0',
                             'mac': '00-00-5E-00-53-01', 'dev_id': 'fixture-device-id', 'private_note': 'must not leak'}
        self.hashed = up_sha(password) if mode == 'sha' else up_md5(password)
        self.seq = 100; self.probes = 0

    def post(self, path, body, headers):
        self.active += 1
        if self.active > 1: self.overlap = True
        time.sleep(0.002)
        try:
            self.calls.append((path, body.decode(), dict(headers)))
            return 200, json.dumps(self.answer(path, json.loads(body), body.decode(), headers)).encode()
        finally:
            self.active -= 1

    def answer(self, path, request, raw, headers):
        if path == '/':
            params = request['params']
            if self.sec_left:
                return {'error_code': -40404, 'result': {'data': {'code': -40404, 'sec_left': self.sec_left}}}
            if self.mode == 'legacy':
                if params.get('encrypt_type'):
                    return {'error_code': -40210}
                if params.get('hashed') and params.get('password') == up_md5(self.password) and params.get('username') == 'admin':
                    return {'error_code': 0, 'result': {'stok': 'LEGACYSTOK'}}
                return {'error_code': -40401}
            if 'digest_passwd' in params:
                expected = up_sha(self.hashed + params['cnonce'] + NONCE) + params['cnonce'] + NONCE
                if params['digest_passwd'] != expected or params['username'] != 'admin':
                    return {'error_code': -40411, 'result': {'data': {'code': -40411}}}
                self.cnonce = params['cnonce']
                return {'error_code': 0, 'result': {'stok': 'SECURESTOK', 'user_group': 'root', 'start_seq': self.seq}}
            self.probes += 1
            data = {'code': -40401, 'encrypt_type': ['3']}
            if self.challenge_in_probe or self.probes > 1:
                data.update(nonce=NONCE, device_confirm=up_sha(params['cnonce'] + self.hashed + NONCE) + NONCE + params['cnonce'])
            return {'error_code': -40413, 'result': {'data': data}}
        if self.expire_next:
            self.expire_next = False; return {'error_code': -40401}
        if self.mode == 'legacy':
            assert path == '/stok=LEGACYSTOK/ds'
            return self.reply(request)
        assert path == '/stok=SECURESTOK/ds' and request['method'] == 'securePassthrough'
        assert headers['Seq'] == str(self.seq), (headers['Seq'], self.seq)
        tag = up_sha(up_sha(self.hashed + self.cnonce) + raw + str(self.seq))
        assert headers['Tapo_tag'] == tag
        self.seq += 1
        hk = up_sha(self.cnonce + self.hashed + NONCE)
        key = hashlib.sha256(('lsk' + self.cnonce + NONCE + hk).encode()).digest()[:16]
        iv = hashlib.sha256(('ivb' + self.cnonce + NONCE + hk).encode()).digest()[:16]
        inner = json.loads(aes(key, iv, base64.b64decode(request['params']['request']), decrypt=True))
        return {'error_code': 0, 'result': {'response': base64.b64encode(aes(key, iv, json.dumps(self.reply(inner)).encode())).decode()}}

    def reply(self, inner):
        assert inner['method'] == 'multipleRequest'
        assert inner['params']['requests'][0] == {'method': 'getDeviceInfo', 'params': {'device_info': {'name': ['basic_info']}}}
        return {'error_code': 0, 'result': {'responses': [{'method': 'getDeviceInfo', 'error_code': 0, 'result': {'device_info': {'basic_info': self.info}}}]}}


def client(camera, password=PASSWORD, host='192.0.2.10'):
    return tapo.TapoLocalClient(host, password, config=CONFIG, transport=camera)


class Login(unittest.TestCase):
    def assert_no_plain_password(self, camera, password=PASSWORD):
        self.assertFalse(any(password in body for _, body, _ in camera.calls))

    def test_secure_sha256_login_and_device_info(self):
        camera = FakeTapo(mode='sha'); c = client(camera)
        info = c.device_info()
        self.assertEqual(info, {'device_type': 'SMART.IPCAMERA', 'device_model': 'C310', 'sw_version': '1.3.0', 'hw_version': '2.0', 'mac': '00-00-5E-00-53-01'})
        self.assertEqual(len(camera.calls), 3)  # probe with challenge, digest login, one encrypted call
        c.device_info(); self.assertEqual(camera.seq, 102)  # Seq advances per call, no new login
        self.assert_no_plain_password(camera)
        self.assertNotIn(PASSWORD, repr(c))

    def test_secure_md5_firmware_variant(self):
        camera = FakeTapo(mode='md5')
        self.assertEqual(client(camera).device_info()['device_model'], 'C310')

    def test_challenge_requested_once_when_probe_only_announces_secure_login(self):
        camera = FakeTapo(challenge_in_probe=False)
        client(camera).device_info()
        self.assertEqual(camera.probes, 2); self.assertEqual(len(camera.calls), 4)

    def test_wrong_password_stops_before_sending_any_digest(self):
        camera = FakeTapo(password='the-real-one'); c = client(camera, password='fixture-wrong')
        with self.assertRaises(tapo.TapoAuthError) as raised:
            c.device_info()
        self.assertEqual(len(camera.calls), 1)
        self.assertFalse(any('digest_passwd' in body for _, body, _ in camera.calls))
        self.assertNotIn('fixture-wrong', str(raised.exception))
        with self.assertRaises(tapo.TapoAuthError):
            c.device_info()  # A second explicit call is the caller's choice: still one request each.
        self.assertEqual(len(camera.calls), 2)

    def test_attempt_counters_in_the_probe_are_not_a_lockout(self):
        # Field reply of a Tapo C110 (December 2026): time/max_time without sec_left.
        camera = FakeTapo(); original = camera.answer
        def with_counters(path, request, raw, headers):
            reply = original(path, request, raw, headers)
            if path == '/' and reply.get('error_code') == -40413:
                reply['result']['data'].update(time=9, max_time=10)
            return reply
        camera.answer = with_counters; c = client(camera)
        self.assertEqual(c.device_info()['device_model'], 'C310')
        self.assertEqual((c.login_trace[0]['time'], c.login_trace[0]['max_time']), (9, 10))
        self.assertNotIn('sec_left', c.login_trace[0])
        trace = repr(c.login_trace)
        self.assertNotIn(PASSWORD, trace); self.assertNotIn(NONCE, trace); self.assertNotIn('SECURESTOK', trace)

    def test_lockout_is_reported_with_seconds(self):
        camera = FakeTapo(sec_left=1800)
        with self.assertRaises(tapo.TapoLockedError) as raised:
            client(camera).device_info()
        self.assertEqual(raised.exception.seconds, 1800); self.assertEqual(len(camera.calls), 1)
        self.assertIsInstance(raised.exception, RetryableRecordingError)

    def test_legacy_firmware_hashed_login(self):
        camera = FakeTapo(mode='legacy')
        self.assertEqual(client(camera).device_info()['sw_version'], '1.3.0')
        self.assert_no_plain_password(camera)

    def test_legacy_wrong_password_is_not_retried(self):
        camera = FakeTapo(mode='legacy', password='the-real-one')
        with self.assertRaises(tapo.TapoAuthError):
            client(camera, password='fixture-wrong').device_info()
        self.assertEqual(len(camera.calls), 2)  # probe + one hashed login, nothing else

    def test_expired_session_is_retryable_and_relogs_next_time(self):
        camera = FakeTapo(); c = client(camera); c.device_info()
        camera.expire_next = True
        with self.assertRaises(RetryableRecordingError):
            c.device_info()
        before = len(camera.calls); c.device_info()
        self.assertEqual(len(camera.calls) - before, 3)  # fresh login, then the call

    def test_calls_are_serialized(self):
        camera = FakeTapo(); c = client(camera)
        threads = [threading.Thread(target=c.device_info) for _ in range(4)]
        for t in threads: t.start()
        for t in threads: t.join()
        self.assertFalse(camera.overlap)

    def test_close_forgets_the_password(self):
        camera = FakeTapo(); c = client(camera); c.close()
        with self.assertRaises(tapo.TapoAuthError):
            c.login()
        self.assertEqual(camera.calls, [])


class Destination(unittest.TestCase):
    def test_only_lan_hosts_and_never_the_server(self):
        for host in ('198.51.100.7', '192.0.2.1', '192.0.2.255', '127.0.0.1', 'camera.example', ''):
            with self.subTest(host=host), self.assertRaises(tapo.TapoError):
                tapo.TapoLocalClient(host, PASSWORD, config=CONFIG, transport=FakeTapo())
        with self.assertRaises(tapo.TapoError):
            tapo.TapoLocalClient('192.0.2.10', PASSWORD, config={}, transport=FakeTapo())
        with self.assertRaises(tapo.TapoAuthError):
            tapo.TapoLocalClient('192.0.2.10', '', config=CONFIG, transport=FakeTapo())


class Helpers(unittest.TestCase):
    def test_device_confirm_detects_tampering(self):
        good = up_sha('C' + up_sha(PASSWORD) + 'N') + 'N' + 'C'
        self.assertEqual(tapo.confirmed_hash(PASSWORD, 'C', 'N', good), up_sha(PASSWORD))
        self.assertIsNone(tapo.confirmed_hash(PASSWORD, 'C', 'N', good[:-1] + 'X'))

    def test_bad_ciphertext_is_a_protocol_error(self):
        key, iv = tapo.session_keys('H', 'C', 'N')
        self.assertEqual(tapo.decrypt(key, iv, tapo.encrypt(key, iv, b'{}')), b'{}')
        for data in (b'', b'x' * 15, b'x' * 16):
            with self.assertRaises(tapo.TapoError):
                tapo.decrypt(key, iv, data)

    def test_stream_digest_matches_rfc2617_example(self):
        # RFC 2617 section 3.5 example; the 8800 stream uses the same construction with POST.
        self.assertEqual(tapo.stream_digest_response('Mufasa', 'Circle Of Life', 'testrealm@host.com', 'dcd98b7102dd2f0e8b11d0f600bfb0c093',
                                                     '/dir/index.html', '0a4f113b', 'auth', method='GET'), '6629fae49393a05397450978507c4ef1')

    def test_stream_hash_and_keys(self):
        self.assertEqual(tapo.stream_password_hash('pw', True), up_sha('pw'))
        self.assertEqual(tapo.stream_password_hash('pw', False), up_md5('pw'))
        key, iv = tapo.stream_key_iv('admin', 'HASH', 'NONCE')
        self.assertEqual(key, hashlib.md5(b'NONCE:HASH').digest()); self.assertEqual(iv, hashlib.md5(b'admin:NONCE').digest())


if __name__ == '__main__':
    unittest.main()
