"""Editable warranty terms, isolated document parsing and atomic two-version storage."""
import datetime as dt
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile

from odr import InputError

ROOT=Path(os.environ.get('WABCO_STATE','/var/lib/wabco-reports'))
LIMIT=10*1024*1024
MIMES={'pdf':'application/pdf','docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}
NUMBER={'base_months':1200,'base_km':99999999,'brake_months':1200,'brake_km':99999999}
TEXT={'base_ref':24,'brake_ref':24,'load_ref':24,'use_ref':24,'decision_ref':24,
      'brake_note':65,'load_note':120,'use_note':95,'decision_note':155,'period_note':100}
DEFAULT={'id':'original','name':'Встроенная редакция САТ','date':'2026-04-01',
         'base_months':24,'base_km':100000,'brake_months':24,'brake_km':150000,
         'base_ref':'4.2.1','brake_ref':'4.4.3','load_ref':'4.3.1 «д»','use_ref':'4.3.1 «а»',
         'decision_ref':'7.3–7.5','brake_note':'Без расходных элементов',
         'load_note':'Сверить полную массу и нагрузку на оси с технической документацией.',
         'use_note':'Соблюдать требования руководства по эксплуатации.',
         'decision_note':'Причину дефекта и ответственность устанавливает комиссия с участием покупателя и изготовителя или поставщика.',
         'period_note':'Действует ограничение, которое наступит раньше.'}


def human_date(record):
    return dt.date.fromisoformat(record['date']).strftime('%d.%m.%Y')


def validate(fields):
    if not isinstance(fields,dict) or set(fields)!=set(TEXT)|set(NUMBER)|{'date'}:
        raise InputError('Проверьте состав полей политики.')
    try:
        date=dt.date.fromisoformat(fields['date'])
        if not 1900<=date.year<=2200:raise ValueError()
    except (TypeError,ValueError):
        raise InputError('Укажите дату редакции политики.')
    clean={'date':date.isoformat()}
    for key,limit in NUMBER.items():
        val=fields[key]
        if val is not None and (type(val)!=int or not 1<=val<=limit):
            raise InputError('Срок и пробег должны быть положительными целыми числами.')
        clean[key]=val
    for key,limit in TEXT.items():
        val=fields[key]
        if not isinstance(val,str) or len(val)>limit or any(not c.isprintable() and not c.isspace() for c in val):
            raise InputError('Проверьте длину и символы пояснений и пунктов.')
        clean[key]=' '.join(val.split())
    if not any(clean[k] for k in NUMBER) and not any(clean[k] for k in TEXT if k.endswith('_note')):
        raise InputError('Укажите хотя бы один срок, пробег или условие из документа.')
    return clean


def _docx(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if len(z.infolist())>1500 or any(i.flag_bits&1 or i.filename.lower().endswith('vbaproject.bin') for i in z.infolist()):
            raise InputError('Нужен обычный DOCX без пароля и макросов.')
        item=z.getinfo('word/document.xml')
        if item.file_size>6*1024*1024 or item.compress_type not in (0,8):
            raise InputError('Слишком большой или неподдерживаемый DOCX.')
        xml=z.read(item).decode('utf-8-sig')
        if '\0' in xml or '<!DOCTYPE' in xml.upper() or '<!ENTITY' in xml.upper():
            raise InputError('Структура DOCX не поддерживается.')
        root=ET.fromstring(xml)
        ns='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
        if root.tag!=ns+'document':raise ValueError()
        def content(node):
            return ' '.join(''.join(t.text or '' for t in p.iter(ns+'t')) for p in node.iter(ns+'p')).strip()
        lines=[]
        for child in root.find(ns+'body'):
            if child.tag==ns+'tbl':
                for row in child.findall(ns+'tr'):
                    lines.append(' '.join(content(c) for c in row.findall(ns+'tc')))
            else:lines.append(content(child))
        return '\n'.join(lines)


def extract(raw,ext):
    if not 0<len(raw)<=LIMIT:raise InputError('Выберите файл политики до 10 МБ.')
    try:
        if ext=='docx' and raw[:4]==b'PK\x03\x04':
            text=_docx(raw)
        elif ext=='pdf' and raw.startswith(b'%PDF-'):
            out=subprocess.run(['/usr/bin/pdftotext','-layout','-nopgbrk','-','-'],input=raw,
                               stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=18,check=True)
            text=out.stdout.decode('utf-8')
        else:raise InputError('Содержимое файла не соответствует формату DOCX или PDF.')
    except InputError:raise
    except Exception as exc:
        raise InputError('Не удалось прочитать политику. Нужен DOCX или текстовый PDF без пароля.') from exc
    if len(text)>600000:raise InputError('Слишком большой объём текста политики.')
    if not text.strip():raise InputError('Нет текстового слоя. Загрузите DOCX или PDF с распознанным текстом.')
    if not re.search(r'гаранти[йяию]',text,re.I) or not re.search(r'политик|срок|обязательств|гаранти[йи]\s+на|пробег',text,re.I):
        raise InputError('Не найдены условия гарантии. Проверьте, что загружена гарантийная политика.')
    return text


def _date(text,name):
    pat=r'(?<!\d)(\d{1,2})[._/-](\d{1,2})[._/-](20\d\d)(?!\d)'
    def find(s):
        choices=set()
        for d,m,y in re.findall(pat,s):
            try:choices.add(dt.date(int(y),int(m),int(d)).isoformat())
            except ValueError:pass
        return choices
    hints=find(name)
    for line in text.splitlines():
        if re.search(r'вступает в силу|действует с|редакци[яи] от|гарантийная политика.{0,60}(?:от|с)\s+\d|вводится в действие',line,re.I):
            hints.update(find(line))
    return hints.pop() if len(hints)==1 else ''


def _paragraphs(text):
    # Join wrapped lines from pdftotext, keeping numbered provisions separate.
    ref='';pending=''
    for raw in text.splitlines():
        line=' '.join(raw.split()).replace('\u00ad','')
        if not line:continue
        numbered=re.match(r'^(?:п\.\s*)?(\d{1,3}(?:\.\d{1,3}){1,4})[.)]?\s+',line)
        sub=re.match(r'^([а-яё])\)\s+',line,re.I)
        if numbered or sub or len(pending)>1200 or (pending and (pending.endswith(('.',';',':')) or
                re.match(r'^(?:базовая гарантия|основная гарантия|гарантия на|пневматическ\w* тормоз|тормозная система|раздел\s+\d)',line,re.I))):
            if pending:yield key,pending
            pending=''
        if numbered:ref=numbered[1]
        if not pending:
            key=ref if numbered else (f'{ref} «{sub[1]}»'.strip() if sub else '')
        pending=(pending+' '+line).strip()
    if pending:yield key,pending


def _number(line,months):
    gap=r'(?:\s*\([^()]{1,90}\))?\s*'
    pat=(r'(?<![\d.,])(\d{1,4})'+gap+r'мес(?:яц\w*)?\b' if months else
         r'(?<![\d.,])(\d{1,3}(?: \d{3}){1,2}|\d{1,8})'+gap+r'(км|километр\w*)\b')
    vals={int(m[1].replace(' ','')) for m in re.finditer(pat,line,re.I)}
    if months and not vals:
        vals={int(m[1])*12 for m in re.finditer(r'(?<![\d.,])(\d{1,2})'+gap+r'(?:год[а]?|лет)\b',line,re.I)}
    if not months and re.search(r'тыс[.я]',re.sub(r'\([^()]*\)','',line),re.I):return None
    if not months and vals and min(vals)<100: return None
    return next(iter(vals)) if len(vals)==1 and 0<min(vals)<=(1200 if months else 99999999) else None


def preview(raw,name):
    ext=name.rsplit('.',1)[-1].lower()
    text=extract(raw,ext)
    fields={**dict.fromkeys(TEXT,''),**dict.fromkeys(NUMBER),'date':_date(text,name)}
    evidence={}
    hits={'base':[],'brake':[]}
    def add(group,ref,line):
        items=evidence.setdefault(group,[])
        if len(items)<4:items.append(line[:650]+('…' if len(line)>650 else ''))
        k=group+'_ref'
        if k in TEXT and len(items)==1 and len(ref)<=TEXT[k]:fields[k]=ref
    for ref,line in _paragraphs(text):
        s=line.lower().replace('ё','е')
        if not re.search(r'тракторн|продлени|дополнительно к|расширенн\w* гаранти|гидравлическ\w* систем',s) and re.search(r'\d',s):
            group=None
            if re.search(r'тормозн\w* систем|пневматическ\w* тормоз|тормоз\w* пневмат',s):group='brake'
            elif re.search(r'автомобильн\w* полуприцеп|базов\w* гаранти|основн\w* гаранти|гаранти\w* (?:срок )?на полуприцеп|для полуприцеп|общий гарантийный срок',s):group='base'
            if group:
                months,km=_number(line,True),_number(line,False)
                if months or km:
                    hits[group].append((months,km))
                    add(group,ref,line)
                    if group=='brake' and re.search('за исключением расходных|без расходных|кроме расходных',s):
                        fields['brake_note']='Без расходных элементов.'
        if re.search('в пределах допустимых нагрузок|превышение полной массы|перегрузк|нагрузк[аиу] на ос',s):
            add('load',ref,line)
            if 'в пределах допустимых нагрузок' in s and 'технической документации' in s:
                fields['load_note']='Сверить нагрузки с пределами, указанными в технической документации.'
        if 'скорост' in s or 'в соответствии с руководством по эксплуатации' in s:
            add('use',ref,line)
            if 'в соответствии с руководством по эксплуатации' in s:
                fields['use_note']='Соблюдать требования руководства по эксплуатации.'
        if 'комисси' in s and ('причин' in s or 'виновн' in s):
            add('decision',ref,line)
            if 'устанавливает виновную сторону' in s:
                fields['decision_note']='Причину дефекта и ответственность определяет комиссия.'
        if 'наступит ранее' in s or 'наступит раньше' in s or 'наступлению первого из двух событий' in s:
            add('period',ref,line)
            fields['period_note']='Действует ограничение, которое наступит раньше.'
    warnings=[]
    for group,label in [('base','Базовая гарантия'),('brake','Тормоза')]:
        pairs=set(hits[group])
        if len(pairs)==1:fields[group+'_months'],fields[group+'_km']=pairs.pop()
        elif len(pairs)>1:
            fields[group+'_ref']=''
            warnings.append(label+' — несколько вариантов, укажите нужный вручную.')
        if not fields[group+'_months'] or not fields[group+'_km']:
            warnings.append(label+' — проверьте незаполненные поля.')
    if not fields['date']:warnings.append('Укажите дату редакции документа.')
    return {'fields':fields,'evidence':evidence,'warnings':warnings}


def state():
    try:record=json.loads((ROOT/'state.json').read_text('utf-8'))
    except FileNotFoundError:return {'current':DEFAULT.copy(),'previous':None}
    for item in (record['current'],record['previous']):
        if item is None:continue
        if item['id']=='original':continue
        validate({k:item[k] for k in [*TEXT,*NUMBER,'date']})
        if not re.fullmatch('[a-f0-9]{32}',item['id']) or item['ext'] not in MIMES:
            raise ValueError('invalid policy version')
    return record


def source(record):
    return ROOT/(record['id']+'.'+record['ext'])


def _atomic(path,data):
    with tempfile.NamedTemporaryFile(dir=ROOT,delete=False) as f:
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            os.replace(f.name,path)
        finally:Path(f.name).unlink(missing_ok=True)


def _save(record):
    _atomic(ROOT/'state.json',json.dumps(record,ensure_ascii=False).encode())
    return record


def replace(old,raw,name,fields):
    item={**validate(fields),'id':secrets.token_hex(16),'ext':name.rsplit('.',1)[-1].lower(),
          'name':name,'sha256':hashlib.sha256(raw).hexdigest()}
    ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
    file=source(item)
    _atomic(file,raw)
    try:result=_save({'current':item,'previous':old['current']})
    except Exception:
        file.unlink(missing_ok=True)
        raise
    discarded=old['previous']
    if discarded and discarded['id']!='original':
        try:source(discarded).unlink(missing_ok=True)
        except OSError:pass
    return result


def restore(old):
    previous=old['previous']
    if not previous:raise InputError('Предыдущей редакции нет.')
    if previous['id']!='original' and not source(previous).is_file():
        raise InputError('Файл предыдущей редакции не найден.')
    return _save({'current':previous,'previous':old['current']})
