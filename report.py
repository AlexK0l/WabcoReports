"""Five-page A4 report and three embedded, independently downloadable CSVs."""
from collections import defaultdict
import math
from copy import copy
import policy as warranty
import io
from pathlib import Path
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase import pdfdoc as pdf
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor
from odr import D,fmt,percent,tons,ids,ranges,series,hhmm,stamp,total

for face,weight in [('I','400Regular'),('B','700Bold')]:
    fm.registerFont(TTFont(face,str(Path(__file__).parent/'fonts'/f'Roboto_{weight}.ttf')))
N='#102F4A'; I='#19334A'; G='#465F74'; T='#00857F'; R='#C82D3D'; W='#FFFFFF'
L='#CDDCE4'; BG='#EDF3F7'; MINT='#E2F4F1'; A='#12A79E'
GREY='#BDC9D4'; ORANGE='#F28B31'; VIOLET='#9273B7'; BLUE='#2B69A4'
CW,CH=A4
M=28
B=CW-M*2
NO='Нет данных в выгрузке.'
DOC='https://www.wabco-customercentre.com/catalog/docs/8159802423.pdf#page=23'

def brief(s,limit):
    return s if len(s)<=limit else s[:limit-1]+'…'

def embed_csv(canvas,files):
    """A PDF name tree, with all streams compressed in memory."""
    doc=canvas._doc
    names=[]
    for name,data in sorted(files.items()):
        params=pdf.PDFDictionary({'Size':len(data)})
        meta=pdf.PDFDictionary({'Type':pdf.PDFName('EmbeddedFile'),'Subtype':'/text#2Fcsv','Params':params})
        stream=pdf.PDFStream(meta,data,filters=[pdf.PDFZCompress])
        filename=pdf.PDFString(name)
        spec=pdf.PDFDictionary({'Type':pdf.PDFName('Filespec'),'F':filename,'UF':filename,
                                'EF':pdf.PDFDictionary({'F':doc.Reference(stream)})})
        names.extend((filename,doc.Reference(spec)))
    tree=pdf.PDFDictionary({'Names':pdf.PDFArray(names)})
    doc.Catalog.Names=pdf.PDFDictionary({'EmbeddedFiles':doc.Reference(tree)})

def bold(text,color=N):
    return str(text),'B',color

def txt(v):
    return '—' if v is None else str(v)

def width(text,font,size):
    return fm.stringWidth(str(text),font,size)

def wrap(value,available,font,size):
    lines=[]
    for part in str(value).split('\n'):
        current=''
        for word in part.split(' '):
            candidate=(current+' '+word) if current else word
            if current and width(candidate,font,size)>available:
                lines.append(current.rstrip())
                current=word
            else:
                current=candidate
            while width(current,font,size)>available and len(current)>1:
                cut=max(1,int(len(current)*available/width(current,font,size)))
                while cut>1 and width(current[:cut],font,size)>available:cut-=1
                lines.append(current[:cut])
                current=current[cut:]
        lines.append(current.rstrip())
    return lines

def pages(r,key):
    if key=='diag' and r.codes:return ranges(c.page for c in r.codes)
    if key=='events' and r.events:return ranges(e.page for e in r.events)
    return ranges(r.sources[key])

def source_pages(r,n):
    if n==1:return ranges(range(1,r.page_count+1))
    main,load=r.sources['main'],r.sources['load']
    groups={2:[main|load,'trips'],3:['load','speed','trips','diag','events'],
            4:[(main-{1})|load,'air','comparison','trips'],
            5:[main|load,'air','trips','diag','events']}[n]
    seen=set()
    out=[]
    for key in groups:
        if key=='diag' and r.codes:key={d.page for d in r.codes}
        if key=='events' and r.events:key={e.page for e in r.events}
        part=(r.sources[key] if isinstance(key,str) else key)-seen
        if part:out.append(ranges(part))
        seen.update(part)
    return ', '.join(out) or '—'

