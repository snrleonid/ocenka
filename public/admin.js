'use strict';
const $=s=>document.querySelector(s);
let records=[],stages=[],current=null;
function signedOut(){
  records=[];current=null;
  $('#board').hidden=$('#logout').hidden=true;$('#login').hidden=false;
  $('#edit').reset();$('#items').replaceChildren();$('#info').replaceChildren();
  $('#search').value='';$('#stats').textContent='';
}
async function request(path='',method='GET',data){
  $('#error').textContent='';
  const r=await fetch('/api/admin/'+path,{method,headers:{'X-Ocenka':'admin','Content-Type':'application/json'},
      body:data?JSON.stringify(data):undefined,cache:'no-store'});
  if(r.status===401)signedOut();
  if(!r.ok){
    if(r.status===401&&path==='cards')return null;
    const d=await r.json().catch(()=>({}));
    throw new Error(typeof d.detail==='string'?d.detail:'Не удалось получить данные. Проверьте конфигурацию сервера.');
  }
  return r.json();
}
function handle(error){$('#error').textContent=error.message;$('#error').scrollIntoView()}
function tag(type,value){const el=document.createElement(type);el.textContent=value;return el}
function stamp(t){return new Date(t*1000).toLocaleString('ru-RU',{timeZone:'Europe/Moscow',dateStyle:'short',timeStyle:'short'})}
function show(r){
 current=r;$('#detail').hidden=!r;$('#result').textContent='';
 if(!r)return;
 for(const b of document.querySelectorAll('#items button'))b.setAttribute('aria-current',String(b.dataset.id===r.id));
 const info=$('#info'),link=tag('a',r.phone);
 link.className='call';link.href='tel:'+r.phone;
 info.replaceChildren(tag('h3',r.name+' · № '+r.number),link,tag('p',r.city+' · '+r.contact+'\n'+r.service));
 if(r.quote){
  const q=r.quote;
  const parts=[q.location,q.purpose,q.format];
  if(q.size)parts.push(q.size+' '+q.units+' × '+q.quantity,q.visit,q.urgent?'Срочно':'Стандартный срок',q.land?'С участком':'',q.breakdown);
  parts.push('Расчёт клиента, требует проверки: от '+q.price.toLocaleString('ru-RU')+' ₽ · рабочих дней: '+q.days);
  info.append(tag('p',parts.filter(Boolean).join('\n')));
 }
 if(r.comment)info.append(tag('p','Комментарий клиента\n'+r.comment));
 const status=v=>v===null?'нет данных':v?'отправлено':'ожидает отправки';
 info.append(tag('p','Почта — '+status(r.email)+' · Telegram — '+status(r.telegram)+'\nИзменено '+stamp(r.modified)+' МСК · '+r.actor));
 $('#stage').value=r.stage;$('#note').value=r.note;$('#appointment').value=r.appointment;
}
function render(selected=current?.id){
 const q=$('#search').value.trim().toLowerCase(),stage=$('#filter').value;
 const found=records.filter(r=>(stage===''||String(r.stage)===stage)&&
 [r.name,r.city,r.phone,r.number,r.service].join(' ').toLowerCase().includes(q));
 $('#items').replaceChildren();
 for(const r of found){
  const b=document.createElement('button');b.dataset.id=r.id;
  b.append(tag('span',stages[r.stage]+' · № '+r.number),tag('strong',r.name+' · '+r.city),tag('small',r.service+' · '+stamp(r.created)+' МСК'));
  b.onclick=()=>{show(r);if(innerWidth<850)$('#detail').scrollIntoView()};$('#items').append(b);
 }
 $('#stats').textContent='За 30 дней: '+records.length+' · Новых: '+records.filter(r=>!r.stage).length+' · Найдено: '+found.length;
 if(!found.length)$('#items').append(tag('p','Нет подходящих заявок.'));
 show(found.find(r=>r.id===selected)||found[0]);
}
async function load(id){
 const data=await request('cards');if(!data)return;
 const filter=$('#filter').value;
 records=data.items;stages=data.stages;
 $('#filter').replaceChildren(new Option('Все статусы',''),...stages.map((s,i)=>new Option(s,i)));
 $('#filter').value=filter;
 $('#stage').replaceChildren(...stages.map((s,i)=>new Option(s,i)));
 $('#login').hidden=true;$('#board').hidden=$('#logout').hidden=false;
 render(id||current?.id||location.hash.slice(1));
}
$('#login').onsubmit=async e=>{
 e.preventDefault();
 try{await request('login','POST',{key:e.target.elements.key.value});e.target.reset();await load()}catch(err){handle(err)}
};
$('#edit').onsubmit=async e=>{
 e.preventDefault();if(!current)return;
 const id=current.id;
 try{
  await request('cards/'+id,'PATCH',{version:current.version,stage:+$('#stage').value,note:$('#note').value,appointment:$('#appointment').value});
  $('#filter').value='';await load(id);$('#result').textContent='Сохранено';
 }catch(err){handle(err)}
};
$('#logout').onclick=async()=>{try{await request('logout','POST')}catch(err){handle(err)}finally{signedOut()}};
$('#refresh').onclick=()=>load().catch(handle);
$('#search').oninput=$('#filter').onchange=()=>render();
window.onpageshow=e=>{if(e.persisted){signedOut();load().catch(handle)}};
load().catch(handle);
