"""Five-page A4 report and three embedded, independently downloadable CSVs."""
from collections import Counter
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
from odr import D,fmt,percent,tons,ids,hours,ranges,series,time_share,hhmm,trip_count,stamp,total

for face,weight in [('I','400Regular'),('B','700Bold')]:
    fm.registerFont(TTFont(face,str(Path(__file__).parent/'fonts'/f'Inter_{weight}.ttf')))
N='#132F48'; I='#233B4A'; G='#495F6E'; T='#006C68'; R='#AD3522'; W='#FFFFFF'
L='#D5E1E5'; BG='#F1F6F7'; MINT='#E7F4F1'; AMBER='#D77A33'; CYAN='#80B8B4'
CW,CH=A4
M=30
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

def tolines(text,w,size,font):
    lines=[]
    width=lambda a:fm.stringWidth(a,font,size)
    for para in str(text).replace('№ ', '№\xa0').split('\n'):
        s=''
        for word in para.split(' '):
            if width((s+' '+word).strip())>w and s:
                lines.append(s);s=''
            while width(word)>w:
                j=len(word)-1
                while j>1 and width(word[:j])>w:j-=1
                lines.append(word[:j]);word=word[j:]
            s=(s+' '+word).strip()
        lines.append(s)
    return lines

class Page:
    def __init__(self,r,n,heading,title,sections,policy,compact=False):
        self.r=r;self.n=n;self.heading=heading;self.title=title
        self.terms=getattr(r,'terms',warranty.DEFAULT)
        self.custom=self.terms['id']!='original'
        self.policy=policy;self.compact=compact
        if self.custom:
            keys={1:['base','load','use'],2:['load'],3:['use','load'],4:['brake'],
                  5:['base','brake','decision']}[n]
            refs=list(dict.fromkeys(self.terms[k+'_ref'] for k in keys if self.terms[k+'_ref']))
            self.policy=('п. ' if len(refs)==1 else 'пп. ')+', '.join(refs) if refs else ''
        self.src=ranges(set().union(*(r.sources[k] for k in sections.split())))
        self.ops=[];self.y=0
    def text(self,x,y,t,sz=10,f='I',color=I,align='l',bound=B,url=None):
        s=str(t)
        if fm.stringWidth(s,f,sz)>bound:
            while s and fm.stringWidth(s+'…',f,sz)>bound:s=s[:-1]
            s+='…'
        self.ops.append(('t',x,y,s,sz,f,color,align,url))
    def box(self,x,y,w,h,co):
        self.ops.append(('b',x,y,w,h,co))
    def gap(self,n=10):
        self.y+=n*(.74 if self.compact else 1)
    def title2(self,s,side=''):
        self.box(0,self.y+1,2.7,12,T)
        self.text(8,self.y,s,12.7,'B',N)
        if side:self.text(B,self.y+2,side,8.7,'I',G,'r',B-14-fm.stringWidth(s,'B',12.7))
        self.y+=19 if self.compact else 22
    def p(self,s,size=10.1,color=I,bold=False,after=10):
        f='B' if bold else 'I'
        for line in tolines(s,B,size,f):
            self.text(0,self.y,line,size,f,color)
            self.y+=size*1.38
        self.gap(after)
    def call(self,head,body,alert=False):
        lines=tolines(body,B-128,9.95,'I')
        h=max(35,19+len(lines)*13.4)
        self.box(0,self.y,B,h,'#FFF1E9' if alert else MINT)
        self.box(0,self.y,3,h,R if alert else T)
        self.text(11,self.y+10,head,9.9,'B',R if alert else T,bound=103)
        for j,s in enumerate(lines):
            self.text(117,self.y+10+13.4*j,s,9.95)
        self.y+=h;self.gap(11)
    def table(self,header,rows,widths,align=None,fs=9.45,pad=5,bold=(0,),after=12,bar=None,hs=8.55):
        widths=[x*B/sum(widths) for x in widths]
        align=align or ('l'+'r'*(len(widths)-1))
        if self.compact:pad*=.8
        for i,row in enumerate([header]+rows):
            info=[];h=0
            for j,(s,w) in enumerate(zip(row,widths)):
                co,f=(W,'B') if i==0 else ((N,'B') if j in bold else (I,'I'))
                if isinstance(s,tuple):s,co=s;f='B'
                size=hs if i==0 else fs
                inset=max(pad,3.8) if bar and j>bar[0] else pad
                lines=tolines(s,w-2*inset,size,f)
                h=max(h,len(lines)*size*1.30+pad*2)
                info.append((lines,w,co,f))
            self.box(0,self.y,B,h,N if not i else W if i%2 else BG)
            x=0
            for j,(lines,w,co,f) in enumerate(info):
                a=align[j]
                inset=max(pad,3.8) if bar and j>bar[0] else pad
                tx=x+{'l':inset,'c':w/2,'r':w-inset}[a]
                top=self.y+(h-len(lines)*size*1.3)/2+.11*size
                if i and bar and j==bar[0]:
                    bw=w-2*pad-25
                    self.box(x+pad,self.y+h/2-3,bw,6,L)
                    self.box(x+pad,self.y+h/2-3,bw*int(lines[0])/bar[1],6,T)
                for k,s in enumerate(lines):
                    self.text(tx,top+k*size*1.30,s,size,f,co,a,w-2*pad)
                x+=w
            self.y+=h
        self.box(0,self.y,B,.65,L);self.gap(after)
    def grid(self,labels,values,right,hot=(1,2),colors=(L,CYAN,T),size=14):
        rows=self.r.rows
        if not rows:return
        counts=Counter(values)
        offsets=[0,179,368,B]
        for j,t in enumerate(labels):
            x=offsets[j];self.box(x,self.y+1,8,8,colors[j])
            self.text(x+12,self.y,f'{counts[j]}  ·  {t}',8.9,'B',I,bound=offsets[j+1]-x-13)
        self.y+=17
        n=len(rows)
        nc=min(max(65,math.ceil(n/12)),130)
        if n<30:nc=max(n,20)
        nr=math.ceil(n/nc)
        self.text(0,self.y,'Рейсы №',8.4,'B',G)
        self.text(68,self.y,'Одна отметка — один рейс, слева направо по номерам' if counts[-1]==0 else f'Фиолетовым отмечены пропуски данных — {counts[-1]}',8.3,'I',G)
        self.text(B,self.y,right,8.35,'B',G,'r')
        self.y+=14
        rh=min(size,112/nr)
        cell=(B-137)/nc
        for i in range(nr):
            sub=rows[i*nc:(i+1)*nc]
            vals=values[i*nc:(i+1)*nc]
            label=i%math.ceil(6.6/rh)==0
            label_size=min(8.4,rh*.93)
            if label:
                self.text(0,self.y+(rh-label_size)/2,f'{sub[0].no}–{sub[-1].no}',label_size,'I',G)
            for k,v in enumerate(vals):
                ch=rh*.67+(rh*.15 if v==2 else 0)
                x=68+k*cell
                self.box(x,self.y+(rh-ch)/2,cell*.86,ch,colors[v] if v>=0 else '#9166B0')
            if label:
                self.text(B,self.y+(rh-label_size)/2,f'{sum(v in hot for v in vals)} из {len(vals)}',label_size,'B',N,'r')
            self.y+=rh
        self.gap(9)

    def paint(self,c,name):
        y0=89
        ratio=min(1.07,683/max(1,self.y))
        if ratio<.83:raise ValueError('layout overflow')
        ops=self.ops;self.ops=[]
        c.bookmarkPage('page'+str(self.n));c.addOutlineEntry(self.title,'page'+str(self.n))
        self.box(-M,0,CW,4,N);self.box(0,0,80,4,'#0BA9A0')
        self.text(0,18,self.r.model or 'Модель —',12.5,'B',N,bound=81)
        self.text(87,20,'WABCO ODR TRACKER',8.85,'B',T)
        self.text(222,20,'VIN  '+(self.r.vin or '—'),9.55,'B',N)
        self.text(B,20,'Данные на '+(self.r.date or '—'),9,'B',N,'r')
        self.box(0,42,B,.8,L)
        size=min(21.4,21.2*B/fm.stringWidth(self.title,'B',21.2))
        self.text(0,55,self.title,size,'B',N)
        self.box(0,787,B,.8,N)
        self.text(0,795,'ODR   /   '+brief(name,46)+'   ·   стр. '+self.src,8.25,'B',T,bound=B-49)
        version='Гарантийная политика САТ от '+warranty.human_date(self.terms)
        if self.custom:version+='   /   '+self.terms['id'][:8]
        if self.policy:version+='    ·    '+self.policy
        for j,line in enumerate(tolines(version,B-58,8.3,'I')[:2]):
            self.text(0,809+j*10,line,8.3,'I',G,bound=B-58)
        self.text(B,800,f'0{self.n} / 05',10,'B',N,'r')
        for items,yoffset,factor in [(self.ops,0,1),(ops,y0,ratio)]:
            for op in items:
                x=M+op[1];y=yoffset+factor*op[2]
                if op[0]=='b':
                    _,_,_,w,h,color=op
                    c.setFillColor(HexColor(color));c.rect(x,CH-y-h*factor,w,h*factor,fill=1,stroke=0)
                else:
                    _,_,_,s,sz,f,col,a,url=op
                    sz*=min(1,factor**.75)
                    c.setFont(f,sz);c.setFillColor(HexColor(col))
                    {'l':c.drawString,'r':c.drawRightString,'c':c.drawCentredString}[a](x,CH-y-sz*.82,s)
                    if url:c.linkURL(url,(x,CH-y-sz-3,x+fm.stringWidth(s,f,sz),CH-y+2),thickness=0)
        c.showPage()