class Page:
    """Compose the body in top-down points, then paint only the chosen layout."""
    def __init__(self,r,n,scale):
        self.r=r
        self.n=n
        self.y=88
        self.s=scale
        self.ops=[]
        self.flex=defaultdict(float)
        self.terms=r.terms
        self.custom=r.terms['id']!='original'
        self.count=len(r.rows)
        self.b=fmt(r.base,0) if r.base and r.base==int(r.base) else tons(r.base)
        self.t=tons(r.limit)
        self.peak=max(r.valid,key=lambda t:t.high,default=None)
        self.partial=[t for t in r.over if t.low is not None and t.low<=r.limit]
        self.dense=scale<.76

    def box(self,x,y,w,h,color):
        self.ops.append(('box',M+x,y,w,h,color))

    def text(self,x,y,value,size,f='I',color=I,right=False,limit=B,url=None):
        value=str(value)
        if width(value,f,size)>limit:
            size=max(size*.82,size*limit/width(value,f,size))
            if width(value,f,size)>limit:
                while value and width(value+'…',f,size)>limit:value=value[:-1]
                value+='…'
        if right:x-=width(value,f,size)
        self.ops.append(('text',M+x,y,value,size,f,color,url))

    def title(self,title,side='',size=12,step=20):
        sz=self.s*size
        self.box(0,self.y+1,2.8,.92*sz,A)
        self.text(8,self.y,title,sz,'B',N)
        self.text(B,self.y+.22*sz,side,8*self.s,'I',G,True,B-15-width(title,'B',sz))
        self.gap(step,1.54 if 'Справа' in side else 1.154 if self.n in (1,2,4,5) and step>18.3 else 1)

    def distribute(self):
        # Distribute available whitespace between sections, never inside a row.
        cap=(4.6,4.93,5.33,3.407,5.1)[self.n-1]
        delta=min(cap,(784-self.y)/max(1,sum(self.flex.values())))
        shift=0
        for i,op in enumerate(self.ops):
            shift+=self.flex.get(i,0)*delta
            self.ops[i]=(*op[:2],op[2]+shift,*op[3:])
        self.y+=shift

    def gap(self,amount,weight=0):
        self.flex[len(self.ops)]+=weight
        self.y+=amount*self.s

    def p(self,value,size=9.1,color=I,strong=False,after=0,lead=1.28):
        font='B' if strong else 'I'
        for line in wrap(value,B,font,size*self.s):
            self.text(0,self.y,line,size*self.s,font,color)
            self.gap(lead*size)
        self.gap(after,2 if after>=11 else 1.54 if after>=8 else 1 if after else 0)

    def call(self,value,size=9.4):
        fs=size*self.s
        lines=wrap(value,B-20,'B',fs)
        h=len(lines)*1.26*fs+13*self.s
        self.box(0,self.y,B,h,MINT)
        self.box(0,self.y,2.8,h,T)
        for i,line in enumerate(lines):
            self.text(10,self.y+6.6*self.s+i*1.26*fs,line,fs,'B',N)
        self.y+=h

    def table(self,headers,rows,weights,size=9.2,pad=3.2,*,hs=9.2,hpad=None,px=5.5,
              lead=1.2,boldcols=(0,),bars=None):
        widths=[B*w/sum(weights) for w in weights]
        for j,row in enumerate([headers,*rows]):
            fs=(size if j else hs)*self.s
            lh=lead*fs
            cells=[]
            for k,(item,w) in enumerate(zip(row,widths)):
                if not j:item=bold(item,W)
                elif not isinstance(item,tuple):
                    item=bold(item) if k in boldcols else (item,'I',I)
                value,font,color=item
                lines=wrap(value,w-2*px,font,fs) if ' ' in str(value) or '\n' in str(value) else [str(value)]
                cells.append((lines,font,color))
            h=max(len(c[0]) for c in cells)*lh+2*self.s*(pad if j or hpad is None else hpad)
            self.box(0,self.y,B,h,(('#F7F9FB' if j%2 else BG) if j else N))
            x=0
            for k,((lines,font,color),w) in enumerate(zip(cells,widths)):
                y=self.y+(h-len(lines)*lh)*.5+.085*fs
                for m,line in enumerate(lines):
                    self.text(x+px,y+m*lh,line,fs,font,color,limit=w-2*px)
                if j and bars and k in bars and (ratio:=bars[k][j-1]) is not None:
                    left=x+px+max(width(a,font,fs) for a in lines)+5
                    if k==2 and len(weights)==4:left=max(left,x+px+fs*1.9)
                    if k in (1,4) and len(weights)==6:left=max(left,x+px+fs*1.9)
                    span=x+w-px-left
                    if span>3:
                        self.box(left,self.y+h/2-1.6,span,3.2,'#D6E6E9')
                        if ratio:self.box(left,self.y+h/2-1.6,span*float(ratio),3.2,A)
                x+=w
            self.y+=h
        self.box(0,self.y-.5,B,.55,L)

    def grid(self,labels,values,selected=(1,2),colors=(GREY,ORANGE,R,VIOLET),pitch=11.1):
        count=len(values)
        if not count:
            self.p('В выгрузке нет рейсов.')
            return
        s=self.s
        legend=8.45 if pitch==11.1 else 7.9
        number=8.15 if pitch==11.1 else 7.25 if pitch<=8.15 else 7.75
        labels=[f'{label}  {values.count(i)}' for i,label in enumerate(labels)]
        sizes=[width(a,'B',legend*s)+11 for a in labels]
        x=0
        for label,color,w in zip(labels,colors,sizes):
            self.box(x,self.y+.7,legend*.9*s,legend*.9*s,color)
            self.text(x+11,self.y,label,legend*s,'B',I)
            x+=w+(B-sum(sizes))/3
        self.gap(14.01 if pitch==11.1 else 13.45)
        cols=min(count,50 if count<=300 else 55 if count<=400 else 60 if count<=550 else 65)
        cols=max(cols,math.ceil(count/12))
        dx=(B-86)/cols
        for i in range(0,count,cols):
            row=values[i:i+cols]
            for k,val in enumerate(row):
                self.box(42+k*dx,self.y,dx-min(.88,dx*.32),pitch*s-1.35,colors[val])
            nums=self.r.rows[i:i+cols]
            label=f'{nums[0].no}–{nums[-1].no}' if len(row)>1 else str(nums[0].no)
            self.text(36,self.y+s*(.47+(pitch-11.1)*.27)+.5,label,number*s,'I',G,True,40)
            self.text(B,self.y+s*(.47+(pitch-11.1)*.27)+.5,f'{sum(v in selected for v in row)} / {len(row)}',number*s,'B',N,True,43)
            self.gap(pitch)

    def paint(self,c,source):
        r,n=self.r,self.n
        title=['Отчёт об эксплуатации полуприцепа '+r.model,'Нагрузка на оси','Скорость с грузом',
               'Пневматика и тормоза','Диагностика, гарантия и рекомендации'][n-1]
        c.bookmarkPage(str(n))
        c.addOutlineEntry(title,str(n))
        body=self.ops
        self.ops=[]
        self.box(-M,0,CW,4,N)
        self.box(0,0,76,4,A)
        self.text(0,18,r.model or '—',14,'B',N,limit=80)
        self.text(83,21,'WABCO ODR TRACKER',9.3,'B',T)
        self.text(226,21,'VIN  '+(r.vin or '—'),9.3,'B',N)
        self.text(B,21,'Данные на '+(r.date or '—'),9.3,'B',N,True)
        self.box(0,41,B,.55,L)
        self.text(0,54,title,18.3 if n==1 else 19.8,'B',N)
        self.box(0,796,B,.8,N)
        refs='пп. 3.5, 4.1.2, 4.2.1, 4.2.4–4.2.6, 4.3.1 «а», «д», 4.4.3, 4.4.14, 7.3–7.5'
        if self.custom:
            keys={1:['base','load','use'],2:['load'],3:['use','load'],4:['brake'],5:['base','brake','decision']}[n]
            refs=', '.join(dict.fromkeys(self.terms[k+'_ref'] for k in keys if self.terms[k+'_ref']))
        footer='Гарантийная политика САТ от '+warranty.human_date(self.terms)
        if refs:footer+='  •  '+refs
        self.text(0,803,f'ODR   /   {brief(source,58)}   •   стр. {source_pages(r,n)}',8,'B',G,limit=B-36)
        self.text(0,817,footer,7.45,'I',G,limit=B-36)
        self.text(B,806,f'{n} / 5',11.3,'B',N,True)
        for op in self.ops+body:
            if op[0]=='box':
                _,x,y,w,h,col=op
                c.setFillColor(HexColor(col))
                c.rect(x,CH-y-h,w,h,fill=1,stroke=0)
            else:
                _,x,y,text,size,font,col,url=op
                if not text:continue
                c.setFillColor(HexColor(col))
                c.setFont(font,size)
                c.drawString(x,CH-y-.79*size,text)
                if url:
                    w=width(text,font,size)
                    c.rect(x,CH-y-size-1.4,w,.4,fill=1,stroke=0)
                    c.linkURL(url,(x,CH-y-size-2,x+w,CH-y+2),relative=0)
        c.showPage()

def peaks(rows,field):
    items=[t for t in rows if getattr(t,field) is not None]
    v=max((getattr(t,field) for t in items),default=None)
    return v,[t for t in items if getattr(t,field)==v]

def listed(rows,limit=220):
    result=ids(rows)
    if len(result)<=limit:return result
    return result[:limit].rsplit(',',1)[0]+' и др. (полный список в CSV)'

