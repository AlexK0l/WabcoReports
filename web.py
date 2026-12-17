"""Single-process ASGI app. Only the local Caddy proxy can reach the listener."""
import asyncio
import contextlib
import functools
from http.cookies import SimpleCookie,CookieError
import hmac
import hashlib
import policy
import json
import os
from pathlib import Path
import re
import secrets
import sys
import time
from urllib.parse import unquote
from manage import MAX_PASSWORD_LENGTH,password_version,verify

ROOT=Path(__file__).resolve().parent
ORIGIN=os.environ.get('WABCO_ORIGIN','').rstrip('/')
if not re.fullmatch(r'https://[a-zA-Z0-9.-]+(:\d+)?|http://(127\.0\.0\.1|localhost):\d+',ORIGIN):
    raise RuntimeError('Set WABCO_ORIGIN to the HTTPS site origin')
SECURE=ORIGIN.startswith('https://')
COOKIE='__Host-odr' if SECURE else 'odr-local'
TTL=8*3600
MAX=25*1024*1024
sessions={}
attempts={}
login_lock=asyncio.Lock()
job_lock=asyncio.Lock()
FILES={'/policy.js':('static/policy.js','text/javascript; charset=utf-8'),'/':('static/index.html','text/html; charset=utf-8'),'/app.js':('static/app.js','text/javascript; charset=utf-8'),
       '/style.css':('static/style.css','text/css; charset=utf-8'),'/trailer.svg':('static/trailer.svg','image/svg+xml'),
       '/mark.svg':('static/mark.svg','image/svg+xml')}
for n in ('400Regular','700Bold'):
    FILES['/'+n+'.ttf']=('fonts/Inter_'+n+'.ttf','font/ttf')

@functools.lru_cache(maxsize=10)
def asset(path):
    return (ROOT/FILES[path][0]).read_bytes()

class Reject(Exception):
    def __init__(self,status,reason):
        self.status=status
        self.reason=reason

def cookie(key,age):
    return (b'set-cookie',f'{COOKIE}={key}; Path=/; Max-Age={age}; HttpOnly; SameSite=Strict{"; Secure" if SECURE else ""}'.encode())

async def body(receive,h,limit):
    size=h.get('content-length','')
    if not size.isdigit() or len(size)>10:raise Reject(411,'Неизвестный размер запроса.')
    if int(size)>limit:raise Reject(413,'Превышен допустимый размер файла.')
    data=bytearray()
    while True:
        m=await receive()
        if m['type']=='http.disconnect':raise Reject(400,'Загрузка прервана.')
        data.extend(m.get('body',b''))
        if len(data)>limit:raise Reject(413,'Слишком большой запрос.')
        if not m.get('more_body'):break
    if len(data)!=int(size):raise Reject(400,'Файл передан не полностью.')
    return data

def session(h):
    cookies=SimpleCookie()
    try:
        cookies.load(h.get('cookie',''))
    except CookieError:return '',None
    token=cookies[COOKIE].value if COOKIE in cookies else ''
    now=time.monotonic()
    for k in [k for k,s in sessions.items() if s['until']<=now]:sessions.pop(k,None)
    sess=sessions.get(token)
    if sess and password_version()!=sess['version']:
        sess=None;sessions.pop(token,None)
    return token,sess

async def run_worker(data,name,active=None):
    task='report' if active else 'preview'
    header=json.dumps(dict(task=task,filename=name,policy=active)).encode()+b'\n'
    data[:0]=header
    proc=await asyncio.create_subprocess_exec(sys.executable,'-B',str(ROOT/'worker.py'),
        stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL,
        env={'LANG':'C.UTF-8','PATH':'/usr/bin:/bin','PYTHONDONTWRITEBYTECODE':'1'})
    try:
        out,_=await asyncio.wait_for(proc.communicate(data),46)
    finally:
        if proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):proc.kill()
            await proc.wait()
    if proc.returncode or not out:
        raise Reject(422,'Не удалось прочитать политику. Проверьте файл.' if task=='preview' else
                     'Не удалось обработать эту структуру PDF. Проверьте текстовую выгрузку ODR Tracker.')
    if out.startswith(b'{"error"'):raise Reject(422,json.loads(out)['error'])
    return out