def listids(q,rows,maxlen=160):
    lst=ids(rows)
    limit=min(75,maxlen) if q.compact else maxlen
    if len(lst)<=limit:return lst
    return ', '.join(map(str,[t.no for t in rows[:6]]))+'… (все номера в CSV)'

def extrema(rows,field):
    maximum=max((getattr(t,field) for t in rows if getattr(t,field) is not None),default=None)
    return [t for t in rows if getattr(t,field)==maximum] if maximum is not None else []

def first_page(r,compact):
    q=Page(r,1,'Итоги эксплуатации','Отчёт об эксплуатации полуприцепа '+(r.model or ''),'main trips load diag events hist','п. 4.3.1, подп. «а» и «д», п. 7.3.',compact)
    q.src=f'1–{r.page_count}' if r.page_count>1 else '1'
    count=f'{len(r.rows)} из {fmt(r.total,0)}' if r.total is not None else str(len(r.rows))
    q.table(['Общий пробег, км','Рейсов в анализе','Наработка, ч:мин','Торможения'],
            [[fmt(r.odo),count,hhmm(r.hours) or '—',fmt(r.brakes,0)]],
            [141,143,133,118],'cccc',16 if len(count)>10 else 17.5,7.3,(0,1,2,3),15)
    warnings=[w for w in r.warnings if not w.startswith('Без максимума')]
    if warnings:q.p(' '.join(warnings),9.35,R,True)
    over=r.over
    peaks=extrema(r.rows,'high')
    high=extrema(r.rows,'low')
    fast=extrema(r.rows,'speed')
    brakes=extrema(r.rows,'ab')
    press=extrema(r.rows,'pressure')
    q.title2('Что показал регистратор','Ссылки на исходный отчёт WABCO')
    if r.valid:
        load=f'Пик выше {tons(r.limit)} т (110%) в {len(over)} из {len(r.valid)} рейсов ({percent(len(over),len(r.valid))}). Пропусков — {len(r.missing)}.'
    else:
        load=f'Счётчик WABCO — {fmt(r.counter,0)}. '+('Нет максимумов нагрузки по рейсам.' if not peaks else 'Настройка 100% не определена.')
    detail=(f'Пик {tons(peaks[0].high)} т в № {listids(q,peaks,28)}. Стр. ODR {ranges(t.page for t in peaks[:6])}.' if peaks else 'Настройка и гистограмма на стр. 2 отчёта.')
    speed=f'Пик {fmt(fast[0].speed,0)} км/ч в № {listids(q,fast,24)}. Выше 90 км/ч — {sum(t.speed>90 for t in r.speeds)} из {len(r.speeds)}. Пропусков — {len(r.rows)-len(r.speeds)}.' if fast else NO
    evidence=(f'Оба порога превышены за рейс — {len(r.speed)}. ' if r.valid else '')+(f'Одновременно — {len(r.fast_events)} из {len(r.pairs)} замеров в событиях.' if r.pairs and r.limit else 'Сопоставление на стр. 3 отчёта.')
    ab=(f'Всего срабатываний ABS — {total(r.rows,"ab")}. Максимум за рейс — {brakes[0].ab}.' if brakes else NO)
    ab_ref=(f'Среднее давление до {fmt(press[0].pressure,2)} бар в № {listids(q,press,30)}.' if press else '')
    if brakes and brakes[0].ab:ab_ref+=' Пик ABS в № '+listids(q,brakes,68)+'.'
    d=r.focus
    diag=f'После 0 км — {sum(x.km>0 for x in r.codes)} из {len(r.codes)} записей. Код {d.name} при {fmt(d.km)} км.' if d else 'Распознанных записей о неисправностях нет.'
    q.table(['Показатель','Что зафиксировано','Где проверить'],[
        [('Перегрузка',R if over else N),load,detail],
        ['Скорость',speed,evidence],
        ['Пневматика и тормоза',ab,ab_ref or NO],
        ['Диагностика',diag,f'Диагностика, стр. {ranges(r.sources["diag"])}. События, стр. {ranges(r.sources["events"])}.']
    ],[96,250,189],'lll',9.65,5,after=13)
    if r.rows:
        q.title2('Нагрузка по порядку рейсов')
        q.grid(['Без перегрузки','Часть замеров выше','Все замеры выше'],[
            -1 if r.limit is None or t.high is None or t.high>r.limit and t.low is None else
            0 if t.high<=r.limit else 2 if t.low>r.limit else 1 for t in r.rows],
            'Выше порога',colors=('#BFCFDC',AMBER,R),size=14)
        if r.valid:
            longest,gr=series(over)
            summary=''
            if longest>=2:
                g=gr[0]
                summary=f'Самая длинная серия перегрузок — {longest} подряд (№ {g[0][1].no}–{g[-1][1].no}). '
            if high:summary+=f'Наибольший минимум — {tons(high[0].low)} т в № {listids(q,high,60)}. '
            if r.steady:
                summary+=f'Минимум выше порога в {len(r.steady)} из {len(r.valid)} рейсов. Путь этих рейсов — {fmt(total(r.steady,"km"))} км. Точный путь с перегрузкой неизвестен.'
            elif not over:summary+='По известным максимумам превышений порога нет.'
            if r.missing:summary+=' Пропуск прерывает серию.'
            q.p(summary,9.75,after=11)
        else:q.p('Установить число рейсов с перегрузкой нельзя. По общему счётчику невозможно определить номера рейсов.',9.85,after=10)
        q.title2('Проверка полноты данных','Рейсы на стр. '+ranges(r.sources['trips']))
        sequence=f'№ {r.rows[0].no}–{r.rows[-1].no} без разрывов.' if not r.gaps else ''
        dates=sum(t.calendar for t in r.rows)
        summary=f'В ODR обработано рейсов — {fmt(r.n,0)}, распознано — {len(r.rows)}. {sequence} В пути — {hours(total(r.rows,"duration"))}. С датой начала — {dates}, с наработкой — {len(r.rows)-dates}.'
        if any(t.km is None or t.brakes is None or t.duration is None for t in r.rows):
            summary+=f' Пропуски по пути, торможениям и времени — {sum(t.km is None for t in r.rows)}, {sum(t.brakes is None for t in r.rows)} и {sum(t.duration is None for t in r.rows)}. Суммы даны по заполненным строкам.'
        q.p(summary,9.45,after=6)
        def line(label,summary,rows,hist,digits):
            delta=summary-rows if summary is not None and rows is not None else None
            return [label,fmt(summary,digits),fmt(rows,digits),('+' if delta and delta>0 else '')+fmt(delta,digits),fmt(hist,digits)]
        q.table(['Показатель','Сводка','По рейсам','Сводка − рейсы','Гистограмма'],[
            line('Путь, км',r.odo,total(r.rows,'km'),r.hist_km,1),
            line('Торможения',r.brakes,total(r.rows,'brakes'),r.hist_brakes,0)],
            [106,95,96,116,104],fs=9.35,pad=3.45,after=7)
    q.p('К PDF приложены три файла CSV с рейсами, событиями и диагностикой.',9.45,G,after=9)
    note=q.terms['load_note'] if q.custom else 'По п. 4.3.1 «д» нужно сверить полную массу и нагрузку на каждую ось с технической документацией.'
    q.call('Для гарантии',(note+' ' if note else '')+'Порог 110% используется только для подсчёта перегрузок в отчёте.')
    return q