def first_page(q):
    r=q.r
    n=q.count
    valid=len(r.valid)
    over=len(r.over)
    s=q.s
    q.box(0,q.y,B,21*s,N)
    q.box(0,q.y+21*s,B,32*s,BG)
    values=[fmt(r.odo)+' км',f'{n} из {fmt(r.total,0)}',hhmm(r.hours) or '—',fmt(r.brakes,0)]
    for i,label in enumerate(['Общий пробег','Рейсов в анализе','Наработка, ч:мин','Торможения']):
        x=B*i/4
        if i:q.box(x,q.y+21*s,1,32*s,W)
        q.text(x+8,q.y+6*s,label,9*s,'B',W)
        q.text(x+8,q.y+29*s,values[i],14*s,'B',N,limit=B/4-14)
    q.gap(53)
    q.box(0,q.y,B,1.3,A)
    q.gap(14.3,2)
    q.title('Основные наблюдения','Ссылки на страницы исходного ODR',step=20.344)
    high,loads=peaks(r.rows,'high')
    low,minima=peaks(r.rows,'low')
    speed,fast=peaks(r.rows,'speed')
    pressure,press=peaks(r.rows,'pressure')
    ab,brake=peaks(r.rows,'ab')
    def refs(rows):
        return ranges(t.page for t in rows)
    if not r.limit:
        load='Настройка 100% отсутствует или неоднозначна. Перегрузка не рассчитана.'
        loc='Гистограмма WABCO'
    elif valid:
        load=f'Пик выше {q.t} т — {over} из {valid} ({percent(over,valid)}). Максимум {tons(high)} т. Пропусков — {n-valid}.'
        if over:load=bold(load,R)
        loc=f'Пик в № {listed(loads,50)}.\nODR, стр. {refs(loads)}'
    else:
        load=f'«Езда с перегрузкой» — {txt(r.counter)}. Максимумы отсутствуют во всех рейсах.'
        loc=f'№ {listed(r.rows,35)}, стр. {pages(r,"trips")}. Гистограмма на стр. {pages(r,"load")}'
    d=r.focus
    positive=sum(d.km>0 for d in r.codes)
    diagnostic=NO
    if positive:
        diagnostic=f'Записей после 0 км — {positive} из {len(r.codes)}. Код {d.name} при {fmt(d.km)} км.'
    elif d:
        first=r.rows[0] if r.rows else None
        before=first and first.no==1 and all(c.calendar==first.calendar and c.start<=first.when for c in r.codes)
        diagnostic=f'Все записи ({len(r.codes)}) при 0 км. '+('До рейса № 1 записаны коды ' if before else 'Коды ')+', '.join(sorted(set(c.name for c in r.codes))[:10])+'.'
    q.table(['Показатель','Что зафиксировано','Где проверить'],[
        ['Нагрузка',load,loc],
        ['Скорость',f'Пик {fmt(speed,0)} км/ч. Выше 90 км/ч — {sum(t.speed>90 for t in r.speeds)} из {len(r.speeds)} рейсов с данными, пропусков — {n-len(r.speeds)}.',f'№ {listed(fast,54)}, стр. {refs(fast)}'],
        ['Пневматика и тормоза',f'Наибольшее среднее управляющее давление — {fmt(pressure,2)} бар. Максимум ABS за рейс — {txt(ab)}.',f'Давление — № {listed(press,50)}.\nABS — № {listed(brake,58)}'],
        ['Диагностика',diagnostic,f'Диагностика, стр. {pages(r,"diag")}. Лампа, стр. {pages(r,"events")}']
    ],[96,278,165],9.7,5.1)
    q.gap(13.3,2)
    q.title('Нагрузка по порядку рейсов','Справа — рейсы с M > T / все в строке',step=20.98)
    portion='Часть замеров выше T' if len(q.partial)+len(r.steady)==over else 'Пик выше T'
    q.grid(['Без перегрузки',portion,'Минимум выше T','Нет данных'],
           [3 if not r.limit or t.high is None else 0 if t.high<=r.limit else
            2 if t.low is not None and t.low>r.limit else 1 for t in r.rows])
    q.gap(8.98,1.54)
    info=f'Порог T = {q.t} т. '
    if not valid:
        note='Нет данных в выгрузке по полям «Начало», «Мин.» и «Макс.». Определить серию перегрузок, самый большой пик и самый высокий минимум нельзя.'
        if high is not None or low is not None or any(t.start is not None for t in r.rows):note='Недостаточно данных для определения серии перегрузок.'
        info+='Фиолетовые ячейки показывают пропуски. Счётчик WABCO не содержит номеров рейсов.'
        if not r.limit:info='Без однозначной настройки 100% порог T не рассчитывается.'
    else:
        length,seq=series(r.over)
        if length>1:
            note=f'Самая длинная серия — {length} подряд (№ '+listed([t for g in seq for _,t in g],95)+').'
        elif length:
            note=f'Только одиночные превышения (№ {listed(r.over,95)}).'
        else:
            note='Среди известных максимумов превышений порога нет. Серий перегрузок нет.'
        note+=f' Наибольшая нагрузка — {tons(high)} т в № {listed(loads,70)}.'
        if minima:note+=f' Самый высокий минимум — {tons(low)} т в № {listed(minima,70)}.'
        if over:
            info+=f'Число рейсов, где все замеры выше T, — {len(r.steady)}. Только часть замеров выше T — {len(q.partial)}. '
        else:info+='Рейс учитывается, только если его максимум строго выше T. '
        info+='Пропуск прерывает серию.'
    q.call(note,9.8)
    q.gap(6.65,1)
    q.p(info,9.3,after=13.3)
    q.title('Полнота данных','Рейсы на стр. '+pages(r,'trips'),step=20.1)
    combined=sum(t.km is not None and t.brakes is not None for t in r.rows)
    km=total(r.rows,'km')
    brakes=total(r.rows,'brakes')
    numbers=f'номера {ids(r.rows)} без повторов и разрывов' if n and not r.gaps else f'пропущено номеров внутри таблицы — {r.gaps}'
    summ=f'Всего рейсов — {fmt(r.total,0)}, обработано — {txt(r.n)}. Строк в таблице — {n}, {numbers}. Путь и торможения известны для {combined} рейсов, пропусков — {n-combined}. Суммы по рейсам — {fmt(km)} км и {fmt(brakes,0)} тормож.'
    if None not in (km,brakes,r.odo,r.brakes):
        summ+=f' Разница со сводкой — {fmt(r.odo-km)} км и {fmt(r.brakes-brakes,0)} тормож.'
    q.p(summ,9.5,after=6.65)
    timed=sum(t.duration is not None for t in r.rows)
    dated=sum(t.calendar for t in r.rows)
    clock=f'Время в пути — {hhmm(total(r.rows,"duration")) or "—"} ч:мин. Строк с длительностью — {timed}, пропусков — {n-timed}. '
    clock+=(f'Строк с датой начала — {dated}. Отметки без даты обозначают наработку.' if dated else 'Начало рейса указано в часах и минутах наработки. Календарных дат рейсов нет.')
    if timed<n:clock+=' Нет данных в выгрузке по части полей.'
    q.p(clock,9.3,G,after=6.65)
    if None not in (r.hist_km,r.hist_brakes):
        hist=f'На стр. {pages(r,"load")} путь составил {fmt(r.hist_km,0)} км, на стр. {pages(r,"air")} число торможений — {fmt(r.hist_brakes,0)}.'
        if r.hist_km!=r.odo and r.hist_brakes!=r.brakes:
            hist='Суммы по гистограммам также отличаются от сводки. '+hist+' Причины расхождений в ODR не указаны.'
        q.p(hist,9.1,G,after=6.65)
    q.p('Во вложениях PDF — три файла CSV с рейсами, диагностикой, событиями и страницами ODR.',8.8,T,True)

def double_hist(q,bins,air,compact=False):
    count=(len(bins)+1)//2
    amount=sum(t[2] for t in bins)
    rows=[]
    bars={2:[],5:[]} if air else {1:[],4:[]}
    for i in range(count):
        row=[]
        for j in (0,1):
            idx=i+j*count
            bar=bars[j*3+(2 if air else 1)]
            if idx>=len(bins):
                row.extend(['','',''])
                bar.append(None)
                continue
            lo,hi,value=bins[idx]
            if air:
                label=f'{fmt(lo)}–{fmt(hi)}'
                value_text=hhmm(value)
            else:
                label=(f'{fmt(lo,0)}–{fmt(hi,0)}' if hi is not None else f'>{fmt(lo,0)}')+'%'
                value_text=fmt(value,0)
            row.extend([label,value_text,percent(value,amount)])
            bar.append(value/(amount if air else max(x[2] for x in bins)) if amount else 0)
        rows.append(row)
    if air:
        q.table(['Бар','Ч:мин','Доля времени']*2,rows,[66.6,65.6,137.3]*2,9.3,2.3 if compact else 3.4,hpad=3.1,boldcols=(0,3),bars=bars)
    else:
        q.table(['От B','Путь, км','Доля']*2,rows,[62.1,144.3,63.1]*2,9.6,3.9,boldcols=(0,3),bars=bars)