def access(h,sess):
    if session(h)[1] is not sess:raise Reject(401,'Сессия истекла. Войдите заново.')


def source_name(h,fallback):
    name=unquote(h.get('x-source-name','')[:1600])
    name=re.sub(r'[^\w.() +–-]','_',name).strip()
    if len(name)>140:name=name[:120]+name[-20:]
    return name or fallback


async def change_policy(path,h,receive,sess):
    if job_lock.locked():raise Reject(503,'Дождитесь окончания обработки текущего документа.')
    async with job_lock:
        current=policy.state()
        active_id=current['current']['id']
        if h.get('x-policy-id')!=active_id:
            raise Reject(409,'Редакция уже изменилась. Откройте раздел политики заново.')
        if path=='/api/policy/restore':
            prev=current['previous']
            if not prev or h.get('x-previous-id')!=prev['id']:
                raise Reject(409,'Проверьте предыдущую редакцию.')
            return 200,policy.restore(current),[]
        if h.get('content-type')!='application/octet-stream':raise Reject(415,'Ожидается файл политики.')
        if path=='/api/policy/preview':
            name=source_name(h,'')
            if name.rsplit('.',1)[-1].lower() not in policy.MIMES:
                raise Reject(415,'Выберите документ DOCX или PDF.')
            raw=await asyncio.wait_for(body(receive,h,policy.LIMIT),60)
            digest=hashlib.sha256(raw).digest()
            result=json.loads(await run_worker(raw,name))
            access(h,sess)
            nonce=secrets.token_urlsafe(24)
            sess['draft']=(nonce,active_id,name,digest,time.monotonic()+1800)
            return 200,dict(result,token=nonce),[]
        packet=await asyncio.wait_for(body(receive,h,policy.LIMIT+16384),60)
        access(h,sess)
        draft=sess.get('draft')
        if not draft or draft[1]!=active_id or draft[4]<=time.monotonic() or draft[0]!=h.get('x-draft-token'):
            raise Reject(409,'Предпросмотр устарел. Загрузите документ заново.')
        end=packet.find(b'\n',0,16384)
        if end<0:raise Reject(400,'Не найдены параметры политики.')
        try:fields=json.loads(packet[:end])
        except (ValueError,RecursionError):raise Reject(400,'Проверьте параметры политики.')
        raw=memoryview(packet)[end+1:]
        if not hmac.compare_digest(hashlib.sha256(raw).digest(),draft[3]):
            raise Reject(409,'Загружен другой документ. Повторите проверку.')
        updated=policy.replace(current,raw,draft[2],fields)
        sess.pop('draft',None)
        return 200,updated,[]


