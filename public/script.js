'use strict';
// Замените https://max.ru/ на персональную ссылку из профиля MAX.
const links = { MAX:'https://max.ru/', Telegram:'https://t.me/+79168621555', WhatsApp:'https://wa.me/79168621555' };

const $ = (selector, root = document) => root.querySelector(selector);
const all = (selector, root = document) => [...root.querySelectorAll(selector)];
const burger = $('#burger');
const menu = $('#menu');
function toggleMenu(open) {
  burger.setAttribute('aria-expanded', String(open));
  burger.setAttribute('aria-label', open ? 'Закрыть меню' : 'Открыть меню');
  menu.classList.toggle('open', open);
}
burger.onclick = () => toggleMenu(!menu.classList.contains('open'));
document.addEventListener('click', event => {
  if (!burger.contains(event.target) && !event.target.closest('.more summary')) toggleMenu(false);
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && menu.classList.contains('open')) {
    toggleMenu(false);
    burger.focus();
  }
});
matchMedia('(min-width:1330px)').addEventListener('change', () => toggleMenu(false));
for (const tab of all('#services .switch button')) {
  tab.onclick = () => {
    for (const other of all('#services .switch button')) {
      other.setAttribute('aria-pressed', String(other === tab));
      document.getElementById(other.getAttribute('aria-controls')).hidden = other !== tab;
    }
  };
}