def load_distribution(q,r):
    if not r.load_bins or not r.hist_km:return
    q.title2('Путь по диапазонам осевой нагрузки','Гистограмма WABCO, стр. '+ranges(r.sources['load']))
    bins=r.load_bins[:20]
    n=(len(bins)+1)//2
    top=max(v for _,_,v in bins)
    step=18 if q.compact else 20
    for j in range(2):
        x=j*(B+10)/2
        w=(B-10)/2
        q.box(x,q.y,w,step,N)
        for label,offset,align in [('Нагрузка',6,'l'),('Путь, км',107,'r'),('Доля',w-6,'r')]:
            q.text(x+offset,q.y+5,label,8.7,'B',W,align)
        for k,(a,b,v) in enumerate(bins[j*n:(j+1)*n]):
            y=q.y+(k+1)*step
            if k%2:q.box(x,y,w,step,BG)
            q.text(x+6,y+5,f'{fmt(a,0)}–{fmt(b,0)}%',9.15,'B',N)
            q.text(x+107,y+5,fmt(v,0),9.2,'I',I,'r')
            q.box(x+116,y+step/2-2,87,4,L)
            q.box(x+116,y+step/2-2,87*float(v/top),4,T)
            q.text(x+w-6,y+5,percent(v,r.hist_km),9.15,'I',I,'r')
    q.y+=step*(n+1)+7
    upper=sum(v for a,b,v in r.load_bins if a>=110)
    note=f'Всего по гистограмме — {fmt(r.hist_km,0)} км.'
    if any(a==110 for a,b,v in r.load_bins):
        note+=f' В диапазонах от 110% — {fmt(upper,0)} км. Отделить ровно 110% и определить номера рейсов по этим интервалам нельзя.'
    if len(r.load_bins)>20:note+=' Показаны первые 20 интервалов.'
    q.p(note,9.65,after=10)

