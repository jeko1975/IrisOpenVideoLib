# Copyright (C) 2026 IrisOpenVideoLib contributors; SPDX-License-Identifier: Apache-2.0
"""Tapo local control API on HTTPS 443: login and read-only device information.

Draft driver. It authenticates with the local user ``admin`` and the TP-Link account
(cloud) password, the scheme described for Tapo cameras by open-source clients; it is
written from the protocol description in docs/TAPO_LOCAL_PROTOCOL.md, no third-party
code is copied. Not yet verified on real hardware.

Rules, the same as the rest of Iris:
- destination only inside the configured LAN, never the server itself
  (iris.discovery.policy/local_host);
- one request at a time per camera: Tapo firmware drops the session on concurrent calls;
- the first credential rejection stops: nothing is retried with another hash or user,
  and a camera lockout (``sec_left``) is reported, never waited out silently;
- the password never appears in exceptions, ``repr`` or return values;
- the camera certificate is self-signed: pass ``tls_sha256`` to pin it, otherwise the
  observed fingerprint is exposed in ``peer_sha256`` so the caller can pin it.
"""
import base64
import hashlib
import http.client
import json
import secrets
import ssl
import threading
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from iris.core.errors import RecordingError, RetryableRecordingError
from iris.discovery import DiscoveryError, local_host, policy

PORT = 443
USER = 'admin'
SECURE_OFFERED = -40413          # login probe answer: "use encrypt_type 3"
REJECTED = (-40401, -40411)      # credentials refused during login
SESSION_EXPIRED = -40401         # same code on /ds: the stok is no longer valid
MAX_REPLY = 1024 * 1024
DEVICE_FIELDS = ('device_type', 'device_model', 'device_alias', 'sw_version', 'hw_version', 'mac')
HEADERS = {'Accept': 'application/json', 'Accept-Encoding': 'identity', 'User-Agent': 'Tapo CameraClient Android',
           'Connection': 'keep-alive', 'requestByApp': 'true', 'Content-Type': 'application/json; charset=UTF-8'}


class TapoError(RecordingError):
    """Camera reply outside the described shapes, or a refused destination."""


class TapoAuthError(TapoError):
    """Credentials refused: never retried automatically."""


class TapoLockedError(RetryableRecordingError):
    """The camera suspended logins; ``seconds`` tells when to try again."""
    def __init__(self, seconds):
        super().__init__(f'La telecamera ha sospeso gli accessi per troppi tentativi: riprovare fra {seconds} secondi.')
        self.seconds = seconds


def md5_upper(text):
    return hashlib.md5(text.encode()).hexdigest().upper()


def sha256_upper(text):
    return hashlib.sha256(text.encode()).hexdigest().upper()


def confirmed_hash(password, cnonce, nonce, device_confirm):
    """The password hash the camera proved to know, or None: the camera answers first.

    device_confirm = SHA256(cnonce + H + nonce) + nonce + cnonce, with H the uppercase
    SHA-256 or MD5 of the password. A mismatch means the password is wrong and lets the
    client stop before sending any digest.
    """
    for hashed in (sha256_upper(password), md5_upper(password)):
        if secrets.compare_digest(sha256_upper(cnonce + hashed + nonce) + nonce + cnonce, str(device_confirm)):
            return hashed
    return None


def digest_passwd(hashed, cnonce, nonce):
    return sha256_upper(hashed + cnonce + nonce) + cnonce + nonce


def session_keys(hashed, cnonce, nonce):
    """AES-128 key and IV of the secure session: 16 bytes each."""
    hk = sha256_upper(cnonce + hashed + nonce)
    material = lambda kind: hashlib.sha256((kind + cnonce + nonce + hk).encode()).digest()[:16]
    return material('lsk'), material('ivb')


def tapo_tag(hashed, cnonce, body, seq):
    return sha256_upper(sha256_upper(hashed + cnonce) + body + str(seq))