const cfg=siteConfig;
const params=new URLSearchParams(location.search);
const zone=$('#zone'),area=$('#location'),service=$('#service'),purpose=$('#purpose'),visit=$('#visit');
const city=id=>cfg.cities.find(c=>c.id===id);
const money=n=>new Intl.NumberFormat('ru-RU').format(n)+' ₽';
const duration=n=>n+([11,12,13,14].includes(n%100)?' дней':n%10===1?' день':[2,3,4].includes(n%10)?' дня':' дней');
const modes={visit:'Обычный выезд',agree:'По согласованию',remote:'Дистанционно'};
$('#reviews-url').href=cfg.reviews;
for(const el of [zone,area]){
  for(const [mode,label] of Object.entries(modes)){
    const group=document.createElement('optgroup');
    group.label=label;
    for(const c of cfg.cities.filter(c=>c.mode===mode))group.append(new Option(c.name,c.id));
    if(group.children.length)el.append(group);
  }
  el.value=city(params.get('city'))?.id||cfg.cities[0].id;
}
function svgTag(tag,attrs,parent){
  const node=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for(const [key,val] of Object.entries(attrs))node.setAttribute(key,val);
  parent.append(node);return node;
}
for(const c of cfg.cities.filter(c=>c.mode!=='remote'&&Number.isFinite(c.x)&&Number.isFinite(c.y))){
  const {x,y,id,name,mode}=c;
  if(id!=='stupino')svgTag('line',{x1:city('stupino')?.x??328,y1:city('stupino')?.y??393,x2:x,y2:y,class:mode},$('#roads'));
  const g=svgTag('g',{transform:'translate('+x+' '+y+')',tabindex:'0',role:'button','aria-label':name+', '+modes[mode],class:mode,'data-city':id},$('#markers'));
  svgTag('rect',{x:-81,y:-28,width:162,height:57,rx:14},g);
  svgTag('circle',{cy:-11,r:6},g);
  svgTag('text',{y:18,'text-anchor':'middle'},g).textContent=name;
  const choose=()=>{zone.value=id;syncZone()};
  g.onclick=choose;
  g.onkeydown=e=>{if(['Enter',' '].includes(e.key)){e.preventDefault();choose()}};
}
function syncZone(){
 const c=city(zone.value);
 for(const g of all('#markers g'))g.setAttribute('aria-pressed',String(g.dataset.city===c.id));
 $('#zone-message').textContent=c.name+' · '+modes[c.mode]+'. '+(c.mode==='remote'?'Проверим документы и фотографии.':c.id==='other'?'Стоимость поездки уточним по адресу.':c.fee?'Ориентир за поездку — '+money(c.fee)+'.':'Без доплаты за выезд по базовому тарифу.');
}
zone.onchange=syncZone;syncZone();
const goals=Object.keys(cfg.goals);
const sizes=[120,10,60,10,120,15];
function optionsForService(reset=true){
 const s=+service.value;
 if(reset){$('#size').value=sizes[s];$('#withLand').checked=false}
 $('#unit').textContent=[1,3,5].includes(s)?'Площадь, сотки':'Площадь, м²';
 $('#landOpt').hidden=s!==0;
 const permitted=s<3?[0,1,2,3,4,5,12]:s===3?[7,8,9,10,6,12]:s===4?[6,11,12]:[6,7,8,9,10,11,12];
 const names=permitted.map(i=>goals[i]);
 purpose.replaceChildren(...names.map(g=>new Option(g,g)));
 setVisits();
}
function setVisits(){
 const c=city(area.value),cad=+service.value>=3;
 const opts=[new Option(cad?'По материалам местного инженера':'По документам и фото','remote')];
 if(c.mode!=='remote')opts.unshift(new Option(c.mode==='agree'?'Выезд по согласованию':'Выезд специалиста','visit'));
 visit.replaceChildren(...opts);
}
function calculate(){
 const s=+service.value,c=city(area.value),rate=cfg.rates[s],q=+$('#quantity').value,size=+$('#size').value;
 const cad=s>=3,remote=visit.value==='remote',fast=$('#fast').checked,land=s===0&&$('#withLand').checked;
 const format=$('input[name=format]:checked').value,paper=format.startsWith('Бумажный');
 const valid=[$('#size'),$('#quantity')].every(i=>i.validity.valid);
 $('#proceed').disabled=!valid;
 if(!valid){
  $('#cost').textContent='—';$('#days').textContent='—';
  $('#terms').textContent='Укажите площадь от 0,01 до 100 000 и количество объектов от 1 до 20.';
  $('#documents').replaceChildren();$('#breakdown').replaceChildren();return null;
 }
 const [bonus,time,tip]=cfg.goals[purpose.value];
 const units=Math.max(0,Math.ceil((size-rate.limit)/rate.step));
 const fees=[['Базовая цена × '+q,rate.price*q],['Площадь сверх '+rate.limit+' '+([1,3,5].includes(s)?'сот.':'м²'),units*rate.extra*q],['Цель работы',bonus*q],['Земля под домом',land?cfg.houseLand*q:0]];
 const sum=()=>fees.reduce((t,line)=>t+line[1],0);
 if(fast)fees.push(['Срочность, '+cfg.urgentPercent+'%',Math.round(sum()*cfg.urgentPercent/100)]);
 fees.push(['Одна поездка',remote?0:c.fee],['Бумажный экземпляр × '+q,paper?cfg.paperFee*q:0]);
 const price=sum(),normal=rate.days+time+Math.ceil((q-1)/2)+Number(land)+(cad&&remote?2:0);
 const days=(fast?Math.max(1,Math.floor(normal*.7)):normal)+(paper?1:0);
 const docs=[...rate.docs,tip],notes=['Ориентир в рабочих днях после получения материалов. Цену и сроки подтвердим до начала работ.'];
 if(!remote)notes.push(c.mode==='agree'?'Поездку и её стоимость согласуем по адресу.':'Выезд рассчитан на один маршрут.');
 if(remote&&cad){docs.push('Материалы геодезической съёмки');notes.push('Полевые работы не включены. Возможность подготовки плана уточнит инженер.')}
 if(remote&&!cad){docs.push('Фотографии по согласованному списку');notes.push('Дистанционный формат проверим у получателя отчёта.')}
 if(paper)notes.push('Доставка отдельно.'+(cad?' Электронный план для подачи подготовим дополнительно.':''));
 if(fast)notes.push('Срочность требует подтверждения.');
 $('#breakdown').replaceChildren(...fees.filter(f=>f[1]).map(([k,v])=>{
  const row=document.createElement('div'),b=document.createElement('b');b.textContent=money(v);row.append(k,b);return row;
 }));
 $('#cost').textContent='от '+money(price);$('#days').textContent=duration(days);
 $('#documents').replaceChildren(...docs.map(d=>{const li=document.createElement('li');li.textContent=d;return li}));
 $('#photo-link').hidden=![0,2].includes(s);
 $('#terms').textContent=notes.join(' ');
 return {location:c.name,purpose:purpose.value,format,price,days,size,quantity:q,units:[1,3,5].includes(s)?'сот.':'м²',visit:visit.selectedOptions[0].textContent,urgent:fast,land,breakdown:fees.filter(f=>f[1]).map(f=>f.join(' — ')).join(', ')};
}
function jump(){ $('#calc').scrollIntoView();service.focus({preventScroll:true}) }
for(const b of all('.pick[data-service]'))b.onclick=()=>{service.value=b.dataset.service;optionsForService();calculate();jump()};
$('#caseCalc').onclick=()=>{service.value='2';optionsForService();purpose.value='Органы опеки';calculate();jump()};
$('#use-zone').onclick=()=>{area.value=zone.value;setVisits();calculate();jump()};
service.onchange=()=>{optionsForService();calculate()};
area.onchange=()=>{zone.value=area.value;syncZone();setVisits();calculate()};
for(const el of all('#calc input,#purpose,#visit'))el.oninput=calculate;
if(/^[0-5]$/.test(params.get('service')))service.value=params.get('service');
optionsForService();
if([...purpose.options].some(o=>o.value===params.get('goal')))purpose.value=params.get('goal');
calculate();
if(city(params.get('city')))$('.lead [name=city]').value=city(params.get('city')).name;
const order = $('#order'), done = $('#done');
const modalForm = $('.lead').cloneNode(true);
$('.mount').append(modalForm);
for (const anchor of all('[data-messenger]')) anchor.href = links[anchor.dataset.messenger];
for (const button of all('[data-info]')) {
  button.onclick = () => document.getElementById(button.dataset.info).showModal();
}
for (const dialog of all('dialog')) {
  $('.close',dialog).onclick = () => dialog.close();
  dialog.addEventListener('click', e => {
    if (e.target !== dialog) return;
    const rect = dialog.getBoundingClientRect();
    if (e.clientX < rect.left || e.clientX > rect.right || e.clientY < rect.top || e.clientY > rect.bottom) dialog.close();
  });
}
let selectedQuote = null;
function showOrder(quote) {
  if (modalForm.dataset.sending) return;
  selectedQuote = quote;
  const fields = modalForm.elements;
  $('#title-order').textContent = quote ? 'Оформить расчёт' : 'Заказать звонок';
  fields.service.value = quote ? service.value : '-1';
  fields.service.disabled = !!quote;
  fields.city.value = quote && !quote.location.startsWith('Другой') ? quote.location : '';
  fields.contact.value = 'Звонок';
  fields.consent.checked = false;
  $('.error',modalForm).hidden = true;
  $('.summary').hidden = !quote;
  if (quote) {
    $('.summary').textContent = [quote.location, quote.purpose, quote.format, quote.size+' '+quote.units+' × '+quote.quantity, quote.visit, quote.urgent?'Срочно':'Стандартный срок', quote.land?'С землёй':'', 'от ' + money(quote.price),
      duration(quote.days)].filter(Boolean).join(' · ');
  }
  order.showModal();
  order.scrollTop = 0;
  fields.namedItem('name').focus({preventScroll:true});
}
$('#proceed').onclick = () => showOrder(calculate());
for (const button of all('[data-call]')) button.onclick = () => showOrder(null);