def load_register(q,r):
    levels={}
    for t in r.over:levels.setdefault(t.high,[]).append(t)
    keys=sorted(levels,reverse=True)
    q.title2('Рейсы с максимумом выше '+tons(r.limit)+' т (110%)',trip_count(len(r.over)))
    dense=len(keys)>15
    shown=keys[:(35 if dense else 15)]
    if len(keys)>len(shown):
        q.p('Показаны самые высокие значения. Полный реестр — в trips.csv.',9.25,G,after=6)
    items=[[tons(x),(r.excess(x),R),len(levels[x]),ids(levels[x])] for x in shown]
    header=['Пик, т','Сверх '+tons(r.limit)+' т (% от '+tons(r.base)+' т)','Рейсы','Номера рейсов']
    if dense:
        widths=[41,106,63,325]
        fs,pad,hs=(7.7,1.04,7.5) if len(keys)>24 else (8.75,2.4,8.1)
    else:
        widths=[48,129,84,274]
        fs,pad,hs=9.35,4.35,8.55
    if q.compact:
        pad=min(pad,2.85)
        if len(r.over)>260:
            for row,x in zip(items,shown):row[3]=listids(q,levels[x],160)
    q.table(header,items,widths,'llrl',fs,pad,(0,2),9,bar=(2,max(x[2] for x in items)),hs=hs)

def load_page(r,compact):
    q=Page(r,2,'Нагрузка на оси','Нагрузка на оси','load trips main','п. 4.3.1, подп. «д».',compact)
    peaks=extrema(r.rows,'high')
    peak=peaks[0] if peaks else None
    if r.base:
        q.table(['Настройка WABCO (100%)','Расчётный порог нагрузки (110%)','Фактический максимум'],
            [[tons(r.base)+' т',f'{tons(r.base)} × 1,10 = {tons(r.limit)} т',
              (tons(peak.high)+' т' if peak else 'Нет данных',R if r.over else N)]],
            [156,220,159],'lll',11.4,6,(0,1,2),9)
        q.p('За 100% принята суммарная нагрузка на оси из WABCO. Ровно 110% перегрузкой не считается. В тоннах показана разница с порогом, в скобках — доля нагрузки от настройки WABCO.',9.7)
    if r.valid:
        nums=[sum(t.high<=r.base for t in r.valid),sum(r.base<t.high<=r.limit for t in r.valid),len(r.over)]
        q.table([f'До {tons(r.base)} т включительно',f'Свыше {tons(r.base)} до {tons(r.limit)} т включительно',f'Выше {tons(r.limit)} т'],[
            [(f'{trip_count(n)}  ·  {percent(n,len(r.valid))}',col) for n,col in zip(nums,[N,T,R if r.over else N])]
        ],[150,213,172],'ccc',9.85,5,(),8)
        if r.over:
            q.p(f'Рейс № {peak.no}. Пик {tons(peak.high)} т. Превышение порога — {tons(peak.high)} − {tons(r.limit)} = {tons(peak.high-r.limit)} т. Доля от настройки — {percent(peak.high,r.base)}.',9.6,N,True,after=7)
        else:
            q.call('Результат',f'Пик в рейсе № {peak.no} — {tons(peak.high)} т ({percent(peak.high,r.base)}). До порога осталось {tons(r.limit-peak.high)} т. По известным максимумам перегрузок нет.')
        if r.missing:
            q.p(f'Максимум известен для {len(r.valid)} из {len(r.rows)} рейсов. Нет данных по № {listids(q,r.missing,98)}. Доли рассчитаны по заполненным строкам.',9.55,G,after=7)
        if r.over:load_register(q,r)
        if not r.over or len(set(t.high for t in r.over))<=6:load_distribution(q,r)
        if r.inconsistent:
            info=f'«Начало» выше «Макс.» в {len(r.inconsistent)} из {len(r.rows)} рейсов. '
            if r.special:info+='В № '+listids(q,r.special,92)+' порог превышен только в графе «Начало». Такие записи исключены из подсчёта. '
            q.p(info+'Для расчёта использована графа «Макс.».',9.5,G)
        discrepancy=f'Разница — {abs(r.counter-len(r.over))}. Причина расхождения по выгрузке не установлена.' if r.counter!=None and r.counter!=len(r.over) else ''
        q.call('Сверка итогов',f'Счётчик WABCO «Езда с перегрузкой» — {fmt(r.counter,0)}. По графе «Макс.» — {len(r.over)} из {len(r.valid)}. {discrepancy} Показатели не складываются.')
    elif not r.base:
        q.call('Нет настройки','Без однозначной настройки 100% нельзя установить расчётный порог или долю перегрузок.',True)
        rows=sorted((t for t in r.rows if t.high!=None),key=lambda t:-t.high)[:12]
        if rows:q.table(['Рейс','Начало, т','Мин., т','Макс., т','Стр. ODR'],[[t.no,fmt(t.start),fmt(t.low),fmt(t.high),t.page] for t in rows],[1,1,1,1,1])
    else:
        q.call('Нет максимумов',f'В {len(r.rows)} строках рейсов нет максимума нагрузки. Долю перегрузок и номера рейсов с превышением определить нельзя.',True)
        load_distribution(q,r)
        q.call('Счётчик WABCO',f'«Езда с перегрузкой» — {fmt(r.counter,0)}. Без максимумов по рейсам проверить этот показатель нельзя.')
    return q