def load_page(q):
    r=q.r
    b,t=q.b,q.t
    n=q.count
    v=len(r.valid)
    o=len(r.over)
    peak=q.peak
    levels=defaultdict(list)
    for row in r.over:levels[row.high].append(row)
    dense=len(levels)>20
    step=5.65 if dense else 6.37
    if not r.limit:
        q.call('Настройка 100% отсутствует или неоднозначна. Перегрузка не рассчитана.')
        q.gap(12)
        q.p('Проверьте значение 100% в гистограмме общей осевой нагрузки WABCO. Рейсы и доступные замеры приведены в CSV.')
        return
    q.table(['Нормативные','Допустимая перегрузка (110%)','Фактические'],
            [[f'B = {b} т  •  100%',bold(f'T = 1,10 × {b} = {t} т'),bold('Пик '+tons(peak.high)+' т' if peak else 'Нет данных в выгрузке',R if o else N)]],
            [130,212,197],10 if dense else 11,4 if dense else 6,hpad=4 if dense else 6,hs=9.2)
    q.gap(step,1)
    extra=q.terms['load_note'] if q.custom else 'Порог отчёта не даёт дополнительного допуска по гарантии САТ.'
    q.p(f'B — настроенная суммарная нагрузка на оси по гистограмме WABCO, стр. {pages(r,"load")}. Ровно 110% перегрузкой не считается. '+extra,9.2,after=(step+.2 if v else 9.1))
    if v:
        first=sum(row.high<=r.base for row in r.valid)
        second=v-o-first
        col=R if o else N
        q.table(['Группа по максимуму M','Условие, т','Число рейсов',f'Доля из {v}'],[
            ['В пределах 100%',f'M ≤ {b}',first,percent(first,v)],
            ['Свыше 100% до 110% включительно',f'{b} < M ≤ {t}',second,percent(second,v)],
            [bold('Перегрузка',col),f'M > {t}',bold(o,col),bold(percent(o,v),col)]],
            [202,126,110,101],9.3 if dense else 9.8,2.3 if dense else 4,hpad=3.8 if dense else 4)
        q.gap(step,1)
        x=tons(peak.high)
        ratio=percent(peak.high,r.base)
        calc=f'Рейс № {peak.no}. '
        if o:calc+=f'{x} − {t} = {tons(peak.high-r.limit)} т. {x} / {b} × 100 = {ratio}. Итог — {r.excess(peak.high)}.'
        else:calc+=f'Пик {x} т равен {ratio} от B. До порога {t} т остаётся {tons(r.limit-peak.high)} т. Превышений нет.'
        q.p(calc,9.3 if dense else 10,col,True,after=step)
        note=f'Известно {v} из {n} максимумов. Пропусков — {n-v}.'
        if r.missing:note+=' Нет данных в выгрузке по № '+listed(r.missing,160)+'.'
        if o:note+=f' При M > T число рейсов с m ≤ T — {len(q.partial)}, с m > T — {len(r.steady)}, без минимума — {o-len(q.partial)-len(r.steady)}.'
        q.p(note,9 if dense else 9.6,after=9.2 if dense else step*2)
    else:
        detail=f'Во всех {n} строках пусты три поля нагрузки.' if not any(t.low is not None or t.start is not None for t in r.rows) else 'Нет максимумов нагрузки.'
        q.call(f'Нет данных в выгрузке. {detail} Доступно 0 максимумов, пропусков — {n}. Доли для M ≤ {b} т, {b} < M ≤ {t} т и M > {t} т не определяются.',9.8)
        q.gap(6.4,1)
        q.p('Нельзя выделить рейсы по минимуму или проверить отдельные значения в начале рейса. Без рейсовых максимумов нельзя составить реестр и показать расчёт на реальном пике.' if not any(x.low is not None for x in r.rows) else 'Без рейсовых максимумов нельзя составить реестр и показать расчёт на реальном пике.',9.6,after=12.74)
    if o:
        q.title('Реестр превышений','Полоса — число рейсов с данным пиком',step=19.2 if dense else 20.018)
        entries=sorted(levels.items(),reverse=True)
        if len(entries)>40 or q.dense:
            q.p('Самые высокие пики приведены ниже. Все превышения и номера рейсов доступны в CSV.',9,after=4)
            entries=entries[:24]
        rows=[[tons(x),bold(r.excess(x),R),bold(len(ts)),listed(ts,320 if dense else 550)] for x,ts in entries]
        maximum=max(len(ts) for x,ts in entries)
        q.table(['Пик, т',f'Сверх {t} т (% от {b} т)','Число рейсов','Номера рейсов'],rows,[40,108,75,316],
                8.1 if dense else 9.25,1.05 if dense else 3.1,hpad=3,hs=8.1 if dense else 8.6,px=4,lead=1.12 if dense else 1.18,bars={2:[len(ts)/maximum for _,ts in entries]})
        q.gap(step,1)
    elif r.load_bins:
        q.title('Путь по диапазонам осевой нагрузки','Гистограмма WABCO  •  стр. '+pages(r,'load'),step=20.02)
        double_hist(q,r.load_bins,False)
        q.gap(step,1)
        distance=sum(v for a,_,v in r.load_bins if a>=110)
        q.p(f'Всего по гистограмме {fmt(r.hist_km,0)} км. В диапазонах от 110% — {fmt(distance,0)} км. Интервалы не позволяют отделить ровно 110% от превышений или установить номера рейсов.',9.6,after=6.37 if v else 9.1)
    counter=f'Счётчик «Езда с перегрузкой» — {txt(r.counter)}'
    if v:
        if r.special:
            note=', '.join(f'№ {a.no} ({tons(a.start)} / {tons(a.high)})' for a in r.special[:12])
            if len(r.special)>12:note+=' и др. (см. CSV)'
            q.p('Вне реестра, «Начало» > T при M ≤ T (начало / максимум, т) — '+note+'.',9.45,I,True,after=9.1)
        elif any(t.start is not None for t in r.valid):
            q.p('Среди заполненных строк нет случаев, где «Начало» выше T при M ≤ T.',9.15,after=5.65 if dense else 9)
        counter+=f'. По «Макс.» — {o} из {v}. '
        if r.counter is not None:
            counter+=('Результаты совпадают.' if o==r.counter else f'Разница — {abs(o-r.counter)}. Причина не установлена.')+' Показатели не складываются.'
    else:
        counter+=f' (стр. {max(r.sources["main"])}). Сравнение с числом рейсов по «Макс.» невозможно. Счётчик не заменяет пропущенные измерения.'
    if dense:q.p(counter,9,I,True)
    else:q.call(counter,9.55)