// Оставляем код страны вне десяти цифр номера, включая вставку из контактов.
function phoneDigits(raw) {
  const digits = raw.replace(/\D/g,'');
  return (/^\s*\+7/.test(raw) || (digits.length >= 11 && /^[78]/.test(digits))) ?
    digits.slice(1,11) : digits.slice(0,10);
}
function formatPhone(d) {
  if (!d) return '';
  return '+7 (' + d.slice(0,3) + (d.length > 3 ? ') ' + d.slice(3,6) : '') +
    (d.length > 6 ? '-' + d.slice(6,8) : '') + (d.length > 8 ? '-' + d.slice(8) : '');
}
function maskPhone(input) {
  input.addEventListener('beforeinput', e => {
    if (e.inputType !== 'deleteContentBackward' || input.selectionStart !== input.selectionEnd) return;
    const end = input.selectionStart;
    if (end > 4 && /\D/.test(input.value[end-1])) {
      const match = input.value.slice(0,end).match(/\d\D+$/);
      if (match) input.setSelectionRange(end-match[0].length,end);
    }
  });
  input.addEventListener('input', e => {
    const raw = input.value;
    const until = input.selectionStart;
    let digits = phoneDigits(raw);
    if (/^[78]$/.test(raw) && e.inputType !== 'deleteContentBackward') {
      input.value = '+7 (';
    } else {
      input.value = formatPhone(digits);
      if (until < raw.length) {
        const pos = formatPhone(phoneDigits(raw.slice(0,until))).length || 4;
        input.setSelectionRange(pos,pos);
      }
    }
    input.setCustomValidity(digits.length === 10 ? '' : 'Введите номер полностью, включая код оператора.');
  });
}