def paired_measurements(q,r):
    q.title2('Одновременные замеры скорости и нагрузки',f'В событиях — {len(r.pairs)} из {len(r.events)}')
    if r.pairs and len(r.steady)<5:
        q.p('В таблице показаны события с максимальной скоростью, максимальной нагрузкой и превышением порога. Отдельно учтены превышения из журнала диагностики.',9.55,after=7)
    if not r.pairs and not r.diag_pairs:
        q.p('В журналах нет распознанных пар скорости и нагрузки. По двум максимумам рейса определить нагрузку в момент пика скорости нельзя.',9.7)
        return
    selected=[]
    if r.pairs:
        selected=[max(r.pairs,key=lambda e:e.speed),max(r.pairs,key=lambda e:e.load)]
        selected+=sorted(r.loaded_events,key=lambda e:-e.speed)
    diagnostic=[e for e in r.diag_pairs if r.limit and e.load>r.limit]
    if not r.pairs:
        q.p(f'Среди событий нет полных пар. В диагностике их {len(r.diag_pairs)} из {len(r.codes)}. '+('Все они при 0 км.' if not any(d.km for d in r.diag_pairs) else ''),9.5,after=7)
        selected+=sorted(r.diag_pairs,key=lambda d:-d.speed)
    selected=sorted(set(selected+diagnostic),key=lambda e:(-e.speed,-e.load,e.page,e.no))
    shown=selected[:(4 if q.compact else 6)]
    rows=[]
    for e in shown:
        t=r.pair(e)
        hot=r.limit and e.load>r.limit
        if hasattr(e,'name'):kind=e.name
        else:kind='ABS' if 'ABS' in e.kind else 'RSS' if 'RSS' in e.kind else 'Лампа' if 'ламп' in e.kind.lower() else 'Событие'
        rows.append([f'{kind} № {e.no}',fmt(e.km),fmt(e.speed,0),
                     (tons(e.load),R) if hot else tons(e.load),r.excess(e.load),t.no if t else '—',e.page])
    q.table(['Запись','Одометр, км','км/ч','Тонны','Сверх 110% (% от базы)','Рейс','Стр. ODR'],
            rows,[95,81,47,50,146,43,60],fs=9.35,pad=3.35,after=6)
    above=r.fast_events+[d for d in diagnostic if d.speed>90]
    if r.limit:
        if above:
            msg=f'Одновременно выше {tons(r.limit)} т и 90 км/ч в журналах — {len(above)}. Для проверки нарушения нужен лимит на участке.'
        else:msg=f'Ни один парный замер не показал одновременно более {tons(r.limit)} т и более 90 км/ч.'
        if r.loaded_events or diagnostic:
            e=max(r.loaded_events+diagnostic,key=lambda e:e.speed)
            msg+=f' Максимальная скорость при перегрузке среди парных замеров — {fmt(e.speed,0)} км/ч при {tons(e.load)} т.'
    else:msg='Без настройки нагрузки оценить перегрузку в момент события нельзя.'
    if not r.pairs and not any(e.km for e in r.diag_pairs):
        msg='Парные замеры есть только при нулевом пробеге. Подтвердить скорость при перегрузке в эксплуатации нельзя.'
    q.p(msg,9.7,R if above else N,True,after=5)
    detail='Рейс указан при совпадении пробега и времени. Полные журналы — в events.csv и diagnostics.csv.'
    if len(shown)<len(selected):detail='Показана часть замеров. '+detail
    q.p(detail,9.2,G,after=0)

def many_steady(q,r):
    # Three newspaper-style columns, ordered downwards by trip number.
    tail=copy(q)
    tail.ops=[]
    tail.y=0
    paired_measurements(tail,r)
    available=max(120,min(625,788-tail.y)-q.y)
    ncols=3 if len(r.steady)>66 else 2
    rows=r.steady[:min(135,ncols*int(available/8))]
    count=3 if len(rows)>66 else 2
    nr=math.ceil(len(rows)/count)
    space=6
    width=(B-space*(count-1))/count
    fs=6.9 if count==3 else 8.3
    h=min(13.5,available/nr)
    fields=['№','Мин.','Пик','Сверх (% базы)','км/ч','км','Стр.']
    cols=[16,19,19,56,20,25,17]
    for j in range(count):
        left=j*(width+space)
        group=rows[j*nr:(j+1)*nr]
        for k,t in enumerate([None]+group):
            y=q.y+h*k
            if not k or k%2==0:q.box(left,y,width,h,N if not k else BG)
            row=fields if not k else [t.no,tons(t.low),tons(t.high),r.excess(t.high).replace(' т',''),fmt(t.speed,0),fmt(t.km),t.page]
            x=left
            for m,(v,w) in enumerate(zip(row,cols)):
                w=w*width/sum(cols)
                font='B' if not k or m==0 else 'I'
                size=min(fs,(w-1.6)/fm.stringWidth(str(v),font,1))
                q.text(x+w/2,y+(h-size)/2,v,size,font,W if not k else R if m==3 else N,'c',w)
                x+=w
    q.y+=h*(nr+1)+7
    if len(r.steady)>len(rows):q.p(f'Показано рейсов — {len(rows)} из {len(r.steady)}. Все строки есть в trips.csv.',9.1,G,after=5)