def paired_measurements(q):
    r=q.r
    q.title('Одновременные замеры','События на стр. '+pages(r,'events'),step=19.46)
    pairs=r.pairs
    diag=[d for d in r.diag_pairs if r.limit and d.load>r.limit]
    if pairs:
        note=f'Событий с парой скорости и нагрузки — {len(pairs)} из {len(r.events)}. Пропусков — {len(r.events)-len(pairs)}. Показаны наибольшая скорость среди пар, пик нагрузки и все замеры выше T.'
        if diag:note+=' Также приведены диагностические записи выше T.'
        selected=[max(pairs,key=lambda e:e.speed),max(pairs,key=lambda e:e.load),*r.loaded_events,*diag]
        if len(set(selected))==1 and len(pairs)>1:
            selected.append(sorted(pairs,key=lambda e:-e.speed)[1])
    else:
        note=f'В журнале событий нет пар скорости и нагрузки. Пропуски нагрузки — {sum(e.load is None for e in r.events)} из {len(r.events)}. В диагностике число пар — {len(r.diag_pairs)} из {len(r.codes)}.'
        if r.diag_pairs and not any(d.km for d in r.diag_pairs):note+=' Все они при 0 км.'
        selected=r.diag_pairs
    selected=list(dict.fromkeys(selected))
    if len(selected)>7:
        note=note.split(' Показаны')[0]+' Показаны 7 записей с наибольшей скоростью из выбранных замеров. Полный журнал в CSV.'
    q.p(note,9.4 if pairs else 9.45,after=6.17 if pairs else 6.89)
    rows=[]
    for e in selected[:7]:
        if hasattr(e,'name'):kind='Диагн. '+e.name
        elif 'ABS' in e.kind:kind='ABS'
        elif 'RSS' in e.kind:kind='Тест RSS'
        elif e in r.lamps:kind='Лампа'
        else:kind='Событие'
        trip=r.pair(e)
        load=fmt(e.load,2) if hasattr(e,'name') else tons(e.load)
        rows.append([f'{kind}  /  {e.no}',fmt(e.km),fmt(e.speed,0),
                     bold(load,R) if r.limit and e.load>r.limit else load,
                     trip.no if trip else '—',e.page])
    if rows:
        q.table(['Запись / №','Пробег, км','Скорость, км/ч','Нагрузка, т','Рейс №','Стр. ODR'],
                rows,[129,93,105,82,60,70],9.4,3.1,hpad=3.8,boldcols=())
        q.gap(6.01,1)
        q.p('Номер рейса указан при совпадении пробега и времени с одним рейсом. Прочерк означает, что однозначной привязки нет. Все записи приведены в CSV.',9,G,after=8.56)
    fast=r.fast_events+[e for e in diag if e.speed>90]
    if fast:
        peak=max(fast,key=lambda e:e.speed)
        text=f'Одновременно выше T и свыше 90 км/ч — {len(fast)}. Пик {fmt(peak.speed,0)} км/ч при {tons(peak.load)} т (стр. {peak.page}). Без применимого лимита нарушение скорости не установлено.'
    else:
        text='В журналах нет одновременного замера выше T и свыше 90 км/ч. Значения 90 и 100 км/ч служат для сравнения. Без применимого лимита и парного замера нарушение при конкретной нагрузке не установлено.'
    if not r.limit:text='Без настройки нагрузки оценить перегрузку в момент события нельзя.'
    if not pairs and not r.diag_pairs:text='В журналах нет парных замеров скорости и нагрузки. Определить нагрузку в момент пика скорости по максимумам рейса нельзя.'
    q.call(text)

def many_steady(q,minimum):
    """Use column-major order so a dense trip register remains readable on A4."""
    r=q.r
    rows=r.steady
    shown=rows[:135]
    q.p(minimum+' Ниже — '+('все m > T.' if len(shown)==len(rows) else 'первые 135 рейсов с m > T. Все записи в CSV.')+' Нагрузка в тоннах, v — пик в км/ч, стр. — страница ODR.',8.5,after=6)
    cols=3 if len(shown)>65 else 2
    nr=math.ceil(len(shown)/cols)
    gap=5
    w=(B-gap*(cols-1))/cols
    h=(8.75 if cols==3 else 11)*q.s
    for j in range(cols):
        left=j*(gap+w)
        group=shown[j*nr:(j+1)*nr]
        head=11*q.s
        for k,t in enumerate([None,*group]):
            y=q.y+(head+(k-1)*h if k else 0)
            line_height=h if k else head
            q.box(left,y,w,line_height,N if not k else BG if k%2==0 else '#F7F9FB')
            fields=['№','Мин.','Пик','Сверх T (% B)','v','км','Стр.'] if not k else [
                t.no,tons(t.low),tons(t.high),r.excess(t.high),fmt(t.speed,0),fmt(t.km),t.page]
            x=left
            for m,(v,a) in enumerate(zip(fields,[16,20,21,59,15,25,20])):
                cell=w*a/176
                font='B' if not k or m==0 else 'I'
                size=min(7.12*q.s if cols==3 else 8.6*q.s,(cell-1)/width(v,font,1))
                q.text(x+(cell-width(v,font,size))/2,y+(line_height-size)/2,v,size,font,W if not k else R if m==3 else I)
                x+=cell
        q.box(left,q.y+head+len(group)*h-.5,w,.55,L)
    q.y+=head+h*nr
    q.gap(6)
    high=r.loaded_events+[e for e in r.diag_pairs if e.load>r.limit]
    detail=f'Полных пар в событиях — {len(r.pairs)} из {len(r.events)}. '
    if high:
        detail+=('Все одновременные замеры с нагрузкой выше T приведены по рейсам. ' if len(high)<=4 else 'Первые четыре замера выше T, остальные в CSV. ')
        def event(e):
            trip=r.pair(e)
            return f'№ {trip.no if trip else "—"} при {fmt(e.km)} км — {fmt(e.speed,0)} км/ч и {tons(e.load)} т (стр. {e.page})'
        detail+=', '.join(map(event,high[:4]))+'.'
    q.p(detail,8.55,after=5)
    count=sum(e.speed>90 for e in high)
    conclusion=f'Одновременных пар выше T и 90 км/ч — {count}.' if count else 'Одновременных пар выше T и 90 км/ч нет.'
    q.p('При m > T все сохранённые замеры выше порога. Непрерывность, время и путь перегрузки не установлены. 90 и 100 км/ч — ориентиры. '+conclusion+' Без применимого лимита нарушение не установлено.',8.55)

def speed_page(q):
    r=q.r
    n=q.count
    valid=[t for t in r.valid if t.speed is not None]
    count=len(valid)
    both=len(r.speed)
    dense=len(r.steady)>13
    allfast=[t for t in r.speeds if t.speed>90]
    fast=r.speed or allfast
    if dense:
        q.p(f'M > {q.t} т и скорость выше 90 км/ч — {both} из {count} ({percent(both,count)}). Пики могли не совпасть. Справа — выделено / всего.',8.8,N,True,after=5.5)
    else:q.title('Максимумы в одном рейсе','Справа — оба условия / все в строке')
    q.grid(['Остальные','M > T и 90 < v ≤ 100','M > T и v > 100','Нет данных'],
           [3 if not r.limit or t.high is None or t.speed is None else 0 if t.high<=r.limit or t.speed<=90 else 1 if t.speed<=100 else 2 for t in r.rows],pitch=8.15 if dense else 11.1)
    q.gap(6.5 if dense else 5.46 if count else 10.6,1)
    if not dense:
        if both:
            note=f'Максимум нагрузки выше {q.t} т и скорость выше 90 км/ч — {both} из {count} рейсов ({percent(both,count)}). Пропусков — {n-count}.'
        elif count:note=f'Сочетаний M > {q.t} т и скорости выше 90 км/ч нет. Проверено рейсов — {count}, пропусков — {n-count}.'
        else:
            note=f'Нет данных в выгрузке по M для {len(r.missing)} из {n} рейсов. Сочетания с перегрузкой не определяются. Только по скорости пик выше 90 км/ч в {len(allfast)} из {len(r.speeds)} рейсов ({percent(len(allfast),len(r.speeds))}), пропусков скорости — {n-len(r.speeds)}.'
        if count:note+=' Два пика в строке могли быть достигнуты в разное время.'
        if count:
            q.p(note,9.65,N,True,after=6.17 if both else 12.03)
        else:
            q.call(note,9.8)
            q.gap(12.03,2)
    if not both:q.title('Скорость без отбора по нагрузке','По известным максимумам скорости')
    if fast:
        rows=[]
        for label,group in [('Свыше 90 до 100 включительно',[t for t in fast if t.speed<=100]),('Свыше 100',[t for t in fast if t.speed>100])]:
            rows.append([label,len(group),listed(group,680 if not q.dense else 190) if group else 'Таких рейсов нет'])
        q.table(['Пик скорости, км/ч','Рейсов','Номера рейсов '+('с M > T' if both else 'без отбора по нагрузке')],
                rows,[118.2,45.1,375.7] if dense else [129.7,43.8,365.5],8.1 if dense else 9.35,1.5 if dense else 3.4,px=4,lead=1.14 if dense else 1.21,hpad=2 if dense else 3.7,hs=8.1 if dense else 9.2,boldcols=(1,))
    elif r.speeds:
        v,ts=peaks(r.speeds,'speed')
        q.p(f'Превышений 90 км/ч в {len(r.speeds)} рейсах с данными нет. Наибольшее значение — {fmt(v,0)} км/ч в № {listed(ts)}.',9.35)
    else:q.p('Данные о максимальной скорости не найдены.')
    q.gap(6 if dense else 12.03,2)
    low=[t for t in r.rows if t.low is not None and r.base]
    above=[t for t in low if t.low>r.base]
    mid=[t for t in above if t.low<=r.limit]
    def speedy(group):return sum(t.speed is not None and t.speed>90 for t in group)
    if dense:
        msg=f'Минимум выше {q.b} т в {len(above)} рейсах (из них {speedy(above)} со скоростью > 90), выше {q.t} т в {len(r.steady)} (из них {speedy(r.steady)} со скоростью > 90).'
        if mid:msg+=f' При {q.b} < m ≤ {q.t} т — № {listed(mid,154)}.'
        many_steady(q,msg)
        return
    q.title('Минимальная нагрузка в рейсе',f'B = {q.b} т   /   T = {q.t} т',step=19.46)
    if above:
        note=f'Минимум выше {q.b} т — {len(above)} из {len(low)} рейсов, из них {speedy(above)} с пиком выше 90 км/ч. Минимум выше {q.t} т — {len(r.steady)} из {len(low)}, из них {speedy(r.steady)} с пиком выше 90 км/ч. Пропусков — {n-len(low)}.'
        if mid:note+=f' При {q.b} < m ≤ {q.t} т отмечены № {listed(mid,500 if not q.dense else 120)}.'
    elif low:
        v,ts=peaks(low,'low')
        note=f'Ни один известный минимум не превысил {q.b} т или порог T. Проверено рейсов — {len(low)}, пропусков — {n-len(low)}. Наибольший минимум — {tons(v)} т в № {listed(ts)}.'
    else:
        note='Нет данных в выгрузке для проверки m > B и m > T.'
        bins={(lo,hi):v for lo,hi,v in r.speed_bins}
        if (90,100) in bins and (100,160) in bins:
            note+=f' Гистограмма скорости ODR (стр. {pages(r,"speed")}) даёт время без привязки к нагрузке. В диапазоне 90–100 км/ч — {hhmm(bins[90,100])}, в диапазоне 100–160 км/ч — {hhmm(bins[100,160])} ч:мин.'
    q.p(note,9.35 if above else 9.6,after=6.17 if r.steady else 0)
    if r.steady:
        q.table(['№','Мин., т','Макс., т','Сверх T (% от B)','Пик, км/ч','Путь, км','Стр. ODR'],
                [[a.no,bold(tons(a.low),R),bold(tons(a.high),R),bold(r.excess(a.high),R),fmt(a.speed,0),fmt(a.km),a.page] for a in r.steady],
                [43,61,66,133,81,77,78],9.4,2.7,hpad=3.8)
        q.gap(6.01,1)
        q.p('При m > T все сохранённые замеры выше порога. В таблице приведён весь путь рейса. Время и путь непрерывной перегрузки неизвестны.',9.1,G)
    q.gap(12.03,2)
    paired_measurements(q)