function requestId() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), x => x.toString(16).padStart(2,'0')).join('');
}
for (const form of all('.lead')) {
  const f = form.elements;
  maskPhone(f.phone);
  let lastBody, id;
  form.addEventListener('submit',async e => {
    e.preventDefault();
    if (form.dataset.sending) return;
    const error = $('.error',form), submit = $('button[type=submit]',form);
    const payload = {
      name:f.namedItem('name').value.trim(), phone:'+7'+phoneDigits(f.phone.value),
      city:f.city.value.trim(), service:f.service.selectedOptions[0].textContent,
      contact:f.contact.value, comment:f.comment.value.trim(), consent:f.consent.checked,
      website:f.website.value, quote:form === modalForm ? selectedQuote : null
    };
    const body = JSON.stringify(payload);
    if (body !== lastBody) { id = requestId(); lastBody = body; }
    error.hidden = true;
    form.dataset.sending = '1';
    submit.disabled = true;
    const label = submit.innerHTML;
    submit.textContent = 'Отправляем…';
    const controller = new AbortController();
    const timeout = setTimeout(()=>controller.abort(),15000);
    try {
      if (!/^https?:$/.test(location.protocol) || document.documentElement.hasAttribute('data-preview')) {
        error.textContent = 'В автономном просмотре отправка отключена. Для связи позвоните по номеру +7 (916) 862-15-55.';
        error.hidden = false;
        return;
      }
      const res = await fetch('/api/lead',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({...payload,id}),signal:controller.signal});
      if (!res.ok) {
        const messages = {422:'Проверьте имя, телефон, регион и согласие на обработку данных.',
          429:'Слишком много попыток. Попробуйте через несколько минут.'};
        throw new Error(messages[res.status] || 'Сервис временно недоступен. Попробуйте позже или позвоните +7 (916) 862-15-55.');
      }
      const result = await res.json();
      if (!result.accepted || !result.number) throw new Error('Не получено подтверждение. Попробуйте ещё раз.');
      form.reset();
      lastBody = null;
      if (form === modalForm) order.close();
      $('b',done).textContent = '№ ' + result.number;
      done.showModal();
    } catch (err) {
      error.textContent = err instanceof TypeError || err.name === 'AbortError' || err instanceof SyntaxError ?
        'Не удалось подтвердить отправку. Проверьте соединение и повторите попытку.' : err.message;
      error.hidden = false;
    } finally {
      clearTimeout(timeout);
      submit.disabled = false;
      submit.innerHTML = label;
      delete form.dataset.sending;
    }
  });
}
const reduced = matchMedia('(prefers-reduced-motion: reduce)');
if (!reduced.matches && 'IntersectionObserver' in window) {
  const observer = new IntersectionObserver(entries => {
    for (const entry of entries) if (entry.isIntersecting) {
      entry.target.classList.add('shown');
      observer.unobserve(entry.target);
    }
  },{rootMargin:'90px 0px'});
  for (const block of all('.block')) if (block.getBoundingClientRect().top > innerHeight) {
    block.classList.add('reveal');
    observer.observe(block);
  }
}
const hero = $('.hero'), glow = $('.glow');
const precisePointer = matchMedia('(hover:hover) and (pointer:fine)');
let frame, pointer;
hero.addEventListener('pointermove', e => {
  if (!precisePointer.matches || reduced.matches) return;
  pointer = e;
  if (frame) return;
  frame = requestAnimationFrame(() => {
    const rect = hero.getBoundingClientRect();
    glow.style.transform = 'translate3d('+(pointer.clientX-rect.x-240)+'px,'+(pointer.clientY-rect.y-240)+'px,0)';
    glow.style.opacity = '1';
    frame = null;
  });
},{passive:true});
hero.addEventListener('pointerleave', () => {
  cancelAnimationFrame(frame);
  frame = null;
  glow.style.opacity = '0';
});

