"""Five-page A4 report with variable row counts and a separate complete CSV."""
from collections import Counter
import math
from copy import copy
import policy as warranty
import io
from pathlib import Path
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor
from odr import D,fmt,percent,tons,ids,hours,ranges,series

for face,weight in [('I','400Regular'),('B','700Bold')]:
    fm.registerFont(TTFont(face,str(Path(__file__).parent/'fonts'/f'Inter_{weight}.ttf')))
N='#132F48'; I='#233B4A'; G='#495F6E'; T='#006C68'; R='#AD3522'; W='#FFFFFF'
L='#D5E1E5'; BG='#F1F6F7'; MINT='#E7F4F1'; AMBER='#D77A33'; CYAN='#80B8B4'
CW,CH=A4
M=39
B=CW-M*2
NO='Нет данных в выгрузке.'
DOC='https://www.wabco-customercentre.com/catalog/docs/8159802423.pdf#page=23'

def brief(s,limit):
    return s if len(s)<=limit else s[:limit-1]+'…'

def tolines(text,w,size,font):
    lines=[]
    width=lambda a:fm.stringWidth(a,font,size)
    for para in str(text).split('\n'):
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
    def title2(self,s):
        self.text(0,self.y+1,s,13.4,'B',N)
        self.y+=22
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
    def table(self,header,rows,widths,align=None,fs=9.45,pad=5,bold=(0,),after=12,bar=None):
        widths=[x*B/sum(widths) for x in widths]
        align=align or ('l'+'r'*(len(widths)-1))
        if self.compact:pad*=.8
        for i,row in enumerate([header]+rows):
            info=[];h=0
            for j,(s,w) in enumerate(zip(row,widths)):
                co,f=(W,'B') if i==0 else ((N,'B') if j in bold else (I,'I'))
                if isinstance(s,tuple):s,co=s;f='B'
                size=8.55 if i==0 else fs
                lines=tolines(s,w-2*pad,size,f)
                h=max(h,len(lines)*size*1.30+pad*2)
                info.append((lines,w,co,f))
            self.box(0,self.y,B,h,N if not i else W if i%2 else BG)
            x=0
            for j,(lines,w,co,f) in enumerate(info):
                a=align[j]
                tx=x+{'l':pad,'c':w/2,'r':w-pad}[a]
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
        offsets=[0,178,364,B]
        for j,t in enumerate(labels):
            x=offsets[j];self.box(x,self.y+1,8,8,colors[j])
            self.text(x+12,self.y,f'{counts[j]}  ·  {t}',8.9,'B',I,bound=offsets[j+1]-x-13)
        self.y+=17
        n=len(rows)
        nc=min(max(65,math.ceil(n/12)),130)
        if n<30:nc=max(n,20)
        nr=math.ceil(n/nc)
        self.text(0,self.y,'Рейсы №',8.4,'B',G)
        self.text(68,self.y,'Одна отметка — один рейс, слева направо по номерам' if counts[-1]==0 else 'Белые ячейки — нет данных по рейсу',8.3,'I',G)
        self.text(B,self.y,right,8.35,'B',G,'r')
        self.y+=14
        rh=max(5.3,min(size,112/nr))
        cell=(B-137)/nc
        for i in range(nr):
            sub=rows[i*nc:(i+1)*nc]
            vals=values[i*nc:(i+1)*nc]
            if rh>8 or i%2==0:
                self.text(0,self.y+(rh-8)/2,f'{sub[0].no}–{sub[-1].no}',8.4,'I',G)
            for k,v in enumerate(vals):
                ch=rh*.67+(rh*.15 if v==2 else 0)
                x=68+k*cell
                self.box(x,self.y+(rh-ch)/2,cell*.84,ch,colors[v] if v>=0 else '#EDE9E7')
                if v<0:self.box(x+.55,self.y+(rh-ch)/2+.6,max(.5,cell*.84-1),ch-1,W)
            if rh>8 or i%2==0:
                self.text(B,self.y+(rh-8)/2,f'{sum(v in hot for v in vals)} из {len(vals)}',8.65,'B',N,'r')
            self.y+=rh
        self.gap(9)

    def paint(self,c,name):
        y0=122
        ratio=min(1.05,632/max(1,self.y))
        if ratio<.83:raise ValueError('layout overflow')
        ops=self.ops;self.ops=[]
        c.bookmarkPage('page'+str(self.n));c.addOutlineEntry(self.title,'page'+str(self.n))
        self.text(0,26,self.r.model or 'Модель —',11.1,'B',N,bound=78)
        self.text(83,27,'WABCO ODR TRACKER',8.85,'B',T)
        self.text(215,26,'VIN  '+(self.r.vin or '—'),9.75,'B',N)
        self.text(B,27,'Данные на '+(self.r.date or '—'),9,'I',G,'r')
        self.box(0,49,B,1,L);self.box(0,49,B*self.n/5,2,T)
        self.text(0,65,f'{self.n:02}   /   '+self.heading.upper(),8.9,'B',T)
        size=min(23.3,21.2*B/fm.stringWidth(self.title,'B',21.2))
        self.text(0,85,self.title,size,'B',N)
        self.box(0,773,B,.7,L)
        self.text(0,784,brief(name,46)+'   ·   стр. '+self.src,8.4,'B',T,bound=B-58)
        version='Гарантийная политика САТ от '+warranty.human_date(self.terms)
        if self.custom:version+='   /   '+self.terms['id'][:8]
        if self.policy:version+='    ·    '+self.policy
        for j,line in enumerate(tolines(version,B-58,8.3,'I')[:2]):
            self.text(0,801+j*11,line,8.3,'I',G,bound=B-58)
        self.text(B,789,f'0{self.n} / 05',9.4,'B',N,'r')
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
    return ', '.join(map(str,[t.no for t in rows[:6]]))+'… Все номера в CSV.'

