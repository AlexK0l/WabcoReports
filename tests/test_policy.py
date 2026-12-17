"""Synthetic policies, no client documents or active server state."""
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import subprocess
from xml.sax.saxutils import escape

from reportlab.pdfgen.canvas import Canvas
from odr import Report,InputError
from report import generate
from test_report import SAMPLE
import policy

LINES=[
    'Гарантийная политика от 02.03.2027',
    '6.1. Для автомобильных полуприцепов срок составляет 30 (тридцать) месяцев или 120 000 км.',
    '6.2. На тормозную систему устанавливается срок 36 месяцев или 170 000 километров.',
    '6.3. Продление гарантийного срока на тормозную систему на 12 месяцев и 50 000 км.',
    '6.4. Для тракторных полуприцепов срок гарантии 12 месяцев.',
    '6.5. Для гидравлической системы (для полуприцепов) гарантия 18 месяцев.',
    '8.1. Условия',
    'д) Техника эксплуатируется в пределах допустимых нагрузок по технической документации.',
]


def docx(lines=LINES):
    raw=io.BytesIO()
    body=''.join('<w:p><w:r><w:t>'+escape(line)+'</w:t></w:r></w:p>' for line in lines)
    xml='<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'+body+'</w:body></w:document>'
    with zipfile.ZipFile(raw,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('word/document.xml',xml)
    return raw.getvalue()


def pdf():
    raw=io.BytesIO()
    c=Canvas(raw,pagesize=(600,840))
    c.setFont('I',9)
    for i,line in enumerate(LINES):c.drawString(28,785-i*19,line)
    c.save()
    return raw.getvalue()


class WarrantyTests(unittest.TestCase):
    def test_formats(self):
        for raw,name in [(docx(),'Terms.docx'),(pdf(),'Terms.PDF')]:
            info=policy.preview(raw,name)
            self.assertFalse(info['warnings'])
            fields=policy.validate(info['fields'])
            self.assertEqual(fields['date'],'2027-03-02')
            self.assertEqual((fields['base_months'],fields['base_km']),(30,120000))
            self.assertEqual((fields['brake_months'],fields['brake_km']),(36,170000))
            self.assertEqual(fields['load_ref'],'8.1 «д»')
            self.assertEqual(fields['brake_ref'],'6.2')
            self.assertEqual(fields['brake_note'],'')

    def test_unknown_and_conflicting(self):
        info=policy.preview(docx(LINES[:2]+['9.2. Базовая гарантия 12 месяцев или 20 000 км.']),'a.docx')
        self.assertTrue(info['warnings'])
        for key in policy.NUMBER:self.assertIsNone(info['fields'][key])
        self.assertEqual(info['fields']['base_ref'],'')
        self.assertEqual(info['fields']['load_note'],'')
        with self.assertRaises(InputError):policy.validate(info['fields'])

    def test_bad_input(self):
        for payload,name in [(b'PK','p.docx'),(docx(),'p.pdf'),(docx(['Система ODR Tracker']),'a.docx'),(b'%PDF-x','x.pdf')]:
            with self.assertRaises(InputError):policy.preview(payload,name)
        fields=policy.preview(docx(),'a.docx')['fields']
        for field,value in [('date','2027-02-31'),('base_km',-2),('brake_months',True),
                            ('load_note','a'*121),('base_ref','\0')]:
            with self.assertRaises(InputError):policy.validate({**fields,field:value})

    def test_storage_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(policy,'ROOT',Path(tmp)):
            old=policy.state()
            raw=docx()
            fields=policy.preview(raw,'p.docx')['fields']
            saved=policy.replace(old,raw,'p.docx',fields)
            self.assertEqual(saved,policy.state())
            self.assertEqual(policy.source(saved['current']).read_bytes(),raw)
            self.assertEqual(policy.restore(saved)['current'],policy.DEFAULT)
            self.assertEqual(policy.restore(policy.state()),saved)
            for k in range(2):
                policy.replace(policy.state(),raw,'version.docx',{**fields,'base_km':44444+k})
            self.assertEqual(len(list(Path(tmp).glob('*.docx'))),2)
            self.assertEqual(policy.restore(policy.state())['current']['base_km'],44444)

    def test_pdf_uses_confirmed_terms_only(self):
        r=Report(SAMPLE)
        config=policy.preview(docx(),'p.docx')['fields']
        config.update(id='b'*32,base_km=50000,brake_km=200,decision_note='Проверить заключение эксперта.')
        data=generate(r,'test.pdf',config)
        text=subprocess.check_output(['pdftotext','-layout','-','-'],input=data).decode()
        self.assertEqual(text.count('02.03.2027'),5)
        self.assertNotIn('01.04.2026',text)
        self.assertNotIn('4.3.1',text)
        self.assertIn('8.1 «д»',text)
        self.assertIn('Проверить заключение эксперта.',text)
        self.assertIn('осталось 49 769,0 км',' '.join(text.split()))
        self.assertIn('превышение 31,0 км',' '.join(text.split()))
        self.assertIn('+0,8 т (112,5%)',' '.join(text.split()))
        self.assertEqual(len(r.over),1)