def speed_page(r,compact):
    q=Page(r,3,'Скорость и нагрузка','Скорость с грузом','trips events load diag speed','п. 4.3.1, подп. «а» и «д», п. 7.3.',compact)
    dense=len(r.steady)>66
    known=[t for t in r.valid if t.speed is not None]
    fast=[t for t in r.speeds if t.speed>90]
    if known:
        title=f'Перегрузка и скорость выше 90 км/ч за рейс — {len(r.speed)} из {len(known)}'
        vals=[-1 if t.high is None or t.speed is None else 0 if t.high<=r.limit or t.speed<=90 else 1 if t.speed<=100 else 2 for t in r.rows]
        labels=['Остальные рейсы','Перегрузка и 91–100 км/ч','Перегрузка и > 100 км/ч']
    else:
        title=f'Скорость выше 90 км/ч — {len(fast)} из {len(r.speeds)} рейсов с данными'
        vals=[-1 if t.speed is None else 0 if t.speed<=90 else 1 if t.speed<=100 else 2 for t in r.rows]
        labels=['До 90 км/ч','91–100 км/ч','Свыше 100 км/ч']
    q.title2(title)
    if dense:
        q.grid(labels,vals,'Оба условия',colors=('#BFCFDC',AMBER,R),size=6.9)
    else:
        q.grid(labels,vals,'Оба условия' if known else 'Выше 90 км/ч',colors=('#BFCFDC',AMBER,R),size=11.4)
    if known and not dense:
        q.p(f'Оба порога превышены в {percent(len(r.speed),len(known))} рейсов с полными данными. Пропусков — {len(r.rows)-len(known)}. Границы скорости служат для сравнения.',9.5,G,after=7)
    if not known:
        q.p('Связь скорости и перегрузки по рейсам оценить нельзя. Показаны доступные значения скорости без отбора по нагрузке.',9.8,after=8)
    group=r.speed or fast
    if group:
        rows=[]
        for l,h,label in [(90,95,'91–95'),(95,100,'96–100'),(100,105,'101–105'),(105,110,'106–110'),(110,999,'Свыше 110')]:
            sub=[t for t in group if l<t.speed<=h]
            if sub:rows.append([label,len(sub),ids(sub) if len(sub)<=90 else listids(q,sub,260)])
        q.table(['Пик, км/ч','Рейсы','Номера рейсов с перегрузкой' if r.speed else 'Номера рейсов без отбора по нагрузке'],
                rows,[70,78,387],'lrl',8.35 if dense else 9.25,2 if dense else 3.55,(0,1),7,(1,max(i[1] for i in rows)))
    if r.speeds:
        peak=max(r.speed or r.speeds,key=lambda t:t.speed)
        summary=f'В № {peak.no} пик скорости — {fmt(peak.speed,0)} км/ч. '
        if peak.high is not None:summary+=f'Нагрузка от {tons(peak.low)} до {tons(peak.high)} т. ' if peak.low is not None else f'Пик нагрузки — {tons(peak.high)} т. '
        else:summary+='Нагрузка неизвестна. '
        if dense:
            q.p('Пики могли не совпасть. Без ограничения скорости на участке нарушение не установлено.',9.3,after=5)
        else:
            q.p(summary+('Пики могли не совпасть по времени. ' if peak.high is not None else '')+'Без лимита на участке нарушение не установлено.',9.5,after=8)
    if r.valid:
        low=[t for t in r.rows if t.low is not None]
        high=[t for t in low if t.low>r.base]
        mid=[t for t in high if t.low<=r.limit]
        caption=f'Минимум выше {tons(r.base)} т в {len(high)} из {len(low)} рейсов, выше {tons(r.limit)} т в {len(r.steady)}. Из них с пиком выше 90 км/ч — {sum(t.speed is not None and t.speed>90 for t in r.steady)}.'
        if mid and not dense and len(r.steady)<=4:caption+=f' Минимум выше 100% и до 110% включительно в № {listids(q,mid,150)}.'
        if not mid and not r.steady and low:
            high=extrema(low,'low')
            caption+=f' Наибольший минимум — {tons(high[0].low)} т в № {listids(q,high,60)}.'
        q.p(caption,8.85 if dense else 9.25,G,after=7)
        if r.steady:
            q.title2(f'Минимум выше {tons(r.limit)} т (110%) — {trip_count(len(r.steady))}', 'Нагрузка в тоннах' if len(r.steady)>9 else '')
            if len(r.steady)>9:many_steady(q,r)
            else:
                q.table(['Рейс','Мин., т','Макс., т','Сверх порога (% от базы)','Пик, км/ч','Путь, км','Стр. ODR'],
                    [[t.no,tons(t.low),tons(t.high),(r.excess(t.high),R),(fmt(t.speed,0),R) if t.speed is not None and t.speed>90 else fmt(t.speed,0),fmt(t.km),t.page] for t in r.steady],
                    [48,56,56,140,75,75,67],fs=9.35,pad=3.2,after=10)
    if len(r.steady)<3 and r.speed_bins:
        bins=[[f'{fmt(a,0)}–{fmt(b,0)}',hhmm(v)] for a,b,v in r.speed_bins if a>=90]
        if bins:
            q.title2('Время по диапазонам скорости','Гистограмма без привязки к нагрузке')
            q.table(['Диапазон, км/ч','Время, ч:мин'],bins[:5],[1,1],fs=9.5,pad=4)
    paired_measurements(q,r)
    return q

def brakes_page(r,compact):
    q=Page(r,4,'Пневматика и торможение','Пневматика и тормоза','main air trips load','пп. 3.5, 4.1.2, 4.4.3 и 7.4.',compact)
    duration=sum(n for a,b,n in r.air)
    if r.air:
        q.title2('Питающее давление','За '+hours(duration)+'  ·  стр. '+ranges(r.sources['air']))
        bins=[[f'{tons(a)}–{tons(b)}',hhmm(n),time_share(n,duration)] for a,b,n in r.air]
        if len(bins)>16:
            q.p('Показаны 16 первых диапазонов. Доли рассчитаны по всем диапазонам ODR.',9.2,G)
            bins=bins[:16]
        half=(len(bins)+1)//2
        data=[row+['']+(bins[i+half] if i+half<len(bins) else ['','','']) for i,row in enumerate(bins[:half])]
        q.table(['Бар','Ч:мин','Доля времени','','Бар','Ч:мин','Доля времени'],data,[81,70,108,17,81,70,108],'lrrclrr',9.4,3.8,(0,4),7)
        low=sum(n for a,b,n in r.air if b<=D('6.5'))
        summary=f'В диапазонах до 6,5 бар — {hours(low)} ({time_share(low,duration)}). ' if any(b==D('6.5') for _,b,_ in r.air) else ''
        q.p(summary+'Гистограмма не указывает номера рейсов.',9.45,G,after=10)
    else:q.p('Гистограмма давления питания не обнаружена.')
    if r.rows:
        q.title2('Среднее управляющее давление за рейс')
        def group_ids(group):
            text=ids(group)
            if len(text)<=820:return text
            # A long list of exceptions can be much shorter than the group itself.
            group_nos={t.no for t in group}
            complement=ids(t for t in r.pressures if t.no not in group_nos)
            if len(complement)<350:return 'Все с известным давлением, кроме № '+complement
            return listids(q,group,250)
        q.grid(['Между 1,00 и 1,60 бар','До 1,00 бар вкл.','От 1,60 бар'],[-1 if t.pressure==None else 1 if t.pressure<=1 else 2 if t.pressure>=D('1.6') else 0 for t in r.rows],'≤ 1 или ≥ 1,6',colors=('#BFCFDC',AMBER,T),size=9.4 if compact else 12.4)
        press=r.pressures
        if press:
            lo=min(press,key=lambda t:t.pressure);hi=max(press,key=lambda t:t.pressure)
            q.p(f'Минимум — {fmt(lo.pressure,2)} бар в № {lo.no}, максимум — {fmt(hi.pressure,2)} бар в № {hi.no}. Диапазоны выбраны для сравнения.',9.5,after=6)
            rows=[]
            for key,sub in [('До 1,00 вкл.',[t for t in press if t.pressure<=1]),('От 1,60',[t for t in press if t.pressure>=D('1.6')])]:
                rows.append([key,len(sub),group_ids(sub)])
            if sum(len(row[2]) for row in rows)>400:
                for label,n,listing in rows:
                    q.p(f'{label} бар ({trip_count(n)}) — № '+listing+'.' if n else f'{label} бар — 0 рейсов.',8.65 if compact else 9.2,after=6)
            else:
                q.table(['Среднее, бар','Рейсы','Номера рейсов'],rows,[84,86,347],'lrl',8.55 if compact else 9.25,4,(0,1),10,(1,max(1,max(i[1] for i in rows))))
        else:q.p(NO)
        q.title2('Срабатывания ABS')
        q.grid(['Без срабатываний','1–2 срабатывания','3 и более'],[-1 if t.ab is None else 0 if not t.ab else 1 if t.ab<3 else 2 for t in r.rows],'3 и более',(2,),colors=('#BFCFDC',AMBER,R),size=9.4 if compact else 12.4)
        most=extrema(r.rows,'ab')
        sub=[t for t in r.abs_rows if t.ab>=3]
        note=f'Всего срабатываний ABS — {total(r.rows,"ab")}. Рейсов со срабатываниями — {sum(t.ab>0 for t in r.abs_rows)}. ' if most else NO
        if most and most[0].ab:note+=f'Максимум — {most[0].ab} в № {listids(q,most,50)}. '
        if sub:note+='Три и более срабатывания в № '+(ids(sub) if len(ids(sub))<=400 else listids(q,sub,250))+'.'
        q.p(note,8.65 if compact else 9.5)
        q.title2('Частота срабатываний ABS по нагрузке')
        data=[]
        groups=[]
        if r.valid:groups.extend([('До '+tons(r.limit)+' т включительно',r.under),('Выше '+tons(r.limit)+' т',r.over)])
        if r.missing or not r.valid:groups.append(('Нет максимума' if r.base else 'Без классификации',r.missing if r.valid else r.rows))
        for name,g in groups:
            if not g:continue
            distance=total(g,'km')
            matched=[t for t in g if t.km is not None and t.ab is not None]
            km=total(matched,'km')
            rate=fmt(total(matched,'ab')*10000/km,2) if km else '—'
            data.append([name,len(g),fmt(distance),fmt(total(g,'brakes'),0),fmt(total(g,'ab'),0),(rate,T)])
        q.table(['Максимум за рейс','Рейсы','Путь, км','Торможения','ABS','ABS на 10 000 км'],data,[138,49,82,92,44,112],fs=9.35,pad=4.2,after=7)
    q.p('В расчёт частоты вошли рейсы, где известны путь и число срабатываний. Само срабатывание ABS не доказывает отказ тормозов.' if r.abs_rows else 'По этой выгрузке нельзя установить исправность тормозов.',9.5,G,after=0)
    return q