def first_page(r,compact):
    q=Page(r,1,'Итоги эксплуатации','Отчёт об эксплуатации полуприцепа '+(r.model or ''),'main trips load diag events','п. 4.3.1, подп. «а» и «д», п. 7.3.',compact)
    q.p(f'Система WABCO TEBS. В отчёте ODR Tracker обработано рейсов — {r.n if r.n!=None else "—"}, всего зарегистрировано — {r.total if r.total!=None else "—"}.',10.15)
    q.table(['Общий пробег','Рейсов в анализе','Наработка','Торможения'],[[fmt(r.odo)+' км',len(r.rows),hours(r.hours),fmt(r.brakes,0)]],[128,115,148,125],'cccc',13.6,8,(0,1,2,3),17)
    if r.warnings:q.p(' '.join(r.warnings),9.35,R,True)
    over=r.over
    peak=max(r.valid,key=lambda t:t.high,default=None)
    highest=max([t for t in r.valid if t.low!=None],key=lambda t:t.low,default=None)
    q.title2('Что показал регистратор')
    load=f'Порог {tons(r.limit)} т (110%) превышен в {len(over)} из {len(r.valid)} рейсов ({percent(len(over),len(r.valid))}). Минимум выше порога в {len(r.steady)}.' if r.valid else 'Перегрузку нельзя оценить по имеющимся полям.'
    detail=f'№ {peak.no} — пик {tons(peak.high)} т. ' if peak else ''
    if highest:detail+=f'№ {highest.no} — самый высокий минимум {tons(highest.low)} т.'
    fast=[t for t in r.steady if t.speed>90]
    one=max(r.rows,key=lambda t:t.ab,default=None)
    nz=[d for d in r.codes if d.km>0]
    q.table(['Показатель','Что зафиксировано','Рейсы и подробности'],[
        [('Перегрузка',R if over else N),load,detail+' Стр. 2.'],
        ['Скорость',f'В {len(r.speed)} рейсах с перегрузкой скорость была выше 90 км/ч. Пики могли приходиться на разное время.' if r.valid else 'Оцениваются показания скорости без расчёта перегрузки.',('Минимум выше порога и пик выше 90 км/ч — № '+listids(q,fast,34)+'. ' if fast else '')+'Сопоставление на стр. 3.'],
        ['Пневматика и тормоза','Срабатываний ABS — '+str(sum(t.ab for t in r.rows))+'. По числу срабатываний нельзя установить отказ тормозов.' if r.rows else NO,(f'№ {one.no} — максимум срабатываний ABS ({one.ab}). ' if one and one.ab else '')+'Давление на стр. 4.'],
        ['Диагностика',f'Записей при нулевом пробеге — {len(r.codes)-len(nz)}, после начала эксплуатации — {len(nz)}.' if r.codes else 'Нет распознанных записей о неисправностях.',(f'Код {nz[0].name} при {fmt(nz[0].km)} км. ' if nz else '')+'Оценка на стр. 5.']
    ],[95,240,182],'lll',9.55,5.9,after=16)
    if r.valid:
        q.title2('Как часто повторялись превышения нагрузки')
        q.grid(['Без перегрузки','Часть замеров выше','Все замеры выше'],[-1 if t.high is None or t.high>r.limit and t.low is None else 0 if t.high<=r.limit else 2 if t.low>r.limit else 1 for t in r.rows],'Выше порога',colors=(L,AMBER,R),size=16.5)
        longest,gr=series(over)
        if longest>=2:
            g=gr[0];summary=f'Самая длинная серия перегрузок — {longest} подряд (№ {g[0][1].no}–{g[-1][1].no}). Максимумы от {tons(min(t.high for _,t in g))} до {tons(max(t.high for _,t in g))} т. '
        else:summary='Последовательных превышений нет. '
        if r.steady:summary+=f'Минимум выше порога в рейсах № {listids(q,r.steady,65)}. Их общий путь — {fmt(sum(t.km for t in r.steady))} км. Точный путь с перегрузкой неизвестен.'
        q.p(summary,10.15,after=13)
    if q.custom:
        q.call('Для гарантии',(q.terms['load_note'] or 'Сверить замеры с условиями действующей редакции.')+' Порог 110% применяется для расчёта по журналу рейсов.')
    else:q.call('Для гарантии','Для вывода по п. 4.3.1 «д» нужны данные о точности измерений и заводских пределах нагрузок. Правило 110% применяется для расчёта по журналу рейсов.')
    return q

