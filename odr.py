"""Чтение текстовой выгрузки ODR Tracker. Все расчёты массы — Decimal."""
import csv
import io
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal as D, ROUND_HALF_UP
from itertools import groupby

class InputError(ValueError):
    pass

def fmt(x, digits=1):
    if x is None:
        return '—'
    x = D(str(x)).quantize(D(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    return f'{x:,.{digits}f}'.replace(',', '\xa0').replace('.', ',')

def percent(n,total):
    return fmt(D(n)*100/D(total))+'%' if total else '—'

def tons(v):
    if v is None:
        return '—'
    return fmt(v, max(1,-v.normalize().as_tuple().exponent))

def clock(s):
    if not s:
        return None
    h,m=map(int,s.split(':'))
    return h*60+m if 0<=m<60 else None

def hours(m):
    return f'{m//60} ч {m%60:02} мин' if m is not None else '—'

def ranges(numbers):
    out=[]
    for _,g in groupby(enumerate(sorted(set(numbers))),lambda z:z[1]-z[0]):
        ids=[t[1] for t in g]
        out.append(f'{ids[0]}–{ids[-1]}' if len(ids)>2 else ', '.join(map(str,ids)))
    return ', '.join(out) or '—'

def ids(rows):
    return ranges(t.no for t in rows)

def series(rows):
    seq=[list(g) for _,g in groupby(enumerate(rows),lambda r:r[1].no-r[0])]
    mx=max(map(len,seq),default=0)
    return mx,[g for g in seq if len(g)==mx]

@dataclass(frozen=True)
class Trip:
    no:int
    odo:D
    km:D
    speed:D
    start:D|None
    low:D|None
    high:D|None
    pressure:D|None
    when:int
    duration:int
    brakes:int
    ab:int
    page:int

@dataclass(frozen=True)
class Code:
    name:str
    km:D
    start:int
    end:int|None
    page:int

@dataclass(frozen=True)
class Event:
    no:int
    km:D
    speed:D
    load:D
    time:int
    kind:str
    page:int

N=r'\d{1,9}(?:[.,]\d{1,4})?'
H=r'\d{1,8}:\d\d'
NA={'-','–','—','---','n/a','N/A'}
def dec(x):
    return D(x.replace(',','.')) if x and re.fullmatch(N,x) else None

def matches(pat,s):
    return re.findall(pat,s,re.I|re.M)

def first(pat,s,default=''):
    m=re.search(pat,s,re.I|re.M)
    return m[1].strip() if m else default

def asdate(raw):
    for form in ('%Y-%m-%d','%d.%m.%Y','%d/%m/%Y'):
        try:
            return datetime.strptime(raw,form).strftime('%d.%m.%Y')
        except ValueError:
            pass
    return ''

def readpdf(raw):
    if not raw.startswith(b'%PDF-'):
        raise InputError('Нужен PDF, экспортированный из WABCO ODR Tracker.')
    try:
        p=subprocess.run(['pdftotext','-layout','-enc','UTF-8','-','-'],input=raw,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=27)
    except subprocess.TimeoutExpired:
        raise InputError('Чтение заняло слишком много времени. Проверьте PDF.')
    if p.returncode:
        raise InputError('PDF повреждён или защищён паролем. Сохраните открытый PDF из ODR Tracker.')
    if len(p.stdout)>14_000_000:
        raise InputError('Слишком большой объём текста в PDF.')
    text=p.stdout.decode('utf-8','replace')
    if len(text.strip())<80:
        raise InputError('В PDF нет читаемого текста. Загрузите исходную выгрузку WABCO, а не скан.')
    return Report(text)

def trip(lines,i,pg):
    if i<1 or i+1>=len(lines):
        return None
    a,b,c=lines[i-1].split(),lines[i].split(),lines[i+1].split()
    if len(a)!=8 or len(b)!=1 or not re.fullmatch(r'\d{1,6}',b[0]) or len(c)<5:
        return None
    if not all(re.fullmatch(H,t) for t in c[:2]) or not all(t.isdigit() for t in (c[2],c[4])):
        return None
    if not all(dec(t)!=None or t in NA for t in a):
        return None
    odo,km,speed,avg,start,low,high,pressure=map(dec,a)
    when,duration=map(clock,c[:2])
    if None in (odo,km,speed,when,duration) or speed>300:
        return None
    if high is not None and low is not None and low>high:
        raise InputError(f'На стр. {pg} минимум выше максимума. Проверьте рейс № {b[0]} в ODR.')
    return Trip(int(b[0]),odo,km,speed,start,low,high,pressure,when,duration,int(c[2]),int(c[4]),pg)

class Report:
    def __init__(self,text):
        pages=['\n'.join(' '.join(t.strip().split()) for t in page.splitlines() if t.strip()) for page in text.split('\f')]
        head='\n'.join(pages[:3])
        if not re.search(r'ODR[ -]?Tracker',head,re.I):
            raise InputError('Не найден заголовок ODR Tracker. Нужен полный исходный отчёт WABCO с первой страницей.')
        if sum(bool(re.search(r'ODR[ -]?Tracker',pg,re.I) and re.search(r'Идент|Vehicle ID',pg,re.I)) for pg in pages)>1:
            raise InputError('Обнаружено несколько выгрузок. Загрузите один отчёт за раз.')
        self.model=first(r'^(?:Модель ТС|Vehicle model|Vehicle type)\s+([\w .-]{1,32})$',head) or first(r'(?:Тип ТС|Vehicle type) +([\w.-]{1,32})',head)
        vins=set(matches(r'(?:Идент(?:иф)?\.?\s*№\s*ТС|vehicle id(?:entification)?(?: no\.?)?|\bVIN)\s*:?\s*([A-Z0-9]{17})\b',head))
        if len(vins)>1:
            raise InputError('В выгрузке несколько VIN. Проверьте исходный файл.')
        self.vin=next(iter(vins),'')
        self.date=asdate(first(r'(?:Дата считывания|Readout date|Date of readout)\s*:?\s*([\d./-]{8,10})(?: |$)',head) or first(r'(?:Дата сост|Creation date|Date of creation)[.: ]+([\d./-]{8,10})',head))
        self.odo=dec(first(r'(?:Общий пробег|Total (?:distance|mileage))\s+('+N+r')\s*(?:km|км)',head))
        self.hours=clock(first(r'(?:с учетом времени работы|operating (?:time|hours))\s+('+H+r')',head))
        def count(pat):
            x=first('(?:'+pat+r')[^\n]*?\s(\d{1,9})$',head)
            return int(x) if x else None
        self.n=count(r'Обработанные поездки|(?:Processed|Evaluated) (?:trips|journeys)|Trips (?:processed|evaluated)')
        self.total=count(r'Всего поездок|Total (?:number of )?(?:trips|journeys)')
        self.brakes=count(r'^Количество торможений\s+\d|^Number of (?:brakings|brake applications)')
        self.counter=count(r'Езда с перегрузкой|Drives with overload|Trips with overload')
        self.part=first(r'(?:Номер устройства|№ дет. WABCO|Device number)\s+([0-9 ]{10,15})',head).replace(' ','')
        self.tebs=bool(re.search(r'\bTEBS[ -]?E\b',head,re.I) or self.part=='4801020630')
        bases=set()
        self.rows=[];self.codes=[];self.events=[];self.air=[];self.sources={'main':{1},'trips':set(),'load':set(),'diag':set(),'events':set(),'air':set()}
        self.warnings=[]
        for pg,page in enumerate(pages,1):
            lines=page.splitlines()
            for v,unit in matches(r'(?:общая осевая нагрузка|нагрузка на агрегат|total axle load|aggregate load|axle unit load|bogie load)\s*\(\s*100\s*%\s*=\s*('+N+r')\s*(kg|кг|t|т)\s*\)',page):
                mass=dec(v)/(1000 if unit.lower() in ('kg','кг') else 1)
                if mass>0:
                    bases.add(mass);self.sources['load'].add(pg)
            if matches(r'Значения ODR|ODR values',page):
                self.sources['main'].add(pg)
            if 'ABS' in page and matches(r'поездок|рейс|trips?|journeys?|RSS',page):
                for i in range(len(lines)):
                    t=trip(lines,i,pg)
                    if t:
                        self.rows.append(t);self.sources['trips'].add(pg)
            if matches(r'питающее давление|supply pressure',page):
                for v,w,t in matches(r'^('+N+r')\s*[-–]\s*('+N+r')\s+('+H+r')$',page):
                    if clock(t) is not None and dec(w)<=25:
                        self.air.append((dec(v),dec(w),clock(t)));self.sources['air'].add(pg)
            diagnostic=bool(matches(r'События при диагностике|diagnostic events|events during diagnostics',page))
            events=bool(matches(r'^События\s*:?$|^Events\s*:?$',page))
            if diagnostic or events:
                self.sources['diag' if diagnostic else 'events'].add(pg)
                for i in range(2,len(lines)-1):
                    if not lines[i].isdigit():continue
                    a=lines[i-1].split(); b=lines[i+1].split()
                    if not a or dec(a[0]) is None or not re.fullmatch(H,b[0]) or clock(b[0]) is None:continue
                    if diagnostic:
                        code=first(r'^(\d{1,5}[.]\d{1,3})\b',lines[i-2])
                        if code:
                            self.codes.append(Code(code,dec(a[0]),clock(b[0]),clock(b[1]) if len(b)>1 and re.fullmatch(H,b[1]) else None,pg))
                    elif len(a) in (4,5) and all(dec(z)!=None for z in a) and a[-3].isdigit():
                        self.events.append(Event(int(lines[i]),dec(a[0]),dec(a[-3]),dec(a[-1]),clock(b[0]),lines[i-2][:70],pg))
        if not self.rows and self.n!=0:
            raise InputError('Таблица рейсов не распознана. Выберите полную текстовую выгрузку ODR Tracker с разделом «Поездок».')
        if len(self.rows)>5000:raise InputError('В выгрузке свыше 5 000 рейсов. Выберите более короткий период.')
        self.rows.sort(key=lambda t:t.no)
        if len(set(t.no for t in self.rows))!=len(self.rows):
            raise InputError('Номера рейсов повторяются. Проверьте, что загружена одна выгрузка.')
        self.base=next(iter(bases)) if len(bases)==1 else None
        self.limit=self.base*D('1.10') if self.base else None
        self.valid=[t for t in self.rows if t.high is not None] if self.base else []
        self.over=[t for t in self.valid if t.high>self.limit]
        self.under=[t for t in self.valid if t.high<=self.limit]
        self.steady=[t for t in self.over if t.low is not None and t.low>self.limit]
        self.speed=[t for t in self.over if t.speed>90]
        self.special=[t for t in self.under if t.start!=None and t.start>self.limit]
        if not self.base:self.warnings.append('Настройка 100% отсутствует или неоднозначна. Перегрузка не рассчитана.')
        if self.n!=len(self.rows):self.warnings.append(f'Распознано {len(self.rows)} рейсов. В сводке — {self.n if self.n is not None else "нет числа"}.')
        if self.base and len(self.rows)!=len(self.valid): self.warnings.append(f'Без максимума нагрузки — {len(self.rows)-len(self.valid)} рейсов.')
        if not self.vin:self.warnings.append('VIN не найден.')
        if not self.date:self.warnings.append('Дата считывания не найдена.')
        if not self.model:self.warnings.append('Модель не найдена.')
    def pair(self,e):
        candidates=[t for t in self.rows if t.odo<=e.km<=t.odo+t.km and t.when<=e.time<=t.when+t.duration]
        return candidates[0] if len(candidates)==1 else None
    def excess(self,v):
        if self.limit is None or v is None or v<=self.limit:return '—'
        return f'+{fmt(v-self.limit)} т ({percent(v,self.base)})'
    def csv(self):
        buf=io.StringIO()
        out=csv.writer(buf,delimiter=';')
        out.writerow(['Рейс','Одометр, км','Путь, км','Макс. км/ч','Начало, т','Мин., т','Макс., т','100%, т','110%, т','Сверх 110%, т','Пик от базы, %','Среднее управление, бар','Торможения','ABS','Стр. ODR'])
        for t in self.rows:
            ok=t.high is not None and self.base is not None
            raw=[t.no,t.odo,t.km,t.speed,t.start,t.low,t.high,self.base,self.limit,max(0,t.high-self.limit) if ok else None,fmt(100*t.high/self.base) if ok else None,t.pressure,t.brakes,t.ab,t.page]
            out.writerow(['' if v is None else str(v).replace('.',',').replace('\xa0','') for v in raw])
        return buf.getvalue().encode('utf-8-sig')