def brakes_page(q):
    r=q.r
    n=q.count
    low=[t for t in r.pressures if t.pressure<=1]
    high=[t for t in r.pressures if t.pressure>=D('1.60')]
    frequent=[t for t in r.abs_rows if t.ab>=3]
    detail=sum(len(ids(ts)) for ts in (low,high,frequent))
    compact=n>400 or detail>=390
    tight=detail>850
    pitch=8.15 if tight else 9 if compact else 11.1
    fs=8.6 if tight else 9.1
    minutes=sum(v for _,_,v in r.air)
    q.title('Питающее давление',f'Сумма времени гистограммы — {hhmm(minutes) if r.air else "—"} ч:мин  •  стр. {pages(r,"air")}',11.6,21.098)
    if r.air:
        double_hist(q,r.air,True,compact)
        early=sum(v for _,_,v in r.air[:2])
        q.gap(6.69,1)
        q.p(f'На первые два диапазона приходится {hhmm(early)} ч:мин ({percent(early,minutes)}). У гистограммы нет привязки к рейсам. Доли рассчитаны от {hhmm(minutes)} ч:мин, с округлением до 0,1%.',fs)
    else:q.p('Гистограмма питающего давления отсутствует в выгрузке.')
    q.gap(12.38,2)
    q.title('Среднее управляющее давление за рейс','Справа — крайние группы / все в строке',11.5,22.02)
    q.grid(['≤ 1,00 бар','1,00 < p < 1,60','≥ 1,60 бар','Нет данных'],
           [3 if t.pressure is None else 0 if t.pressure<=1 else 2 if t.pressure>=D('1.60') else 1 for t in r.rows],
           (0,2),(A,GREY,BLUE,VIOLET),pitch)
    q.gap(6.13,1)
    def group(ts):return listed(ts,1200 if not q.dense else 150) if ts else 'нет'
    q.p(f'≤ 1,00 бар — {group(low)}.   ≥ 1,60 бар — {group(high)}.',fs,lead=1.18,after=5.7)
    compare='Границы для сравнения.' if q.custom else 'Границы для сравнения, политика САТ их не задаёт.'
    q.p(f'Верхняя группа — {len(high)} из {len(r.pressures)} ({percent(len(high),len(r.pressures))}). Пропусков — {n-len(r.pressures)}. '+compare,fs,G,after=12.38)
    q.title('Срабатывания ABS','Справа — с ABS / все в строке',11.5,22.02)
    q.grid(['Без срабатываний','1–2 срабатывания','3 и более','Нет данных'],
           [3 if t.ab is None else 0 if not t.ab else 1 if t.ab<3 else 2 for t in r.rows],colors=(GREY,A,BLUE,VIOLET),pitch=pitch)
    q.gap(6.13,1)
    most,ts=peaks(r.abs_rows,'ab')
    msg=f'Три и более — № {group(frequent)}.' if frequent else 'Рейсов с тремя и более срабатываниями нет.'
    if ts:msg+=f' Максимум — {most} в № {listed(ts,210)}. Срабатывание ABS не доказывает поломку.'
    else:msg='Данные о срабатываниях ABS отсутствуют.'
    q.p(msg,fs,lead=1.18,after=12.38)
    q.title('Сравнение по нагрузке','Порог T = '+q.t+' т',11.5,20.99)
    data=[]
    rates={}
    missed=0
    for label,rows in [('M > T',r.over),('M ≤ T',r.under),('Нет M' if r.limit else 'Нет T',r.missing if r.limit else r.rows)]:
        known=[t for t in rows if None not in (t.km,t.brakes,t.ab)]
        missed+=len(rows)-len(known)
        if not known:continue
        distance=total(known,'km')
        ab=total(known,'ab')
        rate=ab*10000/distance if distance else None
        if rate is not None:rates[label]=rate
        data.append([bold(label,R if label=='M > T' else N),len(known),fmt(distance),fmt(total(known,'brakes'),0),fmt(ab,0),fmt(rate)])
    q.table(['Группа','Рейсы','Путь, км','Торможения','ABS','ABS на 10 000 км'],data,[76,59,90,120,67,127],pad=2.6 if compact else 3.8,hpad=3.2)
    q.gap(6.69,1)
    note='Частота = сумма ABS × 10 000 / путь группы. '
    if 'M > T' in rates and 'M ≤ T' in rates:
        diff=rates['M > T']-rates['M ≤ T']
        note+=(('При M > T частота '+('выше' if diff>0 else 'ниже')+', чем при M ≤ T.') if diff else 'Частоты совпадают.')+' Причинная связь не установлена.'
    elif not r.valid:note+='Сравнение невозможно. Нет данных в выгрузке по нагрузке. Показаны итоги всех рейсов.'
    elif not r.over:note+='Среди известных максимумов нет перегрузок. Вторую группу для сравнения сформировать нельзя.'
    else:note+='Нет двух групп с известным ненулевым пробегом для сравнения.'
    if missed:note+=f' Нет данных в выгрузке по пути, торможениям и ABS. Строк с пропусками — {missed}.'
    q.p(note,fs)