def load_page(r,compact):
    q=Page(r,2,'Нагрузка на оси','На сколько тонн превышали порог','load trips main','п. 4.3.1, подп. «д».',compact)
    q.title2('Настройка WABCO и фактические показатели')
    if r.valid:
        nums=[sum(t.high<=r.base for t in r.valid),sum(r.base<t.high<=r.limit for t in r.valid),len(r.over)]
        q.table(['Нормативные','До порога учёта (110%)' if q.custom else 'Допустимая перегрузка (110%)','Фактические'],[
            [f'До {tons(r.base)} т включительно',f'Свыше {tons(r.base)} до {tons(r.limit)} т включительно',f'Максимум выше {tons(r.limit)} т'],
            [(f'{n} рейс.  ·  {percent(n,len(r.valid))}',col) for n,col in zip(nums,[N,T,R if r.over else N])]
        ],[150,198,168],'ccc',9.4,6,(),10)
        peak=max(t.high for t in r.valid)
        q.p(f'За 100% приняты {tons(r.base)} т на оси полуприцепа. Перегрузку учитываем только свыше {tons(r.limit)} т. В тоннах показана разница с порогом, в скобках — доля всей нагрузки от {tons(r.base)} т.',10.1)
        if r.over:
            q.title2(f'Рейсы с максимумом выше {tons(r.limit)} т (110%) — {len(r.over)}')
            items=[]
            levels=sorted(set(t.high for t in r.over))
            for x in levels:
                group=[t for t in r.over if t.high==x]
                items.append([tons(x),(r.excess(x),R),len(group),listids(q,group,210)])
            maxlines=9 if compact else 15
            if len(items)>maxlines:
                q.p('Показаны самые высокие значения. Полный реестр всех значений и номеров рейсов доступен в CSV.',9.4,G)
                items=items[-maxlines:]
            q.table(['Пик, т','Сверх '+tons(r.limit)+' т (% от '+tons(r.base)+' т)','Рейсы','Номера рейсов'],items,[48,129,84,255],'llrl',9.2,4.35,(0,2),9,bar=(2,max(x[2] for x in items)))
        else:
            q.call('Результат',f'Максимальная нагрузка {tons(peak)} т. Превышений расчётного порога нет.')
        if r.special:
            q.p('В рейсах № '+listids(q,r.special,92)+' значение «Начало» выше порога, а «Макс.» не выше него. Эти записи исключены из числа перегрузок.',9.5,G)
        discrepancy=f'Разница — {abs(r.counter-len(r.over))}. Причина расхождения по выгрузке не установлена.' if r.counter!=None and r.counter!=len(r.over) else ''
        q.call('Сверка итогов',f'Счётчик WABCO «Езда с перегрузкой» — {fmt(r.counter,0)}. По графе «Макс.» — {len(r.over)}. {discrepancy}')
    else:
        q.p('Недостаточно данных для оценки перегрузки. Показаны доступные замеры без подстановки нормативов.')
        rows=sorted((t for t in r.rows if t.high!=None),key=lambda t:-t.high)[:12]
        if rows:q.table(['Рейс','Начало, т','Мин., т','Макс., т','Стр. ODR'],[[t.no,fmt(t.start),fmt(t.low),fmt(t.high),t.page] for t in rows],[1,1,1,1,1])
    return q