// Документы оценщика. Если браузер не поддерживает dialog, остаются прямые ссылки.
const viewer = $('#doc-viewer');
const credentials = all('.credential');
if (viewer && credentials.length && typeof viewer.showModal === 'function') {
  const page = $('#doc-image');
  const windowBox = $('.doc-scroll',viewer);
  const zoom = $('#doc-zoom');
  let selected = 0;
  function setZoom(on) {
    windowBox.classList.toggle('enlarged', on);
    zoom.setAttribute('aria-pressed',String(on));
    $('span',zoom).textContent = on ? 'Уместить' : 'Увеличить';
    windowBox.scrollLeft = on ? (windowBox.scrollWidth - windowBox.clientWidth)/2 : 0;
    windowBox.scrollTop = 0;
  }
  function displayDocument(next) {
    selected = (next + credentials.length) % credentials.length;
    const card = credentials[selected];
    const title = $('strong',card).textContent;
    $('#doc-name').textContent = title;
    $('#doc-meta').textContent = ['.doc-desc','.doc-ref','.doc-date'].map(s=>$(s,card).textContent).join(' · ');
    $('#doc-count').textContent = (selected+1) + ' / ' + credentials.length;
    page.alt = title + ' — Антон Александрович Быков';
    page.src = $('img',card).src;
    setZoom(false);
    if (!viewer.open) viewer.showModal();
  }
  credentials.forEach((card, i) => {
    card.addEventListener('click', event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      displayDocument(i);
    });
    const until = card.dataset.until;
    if (until && Date.now() >= Date.parse(until+'T23:59:59.999+03:00')) {
      const label = $('.doc-date',card);
      label.textContent = 'Архив · ' + label.textContent;
    }
  });
  $('#doc-prev').onclick = () => displayDocument(selected-1);
  $('#doc-next').onclick = () => displayDocument(selected+1);
  zoom.onclick = page.onclick = () => setZoom(!windowBox.classList.contains('enlarged'));
  viewer.addEventListener('keydown', event => {
    if (windowBox.classList.contains('enlarged') && event.target === windowBox) return;
    if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
      event.preventDefault();
      displayDocument(selected + (event.key === 'ArrowLeft' ? -1 : 1));
    }
  });
  viewer.addEventListener('close', () => page.removeAttribute('src'));
}