def span(d):
    start=stamp(d.time,d.calendar)
    if d.end is None:return start+' (конец неизвестен)'
    end=stamp(d.end,d.calendar)
    if d.calendar and d.time//1440==d.end//1440:end=end[-5:]
    return start+'–'+end

def diagnostics(q,r):
    zero=sum(d.km==0 for d in r.codes)
    q.title2('Журнал диагностики',f'При 0 км — {zero}   /   после 0 км — {len(r.codes)-zero}   /   лампа — {len(r.lamps)}')
    if not r.codes:
        q.p('Распознанных кодов нет. Отсутствие записи не подтверждает исправность всех узлов.' if r.sources['diag'] else 'Журнал диагностики не обнаружен. Подтвердить или исключить неисправность по выгрузке нельзя.')
        return
    groups={}
    for d in sorted(r.codes,key=lambda d:(d.km,d.start)):
        groups.setdefault((d.name,d.km==0),[]).append(d)
    dense=len(groups)>7
    rows=[]
    for (name,zero),ds in groups.items():
        first,last=ds[0],ds[-1]
        place=fmt(first.km)
        if last.km!=first.km:place+='–'+fmt(last.km)
        times=sorted(d.end-d.start for d in ds if d.end is not None and d.end>=d.start)
        duration='—'
        if times:
            duration=hhmm(times[0])
            if times[-1]!=times[0]:duration+='–'+hhmm(times[-1])
            if len(times)<len(ds):duration+=f' (нет у {len(ds)-len(times)})'
        rows.append([(place,N if zero else R),name+' × '+str(len(ds)),duration,r.meaning(first)])
    if len(rows)>12:
        q.p(f'Показано 12 из {len(rows)} групп кодов. Все записи есть в diagnostics.csv.',9.35,G)
        rows=rows[-12:]
    q.table(['Одометр, км','Код × число','Время, ч:мин','Предварительный вывод'],rows,
            [116,78,100,241],'llll',8.5 if dense else 9.35,2.1 if dense else 4,(0,1),6)
    q.p('Указан диапазон длительности. Прочерк означает отсутствие данных, 0:00 — совпадение минут начала и конца.',8.9,G,after=7)
    if r.tebs:
        part=r.part
        if len(part)==10:part=' '.join((part[:3],part[3:6],part[6:9],part[9:]))
        q.text(0,q.y,'Модулятор WABCO '+part+'   ·   TEBS E',8.85,'B',T)
        q.text(B-210,q.y,'Справочник WABCO 815 980 242 3, стр. 23–26',8.85,'B',T,url=DOC)
        q.gap(18)
    d=r.focus
    note=f'Код {d.name} при {fmt(d.km)} км, {span(d)}. {r.diagnostic_position(d)}. '
    if d.name=='144.00' and r.tebs:
        same=[x for x in r.codes if x.name==d.name]
        first=min(same,key=lambda z:z.km)
        note+=f'Первая запись при {fmt(first.km)} км. {r.diagnostic_position(first)}. '
        if d.air is not None and all(x.air==d.air for x in same):note+=f'Во всех записях подача {fmt(d.air,2)} бар. '
    if r.lamps:
        lamp=min(r.lamps,key=lambda e:(abs(e.km-d.km),e.calendar!=d.calendar,abs(e.time-d.start)))
        note+=f'Ближайшая по пробегу запись о лампе при {fmt(lamp.km)} км, {span(lamp)}'
        if lamp.paired:note+=f' ({fmt(lamp.speed,0)} км/ч при {tons(lamp.load)} т)'
        note+='.'
    q.p(note,9.45,after=8)
    if r.sensors:
        before,after=r.sensor_stats(d)
        if r.valid:
            msg=f'Перегрузки по пробегу до записи {d.name} — {before}. После неё — {after or "конечный пробег неизвестен"}. Рейсы, пересекающие интервал, исключены. Влияние ошибки на замеры не установлено.'
        else:msg='Без расчёта по максимумам нельзя сравнить частоту перегрузок до и после ошибки датчика.'
        q.p(msg,9.4,after=8)