def speed_page(r,compact):
    q=Page(r,3,'Скорость и нагрузка','С какой скоростью ехали с грузом','trips events load','п. 4.3.1, подп. «а» и «д», п. 7.3.',compact)
    q.p('Границы 90 и 100 км/ч выбраны для сравнения. Максимумы скорости и нагрузки за рейс могли не совпадать во времени. Без лимита на участке нельзя подтвердить нарушение.',10.26)
    if r.valid:
        q.title2(f'Перегрузка и скорость выше 90 км/ч в одном рейсе — {len(r.speed)}')
        q.grid(['Остальные рейсы','Перегрузка и 91–100 км/ч','Перегрузка и > 100 км/ч'],[-1 if t.high==None else 0 if t.high<=r.limit or t.speed<=90 else 1 if t.speed<=100 else 2 for t in r.rows],'Оба условия')
        if r.speed:
            rows=[]
            for l,h,label in [(90,95,'91–95'),(95,100,'96–100'),(100,105,'101–105'),(105,110,'106–110'),(110,999,'Свыше 110')]:
                sub=[t for t in r.speed if l<t.speed<=h]
                if sub:rows.append([label,len(sub),listids(q,sub,180)])
            q.table(['Пик, км/ч','Рейсы','Номера рейсов с перегрузкой'],rows,[76,90,351],'lrl',9.25,4,(0,1),10,(1,max(i[1] for i in rows)))
            peak=max(r.speed,key=lambda t:t.speed)
            q.p(f'Среди этих рейсов самая высокая скорость в № {peak.no} — {fmt(peak.speed,0)} км/ч. Минимум нагрузки {fmt(peak.low)} т, максимум {fmt(peak.high)} т. Сама строка рейса не указывает нагрузку в момент пика.',9.9)
        if r.steady:
            q.title2('Минимум выше '+tons(r.limit)+' т (110%)')
            shown=sorted(r.steady,key=lambda t:(-t.speed,t.no))[:(5 if compact else 8)]
            if len(shown)<len(r.steady):
                q.p(f'Из {len(r.steady)} показаны рейсы с наибольшей скоростью. Все строки есть в CSV.',9.4,G)
            q.table(['Рейс','Мин., т','Макс., т','Сверх порога (% от базы)','Пик, км/ч','Путь, км','Стр. ODR'],[[t.no,tons(t.low),tons(t.high),(r.excess(t.high),R),fmt(t.speed,0),fmt(t.km),t.page] for t in sorted(shown,key=lambda t:t.no)],[48,56,56,140,75,75,67],fs=9.35,pad=3.55)
        else:q.p('Рейсов с минимумом выше порога не выявлено.')
    elif r.rows:
        q.title2('Самые высокие значения скорости')
        q.table(['Рейс','Скорость, км/ч','Мин., т','Макс., т','Стр. ODR'],[[t.no,fmt(t.speed,0),fmt(t.low),fmt(t.high),t.page] for t in sorted(r.rows,key=lambda t:-t.speed)[:10]],[1,2,1,1,1])
    events=[e for e in r.events if r.limit and e.load>r.limit]
    if events:
        e=max(events,key=lambda e:e.speed)
        t=r.pair(e)
        q.call(f'Рейс № {t.no}' if t else f'Стр. {e.page} ODR',f'На отметке {fmt(e.km)} км одновременно записаны {fmt(e.speed,0)} км/ч при {tons(e.load)} т — {r.excess(e.load)}. Событий выше порога — {len(events)} из {len(r.events)}. Показана наибольшая скорость при перегрузке среди этих событий.')
    else:q.call('События','В распознанных событиях нет одновременных записей скорости и нагрузки с подтверждённым превышением расчётного порога.')
    return q