def encrypt(key, iv, data):
    padder = padding.PKCS7(128).padder()
    encryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    return encryptor.update(padder.update(data) + padder.finalize()) + encryptor.finalize()


def decrypt(key, iv, data):
    if not data or len(data) % 16:
        raise TapoError('Risposta cifrata non valida.')
    decryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
    unpadder = padding.PKCS7(128).unpadder()
    try:
        return unpadder.update(decryptor.update(data) + decryptor.finalize()) + unpadder.finalize()
    except ValueError:
        raise TapoError('Risposta cifrata non valida: sessione da rinnovare.') from None


# Port 8800 media stream (not used yet): pure helpers, kept next to the control API so
# the two credential paths stay consistent. See docs/TAPO_LOCAL_PROTOCOL.md.
def stream_password_hash(cloud_password, encrypt_type_3):
    return sha256_upper(cloud_password) if encrypt_type_3 else md5_upper(cloud_password)


def stream_digest_response(username, hashed, realm, nonce, uri, cnonce, qop, nc='00000001', method='POST'):
    """RFC 2617/7616 MD5 digest with qop; the 8800 stream uses POST and the password hash."""
    hex_md5 = lambda *parts: hashlib.md5(':'.join(parts).encode()).hexdigest()
    return hex_md5(hex_md5(username, realm, hashed), nonce, nc, cnonce, qop, hex_md5(method, uri))


def stream_key_iv(username, hashed, nonce):
    return hashlib.md5((nonce + ':' + hashed).encode()).digest(), hashlib.md5((username + ':' + nonce).encode()).digest()


class HttpsTransport:
    """One keep-alive HTTPS connection from the server address; optional certificate pin."""
    def __init__(self, host, port, server_ip, tls_sha256=None, timeout=8):
        self.host, self.port, self.server_ip, self.timeout = host, port, server_ip, timeout
        self.pin = (tls_sha256 or '').replace(':', '').lower() or None
        self.peer_sha256 = None; self.connection = None

    def _connect(self):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE  # Self-signed per-device certificate: identity comes from the pin.
        connection = http.client.HTTPSConnection(self.host, self.port, timeout=self.timeout, context=context,
                                                 source_address=(self.server_ip, 0))
        connection.connect()
        fingerprint = hashlib.sha256(connection.sock.getpeercert(binary_form=True)).hexdigest()
        if self.pin and not secrets.compare_digest(fingerprint, self.pin):
            connection.close()
            raise TapoError('Certificato della telecamera diverso da quello fissato: connessione rifiutata.')
        self.peer_sha256 = fingerprint; self.connection = connection

    def post(self, path, body, headers):
        try:
            if self.connection is None:
                self._connect()
            origin = f'https://{self.host}:{self.port}'
            self.connection.request('POST', path, body=body, headers={**HEADERS, 'Host': f'{self.host}:{self.port}', 'Referer': origin, **headers})
            response = self.connection.getresponse()
            data = response.read(MAX_REPLY + 1)
        except (OSError, http.client.HTTPException) as error:
            self.close()
            raise RetryableRecordingError('Telecamera non raggiungibile sulla porta HTTPS.') from error
        if len(data) > MAX_REPLY:
            self.close(); raise TapoError('Risposta della telecamera troppo grande.')
        return response.status, data

    def close(self):
        if self.connection is not None:
            self.connection.close()
        self.connection = None