def checks(q,r):
    controls=[]
    peaks=extrema(r.rows,'high')
    if peaks:
        load=f'Сверить пик {tons(peaks[0].high)} т в № {listids(q,peaks,28)} с весовыми талонами, полной массой и нагрузкой на каждую ось.'
        if r.special:load+=f' Проверить расхождения в № {listids(q,r.special,40)}.'
        if r.missing:load+=f' Проверить регистрацию нагрузки в {len(r.missing)} строках с пропусками.'
    else:load='Проверить запись нагрузки в блоке. Без максимумов по рейсам нужен журнал взвешивания.'
    controls.append([('Нагрузка',R if r.over else N),load])
    high=extrema(r.rows,'speed')
    if high:
        sample=high[:3]+[t for t in r.steady if t.speed is not None and t.speed>90][:3]
        if r.speed:sample+=extrema(r.speed,'speed')[:1]
        speed=f'Для № {ids(sample)} сверить тахограф, время загрузки и лимит на участке. Пик скорости — {fmt(high[0].speed,0)} км/ч.'
    else:speed='Сверить записи тахографа с временем загрузки и ограничениями на маршруте.'
    if q.custom and q.terms['use_note']:speed+=' '+q.terms['use_note']
    controls.append(['Скорость',speed])
    press=extrema(r.rows,'pressure')
    most=extrema(r.rows,'ab')
    pneumatic=[]
    if press:pneumatic.append(f'управляющее давление в № {listids(q,press,25)} ({fmt(press[0].pressure,2)} бар в среднем)')
    if most and most[0].ab:pneumatic.append('торможения с ABS в № '+listids(q,most,78))
    if any(n and b<=D('6.5') for a,b,n in r.air):pneumatic.append('подачу воздуха из-за замеров до 6,5 бар')
    controls.append(['Пневматика','Проверить '+', '.join(pneumatic)+'.' if pneumatic else 'Проверить герметичность системы и тормозные усилия.'])
    if r.codes:
        names={d.name for d in r.codes}
        focus=r.focus
        actions=[]
        if r.tebs:
            if r.sensors:actions.append('цепь датчика нагрузки и показания при контрольном взвешивании')
            if '144.00' in names:actions.append('датчик питающего давления и фактическую подачу')
            if '143.15' in names:actions.append('сброс давления управления по 143.15')
            if '61.05' in names:actions.append('резервную цепь модулятора по 61.05')
            if any(k.startswith('251.') for k in names):actions.append('питание блока и проводку')
            if any(k.startswith('220.') for k in names):actions.append('связь с тягачом')
            if any(k.startswith(('03.','04.','05.','06.')) for k in names):actions.append('цепи колёсных датчиков')
            if names.intersection(('141.05','142.05')):actions.append('цепь клапана подъёмной оси')
        note=f'Код {focus.name} при {fmt(focus.km)} км. Проверить '+(actions[0] if actions else 'память ошибок и настройки блока')+'.'
        if len(actions)>1:note+=' Отдельно проверить '+', '.join(actions[1:3])+'.'
        controls.append(['Диагностика',note])
    q.table(['Параметр','Что проверить перед решением по гарантии'],controls,[94,441],'ll',9.05 if q.compact else 9.4,3.8,after=0)

def final_page(r,compact):
    q=Page(r,5,'Диагностика','Диагностика, гарантия и рекомендации','diag main trips events load air',
           'пп. 3.5, 4.1.2, 4.2.1, 4.2.4–4.2.6, 4.3.1 «а», «д», 4.4.3, 4.4.14, 7.3–7.5.',compact)
    diagnostics(q,r)
    q.call('Вывод','Выгрузка не подтверждает утечку воздуха или отказ тормозов. Для решения по гарантии нужны проверка условий эксплуатации и установление причины дефекта.')
    q.title2('Гарантия САТ','Пробег — '+fmt(r.odo)+' км')
    def rem(v):
        return ('осталось '+fmt(v-r.odo)+' км') if r.odo<v else ('превышение '+fmt(r.odo-v)+' км' if r.odo>v else 'предел достигнут')
    terms=q.terms
    lines=[]
    for prefix,label in [('base','Базовая гарантия'),('brake','Пневматические тормоза')]:
        months,km=terms[prefix+'_months'],terms[prefix+'_km']
        if prefix=='brake' and not q.custom:label+=' без расходных элементов'
        detail=[str(months)+' мес.' if months else 'срок не указан']
        detail.append((fmt(km,0)+' км'+(' ('+rem(km)+')' if r.odo!=None else '')) if km else 'пробег не указан')
        note=' '+terms['brake_note'] if prefix=='brake' and q.custom else ''
        lines.append(label+' — '+', '.join(detail)+'.'+note)
    q.p(' '.join(lines)+' '+terms['period_note']+' Дата передачи неизвестна.',9.6,after=7)
    if q.custom:
        q.p('По одной выгрузке решение об отказе в гарантии принять нельзя. '+terms['decision_note'],9.6,N,True)
    else:
        q.p('Срок обычно считают с передачи покупателю. Условия для тормозов не распространяются автоматически на любой датчик. Пункт 4.3.1 требует соблюдать руководство и заводские ограничения. Порог 110% не даёт дополнительного допуска.',9.5,after=7)
        q.p('Гарантия охватывает дефекты конструкции, изготовления и материалов. Подтверждённое нарушение руководства служит основанием для отказа по п. 7.3. Причину и ответственность определяет комиссия с участием покупателя и изготовителя или поставщика. При согласии составляют акт-рекламацию.',9.5,after=10)
    checks(q,r)
    return q

def generate(r,source,active=None,files=None):
    r=copy(r)
    r.terms=active if active is not None else warranty.DEFAULT
    out=io.BytesIO()
    canvas=Canvas(out,pagesize=A4,pageCompression=1,pdfVersion=(1,7))
    canvas.setTitle('Отчёт об эксплуатации полуприцепа '+r.model+' · '+r.vin+' · '+r.date)
    canvas.setAuthor('WabcoReports')
    embed_csv(canvas,files if files is not None else r.attachments())
    for section in (first_page,load_page,speed_page,brakes_page,final_page):
        page=section(r,False)
        if page.y>760:page=section(r,True)
        page.paint(canvas,source)
    canvas.save()
    return out.getvalue()