def brakes_page(r,compact):
    q=Page(r,4,'Пневматика и торможение','Давление и срабатывания ABS','main air trips','пп. 3.5, 4.1.2, 4.4.3 и 7.4.',compact)
    total=sum(n for a,b,n in r.air)
    if total:
        info=' · '.join(f'{fmt(a)}–{fmt(b)} бар — {hours(n)} ({percent(n,total)})' for a,b,n in r.air if n)
        q.p(f'Подача воздуха за {hours(total)}. '+info+'. Для этих интервалов номера рейсов не указаны.',9.8)
    else:q.p('Гистограмма давления питания не обнаружена.')
    if r.rows:
        q.title2('Среднее управляющее давление за рейс')
        q.grid(['Между 1,00 и 1,60 бар','До 1,00 бар вкл.','От 1,60 бар'],[-1 if t.pressure==None else 1 if t.pressure<=1 else 2 if t.pressure>=D('1.6') else 0 for t in r.rows],'≤ 1 или ≥ 1,6',colors=(L,'#4D82A2',T),size=12.4)
        press=[t for t in r.rows if t.pressure is not None]
        if press:
            lo=min(press,key=lambda t:t.pressure);hi=max(press,key=lambda t:t.pressure)
            q.p(f'Минимум среднего давления команды на торможение — {fmt(lo.pressure,2)} бар в № {lo.no}, максимум — {fmt(hi.pressure,2)} бар в № {hi.no}. Эти диапазоны служат для сравнения.'+('' if q.custom else ' Политика таких пределов не задаёт.'),9.8,after=7)
            rows=[]
            for key,sub in [('До 1,00 вкл.',[t for t in press if t.pressure<=1]),('От 1,60',[t for t in press if t.pressure>=D('1.6')])]:
                rows.append([key,len(sub),listids(q,sub,152)])
            q.table(['Среднее, бар','Рейсы','Номера рейсов'],rows,[84,86,347],'lrl',9.25,4,(0,1),10,(1,max(1,max(i[1] for i in rows))))
        else:q.p(NO)
        q.title2('Как часто срабатывала антиблокировочная система')
        q.grid(['Без срабатываний','1–2 срабатывания','3 и более'],[0 if not t.ab else 1 if t.ab<3 else 2 for t in r.rows],'3 и более',(2,),size=12.4)
        most=max(r.rows,key=lambda t:t.ab)
        sub=[t for t in r.rows if t.ab>=3]
        q.p(f'Всего срабатываний ABS — {sum(t.ab for t in r.rows)} в {sum(t.ab>0 for t in r.rows)} рейсах. '+(f'Максимум в № {most.no} — {most.ab} при {most.brakes} торможениях. ' if most.ab else '')+('Три и более срабатывания в рейсах № '+listids(q,sub,152)+'.' if sub else ''),9.7)
    if r.valid:
        q.title2('Сравнение рейсов с перегрузкой и без неё')
        data=[]
        for name,g in [('До '+tons(r.limit)+' т включительно',r.under),('Выше '+tons(r.limit)+' т',r.over)]:
            distance=sum(t.km for t in g);ab=sum(t.ab for t in g)
            data.append([name,len(g),fmt(distance),fmt(sum(t.brakes for t in g),0),ab,(fmt(ab*10000/distance,2) if distance else '—',T)])
        q.table(['Максимум за рейс','Рейсы','Путь, км','Торможения','ABS','ABS на 10 000 км'],data,[138,49,82,92,44,112],fs=9.35,pad=4.7,after=7)
    q.p(f'По строкам рейсов учтено {fmt(sum(t.km for t in r.rows))} км и {fmt(sum(t.brakes for t in r.rows),0)} торможений. На стр. 1 даны общие счётчики. Срабатывание ABS само по себе не доказывает поломку.',9.55,G)
    return q