async def handle(scope,receive):
    path=scope['path'];method=scope['method']
    h={a.decode('latin1'):b.decode('latin1') for a,b in scope['headers']}
    if path=='/healthz' and method=='GET':return 200,{'ok':True},[]
    if h.get('host','').lower()!=ORIGIN.split('//')[1].lower():raise Reject(400,'Неверный адрес сервиса.')
    if method=='GET' and path in FILES:return 200,asset(path),[]
    key,sess=session(h)
    if method=='GET' and path=='/api/session':
        return 200,({'authenticated':True,'csrf':sess['csrf']} if sess else {'authenticated':False}),[]
    if method=='GET' and path in ('/api/policy','/api/policy/file'):
        if not sess:raise Reject(401,'Войдите в систему ещё раз.')
        record=policy.state()
        if path=='/api/policy':return 200,record,[]
        item=record['current']
        if item['id']=='original':raise Reject(404,'У встроенной редакции нет загруженного файла.')
        content=policy.source(item).read_bytes()
        if hashlib.sha256(content).hexdigest()!=item['sha256']:raise Reject(500,'Не удалось проверить файл политики.')
        fn=f"Policy_{item['date']}.{item['ext']}"
        return 200,content,[(b'content-disposition',f'attachment; filename="{fn}"'.encode())]
    if method!='POST' or path not in ('/api/login','/api/logout','/api/report','/api/policy/preview',
                                      '/api/policy/apply','/api/policy/restore'):raise Reject(404,'Страница не найдена.')
    if h.get('origin')!=ORIGIN:raise Reject(403,'Обновите страницу приложения.')
    if path=='/api/login':
        if h.get('content-type','').split(';')[0]!='application/json':raise Reject(415,'Требуется JSON.')
        try:
            req=json.loads(await asyncio.wait_for(body(receive,h,2048),10))
            if not isinstance(req,dict) or req.keys()!={'password'}:raise ValueError()
            password=req['password']
            if not isinstance(password,str) or not password or len(password)>MAX_PASSWORD_LENGTH:raise ValueError()
            password.encode('utf-8')
        except (ValueError,TypeError):raise Reject(400,'Проверьте пароль и повторите вход.')
        ip=scope['client'][0] if scope.get('client') else 'local'
        now=time.monotonic()
        for addr in [a for a,times in attempts.items() if not times or times[-1]<now-600]:attempts.pop(addr,None)
        history=[t for t in attempts.get(ip,[]) if t>now-600]
        if len(history)>=6 or sum(len(a) for a in attempts.values())>=120:raise Reject(429,'Слишком много попыток. Попробуйте через 10 минут.')
        if login_lock.locked():raise Reject(429,'Повторите вход через несколько секунд.')
        async with login_lock:
            version=await asyncio.to_thread(verify,password)
        if not version:
            attempts[ip]=history+[now]
            raise Reject(401,'Неверный пароль.')
        attempts.pop(ip,None)
        sessions.pop(key,None)
        if len(sessions)>=200:sessions.pop(next(iter(sessions)))
        token=secrets.token_urlsafe(32);csrf=secrets.token_hex(32)
        sessions[token]=dict(csrf=csrf,until=now+TTL,version=version)
        return 200,dict(authenticated=True,csrf=csrf),[cookie(token,TTL)]
    if not sess:raise Reject(401,'Войдите в систему ещё раз.')
    if not hmac.compare_digest(h.get('x-csrf-token','').encode(),sess['csrf'].encode()):raise Reject(403,'Обновите страницу и повторите запрос.')
    if path=='/api/logout':
        sessions.pop(key,None)
        return 200,{'ok':True},[cookie('',0)]
    if path.startswith('/api/policy/'):
        try:return await change_policy(path,h,receive,sess)
        except policy.InputError as e:raise Reject(422,str(e))
    if h.get('content-type','')!='application/pdf':raise Reject(415,'Загрузите файл PDF.')
    if job_lock.locked():raise Reject(503,'Сейчас обрабатывается другой отчёт. Повторите через минуту.')
    async with job_lock:
        raw=await asyncio.wait_for(body(receive,h,MAX),60)
        if not raw.startswith(b'%PDF-'):raise Reject(422,'Файл не является PDF.')
        active=policy.state()['current']
        if h.get('x-policy-id',active['id'])!=active['id']:
            raise Reject(409,'Гарантийная политика изменилась. Откройте раздел политики и проверьте новую редакцию.')
        report=await run_worker(raw,source_name(h,'WABCO.pdf'),active)
        access(h,sess)
        return 200,report,[]

async def app(scope,receive,send):
    if scope['type']!='http':return
    try:
        status,data,extra=await handle(scope,receive)
    except Reject as err:
        status,data,extra=err.status,{'error':err.reason},[]
    except asyncio.TimeoutError:
        status,data,extra=408,{'error':'Истекло время ожидания. Повторите загрузку.'},[]
    except Exception as exc:
        print('Request error:',type(exc).__name__,file=sys.stderr)
        status,data,extra=500,{'error':'Ошибка сервиса. Проверьте установку и повторите попытку.'},[]
    if isinstance(data,bytes) and scope['path']=='/api/policy/file':mime='application/octet-stream'
    elif isinstance(data,bytes):
        mime=FILES.get(scope['path'],('', 'application/json'))[1]
    else:
        data=json.dumps(data).encode();mime='application/json'
    headers=[(b'content-type',mime.encode()),(b'content-length',str(len(data)).encode()),
             (b'cache-control',b'no-store'),(b'x-content-type-options',b'nosniff'),(b'x-frame-options',b'DENY'),
             (b'referrer-policy',b'no-referrer'),(b'permissions-policy',b'camera=(), microphone=(), geolocation=()'),
             (b'content-security-policy',b"default-src 'self'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'; form-action 'self'; connect-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'")]
    await send({'type':'http.response.start','status':status,'headers':headers+extra})
    await send({'type':'http.response.body','body':data})
