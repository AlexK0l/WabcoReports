"""Exercise the password-only HTTP contract without using local credentials."""
import json
import os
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

    async def request(self,path,payload=None,csrf=''):
        body=json.dumps(payload).encode() if payload is not None else b''
        headers={'origin':web.ORIGIN,'host':web.ORIGIN.split('//')[1],
                 'content-length':str(len(body)),'content-type':'application/json',
                 'cookie':self.cookie,'x-csrf-token':csrf}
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