def span(e):
    start=stamp(e.time,e.calendar)
    if e.end is None:return start+' (конец неизвестен)'
    end=stamp(e.end,e.calendar)
    if e.calendar and e.time//1440==e.end//1440:end=end.split()[-1]
    return start+'–'+end

def chronology(r):
    d=r.focus
    if not d:return 'В выгрузке нет распознанных записей диагностики.'
    lamp=min(r.lamps,key=lambda e:(abs(e.km-d.km),abs(e.time-d.time)),default=None)
    if not any(c.km for c in r.codes):
        first=min(r.codes,key=lambda c:c.time)
        s='При 0 км записи начинаются с '+stamp(first.time,first.calendar)
        if lamp and lamp.end is not None:s+=f', лампа горела с {stamp(lamp.time,lamp.calendar)} до {stamp(lamp.end,lamp.calendar)}'
        s+='.'
        if r.rows:
            t=r.rows[0]
            s+=f' Рейс № {t.no} начался при {fmt(t.odo)} км на отметке {stamp(t.when,t.calendar)}.'
        return s+' После 0 км кодов в журнале нет.'
    s=f'{d.name} при {fmt(d.km)} км, {span(d)}.'
    near=min(r.rows,key=lambda t:abs(t.odo-d.km),default=None)
    hit=r.pair(d)
    left=[t for t in r.rows if t.km is not None and t.odo+t.km<=d.km]
    right=[t for t in r.rows if t.odo>=d.km]
    if hit:s+=f' Начало записи совпадает по времени и пробегу с рейсом № {hit.no}.'
    elif left and right and right[0].no==left[-1].no+1:
        a,b=left[-1],right[0]
        s+=f' Начало между № {a.no} (конец {fmt(a.odo+a.km)} км) и № {b.no} (старт {fmt(b.odo)} км).'
    elif left and r.rows[-1]==left[-1]:
        t=left[-1]
        s+=f' Запись после № {t.no} (конец {fmt(t.odo+t.km)} км).'
    elif near:s+=f' Ближайший старт — № {near.no} при {fmt(near.odo)} км. Однозначной привязки нет.'
    if d.name=='144.00' and all(c.name==d.name for c in r.codes):
        first=min(r.codes,key=lambda c:c.km)
        match=r.pair(first)
        if match and near and near.calendar!=d.calendar:
            s=f'Первая запись при {fmt(first.km)} км относится по пробегу и времени к № {match.no}.'
            if d.air is not None and all(c.air==d.air for c in r.codes):s+=f' Подача во всех записях — {fmt(d.air,2)} бар.'
            s+=f' Последняя запись при {fmt(d.km)} км, {stamp(d.start,d.calendar)}. У № {near.no} календарная дата, привязка по времени невозможна.'
    if lamp:
        if lamp.km<d.km-1 and lamp.km==max(e.km for e in r.lamps):
            s+=f' Лампа в последний раз отмечена раньше, при {fmt(lamp.km)} км ({span(lamp)}).'
        else:s+=f' Лампа при {fmt(lamp.km)} км — {span(lamp)}.'
    residual=[c for c in r.codes if c.name=='143.15' and c.km]
    if len(residual)==2 and r.lamps and max(c.km for c in residual)<min(e.km for e in r.lamps):
        match=r.pair(residual[0])
        if match and r.pair(residual[1])==match:s+=f' Обе записи 143.15 совпали с № {match.no}, до первой сохранённой лампы.'
    air=next((c for c in r.codes if c.name=='143.12' and c.km),None)
    if air and air!=d and (match:=r.pair(air)):
        s+=f' Код 143.12 начался в интервале № {match.no} на отметке {stamp(air.time,air.calendar)}.'
    return s

def sensor_summary(r):
    d=r.focus
    if not r.valid:
        return f'Сравнить доли до и после ошибки датчика нельзя. Нет данных в выгрузке по максимумам нагрузки. Пропуски — {len(r.missing)} из {len(r.rows)}.' if r.limit else 'Сравнить доли до и после ошибки датчика без настройки 100% нельзя.'
    def share(rows):
        known=[t for t in rows if t.high is not None]
        n=sum(t.high>r.limit for t in known)
        return f'{n}/{len(known)} ({percent(n,len(known))}), пропусков {len(rows)-len(known)}'
    before=[t for t in r.rows if t.km is not None and t.odo+t.km<=d.km and t.odo<d.km]
    msg=f'Доля перегрузок до последней записи {d.name} ({fmt(d.km)} км) — {share(before)}.'
    if d.end_km is not None and d.end_km>=d.km:
        after=[t for t in r.rows if t.odo>=d.end_km and t.odo>d.km]
        msg+=f' После неё (от {fmt(d.end_km)} км) — {share(after)}.'
    else:msg+=' Конечный пробег неизвестен, доля после записи не определена.'
    msg+=' Рейсы, пересекающие интервал, исключены. Причинная связь не установлена.'
    if len(r.sensors)>1:msg+=' Расчёт по остальным записям есть в CSV.'
    return msg

def diagnostics(q):
    r=q.r
    zero=sum(c.km==0 for c in r.codes)
    q.title('Журнал диагностики',f'При 0 км — {zero}   /   после 0 км — {len(r.codes)-zero}   /   лампа — {len(r.lamps)}',11.6,19.395)
    groups=defaultdict(list)
    for d in sorted(r.codes,key=lambda d:(d.km,d.start,d.no)):
        groups[(d.name,d.km==0)].append(d)
    rows=[]
    for group in groups.values():
        a,b=group[0],group[-1]
        km='0' if not a.km else fmt(a.km)
        if a.km!=b.km:km+='–'+fmt(b.km)
        durations=sorted(c.end-c.start for c in group if c.end is not None and c.end>=c.start)
        length='—'
        if durations:
            length=hhmm(durations[0])
            if durations[0]!=durations[-1]:length+='–'+hhmm(durations[-1])
            if len(durations)<len(group):length+=f' (нет у {len(group)-len(durations)})'
        rows.append([km+' км',f'{a.name} × {len(group)}   /   {length}',r.meaning(a)])
    if rows:
        dense=len(rows)>7
        q.table(['Пробег','Код и длительность','Что можно заключить'],rows[:14],[119,138,282],
                8.55 if dense else 9.25,2.1 if dense else 3.2,px=4.2,lead=1.16,hpad=3,hs=8.55 if dense else 9.2)
        q.gap(5.22,1)
        note='Указаны пробеги начала, число записей и диапазон длительности в ч:мин. Прочерк — нет данных в выгрузке. Значение 0:00 означает совпадение минут. Расшифровка предварительная.'
        if len(rows)>14:note='Первые 14 групп, все записи есть в CSV. '+note
        q.p(note,8.65,G,after=5.86)
        q.gap(0,.54)
    if r.part:
        part=' '.join(r.part[i:i+3] for i in range(0,len(r.part),3))
        q.text(0,q.y,'Модулятор WABCO '+part+('  •  TEBS E' if r.tebs else ''),8.6*q.s,'B',T,url='https://www.wabco-customercentre.com/catalog/en/'+r.part)
        if r.tebs:q.text(B,q.y,'Справочник WABCO 815 980 242 3, стр. 23–26',8.6*q.s,'B',T,True,url=DOC)
        q.gap(17.22,1)
    q.p(chronology(r),9.2,after=5.22 if r.sensors else 6.9)
    if r.sensors:q.p(sensor_summary(r),9.1,N,True,after=6.9)
    q.gap(0,.54)
    q.call('Утечка воздуха не подтверждена. Отказ тормозов не подтверждён. Нарушение условий эксплуатации по данным ODR не установлено.',9.35)
    q.gap(9.43,2)

