"""Synthetic ODR-like fixture. No customer files required."""
import io
import unittest
import subprocess
from decimal import Decimal
from reportlab.pdfgen.canvas import Canvas
from report import generate
from odr import Report,readpdf,InputError

SAMPLE="""Система ODR Tracker
Модель ТС DEMO
Идентиф. № ТС DEMOTRAILER000001
Дата считывания 2026-05-04
Общий пробег 231.0 km
Для обраб. данных с учетом времени работы 8:32
Всего поездок (рейсов) 3
Обработанные поездки (рейсы) 3
Количество торможений 510.0 1/10000км 16
Езда с перегрузкой 47.0 1/10000км 1
Общее пройд. расст. /общая осевая нагрузка (100% = 32t)
Время / питающее давление
0.0 - 4.5 0:05
7.5 - 8.0 7:00
\fПоездок:
Количество торможений RSS ABS
0.0 100.0 96 62.5 35.6 12.8 35.2 1.35
1
0:00 1:45 5 0.05 0 0 0
100.0 120.0 87 50.1 12.4 12.4 34.0 1.65
2
2:00 2:30 7 0.07 1 0 0
220.0 11.0 94 61.2 36.0 36.0 36.0 1.20
3
5:00 0:20 4 0.04 3 0 0
\fСобытия:
1 Регулир. ABS
221.4 62 1.65 35.9
1
5:05
\fСобытия при диагностике:
69.04 -
219.9 220.0 1.95 1.95 1.55 1.65
1
4:55 4:58 1 7.20 27.65"""

def samplepdf():
    stream=io.BytesIO()
    c=Canvas(stream,pagesize=(600,840))
    for page in SAMPLE.split('\f'):
        c.setFont('I',9)
        for i,line in enumerate(page.splitlines()):
            c.drawString(40,790-19*i,line)
        c.showPage()
    c.save()
    return stream.getvalue()

def outputtext(r):
    payload=generate(r,'Example.pdf')
    text=subprocess.run(['pdftotext','-layout','-','-'],input=payload,capture_output=True,check=True).stdout.decode()
    return [p.strip() for p in text.split('\f') if p.strip()]

class Tests(unittest.TestCase):
    def test_numeric(self):
        r=readpdf(samplepdf())
        self.assertEqual(r.base,Decimal('32'))
        self.assertEqual(r.n,3)
        self.assertEqual([x.no for x in r.steady],[3])
        self.assertEqual([x.no for x in r.over],[3])
        self.assertEqual([x.no for x in r.special],[1])
        self.assertEqual(r.excess(r.over[0].high),'+0,8 т (112,5%)')
        self.assertEqual(r.pair(r.events[0]).no,3)
        self.assertEqual(len(r.csv().splitlines()),4)
        self.assertEqual(r.codes[0].start,295)
        self.assertEqual(len(r.air),2)
        pages=outputtext(r)
        self.assertEqual(len(pages),5)
        for page in pages:
            self.assertIn('DEMOTRAILER000001',page)
            self.assertIn('04.05.2026',page)
    def test_no_base(self):
        for text in (SAMPLE.replace('32t','none'), SAMPLE+'\nОбщая осевая нагрузка (100% = 18 т)'):
            r=Report(text)
            self.assertIsNone(r.base)
            self.assertFalse(r.over)
            self.assertTrue(r.warnings)
            self.assertEqual(len(outputtext(r)),5)
    def test_kg_and_zero_overloads(self):
        r=Report(SAMPLE.replace('32t','36000 kg'))
        self.assertEqual(r.base,36)
        self.assertFalse(r.over)
        self.assertEqual(len(outputtext(r)),5)
    def test_invalid(self):
        with self.assertRaises(InputError):readpdf(b'not a PDF')
        with self.assertRaises(InputError):Report('unrelated')
        with self.assertRaises(InputError):Report(SAMPLE.replace('\n3\n','\n1\n'))
    def test_partial(self):
        r=Report(SAMPLE.replace('12.4 12.4 34.0','12.4 12.4 ---'))
        self.assertEqual(len(r.valid),2)
        self.assertTrue(r.warnings)
        self.assertEqual(len(outputtext(r)),5)
    def test_empty(self):
        r=Report('Система ODR Tracker\nОбработанные поездки (рейсы) 0')
        self.assertEqual(len(outputtext(r)),5)
    def test_many(self):
        many=SAMPLE.split('0.0 100.0')[0].replace('рейсы) 3','рейсы) 440')
        for n in range(1,441):
            many+=f'{10*n} 10 {82+n%22} 60 35.5 35.5 {36+n%25/10} 1.20\n{n}\n{n}:00 0:50 6 0.01 {n%4} 0 0\n'
        r=Report(many)
        self.assertEqual(len(r.over),440)
        self.assertEqual(len(outputtext(r)),5)
