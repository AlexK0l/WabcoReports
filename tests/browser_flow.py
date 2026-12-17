"""Optional, runs only against a temporary loopback service with invented data."""
from pathlib import Path
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from urllib.error import URLError
from playwright.sync_api import sync_playwright
from test_report import samplepdf
from test_policy import docx

base='http://127.0.0.1:18082'
def main(tmp):
    os.environ['WABCO_AUTH']=str(tmp/'users.json')
    os.environ['WABCO_ORIGIN']=base
    os.environ['WABCO_STATE']=str(tmp/'policy')
    import manage
    password=secrets.token_urlsafe(20)
    salt=secrets.token_hex(16)
    manage.write({'admin':{'salt':salt,'hash':manage.derive(password,salt)}})
    proc=subprocess.Popen([sys.executable,'-m','uvicorn','web:app','--host','127.0.0.1','--port','18082','--lifespan','off','--no-access-log'])
    try:
        for _ in range(50):
            if proc.poll() is not None:raise RuntimeError('uvicorn failed')
            try:
                with urllib.request.urlopen(base+'/healthz',timeout=1) as resp:
                    if resp.status==200:break
            except URLError:time.sleep(.12)
        with sync_playwright() as pw:
            chrome=shutil.which('google-chrome') or shutil.which('chromium')
            browser=pw.chromium.launch(headless=True,executable_path=chrome)
            p=browser.new_page(viewport={'width':1360,'height':860})
            p.set_default_timeout(12000)
            errors=[]
            p.on('pageerror',lambda e: errors.append(str(e)))
            p.goto(base,wait_until='networkidle')
            p.wait_for_selector('#signin')
            assert p.locator('#signin input').count()==1
            assert p.locator('#signin input').get_attribute('type')=='password'
            p.fill('#password','incorrect')
            p.click('#signin .primary')
            p.wait_for_selector('#loginerror')
            assert p.inner_text('#loginerror')=='Неверный пароль.'
            p.fill('#password',password)
            with p.expect_request('**/api/login') as sent:
                p.press('#password','Enter')
            assert set(sent.value.post_data_json)=={'password'}
            p.wait_for_selector('#workspace')
            p.reload()
            p.wait_for_selector('#workspace')
            p.click('#goPolicy')
            p.wait_for_selector('#pickPolicy:enabled')
            p.locator('#policyFile').set_input_files({'name':'terms.docx','mimeType':'application/vnd.openxmlformats-officedocument.wordprocessingml.document','buffer':docx()})
            p.wait_for_selector('#policyReview')
            assert p.input_value('#edit_base_km')=='120000'
            assert p.input_value('#edit_brake_km')=='170000'
            assert p.is_disabled('#applyPolicy')
            for size in (390,320,1360):
                p.set_viewport_size({'width':size,'height':840})
                assert p.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
            p.fill('#edit_base_km','110000')
            p.check('#policyConfirm')
            p.click('#applyPolicy')
            p.wait_for_selector('#policyDownload')
            p.reload()
            p.click('#goPolicy')
            p.wait_for_selector('#restorePolicy:enabled')
            assert '02.03.2027' in p.inner_text('#activeDate')
            p.click('#goReport')
            p.locator('#file').set_input_files({'name':'test.pdf','mimeType':'application/pdf','buffer':b'Bad PDF'})
            p.click('#generate')
            p.wait_for_selector('#error')
            p.locator('#file').set_input_files({'name':'Проверка.pdf','mimeType':'application/pdf','buffer':samplepdf()})
            p.click('#generate')
            p.wait_for_selector('#result')
            assert p.inner_text('#model')=='DEMO'
            assert '35,2' in p.inner_text('#extra')
            for size in (1360,390,320):
                p.set_viewport_size({'width':size,'height':840})
                assert p.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
            for kind in ['pdf','csv','events','diagnostics']:
                with p.expect_download() as dl:
                    p.click('#'+kind)
                dl.value.save_as(tmp/('demo.'+kind))
            assert len((tmp/'demo.csv').read_text(encoding='utf-8-sig').splitlines())==4
            for kind,name in [('csv','trips.csv'),('events','events.csv'),('diagnostics','diagnostics.csv')]:
                subprocess.run(['pdfdetach','-savefile',name,'-o',str(tmp/name),str(tmp/'demo.pdf')],check=True)
                assert (tmp/name).read_bytes()==(tmp/('demo.'+kind)).read_bytes()
            content=subprocess.check_output(['pdftotext',str(tmp/'demo.pdf'),'-']).decode()
            fonts=subprocess.check_output(['pdffonts',str(tmp/'demo.pdf')]).decode()
            assert 'Roboto-Regular' in fonts and 'Roboto-Bold' in fonts and 'Inter-' not in fonts
            pages=[p for p in content.split('\f') if p.strip()]
            labels=('Основные наблюдения','Реестр превышений','Одновременные замеры',
                    'Сравнение по нагрузке','Что проверить и почему')
            assert len(pages)==len(labels)
            for section,label in zip(pages,labels):
                assert label in ' '.join(section.split())
            assert content.count('DEMOTRAILER000001')==5
            assert content.count('02.03.2027')==5
            assert '109 769,0' in ' '.join(content.split())
            p.click('#new')
            for kind in ['pdf','csv','events','diagnostics']:
                assert p.locator('#'+kind).get_attribute('href') is None
            p.click('#goPolicy')
            p.once('dialog',lambda dialog:dialog.accept())
            p.click('#restorePolicy')
            p.wait_for_selector('#policyDownload',state='hidden')
            assert '01.04.2026' in p.inner_text('#activeDate')
            p.click('#logout')
            p.wait_for_selector('#signin')
            assert not errors,errors
            browser.close()
    finally:
        proc.terminate();proc.wait(timeout=10)
    print('Browser login, invalid upload, PDF + CSV, mobile layout, logout OK')
if __name__=='__main__':
    with tempfile.TemporaryDirectory() as td:main(Path(td))