def checks(q):
    r=q.r
    rows=[]
    peak,high=peaks(r.rows,'high')
    speed,fast=peaks(r.rows,'speed')
    pressure,press=peaks(r.rows,'pressure')
    ab,brakes=peaks(r.rows,'ab')
    if not r.limit:note='Проверить настройку 100% по гистограмме WABCO.'
    elif not high:
        note=f'№ {listed(r.rows,70)} — проверить запись нагрузки и сопоставить весовые документы с допусками по осям.'
        if r.counter is not None:note+=f' Есть счётчик {r.counter}, но нет пиков.'
    elif r.over:
        note=f'№ {listed(high,70)} — сверить пик {tons(peak)} т с данными взвешивания. Проверить полную массу и нагрузку по осям.'
        if r.special:note+=f' Для № {listed(r.special,75)} проверить расхождение начала и пика.'
    else:
        note=f'№ {listed(high,70)} — сверить наибольший пик {tons(peak)} т с результатом взвешивания и допусками по осям.'
        if r.missing:note+=f' Для {len(r.missing)} пропусков проверить регистрацию нагрузки.'
    rows.append(['Нагрузка',note])
    if fast:
        note=f'№ {listed(fast,70)} — сверить пик {fmt(speed,0)} км/ч с лимитом на участке и одновременным замером нагрузки.'
        if r.speed and (t:=max(r.speed,key=lambda t:t.speed)) not in fast:
            note+=f' В № {t.no} проверить время обоих пиков.'
        rows.append(['Скорость',note])
    codes={c.name for c in r.codes}
    if press:
        note=f'№ {listed(press,75)} — проверить управляющее давление ({fmt(pressure,2)} бар в среднем)'
        if ab:note+=' и торможения с ABS в № '+listed(brakes,100)
        note+='.'
        if any(t and b<=D("6.5") for a,b,t in r.air):note+=' Отдельно проверить подачу из-за замеров до 6,5 бар.'
        if '144.00' in codes and r.tebs:note=f'№ {listed(press,75)} — проверить среднее {fmt(pressure,2)} бар. Из-за 144.00 сравнить подачу с показанием контрольного манометра.'
        rows.append(['Пневматика',note])
    if r.focus:
        d=r.focus
        hit=r.pair(d)
        actions={'69.04':'цепь внутреннего датчика нагрузки и его показания','69.12':'внутренний датчик нагрузки и цепь питания',
                 '251.05':'целостность проводки питания','251.12':'питание и проводку модулятора','220.09':'разъёмы и линию связи с тягачом',
                 '06.04':'проводку датчика колеса f','144.00':'датчик подачи и его сигнал','253.14':'параметры блока до начала эксплуатации'}
        if not any(c.km for c in r.codes) and '253.14' in codes and r.tebs:
            note='По коду 253.14 до № 1 проверить параметры блока до начала эксплуатации.'
        else:
            pos=f'в интервале № {hit.no}' if hit else f'при {fmt(d.km)} км без привязки к рейсу'
            action=(actions.get(d.name) if r.tebs else None) or 'память ошибок и расшифровку по документации модулятора'
            note=f'По коду {d.name} {pos} проверить {action}.'
        if r.tebs:
            if '143.15' in codes:note+=' По 143.15 проверить сброс давления управления.'
            if '61.05' in codes:note+=' Проверить резервную цепь по 61.05.'
            if '142.05' in codes and not d.km:note+=' Проверить цепь клапана по 142.05.'
        rows.append(['Ошибки',note])
    q.table(['Направление','Что проверить и почему'],rows,[83,456],9.05,2.7,hs=9.05,hpad=3.3,lead=1.18)

def final_page(q):
    diagnostics(q)
    r=q.r
    terms=q.terms
    badge='Политика от '+warranty.human_date(terms) if not q.custom else 'Действующая редакция'
    q.title('Гарантия САТ',badge+'  •  на пробеге '+fmt(r.odo)+' км',11.6,18.21)
    def remaining(km):
        if r.odo is None:return 'пробег неизвестен'
        if r.odo<km:return 'осталось '+fmt(km-r.odo)+' км'
        if r.odo==km:return 'предел достигнут'
        return ('превышение ' if q.custom else 'превышение на ')+fmt(r.odo-km)+' км'
    descriptions=[]
    for prefix,label in [('base','Базовая гарантия'),('brake','Пневматическая тормозная система')]:
        months,km=terms[prefix+'_months'],terms[prefix+'_km']
        if prefix=='brake' and not q.custom:label+=' без расходных элементов'
        duration=str(months)+(' мес.' if q.custom else ' месяца') if months else 'срок не указан'
        mileage=fmt(km,0)+' км, '+remaining(km) if km else 'пробег не указан'
        descriptions.append(label+' — '+duration+(', ' if q.custom else ' или ')+mileage+'.')
    if q.custom:
        q.p(' '.join(descriptions+[terms['brake_note'],terms['period_note']]),9.25,after=5.22)
        q.p('Дата передачи неизвестна, календарный статус не определён. '+terms['use_note'],9.05,after=5.22)
        q.p(terms['decision_note']+' По ODR решение об отказе не принимается.',9.05,after=8.42)
    else:
        q.p(' '.join(descriptions)+' Действует более ранний предел. Эти условия не распространяются автоматически на любой датчик.',9.25,after=5.22)
        q.p('Срок обычно идёт с передачи покупателю. Дата передачи и особые условия неизвестны, календарный статус не определён. П. 4.3.1 «а», «д» требует соблюдать руководство и указанные в технической документации пределы полной массы и нагрузки на каждую ось. Расчётные 110% не дают дополнительного допуска.',9.05,after=5.22)
        q.p('При соблюдении условий гарантия покрывает дефекты конструкции, производства и материалов. Подтверждённое нарушение руководства служит основанием для отказа. Причину и ответственность определяет комиссия с участием покупателя и изготовителя или поставщика. При согласии составляют акт-рекламацию. По ODR решение об отказе не принимается.',9.05,after=8.42)
    checks(q)

SECTIONS=(first_page,load_page,speed_page,brakes_page,final_page)

def compose(r,n):
    section=SECTIONS[n-1]
    def trial(scale):
        page=Page(r,n,scale)
        section(page)
        # On busy pages tighten the section gaps before reducing text sizes.
        budget=(1.03,1 if len(r.over)>150 else .3,.3,2.23 if len(r.over)>150 else 2.52,.05)[n-1]
        if page.y<784 or (page.y-784)<sum(page.flex.values())*budget:
            page.distribute()
        return page
    page=trial(1.15)
    if page.y<=784.4:return page
    lo,hi=55,115
    while lo+1<hi:
        middle=(lo+hi)//2
        test=trial(middle/100)
        if test.y<=784.4:lo=middle
        else:hi=middle
    page=trial(lo/100)
    if page.y>790:
        from odr import InputError
        raise InputError('Для пяти страниц слишком много записей. Сократите период выгрузки.')
    return page

def generate(r,source,active=None,files=None):
    r=copy(r)
    r.terms=active if active is not None else warranty.DEFAULT
    out=io.BytesIO()
    canvas=Canvas(out,pagesize=A4,pageCompression=1,pdfVersion=(1,7),initialFontName='I')
    canvas.setTitle('Отчёт об эксплуатации полуприцепа '+r.model+' · '+r.vin+' · '+r.date)
    canvas.setAuthor('WabcoReports')
    embed_csv(canvas,files if files is not None else r.attachments())
    for n in range(1,6):compose(r,n).paint(canvas,source)
    canvas.save()
    return out.getvalue()