MEANINGS={
    '69.04':'Возможны низкое напряжение или замыкание на массу в цепи датчика нагрузки.',
    '143.15':'Признак остаточного давления в пневматической линии управления.',
    '76.14':'Запись относится к резервному торможению и выбору управляющего сигнала.',
    '105.11':'Сигнал относится к разъёму GIO 2.',
    '253.14':'Сигнал относится к настройке параметров блока.'
}

def final_page(r,compact):
    q=Page(r,5,'Диагностика, выводы и рекомендации','Ошибки и оценка по гарантии','diag main trips events','пп. 3.5, 4.2, 4.3.1, 4.4.3, 4.4.14, 7.3–7.5.',compact)
    q.title2('Когда появилась ошибка и что она означает')
    codes=sorted(r.codes,key=lambda x:(x.km,x.start))
    if codes:
        groups=Counter((d.name,d.km==0) for d in codes)
        rows=[]
        for (code,zero),n in groups.items():
            ds=[d for d in codes if d.name==code and (d.km==0)==zero]
            place=fmt(ds[0].km)
            if ds[-1].km!=ds[0].km:place+='–'+fmt(ds[-1].km)
            dur=ds[0].end-ds[0].start if ds[0].end!=None and ds[0].end>=ds[0].start else None
            note=MEANINGS.get(code) if r.tebs else None
            rows.append([(place,R if not zero else N),code+(' × '+str(n) if n>1 else f' · {dur} мин' if dur!=None else ''),note or 'Нужна расшифровка по документации установленного блока.',ranges(z.page for z in ds)])
        cut=4 if compact else 7
        if len(rows)>cut:q.p(f'Показано {cut} из {len(rows)} групп кодов по последним записям. Сверьте полный журнал ODR.',9.35,G)
        q.table(['Одометр, км','Код WABCO','Предварительный вывод','Стр.'],rows[-cut:],[104,109,263,41],'lllr',9.2,4.2,after=7)
        if r.tebs:
            q.text(0,q.y,'Справочник WABCO TEBS E, стр. 23–26. Открыть таблицы кодов',8.9,'B',T,url=DOC);q.gap(19)
        recent=[d for d in codes if d.km>0]
        if recent:
            d=next((x for x in recent if x.name=='69.04'),recent[0])
            before=[t for t in r.rows if t.odo+t.km<=d.km and t.when+t.duration<=d.start]
            after=[t for t in r.rows if t.odo>=d.km and t.when>=(d.end if d.end!=None else d.start)]
            during=[t for t in r.rows if t.odo<=d.km<t.odo+t.km and t.when<=d.start<t.when+t.duration]
            note=f'Код {d.name} при {fmt(d.km)} км, наработка {hours(d.start)}. '
            if len(during)==1:note+=f'Начало события в рейсе № {during[0].no}. '
            elif before and after:note+=f'Запись между рейсами № {before[-1].no} и {after[0].no}. '
            else:note+='Точная привязка к рейсу не установлена. '
            lamps=[e for e in r.events if d.end!=None and d.start<=e.time<=d.end and ('ламп' in e.kind.lower() or 'lamp' in e.kind.lower())]
            if lamps:note+=f'В записи о лампе — {fmt(lamps[0].speed,0)} км/ч при {tons(lamps[0].load)} т.'
            q.p(note,9.9)
            if d.name=='69.04' and r.valid:
                groups=[[t for t in g if t.high!=None] for g in (before,after if d.end is not None else [])]
                def portion(g):
                    n=sum(t.high>r.limit for t in g)
                    return f'{n} из {len(g)} ({percent(n,len(g))})' if g else 'нет данных'
                q.call('Код 69.04',f'Перегрузка до записи — {portion(groups[0])}, после — {portion(groups[1])}. Влияние ошибки на точность замеров не установлено.')
    else:
        q.p('Распознанных кодов нет. Отсутствие записи не подтверждает исправность всех узлов.' if r.sources['diag'] else 'Журнал диагностики не обнаружен. Подтвердить или исключить неисправность по выгрузке нельзя.')
    q.title2('Что проверить перед решением по гарантии')
    controls=[]
    if r.over:
        sample=[max(r.over,key=lambda t:t.high)]+sorted(r.steady,key=lambda t:-t.low)[:3]
        controls.append([('Нагрузка',R),'Сверить весовые талоны для № '+ids(sample)+' с пределами полной массы и нагрузок на оси.'+(' См. условия на стр. 1.' if q.custom else ' П. 4.3.1 «д» не даёт дополнительного допуска 10%.')])
    else:controls.append(['Нагрузка','Превышений в доступных максимумах нет.' if r.valid else 'Уточнить параметры нагрузки в блоке. Без них оценка перегрузки невозможна.'])
    if r.speed:
        sample=[t for t in r.steady if t.speed>90][:4]+[max(r.speed,key=lambda t:t.speed)]
        controls.append(['Скорость',f'Для № {ids(sample)} сверить тахограф, время загрузки и ограничения маршрута.'+(' '+q.terms['use_note'] if q.custom else ' См. п. 4.3.1 «а».')])
    else:controls.append(['Скорость','Проверить совместные записи времени, скорости и нагрузки при наличии ограничений по маршруту.'+(' '+q.terms['use_note'] if q.custom else '')])
    controls.append(['Пневматика','Выгрузка не заменяет проверку герметичности и тормозных усилий. Подтверждения утечки или механической поломки по одним счётчикам нет.'])
    if codes:
        sensor=any(d.name=='69.04' for d in codes)
        controls.append(['Датчик нагрузки' if sensor else 'Диагностика','Проверить код 69.04 и сопоставить показания с контрольным взвешиванием. Уточнить период действия возможной погрешности.' if sensor else 'Сверить коды в памяти блока и результаты диагностики с журналом событий.'])
    q.table(['Параметр','Рекомендации по данным выгрузки'],controls,[104,413],'ll',9.45,4.6,after=9)
    def rem(v):
        return ('осталось '+fmt(v-r.odo)+' км') if r.odo<v else ('превышение '+fmt(r.odo-v)+' км' if r.odo>v else 'предел достигнут')
    if q.custom:
        terms=q.terms
        lines=[]
        for prefix,label in [('base','Базовая гарантия'),('brake','Пневматические тормоза')]:
            months,km=terms[prefix+'_months'],terms[prefix+'_km']
            detail=[str(months)+' мес.' if months else 'срок не указан']
            detail.append((fmt(km,0)+' км'+(' ('+rem(km)+')' if r.odo!=None else '')) if km else 'пробег не указан')
            note=' '+terms['brake_note'] if prefix=='brake' else ''
            lines.append(label+' — '+', '.join(detail)+'.'+note)
        q.p(' '.join(lines)+' '+terms['period_note']+' Дата передачи неизвестна.',9.55)
        q.p('По одной выгрузке решение об отказе в гарантии принять нельзя. '+terms['decision_note'],9.6,N,True)
        return q
    q.p('САТ. Базовый предел 100 000 км'+(' — '+rem(100000) if r.odo!=None else '')+'. Пневматические тормоза без расходных деталей — 150 000 км'+(' ('+rem(150000)+')' if r.odo!=None else '')+'. В обоих случаях 24 месяца или до предельного пробега, что наступит раньше. Дата передачи неизвестна.',9.65)
    q.p('Одной выгрузки недостаточно для отказа в гарантии. Подтверждённое нарушение руководства относится к п. 7.3. Причину дефекта и ответственность устанавливает комиссия с участием покупателя и изготовителя или поставщика по п. 7.4.',9.7,N,True)
    return q

def generate(r,source,active=None):
    r=copy(r)
    r.terms=active if active is not None else warranty.DEFAULT
    out=io.BytesIO()
    canvas=Canvas(out,pagesize=A4,pageCompression=1)
    canvas.setTitle('Отчёт об эксплуатации полуприцепа '+r.model)
    canvas.setAuthor('WabcoReports')
    for section in (first_page,load_page,speed_page,brakes_page,final_page):
        page=section(r,False)
        if page.y>711:page=section(r,True)
        page.paint(canvas,source)
    canvas.save()
    return out.getvalue()
