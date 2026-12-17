'use strict';
const $=id=>document.getElementById(id);
let csrf='', source=null, busy=false, sessionNumber=0;
function text(id,str){$(id).textContent=str;}
function show(id,visible){$(id).hidden=!visible;}
function message(id,str=''){text(id,str);show(id,!!str);}
function clearFiles(){
  for (const id of ['pdf','csv','events','diagnostics']) {
    if ($(id).href) URL.revokeObjectURL($(id).href);
    $(id).removeAttribute('href');
  }
  $('metrics').replaceChildren();
  for(const id of ['metadata','model','extra','warnings','filename','filesize']) text(id,'');
  show('result',false);show('upload',true);
  source=null;$('file').value='';
  show('selected',false);show('empty',true);
  message('error');setBusy(false);
}
function setBusy(val){
  busy=val;
  $('generate').disabled=val||!source;
  $('replace').disabled=val;
  text('submittext',val?'Обрабатываем PDF…':'Сформировать отчёт');
  $('upload').setAttribute('aria-busy',String(val));
}
function updateSession(data){
  sessionNumber++;
  csrf=data.csrf||'';
  clearFiles();message('loginerror');
  show('startup',false);show('login',!data.authenticated);show('label',!data.authenticated);
  show('workspace',!!data.authenticated);show('session',!!data.authenticated);
  $('password').value='';
  if ($('password').type==='text') $('eye').click();
  if (window.warranty) window.warranty.reset(!!data.authenticated);
}
async function request(path,body,headers={}){
  const res=await fetch('/api/'+path,{method:body===undefined?'GET':'POST',
    headers:{...headers,'X-CSRF-Token':csrf},body,cache:'no-store'});
  let obj={};
  try {obj=await res.json();} catch(err){throw new Error(res.status===413?'Файл больше 25 МБ.':'Сервис временно недоступен.');}
  if(!res.ok){
    if(res.status===401 && path!=='login'){
      updateSession({});message('loginerror',obj.error);
    }
    throw new Error(obj.error||'Не удалось выполнить запрос.');
  }
  return obj;
}
function explain(e){return e instanceof TypeError?'Не удалось подключиться. Проверьте соединение и повторите.':e.message;}
$('signin').onsubmit=async ev=>{
  ev.preventDefault();message('loginerror');
  const btn=$('signin').querySelector('[type=submit]');
  btn.disabled=true;
  try{
    const body=JSON.stringify({password:$('password').value});
    updateSession(await request('login',body,{'Content-Type':'application/json'}));
  }catch(e){message('loginerror',explain(e));$('password').focus();$('password').select();}
  finally{btn.disabled=false;}
};
$('eye').onclick=()=>{
  const visible=$('password').type==='password';
  $('password').type=visible?'text':'password';
  $('eye').setAttribute('aria-label',visible?'Скрыть пароль':'Показать пароль');
  $('eye').setAttribute('aria-pressed',String(visible));
};
$('logout').onclick=async()=>{
  try{await request('logout','');updateSession({});}
  catch(e){alert(explain(e));}
};
$('choose').onclick=$('replace').onclick=()=>$('file').click();
function select(files){
  if (!files.length||busy) return;
  const file=files[0];
  const count=files.length;
  clearFiles();
  if (count!==1) return message('error','Загрузите один отчёт за раз.');
  if (!file.name.toLowerCase().endsWith('.pdf')||!file.size) return message('error','Выберите непустой PDF из ODR Tracker.');
  if (file.size>25*1024*1024) return message('error','Размер файла не должен превышать 25 МБ.');
  source=file;text('filename',file.name);
  text('filesize',Math.max(1,Math.round(file.size/1024)).toLocaleString('ru-RU')+' КБ');
  show('selected',true);show('empty',false);setBusy(false);
}
$('file').onchange=e=>select(e.target.files);
for (const key of ['dragenter','dragover','dragleave','drop']){
  $('drop').addEventListener(key,ev=>{
    ev.preventDefault();$('drop').classList.toggle('active',key==='dragenter'||key==='dragover');
    if(key==='drop') select(ev.dataTransfer.files);
  });
}
function link(id,data,type,name){
  const bytes=Uint8Array.from(atob(data),c=>c.charCodeAt(0));
  $(id).href=URL.createObjectURL(new Blob([bytes],{type}));$(id).download=name;
}
$('upload').onsubmit=async ev=>{
  ev.preventDefault();
  if(!source||busy)return;
  message('error');setBusy(true);
  const old=sessionNumber;
  try{
    const version=window.warranty?.id();
    const a=await request('report',source,{'Content-Type':'application/pdf','X-Source-Name':encodeURIComponent(source.name),
      ...(version?{'X-Policy-Id':version}:{})});
    if(sessionNumber!==old)return;
    link('pdf',a.pdf,'application/pdf',a.name+'.pdf');
    link('csv',a.csv,'text/csv;charset=utf-8',a.name+'_trips.csv');
    for (const id of ['events','diagnostics']) link(id,a[id],'text/csv;charset=utf-8',a.name+'_'+id+'.csv');
    text('model',a.model||'Отчёт ODR');
    text('metadata',[a.vin?'VIN '+a.vin:'',a.date,'5 страниц','Политика от '+a.policy_date+(a.policy_id==='original'?'':' / '+a.policy_id.slice(0,8))].filter(Boolean).join(' · '));
    for (const [v,l] of [[a.count,'Рейсов в анализе'],[a.km+' км','Общий пробег'],[a.over??'—','С перегрузкой'],[a.steady??'—','Все замеры выше порога']]){
      const cell=document.createElement('div'),b=document.createElement('b');
      b.textContent=v;cell.append(b,document.createTextNode(l));$('metrics').append(cell);
    }
    text('extra',a.over==null?'Проверьте исходные поля в отчёте.':'Настройка 100% — '+a.base+' т. Порог 110% — '+a.limit+' т.'+
      (a.raw!=null&&a.raw!==a.over?' Счётчик WABCO показал '+a.raw+', по максимумам рейсов — '+a.over+'.':''));
    message('warnings',a.warnings.join(' '));
    show('result',true);show('upload',false);$('pdf').focus();
  }catch(e){if(sessionNumber===old)message('error',explain(e));}
  finally{if(sessionNumber===old)setBusy(false);}
};
$('new').onclick=()=>{clearFiles();$('choose').focus();};
window.addEventListener('pageshow',ev=>{if(ev.persisted)window.location.reload();});
request('session').then(updateSession).catch(e=>text('startup',explain(e)));
