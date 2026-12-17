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

def time_share(minutes,total):
    if not total:return '—'
    if minutes and D(minutes)*10000<total:return '<0,01%'
    if minutes and D(minutes)*1000<total:return fmt(D(minutes)*100/total,2)+'%'
    return percent(minutes,total)

def hhmm(minutes):
    return f'{minutes//60}:{minutes%60:02}' if minutes is not None else ''

def stamp(minutes,calendar):
    if minutes is None:return ''
    if calendar:return datetime.fromordinal(minutes//1440).strftime('%d.%m.%Y')+' '+hhmm(minutes%1440).zfill(5)
    return hhmm(minutes)

def time_kind(calendar):
    return 'Дата и время' if calendar else 'Наработка, ч:мин'

def total(rows,field):
    values=[v for t in rows if (v:=getattr(t,field)) is not None]
    return sum(values) if values else None

def trip_count(n):
    word='рейсов' if 11<=n%100<=14 else {1:'рейс',2:'рейса',3:'рейса',4:'рейса'}.get(n%10,'рейсов')
    return f'{n} {word}'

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
        out.append(f'{ids[0]}–{ids[-1]}' if len(ids)>=2 else ', '.join(map(str,ids)))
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
    km:D|None
    speed:D|None
    start:D|None
    low:D|None
    high:D|None
    pressure:D|None
    when:int
    duration:int|None
    brakes:int|None
    ab:int|None
    page:int
    calendar:bool=False

@dataclass(frozen=True)
class Code:
    name:str
    km:D
    start:int
    end:int|None
    page:int
    no:int
    end_km:D|None
    speed:D|None
    load:D|None
    air:D|None
    message:str
    calendar:bool=False

    @property
    def time(self):
        return self.start

@dataclass(frozen=True)
class Event:
    no:int
    km:D
    speed:D|None
    load:D|None
    time:int
    kind:str
    page:int
    end:int|None
    end_km:D|None
    pressure:D|None
    calendar:bool=False

    @property
    def paired(self):
        return self.speed is not None and self.load is not None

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

def histogram(lines,heading,timed=False):
    """Read one continuous histogram and stop before adjacent sections."""
    for i,line in enumerate(lines):
        if not re.search(heading,line,re.I):continue
        bins=[]
        for j,row in enumerate(lines[i+1:]):
            m=re.fullmatch(r'('+N+r')\s*[-–]\s*('+N+r')\s+('+(H if timed else N)+r')',row)
            if m:
                v=clock(m[3]) if timed else dec(m[3])
                if v is not None:bins.append((dec(m[1]),dec(m[2]),v))
            elif not timed and (m:=re.fullmatch(r'>\s*('+N+r')\s+('+N+r')',row)):
                bins.append((dec(m[1]),None,dec(m[2])))
            elif bins or j:break
        return bins
    return []

def read_stamp(tokens):
    if not tokens:return None,False,tokens
    date=asdate(tokens[0]) if '-' in tokens[0] or '.' in tokens[0] or '/' in tokens[0] else ''
    index=1 if date else 0
    if len(tokens)<=index or not re.fullmatch(H,tokens[index]):return None,False,tokens
    minutes=clock(tokens[index])
    if minutes is None:return None,False,tokens
    if date:
        if minutes>=1440:return None,False,tokens
        minutes+=datetime.strptime(date,'%d.%m.%Y').toordinal()*1440
    return minutes,bool(date),tokens[index+1:]

def safe_text(value):
    # Only free-form text comes from the source PDF.
    return "'"+value if value.lstrip().startswith(('=', '+', '-', '@')) else value

def write_csv(header,rows):
    buf=io.StringIO()
    out=csv.writer(buf,delimiter=';')
    out.writerow(header)
    def cell(value):
        if value is None or value=='':return 'Нет данных в выгрузке'
        if isinstance(value,D):return format(value,'f').replace('.',',')
        return value
    for row in rows:out.writerow([cell(v) for v in row])
    return buf.getvalue().encode('utf-8-sig')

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
    if i<1 or i+1>=len(lines) or not re.fullmatch(r'\d{1,6}',lines[i]):
        return None
    a=lines[i-1].split()
    if not a or dec(a[0]) is None:return None
    when,calendar,c=read_stamp(lines[i+1].split())
    if when is None or not c:return None
    no=int(lines[i])
    if len(a)==2 and a[1] in NA and len(c)==1 and c[0] in NA:
        # ODR sometimes keeps only the start odometer and the time.
        return Trip(no,dec(a[0]),None,None,None,None,None,None,when,None,None,None,pg,calendar)
    if len(a)==5:a=a[:4]+['---']*3+a[4:]
    if len(a)!=8 or not all(dec(t) is not None or t in NA for t in a):return None
    odo,km,speed,avg,start,low,high,pressure=map(dec,a)
    duration=None
    if re.fullmatch(H,c[0]) or c[0] in NA:
        duration=clock(c[0]) if c[0] not in NA else None
        c=c[1:]
    if len(c)<3 or not all(re.fullmatch(r'\d{1,9}',t) or t in NA for t in (c[0],c[2])):return None
    if speed is not None and speed>300:return None
    if high is not None and low is not None and low>high:
        raise InputError(f'На стр. {pg} минимум выше максимума. Проверьте рейс № {no} в ODR.')
    return Trip(no,odo,km,speed,start,low,high,pressure,when,duration,
                int(c[0]) if c[0].isdigit() else None,int(c[2]) if c[2].isdigit() else None,pg,calendar)

def journals(lines,layout,diagnostic,pg):
    # With a blank final odometer, the next visible column is pressure.
    boundary=next((line.lower().index('пневматич') for line in layout
                   if 'пневматич' in line.lower() and 'конец' in line.lower()),None)
    for i in range(2,len(lines)-1):
        if not re.fullmatch(r'\d{1,9}',lines[i]):continue
        a=lines[i-1].split()
        if not a or dec(a[0]) is None:continue
        start,calendar,rest=read_stamp(lines[i+1].split())
        if start is None:continue
        end,dated,values=read_stamp(rest)
        if end is not None and dated!=calendar:end=None
        number=int(lines[i])
        if diagnostic:
            code=first(r'^(\d{1,5}[.]\d{1,3})\b',lines[i-2])
            if not code:continue
            end_km=None
            if len(a)>1:
                col=list(re.finditer(r'\S+',layout[i-1]))[1].start()
                if (col<boundary if boundary is not None else end is not None):end_km=dec(a[1])
            speed=load=air=None
            if len(values) in (3,4) and values[0].isdigit():
                speed,air=dec(values[0]),dec(values[-2])
                if len(values)==4:load=dec(values[1])
            msg=lines[i-2][len(code):].strip()
            yield Code(code,dec(a[0]),start,end,pg,number,end_km,speed,load,air,
                       '' if msg in NA else msg[:160],calendar)
        elif re.match(r'^\d+\s',lines[i-2]):
            # The integer speed field is between the odometer(s) and pressure.
            # ODR may omit the end mileage even when the end time is present.
            pos=1 if len(a)>=3 and a[1].isdigit() and len(a)<5 else 2
            known=len(a) in (pos+2,pos+3) and a[pos].isdigit()
            yield Event(number,dec(a[0]),dec(a[pos]) if known else None,
                        dec(a[pos+2]) if known and len(a)==pos+3 else None,start,lines[i-2][:100],
                        pg,end,dec(a[1]) if known and pos==2 else None,
                        dec(a[pos+1]) if known else None,calendar)

class Report:
    def __init__(self,text):
        raw_pages=text.split('\f')
        pages=['\n'.join(' '.join(t.strip().split()) for t in page.splitlines() if t.strip()) for page in raw_pages]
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
        self.tebs=bool(re.search(r'\bTEBS[ -]?E\b',head,re.I) or self.part in ('4801020630','4801020340','4801020660'))
        bases=set()
        self.rows=[];self.codes=[];self.events=[];self.air=[];self.sources={'main':{1},'trips':set(),'load':set(),'diag':set(),'events':set(),'air':set()}
        self.warnings=[]
        self.sources.update(hist=set(),speed=set(),comparison=set())
        self.load_bins=[];self.speed_bins=[]
        self.page_count=sum(bool(p) for p in pages)
        self.hist_km=self.hist_brakes=None
        for pg,page in enumerate(pages,1):
            lines=page.splitlines()
            if matches(r'Срав[.] долговр[.]/кратковр|long.term/short.term',page):
                self.sources['comparison'].add(pg)
            for v,unit in matches(r'(?:общая осевая нагрузка|нагрузка на агрегат|total axle load|aggregate load|axle unit load|bogie load)\s*\(\s*100\s*%\s*=\s*('+N+r')\s*(kg|кг|t|т)\s*\)',page):
                mass=dec(v)/(1000 if unit.lower() in ('kg','кг') else 1)
                if mass>0:
                    bases.add(mass);self.sources['load'].add(pg)
            if matches(r'Значения ODR|ODR values',page):
                self.sources['main'].add(pg)
            km=histogram(lines,r'^(?:Общее пройд\. расст\.|Total distance)\s*/\s*(?:общая осевая нагрузка|total axle load)')
            brakes=histogram(lines,r'^(?:Кол-во торможений|Number of brakings)\s*/\s*(?:управляющее давление|control pressure)')
            if km or brakes:self.sources['hist'].add(pg)
            if km:
                self.load_bins=km
                self.hist_km=sum(v for _,_,v in km)
            if brakes:self.hist_brakes=sum(v for _,_,v in brakes)
            timed=histogram(lines,r'^(?:Время|Time)\s*/\s*(?:скорость|speed)',True)
            if timed:
                self.speed_bins=timed
                self.sources['speed'].add(pg)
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
                layout=[line for line in raw_pages[pg-1].splitlines() if line.strip()]
                journal=self.codes if diagnostic else self.events
                journal.extend(journals(lines,layout,diagnostic,pg))
                if len(journal)>5000:raise InputError('В журнале свыше 5 000 записей. Сократите период выгрузки.')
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
        self.missing=[t for t in self.rows if t.high is None]
        self.speeds=[t for t in self.rows if t.speed is not None]
        self.pressures=[t for t in self.rows if t.pressure is not None]
        self.abs_rows=[t for t in self.rows if t.ab is not None]
        self.speed=[t for t in self.over if t.speed is not None and t.speed>90]
        self.lamps=[e for e in self.events if 'ламп' in e.kind.lower() or 'lamp' in e.kind.lower()]
        self.sensors=[d for d in self.codes if self.tebs and d.name in ('69.04','69.12')]
        self.diag_pairs=[d for d in self.codes if d.speed is not None and d.load is not None]
        self.special=[t for t in self.under if t.start!=None and t.start>self.limit]
        self.inconsistent=[t for t in self.rows if t.start is not None and t.high is not None and t.start>t.high]
        self.pairs=[e for e in self.events if e.paired]
        self.loaded_events=[e for e in self.pairs if self.limit and e.load>self.limit]
        self.fast_events=[e for e in self.loaded_events if e.speed>90]
        self.gaps=sum(b.no-a.no-1 for a,b in zip(self.rows,self.rows[1:]))
        if self.gaps:self.warnings.append(f'Пропущено номеров внутри последовательности рейсов — {self.gaps}.')

        self.focus=max(self.sensors or self.codes,key=lambda d:(d.km,d.start),default=None)
        if not self.base:self.warnings.append('Настройка 100% отсутствует или неоднозначна. Перегрузка не рассчитана.')
        if self.n!=len(self.rows):self.warnings.append(f'Распознано {len(self.rows)} рейсов. В сводке — {self.n if self.n is not None else "нет числа"}.')
        if self.base and len(self.rows)!=len(self.valid): self.warnings.append(f'Без максимума нагрузки — {len(self.rows)-len(self.valid)} рейсов.')
        if not self.vin:self.warnings.append('VIN не найден.')
        if not self.date:self.warnings.append('Дата считывания не найдена.')
        if not self.model:self.warnings.append('Модель не найдена.')
    def pair(self,e):
        candidates=[t for t in self.rows if t.calendar==e.calendar and t.km is not None and t.duration is not None
                    and t.odo<=e.km<=t.odo+t.km and t.when<=e.time<=t.when+t.duration]
        return candidates[0] if len(candidates)==1 else None
    def excess(self,v):
        if self.limit is None or v is None or v<=self.limit:return '—'
        return f'+{tons(v-self.limit)} т ({percent(v,self.base)})'

    def diagnostic_position(self,d):
        """Require both the odometer and elapsed operating time to agree."""
        inside=self.pair(d)
        if inside:return f'Начало в рейсе № {inside.no}'
        before=[t for t in self.rows if t.km is not None and t.odo+t.km<=d.km]
        later=[t for t in self.rows if t.odo>=d.km]
        if before and later and later[0].no==before[-1].no+1:
            left,right=before[-1],later[0]
            if left.calendar==right.calendar==d.calendar and left.duration is not None and left.when+left.duration<=d.start<=right.when:
                return f'Между рейсами № {left.no} и {right.no}'
        if later and later[0].no==1 and later[0].odo>d.km:return 'По пробегу до рейса № 1'
        return 'Нет однозначной привязки'

    def sensor_stats(self,d):
        def share(rows):
            valid=[t for t in rows if t.high is not None]
            missing=len(rows)-len(valid)
            n=sum(t.high>self.limit for t in valid)
            result=f'{n} из {len(valid)} ({percent(n,len(valid))})' if valid else 'нет данных'
            return result+(f', без максимума — {missing}' if missing else '')
        if not self.limit or d.name not in ('69.04','69.12') or not self.tebs:return None,None
        left=share([t for t in self.rows if t.km is not None and t.odo+t.km<=d.km and t.odo<d.km])
        right=None
        if d.end_km is not None and d.end_km>=d.km:
            right=share([t for t in self.rows if t.odo>=d.end_km and t.odo>d.km])
        return left,right

    def classification(self,t):
        if not self.base or t.high is None:return None
        if t.high<=self.base:return 'M ≤ B'
        if t.high<=self.limit:return 'B < M ≤ T'
        if t.low is None:return 'M > T, минимум неизвестен'
        return 'M > T и m > T' if t.low>self.limit else 'M > T и m ≤ T'

    def csv(self):
        def records():
            for t in self.rows:
                ok=t.high is not None and self.base is not None
                start_ok=t.start is not None and t.high is not None
                yield [t.no,t.page,t.odo,t.km,stamp(t.when,t.calendar),time_kind(t.calendar),hhmm(t.duration),
                       t.speed,t.start,t.low,t.high,t.pressure,t.brakes,t.ab,self.base,self.limit,self.classification(t),
                       (self.excess(t.high) if t.high>self.limit else 'Нет превышения') if ok else None,
                       ('Да' if t.start>self.limit>=t.high else 'Нет') if start_ok and ok else None,
                       max(0,t.high-self.limit) if ok else None,fmt(100*t.high/self.base) if ok else None,
                       ('Да' if t.start>t.high else 'Нет') if start_ok else None]
        return write_csv(['№','Страница ODR','Одометр, км','Путь, км','Начало','Тип отметки','В пути, ч:мин',
            'Пик скорости, км/ч','Начало, т','Мин., т','Макс., т','Среднее управляющее давление, бар',
            'Торможения','ABS','B, т','T, т','По максимуму','Сверх T (% от B)','Начало > T при M ≤ T',
            'Сверх 110%, т','Пик от базы, %','Начало выше максимума'],records())

    def journal_row(self,e,code,message):
        trip=self.pair(e)
        duration=e.end-e.time if e.end is not None and e.end>=e.time else None
        return [e.no,e.page,code,safe_text(message),e.km,e.end_km,stamp(e.time,e.calendar),stamp(e.end,e.calendar),
                time_kind(e.calendar),hhmm(duration),e.speed,e.load,trip.no if trip else 'Нет однозначной привязки']

    def events_csv(self):
        def records():
            for e in self.events:
                code,_,name=e.kind.partition(' ')
                ok=e.paired and self.limit is not None
                yield self.journal_row(e,code,name)+[e.pressure,self.limit,
                        ('Да' if e.load>self.limit else 'Нет') if ok else None,
                        ('Да' if e.load>self.limit and e.speed>90 else 'Нет') if ok else None]
        return write_csv(JOURNAL_HEADER+['Управляющее давление, бар','110%, т',
            'Нагрузка выше 110% при парном замере','Одновременно выше 110% и 90 км/ч'],records())

    def diagnostics_csv(self):
        def records():
            for d in self.codes:
                stats=self.sensor_stats(d) if self.tebs and d.name in ('69.04','69.12') else ('Не применяется',)*2
                yield self.journal_row(d,d.name,d.message)+[d.air,self.meaning(d),self.diagnostic_position(d),*stats]
        return write_csv(JOURNAL_HEADER+['Подача, бар','Предварительно по WABCO TEBS E','Положение записи',
            'Доля рейсов с M > T до начала по пробегу','Доля рейсов с M > T после конца по пробегу'],records())

    def attachments(self):
        return {'trips.csv':self.csv(),'events.csv':self.events_csv(),'diagnostics.csv':self.diagnostics_csv()}

    def meaning(self,d):
        if self.tebs and d.name=='251.12' and 'источник электропитания' in d.message.lower():
            return 'Блок упоминает источник питания. Причина не уточнена.'
        if self.tebs and d.name in MEANINGS:return MEANINGS[d.name]
        return 'Уточнить код по справочнику установленного блока.'


JOURNAL_HEADER=['№ записи','Страница ODR','Код','Сообщение ODR','Пробег начала, км','Пробег конца, км',
                'Начало','Конец','Тип отметки','Длительность, ч:мин','Скорость, км/ч','Нагрузка, т',
                'Рейс по времени и пробегу']

# Preliminary descriptions for the TEBS E variants represented in the reference reports.
MEANINGS={
    '03.05': 'Обрыв провода датчика колеса c.',
    '03.09': 'Пропадание сигнала датчика колеса c.',
    '04.04': 'Датчик колеса d, низкое напряжение или замыкание на массу.',
    '04.05': 'Обрыв провода датчика колеса d.',
    '04.09': 'Пропадание сигнала датчика колеса d.',
    '05.09': 'Пропадание сигнала датчика колеса e.',
    '06.04': 'Датчик колеса f, низкое напряжение или замыкание на массу.',
    '103.11': 'Разъём GIO 4, особая ошибка.',
    '105.11': 'Разъём GIO 2, особая ошибка.',
    '141.05': 'Клапан подъёмной оси 2, обрыв провода.',
    '142.05': 'Клапан подъёмной оси 1, обрыв провода.',
    '143.12': 'Пневмолиния управления, особая ошибка. Причина не указана.',
    '143.15': 'Возможно остаточное давление в пневматической линии управления.',
    '144.00': 'Сигнал датчика питающего давления выше рабочего диапазона.',
    '220.09': 'Пропадание сигнала связи тягача с прицепом.',
    '220.14': 'Связь тягача с прицепом, особая ошибка.',
    '251.03': 'Электропитание, повышенное напряжение или замыкание на плюс.',
    '251.05': 'Электропитание, обрыв провода.',
    '251.12': 'Электропитание, особая ошибка без уточнения причины.',
    '253.14': 'Параметрирование, особая ошибка без уточнения причины.',
    '61.05': 'По сообщению блока — обрыв провода резервной цепи модулятора.',
    '69.04': 'Внутренний датчик нагрузки. Возможны низкое напряжение или замыкание на массу.',
    '69.12': 'Внутренний датчик нагрузки, особая ошибка без уточнения причины.',
    '76.14': 'Резервное торможение, особая ошибка без уточнения причины.',
}