class TapoLocalClient:
    def __init__(self, host, password, *, config, port=PORT, transport=None, tls_sha256=None, timeout=8):
        try:
            network, server = policy(config)
        except DiscoveryError:
            raise TapoError('Rete locale del server non configurata correttamente.') from None
        address = local_host(host, network, server)
        if not address:
            raise TapoError('Indirizzo della telecamera fuori dalla rete locale del server.')
        if not isinstance(password, str) or not password or len(password) > 256:
            raise TapoAuthError('Password dell’account TP-Link mancante o non valida.')
        self.host = address
        self._password = password
        self._transport = transport or HttpsTransport(address, port, str(server), tls_sha256, timeout)
        self._lock = threading.Lock()
        self._session = None
        # Non-secret shape of the last login replies (codes and counters only), for field diagnosis.
        self.login_trace = []

    def __repr__(self):
        return f'TapoLocalClient(host={self.host!r}, logged_in={self._session is not None})'

    @property
    def peer_sha256(self):
        return getattr(self._transport, 'peer_sha256', None)

    def close(self):
        with self._lock:
            self._session = None; self._password = ''
            close = getattr(self._transport, 'close', None)
            if close: close()

    def _post(self, path, payload, headers=None):
        body = payload if isinstance(payload, str) else json.dumps(payload)
        status, data = self._transport.post(path, body.encode(), headers or {})
        try:
            reply = json.loads(data)
        except (ValueError, TypeError):
            raise TapoError(f'Risposta della telecamera non leggibile (HTTP {status}).') from None
        if not isinstance(reply, dict):
            raise TapoError('Risposta della telecamera non valida.')
        return reply

    def _lockout(self, reply):
        """Only ``sec_left`` is a wait in seconds. ``time``/``max_time`` have no documented
        meaning (possibly attempt counters): they are kept for diagnosis, never read as a wait."""
        result = reply.get('result') if isinstance(reply.get('result'), dict) else {}
        data = result.get('data') if isinstance(result.get('data'), dict) else reply.get('data') if isinstance(reply.get('data'), dict) else {}
        self.login_trace.append({'error_code': reply.get('error_code'), 'code': data.get('code'),
                                 'encrypt_type': data.get('encrypt_type'), 'has_nonce': bool(data.get('nonce')),
                                 'has_device_confirm': bool(data.get('device_confirm')),
                                 **{key: data[key] for key in ('time', 'max_time', 'sec_left') if isinstance(data.get(key), int)}})
        del self.login_trace[:-6]
        seconds = data.get('sec_left')
        if isinstance(seconds, int) and seconds > 0:
            raise TapoLockedError(seconds)
        if data.get('code') == -40404 or reply.get('error_code') == -40404:
            raise TapoLockedError(0)

    def login(self):
        with self._lock:
            self._login()

    def _login(self):
        if not self._password:
            raise TapoAuthError('Client chiuso: password non più disponibile.')
        cnonce = secrets.token_hex(8).upper()
        reply = self._post('/', {'method': 'login', 'params': {'encrypt_type': '3', 'username': USER, 'cnonce': cnonce}})
        self._lockout(reply)
        data = (reply.get('result') or {}).get('data') or {}
        if reply.get('error_code') == SECURE_OFFERED and '3' in (data.get('encrypt_type') or []):
            if not data.get('nonce') or not data.get('device_confirm'):
                # Some firmware only announces the secure login in the probe: ask once for the challenge.
                cnonce = secrets.token_hex(8).upper()
                reply = self._post('/', {'method': 'login', 'params': {'encrypt_type': '3', 'username': USER, 'cnonce': cnonce}})
                self._lockout(reply)
                data = (reply.get('result') or {}).get('data') or {}
            nonce, confirm = data.get('nonce'), data.get('device_confirm')
            if not isinstance(nonce, str) or not isinstance(confirm, str) or not nonce:
                raise TapoError('La telecamera non ha fornito i dati di accesso sicuro.')
            hashed = confirmed_hash(self._password, cnonce, nonce, confirm)
            if hashed is None:
                # The camera proved a different password: no digest is sent, nothing else is tried.
                raise TapoAuthError('Password dell’account TP-Link rifiutata: la telecamera non la riconosce.')
            reply = self._post('/', {'method': 'login', 'params': {'cnonce': cnonce, 'encrypt_type': '3',
                                     'digest_passwd': digest_passwd(hashed, cnonce, nonce), 'username': USER}})
            self._lockout(reply)
            result = reply.get('result') or {}
            if reply.get('error_code', 0) in REJECTED or result.get('user_group', 'root') != 'root':
                raise TapoAuthError('Password dell’account TP-Link rifiutata.')
            if reply.get('error_code', 0) != 0 or not isinstance(result.get('stok'), str) or not isinstance(result.get('start_seq'), int):
                raise TapoError(f'Accesso sicuro non riuscito (codice {reply.get("error_code")}).')
            key, iv = session_keys(hashed, cnonce, nonce)
            self._session = {'secure': True, 'stok': result['stok'], 'seq': result['start_seq'], 'hashed': hashed,
                             'cnonce': cnonce, 'key': key, 'iv': iv}
            return
        if reply.get('error_code', 0) in REJECTED and not data.get('encrypt_type'):
            raise TapoAuthError('Password dell’account TP-Link rifiutata.')
        # Older firmware without the secure handshake: one hashed login, no retries.
        reply = self._post('/', {'method': 'login', 'params': {'hashed': True, 'password': md5_upper(self._password), 'username': USER}})
        self._lockout(reply)
        result = reply.get('result') or {}
        if reply.get('error_code', 0) in REJECTED:
            raise TapoAuthError('Password dell’account TP-Link rifiutata.')
        if reply.get('error_code', 0) != 0 or not isinstance(result.get('stok'), str):
            raise TapoError(f'Accesso non riuscito (codice {reply.get("error_code")}).')
        self._session = {'secure': False, 'stok': result['stok']}

    def request(self, method, params):
        """One API call through the session; logs in first if needed."""
        with self._lock:
            if self._session is None:
                self._login()
            session = self._session; path = f'/stok={session["stok"]}/ds'
            inner = {'method': method, 'params': params}
            if not session['secure']:
                reply = self._post(path, inner)
            else:
                encrypted = base64.b64encode(encrypt(session['key'], session['iv'], json.dumps(inner).encode())).decode()
                body = json.dumps({'method': 'securePassthrough', 'params': {'request': encrypted}})
                seq = session['seq']; session['seq'] += 1
                reply = self._post(path, body, {'Seq': str(seq), 'Tapo_tag': tapo_tag(session['hashed'], session['cnonce'], body, seq)})
                if reply.get('error_code', 0) == 0:
                    response = (reply.get('result') or {}).get('response')
                    if not isinstance(response, str):
                        raise TapoError('Risposta cifrata mancante.')
                    try:
                        reply = json.loads(decrypt(session['key'], session['iv'], base64.b64decode(response, validate=True)))
                    except (ValueError, TypeError):
                        self._session = None
                        raise TapoError('Risposta cifrata non leggibile: sessione da rinnovare.') from None
            if reply.get('error_code', 0) == SESSION_EXPIRED:
                self._session = None
                raise RetryableRecordingError('Sessione della telecamera scaduta: riprovare.')
            if reply.get('error_code', 0) != 0:
                raise TapoError(f'La telecamera ha rifiutato la richiesta (codice {reply.get("error_code")}).')
            return reply

    def device_info(self):
        """Model, firmware and MAC from getDeviceInfo; only the listed fields are returned."""
        reply = self.request('multipleRequest', {'requests': [{'method': 'getDeviceInfo', 'params': {'device_info': {'name': ['basic_info']}}}]})
        try:
            item = reply['result']['responses'][0]
            if item.get('error_code', 0) != 0:
                raise TapoError(f'Informazioni dispositivo non disponibili (codice {item.get("error_code")}).')
            info = item['result']['device_info']['basic_info']
        except (KeyError, IndexError, TypeError):
            raise TapoError('Informazioni dispositivo in un formato non previsto.') from None
        return {key: str(info[key]) for key in DEVICE_FIELDS if key in info}
