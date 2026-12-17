"""Operations on a local credentials file. No passwords in argv or logs."""
import argparse
import getpass
import grp
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import tempfile

FILE=Path(os.environ.get('WABCO_AUTH','/etc/wabco-reports/users.json'))
# Reuse the initial installation's password hash without migrating users.json.
PASSWORD_KEY='admin'
MIN_PASSWORD_LENGTH=8
MAX_PASSWORD_LENGTH=128

def derive(password,salt):
    return hashlib.scrypt(password.encode('utf-8'),salt=bytes.fromhex(salt),n=2**17,r=8,p=1,maxmem=192*1024**2,dklen=32).hex()

def credentials():
    return json.loads(FILE.read_text(encoding='utf-8'))

def password_version():
    return credentials().get(PASSWORD_KEY,{}).get('salt')

def verify(password):
    record=credentials().get(PASSWORD_KEY)
    if not record:return None
    match=hmac.compare_digest(derive(password,record['salt']),record['hash'])
    return record['salt'] if match else None

def write(users):
    with tempfile.NamedTemporaryFile(mode='w',dir=FILE.parent,delete=False) as f:
        try:
            json.dump(users,f)
            f.flush()
            if os.getuid()==0 and str(FILE).startswith('/etc/wabco-reports/'):
                os.fchown(f.fileno(),0,grp.getgrnam('wabco-reports').gr_gid)
                os.fchmod(f.fileno(),0o640)
            os.replace(f.name,FILE)
        finally:
            Path(f.name).unlink(missing_ok=True)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['set','check'])
    # Keep the previous "set admin" command working.
    parser.add_argument('key',nargs='?',choices=[PASSWORD_KEY],help=argparse.SUPPRESS)
    args=parser.parse_args()
    data=credentials() if FILE.exists() else {}
    if args.action=='check':
        record=data.get(PASSWORD_KEY,{})
        if not record.get('salt') or not record.get('hash'):
            parser.error('Задайте пароль приложения командой python3 manage.py set.')
        return
    while True:
        p=getpass.getpass(f'Новый пароль ({MIN_PASSWORD_LENGTH}–{MAX_PASSWORD_LENGTH} символов): ')
        if len(p.strip())<MIN_PASSWORD_LENGTH or len(p)>MAX_PASSWORD_LENGTH:
            print(f'Введите от {MIN_PASSWORD_LENGTH} до {MAX_PASSWORD_LENGTH} символов.');continue
        if p==getpass.getpass('Повторите пароль: '):break
        print('Пароли различаются.')
    salt=secrets.token_hex(16)
    data[PASSWORD_KEY]={'salt':salt,'hash':derive(p,salt)}
    write(data)
    print('Сохранено.')

if __name__=='__main__':main()
