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

    def test_calendar_and_missing_trip_fields(self):
        data=SAMPLE.replace('100.0 120.0 87 50.1 12.4 12.4 34.0 1.65','100.0 120.0 87 50.1 1.65')
        data=data.replace('0.0 100.0 96 62.5 35.6 12.8 35.2 1.35','0.0 ---').replace('0:00 1:45 5 0.05 0 0 0','0:00 ---')
        data=data.replace('5:00 0:20','2026-03-20 05:00 0:20')
        r=Report(data)
        self.assertEqual(len(r.rows),3)
        self.assertIsNone(r.rows[0].ab)
        self.assertIsNone(r.rows[1].high)
        self.assertEqual(len(r.valid),1)
        self.assertIsNone(r.pair(r.events[0]))
        r=Report(data.replace('5:05','2026-03-20 05:05'))
        self.assertEqual(r.pair(r.events[0]).no,3)
        self.assertIn('20.03.2026 05:00',r.csv().decode('utf-8-sig'))
        self.assertEqual(len(outputtext(r)),5)

    def test_unavailable_mass_and_histograms(self):
        text=SAMPLE.replace('35.6 12.8 35.2 ', '').replace('12.4 12.4 34.0 ', '').replace('36.0 36.0 36.0 ','')
        text=text.replace('32t)','32t)\nНагрузка и путь\n0 - 10 100\n110 - 120 31\nКол-во торможений / управляющее давление pm\n0 - 1 11\n> 1 3')
        r=Report(text)
        self.assertFalse(r.valid)
        self.assertEqual((r.hist_km,r.hist_brakes),(131,14))
        self.assertEqual(r.counter,1)
        pages=outputtext(r)
        self.assertIn('Доступно 0 максимумов',' '.join(pages[1].split()))
        self.assertIn('110–120%',pages[1])
        self.assertNotIn('0,0% перегрузок',pages[0])
        self.assertIn('без отбора по нагрузке',pages[2])

    def test_threshold_speed_and_missing_measurements(self):
        for speed,mass,n in [('90','35.9',0),('91','35.2',0),('91','35.3',1)]:
            r=Report(SAMPLE.replace('62 1.65 35.9',f'{speed} 1.65 {mass}'))
            self.assertEqual(len(r.fast_events),n)
        r=Report(SAMPLE.replace('62 1.65 35.9','221.5 93 1.65'))
        self.assertEqual(len(r.events),1)
        self.assertEqual(r.events[0].speed,93)
        self.assertFalse(r.pairs)
        self.assertIsNone(r.events[0].load)
        self.assertEqual(len(outputtext(r)),5)

    def test_sensor_intervals_and_code_coverage(self):
        data=SAMPLE.replace('Модель ТС','Номер устройства 480 102 066 0\nМодель ТС')
        r=Report(data+'\n69.04 -\n220.1 220.4 0.00 0.00 0.00\n2\n5:01 5:02 10 35.7 7.5 24.0')
        self.assertEqual(r.focus.no,2)
        self.assertIn('№ 3',r.diagnostic_position(r.focus))
        self.assertIn('датчик',r.meaning(r.focus))
        self.assertEqual(r.sensor_stats(r.focus),('0 из 2 (0,0%)','нет данных'))
        self.assertIn('датчик',r.diagnostics_csv().decode('utf-8-sig'))
        self.assertEqual(len(outputtext(r)),5)

    def test_embedded_csv_and_precision(self):
        import tempfile
        from pathlib import Path
        from odr import time_share
        self.assertEqual(time_share(3,91954),'<0,01%')
        self.assertEqual(time_share(0,91954),'0,0%')
        r=Report(SAMPLE.replace('Регулир. ABS','=1+2'))
        self.assertIn("'=1+2",r.events_csv().decode('utf-8-sig'))
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'report.pdf'
            p.write_bytes(generate(r,'Example.pdf'))
            subprocess.run(['pdfdetach','-saveall','-o',folder,str(p)],check=True)
            for name,data in r.attachments().items():
                self.assertEqual(data,(Path(folder)/name).read_bytes())

    def test_very_dense_report(self):
        data=SAMPLE.split('0.0 100.0')[0].replace('рейсы) 3','рейсы) 600')
        for i in range(600):
            low='36.0' if i<135 else '15.0'
            high=f'{36+i%35/10:.1f}' if i<203 else '30.0'
            data+=f'{10*i} 10 {82+i%19} 60 18.5 {low} {high} 1.75\n{i+1}\n{i}:00 0:50 6 0.01 {i%4} 0 0\n'
        r=Report(data)
        self.assertEqual((len(r.over),len(r.steady)),(203,135))
        pages=outputtext(r)
        self.assertEqual(len(pages),5)
        self.assertIn('выше 35,2 т в 135', ' '.join(pages[2].split()))
        self.assertIn('Ниже — все m > T.', ' '.join(pages[2].split()))
        self.assertNotIn('Показаны самые высокие значения',pages[1])

    def test_reference_pdf_fonts_headers_and_table_positions(self):
        import xml.etree.ElementTree as ET
        data=generate(Report(SAMPLE),'Example.pdf')
        fonts=subprocess.check_output(['pdffonts','-'],input=data).decode()
        for font in ['Roboto-Bold','Roboto-Regular']:
            line=next(row for row in fonts.splitlines() if font in row)
            self.assertIn('yes yes yes',' '.join(line.split()))
        self.assertNotIn('Inter-',fonts)
        xml=subprocess.check_output(['pdftotext','-bbox','-','-'],input=data)
        pages=ET.fromstring(xml).findall('.//{*}page')
        self.assertEqual(len(pages),5)
        for i,page in enumerate(pages):
            words=page.findall('.//{*}word')
            self.assertAlmostEqual(float(page.attrib['width']),595.276,places=2)
            self.assertAlmostEqual(float(page.attrib['height']),841.89,places=2)
            def x(word):
                return float(next(w for w in words if w.text==word).attrib['xMin'])
            self.assertAlmostEqual(x('VIN'),254,places=1)
            self.assertAlmostEqual(x('WABCO'),111,places=1)
            if i==0:
                for word,pos in [('Показатель',33.5),('Что',129.55),('Где',407.69)]:
                    self.assertAlmostEqual(x(word),pos,delta=.1)
            if i==1:
                for word,pos in [('Нормативные',33.5),('Допустимая',163.57),('Фактические',375.67)]:
                    self.assertAlmostEqual(x(word),pos,delta=.1)
            for w in words:
                self.assertGreater(float(w.attrib['xMin']),22)
                self.assertLess(float(w.attrib['xMax']),573)
                y=float(w.attrib['yMin'])
                self.assertTrue(y>796 or float(w.attrib['yMax'])<790)

    def test_reference_pdf_sections_and_conclusions(self):
        pages=[' '.join(pg.split()) for pg in outputtext(Report(SAMPLE))]
        sections=[
            ['Основные наблюдения','Нагрузка по порядку рейсов','Полнота данных'],
            ['Нагрузка на оси','Допустимая перегрузка (110%)','Реестр превышений','+0,8 т (112,5%)'],
            ['Максимумы в одном рейсе','Минимальная нагрузка в рейсе','Одновременные замеры'],
            ['Питающее давление','Среднее управляющее давление за рейс','Срабатывания ABS','Сравнение по нагрузке'],
            ['Журнал диагностики','Код и длительность','Гарантия САТ','Что проверить и почему']]
        for page,terms in zip(pages,sections):
            for text in terms:self.assertIn(text,page)
        self.assertIn('Два пика в строке могли быть достигнуты в разное время.',pages[2])
        self.assertIn('В журналах нет одновременного замера',pages[2])
        paired=Report(SAMPLE.replace('62 1.65 35.9','95 1.65 35.9'))
        self.assertIn('95 км/ч при 35,9 т',' '.join(outputtext(paired)[2].split()))
        self.assertIn('По ODR решение об отказе не принимается.',pages[4])

    def test_reference_trip_number_ranges_and_threshold(self):
        from odr import ranges
        self.assertEqual(ranges([2,4,5,7,8,9]),'2, 4–5, 7–9')
        report=Report(SAMPLE.replace('36.0 36.0 36.0','35.2 35.2 35.2'))
        pages=outputtext(report)
        self.assertNotIn('Реестр превышений',pages[1])
        self.assertIn('Превышений нет.',' '.join(pages[1].split()))
        self.assertNotIn('все сохранённые замеры выше порога',pages[2])
