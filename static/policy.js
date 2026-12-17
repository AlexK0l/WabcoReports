'use strict';
(() => {
  let current=null, previous=null, draft=null, working=false, seq=0;
  const labels=[
    ['base','Базовая гарантия',['base_months','base_km','base_ref']],
    ['brake','Пневматические тормоза',['brake_months','brake_km','brake_ref','brake_note']],
    ['period','Как применяется срок',['period_note']],
    ['load','Нагрузка на оси',['load_ref','load_note']],
    ['use','Скорость и эксплуатация',['use_ref','use_note']],
    ['decision','Решение по гарантии',['decision_ref','decision_note']]
  ];
  const max={base_months:1200,brake_months:1200,base_km:99999999,brake_km:99999999,
    brake_note:65,period_note:100,load_note:120,use_note:95,decision_note:155};
  function el(tag,txt,cls){
    const e=document.createElement(tag);
    if(txt)e.textContent=txt;
    if(cls)e.className=cls;
    return e;
  }
  const shortDate=a=>a.date.split('-').reverse().join('.');
  const edition=a=>shortDate(a)+(a.id==='original'?'':' / '+a.id.slice(0,8));
  function display(v){
    return typeof v==='number'?v.toLocaleString('ru-RU'):v||'—';
  }
  function status(s=''){message('policyStatus',s);}
  function lock(value){
    working=value;
    $('pickPolicy').disabled=value||!current;
    $('restorePolicy').disabled=value||!!draft;
    $('cancelPolicy').disabled=value;
    $('applyPolicy').disabled=value||!$('policyConfirm').checked;
    $('policyPane').setAttribute('aria-busy',String(value));
  }
  function pane(policy){
    show('reportPane',!policy);show('policyPane',policy);
    $('goPolicy').setAttribute('aria-pressed',String(policy));
    $('goReport').setAttribute('aria-pressed',String(!policy));
  }
  function clearDraft(){
    draft=null;
    $('policyFile').value='';
    $('policyConfirm').checked=false;
    $('edit_date').value='';
    $('policyFields').replaceChildren();
    show('policyReview',false);
    for(const id of ['applyError','policyWarnings','policyError'])message(id);
    text('policyName','Перетащите документ сюда');text('pickPolicy','Выбрать политику');
    lock(false);
  }
  function render(state){
    current=state.current;previous=state.previous;
    $('policyDetails').replaceChildren();$('activeNotes').replaceChildren();
    show('previousBox',!!previous);show('policyDownload',!!current?.ext);
    text('previousName',previous?'Предыдущая редакция от '+edition(previous):'');
    text('policyVersion',current?'Гарантийная политика от '+edition(current):'');
    show('policyVersion',!!current);
    text('activeDate',current?'От '+edition(current):'Загрузка…');
    text('activeName',current?.name||'');
    $('policyMore').open=false;
    if(!current)return;
    for(const [key,title] of labels){
      const ref=current[key+'_ref'];
      const note=current[key+'_note'];
      if(key==='base'||key==='brake'){
        const months=current[key+'_months'], km=current[key+'_km'];
        const value=[months?months+' мес.':'Срок не указан',km?display(km)+' км':'Пробег не указан'].join(' · ');
        $('policyDetails').append(el('dt',title),el('dd',value));
      }
      if(ref||note)$('activeNotes').append(el('dt',title+(ref?' · п. '+ref:'')),el('dd',note));
    }
    show('policyMore',!!$('activeNotes').childElementCount);
  }
  function buildReview(a){
    $('edit_date').value=a.fields.date;
    message('policyWarnings',a.warnings.join(' '));
    for(const [key,title,keys] of labels){
      const section=el('section'),grid=el('div','','reviewGrid');
      section.append(el('h3',title));
      for(const field of keys){
        const note=field.endsWith('_note'), ref=field.endsWith('_ref');
        const numeric=!note&&!ref;
        const caption=note?(key==='brake'?'Условия и исключения':'Текст для отчёта'):
          ref?'Пункт документа':field.endsWith('_km')?'Предел, км':'Срок, мес.';
        const box=el('div','',note?(keys.length===2?'wide':'full'):'');
        const label=el('label',caption);
        const input=el(note?'textarea':'input');
        input.id='edit_'+field;input.name=field;label.htmlFor=input.id;
        if(numeric){
          input.type='number';input.min='1';input.max=String(max[field]);input.step='1';
          input.inputMode='numeric';
        }else input.maxLength=max[field]||24;
        input.value=a.fields[field]??'';
        input.placeholder=numeric?'Не указано':ref?'Без ссылки':'Не добавлять текст';
        box.append(label,input);
        if((current[field]??'')!==(a.fields[field]??'')){
          box.append(el('small','Сейчас — '+display(current[field])));
        }
        grid.append(box);
      }
      section.append(grid);
      if(a.evidence[key]?.length){
        const detail=el('details');
        detail.append(el('summary','Показать фрагменты документа'));
        for(const q of a.evidence[key])detail.append(el('p',q));
        section.append(detail);
      }else section.append(el('p','Фрагмент не найден. При необходимости заполните вручную.','hint'));
      $('policyFields').append(section);
    }
    show('policyReview',true);
  }
  async function load(){
    const n=++seq;lock(true);
    message('policyError');status('Проверяем действующую редакцию…');
    try{
      const data=await request('policy');
      if(seq!==n)return;
      render(data);status();
    }catch(err){
      if(n===seq){render({});status();message('policyError',explain(err));}
    }finally{if(n===seq)lock(false);}
  }
  function reset(signedIn){
    ++seq;clearDraft();render({});status();pane(false);lock(false);
    if(signedIn)load();
  }
  $('goReport').onclick=()=>pane(false);
  $('goPolicy').onclick=()=>{pane(true);if(!working&&!draft)load();};
  $('pickPolicy').onclick=()=>$('policyFile').click();
  $('policyFile').onchange=e=>preview(Array.from(e.target.files));
  $('cancelPolicy').onclick=()=>{clearDraft();status();$('pickPolicy').focus();};
  $('policyReview').addEventListener('input',e=>{
    if(e.target!==$('policyConfirm'))$('policyConfirm').checked=false;
    $('applyPolicy').disabled=working||!$('policyConfirm').checked;
  });
  for (const kind of ['dragenter','dragover','dragleave','drop']){
    $('policyDrop').addEventListener(kind,e=>{
      e.preventDefault();
      $('policyDrop').classList.toggle('active',kind==='dragenter'||kind==='dragover');
      if(kind==='drop')preview(Array.from(e.dataTransfer.files));
    });
  }
  const headers=()=>({'X-Policy-Id':current.id,'Content-Type':'application/octet-stream'});
  async function preview(files){
    if(working||!current||!files.length)return;
    const file=files[0];
    if(files.length!==1||!/\.(docx|pdf)$/i.test(file.name)||!file.size||file.size>10*1024*1024){
      $('policyFile').value='';
      return message('policyError','Выберите один непустой DOCX или PDF до 10 МБ.');
    }
    clearDraft();lock(true);const n=++seq;
    text('policyName',file.name);status('Читаем документ и ищем условия гарантии…');
    try{
      const a=await request('policy/preview',file,{...headers(),'X-Source-Name':encodeURIComponent(file.name)});
      if(n!==seq)return;
      draft={file,token:a.token};buildReview(a);text('pickPolicy','Заменить документ');
      status('Документ прочитан. Проверьте условия ниже.');
      if(!$('policyPane').hidden)$('policyReview').scrollIntoView({block:'start'});
    }catch(err){if(n===seq){clearDraft();status();message('policyError',explain(err));}}
    finally{if(n===seq)lock(false);}
  }
  $('policyReview').onsubmit=async e=>{
    e.preventDefault();
    if(working||!draft||!$('policyConfirm').checked)return;
    const fields={date:$('edit_date').value};
    for(const [,,keys] of labels)for(const key of keys){
      const input=$('edit_'+key);
      fields[key]=input.type==='number'?(input.value?Number(input.value):null):input.value.trim();
    }
    const n=++seq;
    lock(true);message('applyError');text('applyPolicy','Сохраняем…');
    try{
      const packet=new Blob([JSON.stringify(fields)+'\n',draft.file]);
      const state=await request('policy/apply',packet,{...headers(),'X-Draft-Token':draft.token});
      if(n!==seq)return;
      clearDraft();render(state);
      status('Редакция от '+edition(current)+' сохранена. Она действует для новых отчётов.');
      if(!$('policyPane').hidden)$('policyStatus').scrollIntoView({block:'center'});
    }catch(err){if(n===seq)message('applyError',explain(err));}
    finally{if(n===seq)lock(false);text('applyPolicy','Применить политику');}
  };
  $('restorePolicy').onclick=async()=>{
    if(working||!previous||draft||!window.confirm('Применять редакцию от '+edition(previous)+' ко всем новым отчётам?'))return;
    const n=++seq;lock(true);status('Возвращаем редакцию…');message('policyError');
    try{
      const a=await request('policy/restore','',{'X-Policy-Id':current.id,'X-Previous-Id':previous.id});
      if(n!==seq)return;
      render(a);status('Восстановлена редакция от '+edition(current)+'.');
    }catch(err){if(n===seq){status();message('policyError',explain(err));}}
    finally{if(n===seq)lock(false);}
  };
  window.warranty={reset,id:()=>current?.id};
  reset(!!csrf);
})();
