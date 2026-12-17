"""Operations on a local credentials file. No passwords in argv or logs."""
import argparse
import getpass
import grp
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import tempfile

FILE=Path(os.environ.get('WABCO_AUTH','/etc/wabco-reports/users.json'))
MIN_PASSWORD_LENGTH=8
MAX_PASSWORD_LENGTH=128

def derive(password,salt):
    return hashlib.scrypt(password.encode('utf-8'),salt=bytes.fromhex(salt),n=2**17,r=8,p=1,maxmem=192*1024**2,dklen=32).hex()

def credentials():
    return json.loads(FILE.read_text(encoding='utf-8'))

def verify(user,password):
    data=credentials()
    entry=data.get(user)
    record=entry or {'salt':'00'*16,'hash':'00'*32}
    match=hmac.compare_digest(derive(password,record['salt']),record['hash'])
    return record['salt'] if match and entry else None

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
    parser.add_argument('action',choices=['set','remove','list'])
    parser.add_argument('user',nargs='?',default='admin')
    args=parser.parse_args()
    if not re.fullmatch('[a-zA-Z0-9._-]{1,48}',args.user):parser.error('Недопустимый логин')
    data=credentials() if FILE.exists() else {}
    if args.action=='list':
        print(*sorted(data),sep='\n');return
    if args.action=='set':
        print('Учётная запись приложения:',args.user)
        while True:
            p=getpass.getpass(f'Новый пароль ({MIN_PASSWORD_LENGTH}–{MAX_PASSWORD_LENGTH} символов): ')
            if len(p.strip())<MIN_PASSWORD_LENGTH or len(p)>MAX_PASSWORD_LENGTH:
                print(f'Введите от {MIN_PASSWORD_LENGTH} до {MAX_PASSWORD_LENGTH} символов.');continue
            if p==getpass.getpass('Повторите пароль: '):break
            print('Пароли различаются.')
        salt=secrets.token_hex(16)
        data[args.user]={'salt':salt,'hash':derive(p,salt)}
    else:
        if args.user not in data:parser.error('Нет такого пользователя')
        if len(data)==1:parser.error('Нельзя удалить последнюю учётную запись.')
        del data[args.user]
    write(data)
    print('Сохранено.')

if __name__=='__main__':main()