// Чек-лист на устройстве клиента. Для фото нет сетевого обработчика.
const shotSets={flat:new Map(),house:new Map()};
let kind='flat';
const counts={flat:7,house:10};
const shared=[
 'Фасады со всех доступных сторон и окружение дома',
 'Адресная табличка с улицей и номером дома',
 'Прилегающая территория, двор и подъездные пути'
];
const flatShots=['Входная дверь в подъезд, домофон или кодовый замок','Вестибюль и место консьержа, если есть','Тамбуры, лестничные площадки и лифты','Входная дверь в квартиру'];
const houseShots=['Указатель посёлка и путь от въезда, шлагбаум или КПП','Ориентиры и адресные таблички соседних домов','Весь земельный участок, границы и постройки','Входная дверь дома'];
const endShots=['Балкон, лоджия или терраса, если есть','Все повреждения и дефекты общим планом и крупно','Переоборудованные помещения и перепланировки, в том числе несогласованные'];
const utilities=['Электроснабжение, ввод и щиток','Водоснабжение, ввод или скважина','Канализация, выпуск или септик','Газоснабжение и оборудование','Отопление и другие коммуникации по документам'];
function progress(){
 const marks=all('#shots input[type=checkbox]');
 const n=marks.filter(e=>e.checked).length;
 $('#progress').max=marks.length;$('#progress').value=n;
 $('#photo-count').textContent='Проверено '+n+' из '+marks.length+' пунктов';
}
function renderShots(){
 const house=kind==='house',state=shotSets[kind];
 $('#guide-note').textContent=house?'Снимите все этажи и постройки согласно техническим и кадастровым документам. Покажите все заявленные коммуникации. Для отсутствующих отметьте пункт как проверенный.':'Для квартиры и апартаментов обязательны общие зоны. Для таунхауса обязательно покажите также отдельный вход, подъезд к дому, территорию и окружение.';
 $('#rooms').value=counts[kind];
 for(const b of all('#photoSwitch button'))b.setAttribute('aria-pressed',String(b.dataset.type===kind));
 const grid=$('#shots');grid.replaceChildren();
 function task(id,label,items){
  const block=document.createElement('div');block.className='shot glass';
  const strong=document.createElement('strong');strong.textContent=label;block.append(strong);
  for(const item of items){
    const key=id+item,lab=document.createElement('label'),check=document.createElement('input');
    check.type='checkbox';check.checked=state.get(key)===true;
    check.onchange=()=>{state.set(key,check.checked);progress()};
    lab.append(check,item);block.append(lab);
  }
  const input=document.createElement('input'),pick=document.createElement('button'),summary=document.createElement('small');
  input.type='file';input.multiple=true;input.accept='image/*';input.hidden=true;
  pick.type='button';pick.textContent='+ Выбрать фото';pick.setAttribute('aria-label','Выбрать снимки для проверки. '+label);
  pick.onclick=()=>input.click();
  const status=()=>{
    const n=state.get(id+'files')||0;
    summary.textContent=n?'Выбрано '+n+(id.startsWith('room')&&n<2?' · нужен второй ракурс':' · проверьте ракурсы'):'';
  };
  function files(list){
   const n=[...list].filter(f=>f.type.startsWith('image/')).length;
   state.set(id+'files',n);status();
   if(!n)summary.textContent='Выберите изображения';
   input.value='';
  }
  input.onchange=()=>files(input.files);
  block.ondragover=e=>e.preventDefault();
  block.ondrop=e=>{e.preventDefault();files(e.dataTransfer.files)};
  status();block.append(input,pick,summary);grid.append(block);
 }
 [...shared,...(house?houseShots:flatShots)].forEach((v,i)=>task('outside'+i,v,['Проверено']));
 for(let i=1;i<=counts[kind];i++)task('room'+i,'Помещение '+i,['От двери','С противоположной стороны','Вид из каждого окна или окон нет']);
 [...endShots,...(house?utilities:[])].forEach((v,i)=>task('extra'+i,v,['Снято или отсутствует']));
 progress();
}
function selectGuide(type){kind=type;renderShots()}
for(const b of all('#photoSwitch button'))b.onclick=()=>selectGuide(b.dataset.type);
$('#photo-link').onclick=()=>selectGuide(service.value==='0'?'house':'flat');
$('#rooms').onchange=e=>{counts[kind]=Math.min(100,Math.max(1,Math.trunc(+e.target.value)||1));renderShots()};
$('#print-guide').onclick=()=>window.print();
$('#clear-guide').onclick=()=>{if(confirm('Очистить отметки этого списка?')){shotSets[kind].clear();renderShots()}};
renderShots();
const extraMenu=$('.more');
document.addEventListener('click',e=>{if(!extraMenu.querySelector('summary').contains(e.target))extraMenu.open=false});
document.addEventListener('keydown',e=>{if(e.key==='Escape')extraMenu.open=false});
