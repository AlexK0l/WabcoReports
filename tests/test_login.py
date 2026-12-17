"""Exercise the password-only HTTP contract without using local credentials."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

with patch.dict(os.environ, WABCO_ORIGIN='https://odr.example.com'):
    import web


class LoginTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        for name in ('sessions','attempts'):
            ctx=patch.object(web,name,{})
            ctx.start()
            self.addCleanup(ctx.stop)
        record={'admin':{'salt':'revision-1','hash':'test-value'}}
        self.record=record
        for ctx in (patch('manage.credentials',return_value=record),
                    patch('manage.derive',side_effect=lambda value,salt:
                          'test-value' if value=='sample-1' else 'mismatch')):
            ctx.start()
            self.addCleanup(ctx.stop)
        self.cookie=''

    async def request(self,path,payload=None,csrf='',extra=None):
        body=payload if isinstance(payload,bytes) else json.dumps(payload).encode() if payload is not None else b''
        headers={'origin':web.ORIGIN,'host':web.ORIGIN.split('//')[1],
                 'content-length':str(len(body)),'content-type':'application/json',
                 'cookie':self.cookie,'x-csrf-token':csrf}
        headers.update(extra or {})
        scope={'type':'http','path':'/api/'+path,'method':'POST' if payload is not None else 'GET',
               'headers':[(k.encode(),v.encode()) for k,v in headers.items()]}
        response=[]
        async def receive():
            return {'type':'http.request','body':body}
        async def send(event):
            response.append(event)
        await web.app(scope,receive,send)
        for k,v in response[0]['headers']:
            if k==b'set-cookie':
                self.cookie=v.decode().split(';')[0]
        return response[0]['status'],json.loads(response[1]['body'])

    async def test_password_only(self):
        self.assertEqual(await self.request('session'),(200,{'authenticated':False}))
        for invalid in ({},{'password':''},{'password':42},{'password':'sample-1','user':'admin'}):
            self.assertEqual((await self.request('login',invalid))[0],400)
        self.assertEqual(await self.request('login',{'password':'wrong'}),
                         (401,{'error':'Неверный пароль.'}))
        status,data=await self.request('login',{'password':'sample-1'})
        self.assertEqual(status,200)
        self.assertEqual(set(data),{'authenticated','csrf'})
        self.assertTrue(data['authenticated'])
        self.assertEqual(await self.request('session'),(200,data))
        self.assertEqual((await self.request('logout',{}))[0],403)
        old_cookie=self.cookie
        self.assertEqual((await self.request('logout',{},data['csrf']))[0],200)
        self.cookie=old_cookie
        self.assertEqual((await self.request('report',{},data['csrf']))[0],401)

    async def test_password_change_ends_session(self):
        self.assertEqual((await self.request('login',{'password':'sample-1'}))[0],200)
        self.record['admin']['salt']='revision-2'
        self.assertEqual(await self.request('session'),(200,{'authenticated':False}))

    async def test_attempt_limit(self):
        for _ in range(6):
            self.assertEqual((await self.request('login',{'password':'invalid'}))[0],401)
        self.assertEqual((await self.request('login',{'password':'sample-1'}))[0],429)

    async def test_policy_requires_session_review_and_valid_document(self):
        from test_policy import docx
        with tempfile.TemporaryDirectory() as tmp,patch.object(web.policy,'ROOT',Path(tmp)):
            self.assertEqual((await self.request('policy'))[0],401)
            self.assertEqual((await self.request('policy/file'))[0],401)
            _,auth=await self.request('login',{'password':'sample-1'})
            token=auth['csrf']
            src=docx()
            h={'x-policy-id':'original','content-type':'application/octet-stream','x-source-name':'warranty.docx'}
            self.assertEqual((await self.request('policy/preview',src,'',h))[0],403)
            status,review=await self.request('policy/preview',src,token,h)
            self.assertEqual(status,200)
            self.assertEqual(web.policy.state()['current']['id'],'original')
            packet=json.dumps(review['fields']).encode()+b'\n'+src
            self.assertEqual((await self.request('policy/apply',packet,token,h))[0],409)
            h['x-draft-token']=review['token']
            self.assertEqual((await self.request('policy/apply',packet+b'changed',token,h))[0],409)
            status,saved=await self.request('policy/apply',packet,token,h)
            self.assertEqual(status,200)
            self.assertEqual(saved['current']['base_km'],120000)
            self.assertEqual((await self.request('policy/apply',packet,token,h))[0],409)
            h.update({'x-policy-id':saved['current']['id'],'x-previous-id':'original'})
            status,old=await self.request('policy/restore',b'',token,h)
            self.assertEqual(status,200)
            self.assertEqual(old['current']['id'],'original')
