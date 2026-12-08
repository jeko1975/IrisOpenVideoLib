# Copyright (C) 2026 IrisOpenVideoLib contributors; SPDX-License-Identifier: Apache-2.0
"""Read-only field check of the Tapo local API: one login, device information, certificate fingerprint.

The TP-Link account password is typed at a hidden prompt (getpass): it is never an argument,
never printed, never written to disk. One attempt only: a rejection stops the check.

    python tools/tapo_device_check.py 192.168.1.50 --server-ip 192.168.1.10 --network 192.168.1.0/24
"""
import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from iris.core.errors import RetryableRecordingError  # noqa: E402
from iris.tapo import local_api as tapo  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description='Read-only Tapo local API check (one login attempt).')
    parser.add_argument('host', help='Camera IPv4 address on the LAN')
    parser.add_argument('--server-ip', required=True, help='This PC address on the same LAN')
    parser.add_argument('--network', required=True, help='LAN in CIDR form, e.g. 192.168.1.0/24')
    parser.add_argument('--tls-sha256', default=None, help='Pin the camera certificate (optional)')
    parser.add_argument('--input-only', action='store_true',
                        help='Only check what the hidden prompt received (length, spaces, special characters); no camera contact')
    args = parser.parse_args(argv)
    password = getpass.getpass('Password dell’account TP-Link (non viene mostrata): ')
    if args.input_only:
        # Nothing is sent anywhere: a local check that the terminal delivered the password intact.
        special = sum(1 for char in password if not char.isalnum())
        print(f'Caratteri ricevuti: {len(password)}')
        print(f'Spazi all’inizio o alla fine: {"sì" if password != password.strip() else "no"}')
        print(f'Caratteri non ASCII (accentati, €…): {sum(1 for char in password if ord(char) > 127)}')
        print(f'Simboli (non lettere/cifre): {special}')
        print('Nessuna telecamera contattata, nessun tentativo consumato.')
        return 0
    client = None
    try:
        client = tapo.TapoLocalClient(args.host, password, config={'ip': args.server_ip, 'lan_network': args.network},
                                      tls_sha256=args.tls_sha256)
        password = ''
        info = client.device_info()
        print('Accesso riuscito. Informazioni lette (sola lettura):')
        for key, value in info.items():
            print(f'  {key}: {value}')
        return 0
    except tapo.TapoAuthError as error:
        print('Password rifiutata:', error, '\nNessun altro tentativo eseguito. Controlla la password e che in app Tapo sia attiva la compatibilità con terze parti.')
        return 2
    except tapo.TapoLockedError as error:
        print(error); return 3
    except (tapo.TapoError, RetryableRecordingError) as error:
        print('Prova non riuscita:', error); return 1
    finally:
        password = ''
        if client is not None and client.login_trace:
            print('Risposte di accesso della telecamera (solo codici, nessun segreto):')
            for step in client.login_trace:
                print('  ', step)
        if client is not None:
            if client.peer_sha256:
                print('Impronta SHA-256 del certificato della telecamera:', client.peer_sha256)
            client.close()


if __name__ == '__main__':
    raise SystemExit(main())
