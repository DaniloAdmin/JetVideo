'use strict'
const $=s=>document.querySelector(s),all=s=>Array.from(document.querySelectorAll(s))
const main=$('main'),drawer=$('dialog'),side=$('aside')
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const ic=n=>n?`<i data-lucide="${n}"></i>`:''
const icons=()=>lucide.createIcons()
const b=(act,icon,label='',cls='',key='')=>`<button class="${cls}" data-act="${act}" data-key="${esc(key)}">${ic(icon)}${esc(label)}</button>`
const empty=(icon,t,p='')=>`<div class="empty">${ic(icon)}<h3>${esc(t)}</h3><p>${esc(p)}</p></div>`
const field=(label,key,v,type='text')=>`<label>${esc(label)}<input type="${type}" id="${key}" value="${esc(v)}"></label>`
const val=id=>$('#'+id).value.trim()
const size=n=>(n/1048576).toLocaleString('ru',{maximumFractionDigits:1})+' МБ'
const stamp=n=>new Date(Math.max(0,n||0)*1000).toISOString().slice(11,19)
const date=v=>v?new Date(v).toLocaleString('ru',{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',timeZone:S.cfg.timezone}):'—'
const local=v=>new Date(+new Date(v)-new Date(v).getTimezoneOffset()*60000).toISOString().slice(0,16)
const statuses={sent:'Опубликовано',scheduled:'Запланировано',sending:'Отправляется',error:'Ошибка',uploaded:'Загружено',draft:'Черновик',returned:'Возвращено'}
let S={},page='home',poll={},timer,selected=new Set(),reviewOnly=false,fold=false,clipId='',started=false
const current=()=>S.profiles.find(p=>p.id===S.selected)
const hist=()=>S.history.filter(h=>h.pid===S.selected)
const reviews=()=>S.reviews.filter(r=>r.pid===S.selected)
const reviewing=f=>reviews().find(r=>r.name===f.name)
const thumb=f=>`<img loading="lazy" class="thumb" src="thumb/${f.id}" alt="">`
function toast(s){
 let t=$('#toast');t.textContent=s;t.hidden=false;clearTimeout(timer);timer=setTimeout(()=>t.hidden=true,4300)
}
function error(e){
 const msg=e.message||String(e)
 if(drawer.open){$('#problem').textContent=msg}else toast(msg)
}
async function api(cmd,data={}){
 const r=await pywebview.api.call(cmd,{pid:S.selected,...data})
 if(r.error)throw Error(r.error)
 return r.value
}
async function refresh(p=page){
 S=await api('state');selected.clear();render(p)
}
function modal(title,html){
 drawer.innerHTML=`<div class="bar"><h2>${esc(title)}</h2>${b('close','x','','flat')}</div><div class="stack">${html}<p id="problem" class="error"></p></div>`
 drawer.showModal();icons()
}
drawer.onclose=()=>{if(!drawer.open)drawer.replaceChildren()}
function nav(){
 side.hidden=page==='editor'||page==='montage'
 side.className=fold?'fold':''
 const a=current()
 side.innerHTML=`<button class="group" data-act="profiles" title="Выбрать аккаунт"><div class="avatar">${esc(a.name[0])}</div><span class="clip"><b>${esc(a.name)}</b><small>${a.channel?'@'+esc(a.channel):'Выбрать канал'}</small></span>${ic('chevrons-up-down')}</button>`+
 Object.entries(pages).map(([key,[icon,title]],i)=>([0,3,7].includes(i)?`<small>${({0:'Обзор',3:'Автоматизация',7:'Управление'})[i]}</small>`:'')+`<button data-go="${key}" title="${title}" class="${page===key?'on':'flat'}">${ic(icon)}<span>${title}</span></button>`).join('')+
 `<div class="spacer"></div>${b('fold',fold?'panel-left-open':'panel-left-close',fold?'':'Свернуть панель','flat')}`
 $('#montageTab').className=page==='montage'?'on':''
 $('#edit').className=page==='editor'?'on':''
 $('#pub').className=side.hidden?'':'on'
 const active=S.watch.length>0
 $('#watch').className='flat '+(active?'good':'')
 $('#watch').innerHTML=`<span class="dot"></span>WATCH · ${active?'Включён':'Выкл.'}`
}
function render(p){
 if(page==='montage')mxLeave()
 if(page==='editor'){rememberCut();$('#player')?.pause()}
 page=p;selected.clear();nav()
 main.className=page==='editor'?'editor':''
 main.scrollTop=0
 if(page==='montage'){main.className='montage';openMontage().catch(error);return}
 if(page==='editor'){editor();icons();return}
 const parts={home,covers:coversPage,accounts,history:archivePage,calendar,logs,stats,captions,episodes,connections,sync}
 main.innerHTML=parts[p]()
 icons()
 if(p==='logs')drawLogs().catch(error)
 if(p==='calendar') bindCalendar()
 if(p==='captions') previewText()
 if(p==='covers') bindCovers()
}
function heading(sub,actions=''){
 return `<div class="bar"><div><h1>${pages[page][1]}</h1><p>${esc(sub)}</p></div><div class="actions">${actions}</div></div>`
}
function metrics(arr){
 return `<div class="metrics">${arr.map(([i,n,l])=>`<div class="cell">${ic(i)}<strong>${esc(n)}</strong><small>${l}</small></div>`).join('')}</div>`
}
function home(){
 const a=current(),queued=hist().filter(h=>h.state==='scheduled'),sent=S.history.filter(h=>h.state==='sent'),next=queued.at(-1)
 const watching=S.watch.length
 return `<section class="card pad stack"><div class="bar"><div><div class="row"><h1>${esc(a.name)}</h1>${a.channel?'<small class="good">@'+esc(a.channel)+'</small>':b('profile','plug','Подключить канал','flat')}</div><p>Автопубликация · ${esc(S.cfg.timezone)}</p></div>
 <label class="row"><input type="checkbox" id="approval" ${S.approval?'checked':''}>Одобрять перед отправкой</label></div>
 <div class="actions">${b('pick','plus','Добавить видео')+b('fill','list-plus','Заполнить очередь','primary')+b('plan','calendar-clock','Проверить план','flat')}
 <div class="spacer"></div>${b(watching?'stop':'watch',watching?'square':'play',watching?'Остановить WATCH':'Включить WATCH','pine')+b('fxMore','ellipsis','Ещё')+b('folder','folder-open')}</div></section>
 ${metrics([['files',S.queue.length,'В папке ready'],['layers',queued.length+' / '+a.limit,'По расписанию'],['circle-check',sent.filter(h=>h.pid===a.id).length,'Опубликовано'],['clock',reviews().length,'На одобрении']])}
 <div class="grid"><section id="queue" class="card"><div class="bar pad"><h2>Очередь видео</h2><div class="actions">${b('reviewOnly','filter',reviewOnly?'Все видео':'На одобрении',reviewOnly?'pine':'flat')}<button id="assignSeries" disabled data-act="assignSeries" class="flat">${ic('tag')}Новый выпуск</button><button id="remove" disabled data-act="remove" class="flat error">${ic('trash-2')}Убрать</button></div></div>
 ${S.queue.length?`<div class="list">${S.queue.filter(f=>!reviewOnly||reviewing(f)).map(f=>{
 let r=reviewing(f)
 return `<div class="item" data-act="video" data-key="${f.id}"><input type="checkbox" data-select="${f.id}">${thumb(f)}<div class="clip" title="${esc(f.name)}">${esc(f.name)}<small>${size(f.size)} · ${r?date(r.date):f.part?'Часть '+f.part:'Без номера'}</small></div><small class="${r?'warn':''}">${r?'На одобрении':'В очереди'}</small>${ic('chevron-right')}</div>`
 }).join('')||empty('check','Нет видео на одобрении')}</div><div class="pad muted">Перетащи сюда MP4, MOV или WebM</div>`:`<div class="empty drop">${ic('cloud-upload')}<h3>Перетащи видео в очередь</h3><p>MP4, MOV или WebM · ${esc(a.name)}</p>${b('pick','folder-plus','Выбрать файлы')}</div>`}</section>
 <div class="stack"><section class="card pad"><h2>Ближайшая публикация</h2>${next?`<div class="pad"><h2 class="accent">${date(next.date)}</h2><p>${esc(next.name)}</p></div>`:empty('calendar-clock','Нет публикаций',S.cfg.daily_windows.map(w=>w.start+' – '+w.end).join('   ·   '))}${b('go','calendar-days','Расписание','flat','calendar')}</section>
 <section class="card"><div class="pad"><h2>Последние публикации</h2><p>Все аккаунты</p></div>${sent.slice(0,4).map(h=>`<div class="item">${ic('film')}<div class="clip">${esc(h.name)}<small>${esc(S.profiles.find(p=>p.id===h.pid)?.name)} · ${date(h.date)}</small></div></div>`).join('')||empty('send','Пока нет опубликованных видео')}</section></div></div>
 <section class="pipeline card pad row"><button class="flat" data-act="fxLink" data-key="JetVideo"><img src="logo.svg">JetVideo</button>${[['cloud','Cloudflare R2'],['layers','Buffer'],['music-2','TikTok']].map(([i,t])=>`<span class="line"></span><button class="flat" data-act="fxLink" data-key="${t}">${ic(i)}${t}</button>`).join('')}</section>`
}
function accounts(){
 return heading('У каждого аккаунта своя папка, подписи и расписание',b('fxArchived','archive','Архив')+b('new','plus','Новый аккаунт','primary'))+
 `<div class="two">${S.profiles.map(p=>`<section class="card pad stack"><div class="row"><h2 class="clip">${esc(p.name)}</h2>${p.id===S.selected?'<small class="good">Выбран</small>':b('select','user','Выбрать','',p.id)}</div><small>${esc(p.bufferName)}</small><p>${p.channel?'@'+esc(p.channel):'TikTok не подключён'}</p><div class="bar"><small>Ожидают · ${p.count}</small><small>Запланировано · ${p.scheduled} / ${p.limit}</small></div>${p.id===S.selected?b('profile','settings-2','Настроить профиль')+b('fxPaths','folder','Папки')+b('fxArchive','archive','В архив','flat',p.id):''}</section>`).join('')}</div>`
}
function profile(add){
 const c=S.cfg
 modal(add?'Новый аккаунт':'Параметры аккаунта',field('Название','name',add?'':current().name)+choose('Подключение Buffer','profileBuffer',Object.entries(S.buffers),current().buffer)+field('Канал TikTok в Buffer','channel',add?'':c.target_tiktok_channel)+field('Организация Buffer','org',add?'':c.buffer_organization_name)+
 b('fxBind','layers','Подставить канал из Buffer')+'<div id="targetList"></div><p>Укажи название канала и организации точно как в Buffer. Ключи настраиваются в разделе «Подключения».</p>'+b(add?'create':'update','check','Сохранить','primary'))
 $('#profileBuffer').onchange=()=>{
  $('#channel').value=''
  $('#org').value=''
  $('#targetList').replaceChildren()
 }
}
function archivePage(){
 return heading(current().name,'<input id="find" placeholder="Поиск по названию">')+`<section class="card">${hist().map((h,i)=>`<div class="item" data-search="${esc(h.name.toLowerCase())}">${ic('film')}<div class="clip">${esc(h.name)}<small>${esc(h.caption)}</small></div><small>${date(h.date)}</small><span class="${h.state==='sent'?'good':h.state==='error'?'error':'accent'}">${esc(statuses[h.state]||h.state)}</span>${b('details','chevron-right','','flat',i)}</div>`).join('')||empty('history','История пока пуста','Здесь появятся отправленные и запланированные видео')}</section>`
}
function stats(){
 let rows=S.report||[],sum=k=>rows.some(r=>r.metrics[k]!=null)?rows.reduce((n,r)=>n+(r.metrics[k]||0),0).toLocaleString('ru'):'—'
 let data=rows.filter(r=>r.metrics.views!=null).sort((a,b)=>a.date.localeCompare(b.date)).slice(-30)
 let max=Math.max(1,...data.map(r=>r.metrics.views))
 return heading(current().name+' · Данные Buffer',b('stats','refresh-cw','Получить статистику','primary'))+metrics([['eye',sum('views'),'Просмотры'],['heart',sum('reactions'),'Реакции'],['message-circle',sum('comments'),'Комментарии'],['share',sum('shares'),'Отправки']])+
 `<div class="card pad stack"><h2>Просмотры последних публикаций</h2>${data.length?`<div class="chart">${data.map(r=>`<div style="height:${Math.max(1,r.metrics.views/max*100)}%" title="${esc(date(r.date)+' · '+r.metrics.views+' · '+r.text)}"></div>`).join('')}</div>`:empty('chart-column','Нет данных о просмотрах','Настрой подключение и запроси статистику')}</div>`+reportList(rows)
}
function connections(){
 const keys=Object.keys(S.keys)
 const inputs=ks=>ks.map(k=>field(k.replaceAll('_',' ') + (S.keys[k]?' · сохранено':''),k,'','password')).join('')
 return heading('R2 общий для всех аккаунтов. Buffer выбирается в параметрах каждого аккаунта. Пустые поля сохраняют прежние значения.',b('keys','save','Сохранить','primary'))+
 `<div class="two"><div class="card pad stack"><h2 class="row">${ic('cloud')}Cloudflare R2</h2>${inputs(keys.slice(1))}
 ${b('r2Usage','hard-drive','Проверить объём бакета')}
 ${b('r2Preview','trash-2','Очистить опубликованные видео')}
 <small>Автоочистка при запуске и каждые 30 минут, пока работает JetVideo. Удаляются облачные копии с подтверждением Buffer.</small>
 <div id="r2Meter" aria-live="polite"></div>
 <small>JetVideo проверяет бакет перед каждой загрузкой. Порог 10 ГБ. Другие бакеты и месячный расход не учитываются.</small></div><div class="stack"><div class="card pad stack"><h2 class="row">${ic('layers')}Buffer</h2>${inputs(keys.slice(0,1))}
 <small>Основное подключение · ${esc(S.buffers.main)}</small>
 ${Object.entries(S.buffers).map(([id,name])=>b('bufferEdit','settings-2',name+' · '+S.profiles.filter(p=>p.buffer===id).length+' акк.','',id)).join('')}
 ${b('bufferEdit','plus','Добавить Buffer')}
 ${b('check','activity','Проверить выбранный аккаунт')}</div><div class="card pad stack"><h2>TikTok</h2><p>Для этого режима подключи канал TikTok в Buffer и укажи его в профиле JetVideo.</p>${b('profile','user','Параметры канала')+'</div><div class="card pad stack"><h2>ACRCloud</h2>'+b('fxMusicKeys','music','Настроить проверку музыки')}</div></div></div>`
}
function sync(){
 return heading(current().name)+`<section class="card pad stack"><h2>Сверка с Buffer</h2><p>Обновляет статусы ранее отправленных роликов. Для опубликованных видео применяются правила очистки R2 из профиля.</p><div>${b('sync','refresh-cw','Синхронизировать','primary')+b('fxCompare','list-checks','Сравнить записи')}</div></section><section class="card pad stack"><h2>Локальные папки</h2><p>Файлы Next хранятся отдельно от JetVideo 1.2.0.</p><div class="row">${b('folder','folder','Очередь')+b('out','folder','Экспорт')+b('fxFolders','folder-cog','Управление')}</div></section>`
}
let period=new Date(),view='week'
function calendar(){
 const first=new Date(period)
 if(view==='month')first.setDate(1)
 if(view!=='day')first.setDate(first.getDate()-(first.getDay()+6)%7)
 const days=Array.from({length:view==='month'?42:view==='day'?1:7},(_,i)=>{let d=new Date(first);d.setDate(first.getDate()+i);return d})
 const entries=[...hist().filter(h=>h.date),...reviews()]
 const dayKey=v=>new Date(v).toLocaleDateString('sv-SE',{timeZone:S.cfg.timezone})
 return heading(current().name+' · '+S.cfg.timezone,b('windows','settings-2','Окна и автоматизация','primary'))+
 `<div class="bar"><div class="actions">${b('prev','chevron-left')+b('today','','Сегодня')+b('next','chevron-right')}<h2>${period.toLocaleDateString('ru',{year:'numeric',month:'long'})}</h2></div><nav>${[['day','День'],['week','Неделя'],['month','Месяц']].map(([k,t])=>b('view','',t,view===k?'on':'',k)).join('')}</nav></div>
 <div class="calendar card ${view}" style="grid-template-columns:repeat(${view==='day'?1:7},1fr)">${days.map(d=>{
 const key=local(d).slice(0,10)
 return `<div data-day="${key}" class="day ${dayKey(Date.now())===key?'today':''}"><b>${d.toLocaleDateString('ru',{day:'numeric',weekday:'short',month:'short'})}</b>
 ${view!=='month'?S.cfg.daily_windows.map(w=>`<small>${w.start} – ${w.end}</small>`).join(''):''}
 ${entries.filter(h=>dayKey(h.date)===key).sort((a,b)=>Date.parse(a.date)-Date.parse(b.date)).map(h=>b(h.id?'reviewAt':'details','',date(h.date).slice(-5)+' '+h.name,h.id?'warn':'pine',h.id||hist().indexOf(h))).join('')}</div>`}).join('')}</div><p>Серым отмечены ежедневные окна. Перетащи ролик на одобрении на другую дату и проверь новое время. Отправленные посты доступны только для просмотра.</p>`
}
function bindCalendar(){
 for(const el of all('[data-act="reviewAt"]')){
  el.draggable=true
  el.ondragstart=e=>e.dataTransfer.setData('application/x-jetvideo-review',el.dataset.key)
 }
 for(const day of all('[data-day]')){
  day.ondragover=e=>{
   if(!e.dataTransfer.types.includes('application/x-jetvideo-review'))return
   e.preventDefault()
   day.classList.add('over')
  }
  day.ondragleave=()=>day.classList.remove('over')
  day.ondrop=e=>{
   e.preventDefault()
   day.classList.remove('over')
   const r=reviews().find(r=>r.id===e.dataTransfer.getData('application/x-jetvideo-review'))
   const f=r&&S.queue.find(x=>x.name===r.name)
   if(f)video(f,day.dataset.day)
  }
 }
}
function windowLine(w){
 return `<div class="row timeRow"><input type="time" value="${esc(w.start)}">—<input type="time" value="${esc(w.end)}">${b('minus','trash-2','','flat')}</div>`
}
function windows(){
 const c=S.cfg
 modal('Автоматизация',field('Часовой пояс','tz',c.timezone)+field('Лимит очереди Buffer','limit',c.max_queue_posts,'number')+field('Интервал WATCH, минут','delay',c.watch_interval_minutes,'number')+'<h3>Ежедневные окна</h3><div id="times" class="stack">'+c.daily_windows.map(windowLine).join('')+'</div>'+b('addWindow','plus','Добавить окно')+b('saveWindows','check','Сохранить','primary'))
}
function rangeLine(v){
 return `<div class="item range">${['from','to','season','episode'].map((k,i)=>`<label style="flex:1">${['С части','По часть','Сезон','Серия'][i]}<input type="number" min="1" value="${v[k]}"></label>`).join('')}${b('minus','trash-2','','flat')}</div>`
}
function episodes(){
 return heading('Привяжи номера частей к переменным {season} и {episode}',b('addRange','plus','Диапазон')+b('ranges','check','Сохранить','primary'))+
 `<div class="card" id="ranges">${S.cfg.episode_ranges.map(rangeLine).join('')||empty('folder-kanban','Диапазоны не заданы','Например, части 1–10 относятся к первой серии')}</div>`
}
function captions(){
 return heading(current().name+' · Варианты выбираются при заполнении очереди',b('saveText','save','Сохранить','primary'))+
 `<div class="grid"><div class="stack"><div class="card pad stack"><h2>Шаблоны подписей</h2><div class="actions">${['filename','part','season','episode','hashtags'].map(k=>b('insert','','{'+k+'}','accent',k)).join('')}</div><textarea rows="6" id="template">${esc(S.cfg.caption_templates.join('\n---\n'))}</textarea><small>Между шаблонами поставь --- на отдельной строке.</small></div>
 <div class="card pad stack"><h2>Наборы хештегов</h2><textarea id="tags" rows="4" placeholder="#видео #монтаж">${esc(S.cfg.hashtag_sets.map(g=>g.join(' ')).join('\n'))}</textarea><small>Каждая строка — отдельный набор</small></div></div>
 <div class="card pad stack"><h2>Пример подписи</h2><small>Первый шаблон и первый набор</small><div id="example" style="white-space:pre-wrap;overflow-wrap:anywhere"></div></div></div>`
}
function previewText(){
 const f=S.queue[0],part=f?.part||1,r=S.cfg.episode_ranges.find(x=>x.from<=part&&x.to>=part)
 const vars={filename:f?.name.replace(/\.[^.]+$/,'')||'Видео',part,season:r?.season||'?',episode:r?.episode||'?',hashtags:val('tags').split('\n')[0]}
 $('#example').textContent=val('template').split(/\n---\n/)[0].replace(/\{(\w+)\}/g,(m,k)=>vars[k]??m)
}
function zoneTime(iso){
 const pieces=Object.fromEntries(new Intl.DateTimeFormat('en-GB',{timeZone:S.cfg.timezone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).formatToParts(new Date(iso)).map(p=>[p.type,p.value]))
 return pieces.year+'-'+pieces.month+'-'+pieces.day+'T'+pieces.hour+':'+pieces.minute
}
function video(f,day=''){
 const r=reviewing(f)
 modal(f.name,`<video controls preload="metadata" src="video/${f.id}"></video><p>${esc(current().name)} · ${size(f.size)}</p>`+
 (r?field('Дата и время · '+S.cfg.timezone,'due',(day||zoneTime(r.date).slice(0,10))+zoneTime(r.date).slice(10),'datetime-local')+`<label>Подпись и хештеги<textarea rows="5" id="caption">${esc(r.caption)}</textarea></label>`+b('review','save','Сохранить правки','',r.id)+b('approve','send','Одобрить и отправить в Buffer','primary',r.id):'<p>Включи одобрение и заполни очередь, чтобы проверить подпись и время отправки.</p>')+b('remove','trash-2','Убрать из очереди','flat error',f.id))
}
let cut={length:'00:02:00',start:1,template:'часть {part}',fast:false},savedTime=0
function rememberCut(){
 if(!$('#length'))return
 cut={length:val('length'),start:val('start'),template:val('filename'),fast:$('#fast').checked}
 savedTime=$('#player').currentTime
}
function editor(){
 let f=S.library.find(f=>f.id===clipId)||S.library[0]
 if(f?.id!==clipId)savedTime=0
 clipId=f?.id||''
 main.innerHTML=`<section class="stack" id="mediaList"><div class="bar"><h2>Медиатека</h2><small>Файлов · ${S.library.length}</small></div>
 <div class="actions">${b('pick','plus','Видео','primary')+b('pickFolder','folder','Папка')}</div>
 ${b('flowOpen','wand-sparkles','Автомонтаж','pine')}
 ${S.library.map(m=>`<div class="item ${m===f?'active':''}" data-act="clip" data-key="${m.id}">${thumb(m)}<div class="clip" title="${esc(m.name)}">${esc(m.name)}<small>${size(m.size)}</small></div>${b('forget','x','','flat',m.id)}</div>`).join('')||empty('film','Перетащи видео сюда','Или выбери папку с сериями')}
 </section><section class="stage"><div class="row"><span class="clip">${esc(f?.name||'Предпросмотр')}</span><select id="speed">${[0.5,1,1.5,2].map(v=>`<option ${v===1?'selected':''} value="${v}">${v}×</option>`).join('')}</select></div>
 <video id="player" controls preload="metadata" ${f?'src="video/'+f.id+'"':''}></video>
 <div class="bar"><span class="mono" id="clock">00:00:00</span><div class="actions">${b('back','rotate-ccw','5')+b('play','play')+b('forward','rotate-cw','5')}</div><small id="resolution"></small></div></section>
 <section class="stack toolsPanel"><div class="actions">${b('mxUse','clapperboard','В монтаж')+b('fxSub','captions','Субтитры')+b('fxSeason','film','Заставки')+b('fxBanner','layers','Баннеры'+(banners.inserts.length?' · '+banners.inserts.length:''))}</div>
 <h2 class="row">${ic('scissors')}Нарезка</h2>
 <div class="two">${field('Длина части','length',cut.length)+field('С номера','start',cut.start,'number')}</div>${field('Шаблон имени','filename',cut.template)}
 <label class="row"><input type="checkbox" id="fast" ${banners.inserts.length?"disabled":cut.fast?'checked':''}>По ключевым кадрам</label>
 <small>${banners.inserts.length?'Баннеры применятся к каждой части с перекодированием.':'Последний короткий фрагмент сохраняется. В быстром режиме границы приблизительные.'}</small>
 ${b('split','scissors','Нарезать выбранное','primary')+(S.library.length>1?b('splitAll','layers','Нарезать все'):'' )+(S.resume?b('resume','rotate-cw','Продолжить нарезку','pine'):'')}
 <div class="bar"><h3>Экспорт · ${S.exports.length}</h3>${b('out','folder-open','','flat')}</div>
 ${S.exports.length?b('outputs','list-video','Выбрать для очереди'):'<small>Здесь появятся готовые части</small>'}
 </section><section class="rail"><div class="bar"><h3>Таймлайн</h3><small id="partsCount"></small></div>
 <input id="seek" type="range" min="0" max="100" step=".01" value="0"><div class="strip"></div></section>`
 const v=$('#player')
 v.onloadedmetadata=()=>{
  if(savedTime)v.currentTime=Math.min(savedTime,v.duration)
  $('#resolution').textContent=v.videoWidth+' × '+v.videoHeight
  timeline()
 }
 v.onerror=()=>{$('#resolution').textContent='Кодек недоступен для просмотра';if(f)api('info',{id:f.id}).then(m=>{if($('#player')===v)timeline(m.duration)})}
 v.ontimeupdate=()=>{
  if($('#player')!==v)return
  $('#clock').textContent=stamp(v.currentTime)+' / '+stamp(v.duration)
  if(v.duration)$('#seek').value=v.currentTime/v.duration*100
  const n=Math.floor(v.currentTime/partSeconds())
  $('.playing')?.classList.remove('playing')
  $('.strip')?.children[n]?.classList.add('playing')
 }
 $('#seek').oninput=e=>{if(v.duration)v.currentTime=e.target.value*v.duration/100}
 $('#speed').onchange=e=>v.playbackRate=+e.target.value
}
function partSeconds(){return val('length').split(':').reduce((a,t)=>a*60+Number(t),0)}
function timeline(duration=$('#player').duration){
 const length=partSeconds()
 if(!(length>0&&duration>0&&isFinite(duration)))return
 const count=Math.ceil(duration/length)
 $('#partsCount').textContent='Частей · '+count+(count>500?' · показаны первые 500':'')+'  /  '+stamp(duration)
 $('.strip').innerHTML=Array.from({length:Math.min(500,count)},(_,i)=>`<button data-act="seek" data-key="${i*length}">Часть ${+val('start')+i}<small>${stamp(i*length)} · ${stamp(Math.min(duration-i*length,length))}</small></button>`).join('')
}
async function save(cmd,data,msg='Сохранено',p=page){
 await api(cmd,data)
 drawer.close()
 await refresh(p)
 toast(msg)
}
async function afterDrop(n){await refresh();toast(n?'Добавлено видео · '+n:'Новых видео нет. Проверь формат и имена файлов.')}
async function action(a,k){
 if(a.startsWith('flow'))return flowAction(a,k)
 if(a.startsWith('mx'))return mxAction(a,k)
 if(a.startsWith('fx'))return featureAction(a,k)
 switch(a){
 case 'go':return render(k)
 case 'close':if(!busyOp)drawer.close();return
 case 'fold':fold=!fold;nav();icons();return
 case 'profiles':return modal('Аккаунты',S.profiles.map(p=>b('select','user',p.name+' · '+p.bufferName,p.id===S.selected?'pine':'',p.id)).join('')+b('new','plus','Добавить аккаунт','primary'))
 case 'select':reviewOnly=false;return save('select',{pid:k},'Аккаунт выбран')
 case 'new':case 'profile':return profile(a==='new')
 case 'create':case 'update':return save(a==='create'?'new':'profile',{name:val('name'),channel:val('channel'),org:val('org'),buffer:val('profileBuffer')})
 case 'bufferEdit':
  return modal(k?'Параметры Buffer':'Добавить Buffer',
   field('Название','bufferName',S.buffers[k]||'')+
   field(k?'Новый API-ключ · оставь пустым, чтобы сохранить прежний':'API-ключ Buffer','bufferToken','','password')+
   b('bufferSave','check','Сохранить','primary',k)+
   (k&&k!=='main'?b('bufferRemove','trash-2','Удалить подключение','',k):''))
 case 'bufferSave':
  return save('bufferSave',{id:k,name:val('bufferName'),token:val('bufferToken')},'Подключение сохранено')
 case 'bufferRemove':
  if(confirm('Удалить подключение '+S.buffers[k]+' из JetVideo?'))return save('bufferRemove',{id:k},'Подключение удалено')
  return
 case 'r2Preview':{
  modal('Очистка Cloudflare R2','<div id="cleanupInfo">Сверяю историю с Buffer…</div>')
  const result=await job('r2Preview',{})
  const info=$('#cleanupInfo')
  info.innerHTML=`<h3>К удалению · ${result.count} видео · ${(result.size/1e6).toFixed(1)} МБ</h3>
   <p>Из прежних версий · ${result.legacy}. Только облачные копии опубликованных роликов.</p>
   ${result.errors?'<p>Часть данных недоступна. Неподтверждённые файлы пропущены.</p>':''}`
  if(result.count){
   const remove=document.createElement('button')
   remove.className='primary'
   remove.textContent='Удалить из R2'
   remove.onclick=async()=>{
    if(busyOp)return
    remove.disabled=true
    try{
     const done=await job('r2Clean',{ids:result.ids})
     info.textContent=`Удалено · ${done.count} из ${result.count}. Освобождено ${(done.size/1e6).toFixed(1)} МБ. Ошибок · ${done.errors}.`
     await action('r2Usage')
    }catch(e){remove.disabled=false;error(e)}
   }
   info.after(remove)
  }
  return
 }
 case 'r2Usage':{
  const meter=$('#r2Meter')
  meter.textContent='Проверяю сохранённый бакет…'
  try{
   const {used,limit}=await api('r2Usage')
   const status=used>=limit?'Порог достигнут · загрузка остановлена':used>=limit*.9?'Мало места':'Доступно '+((limit-used)/1e9).toFixed(2)+' ГБ'
   meter.innerHTML=`<progress style="width:100%" max="${limit}" value="${used}"></progress><p style="color:${used>=limit?'#ff8989':used>=limit*.9?'#ffc573':'inherit'}">${(used/1e9).toFixed(3)} из 10 ГБ · ${status}</p>`
  }catch(error){meter.textContent=error.message}
  return
 }
 case 'keys':return save('keys',Object.fromEntries(Object.keys(S.keys).map(k=>[k,val(k)])))
 case 'pick':case 'pickFolder':return afterDrop(await api(a,{target:page==='editor'?'editor':'queue'}))
 case 'out':case 'folder':return api('folder',{output:a==='out'})
 case 'reviewOnly':reviewOnly=!reviewOnly;selected.clear();return render('home')
 case 'video':return video(S.queue.find(f=>f.id===k))
 case 'reviewAt':{
  let r=reviews().find(r=>r.id===k),f=S.queue.find(f=>f.name===r.name)
  if(f)return video(f)
  return toast('Видео отсутствует в очереди')
 }
 case 'details':{
  const h=hist()[k]
  return modal(h.name,`<h3>${esc(statuses[h.state]||h.state)} · ${date(h.date)}</h3><p style="white-space:pre-wrap">${esc(h.caption)}</p><small>Buffer ID · ${esc(h.post||'—')}</small>`)
 }
 case 'review':case 'approve':
  if(a==='approve'&&!confirm('Отправить эту публикацию в Buffer?'))return
  return save(a,{id:k,caption:val('caption'),date:val('due')},a==='review'?'Правки сохранены':'Отправлено в Buffer')
 case 'assignSeries':{
  if(!selected.size)return
  return modal('Новая нумерация выпуска',
    '<p>Выбрано видео · '+selected.size+'</p>'+
    field('Код выпуска','seriesCode','')+
    '<small>Например, JoJo-P1. Номера частей сохранятся. Код отделит этот выпуск от прежних публикаций и появится в конце подписи.</small>'+
    b('saveSeries','tag','Применить','primary'))
 }
 case 'saveSeries':return save('assignSeries',{ids:[...selected],code:val('seriesCode')},'Код выпуска применён')
 case 'remove':{
  let ids=k?[k]:[...selected]
  if(ids.length&&confirm('Переместить из ready в архив? Видео · '+ids.length))await save('remove',{ids},'Убрано из очереди')
  return
 }
 case 'prev':case 'next':case 'today':case 'view':{
  const delta=a==='next'?1:-1
  if(a==='view')view=k
  else if(a==='today')period=new Date()
  else if(view==='month'){period.setDate(1);period.setMonth(period.getMonth()+delta)}
  else period.setDate(period.getDate()+delta*(view==='week'?7:1))
  return render('calendar')
 }
 case 'windows':return windows()
 case 'addWindow':$('#times').insertAdjacentHTML('beforeend',windowLine({start:'20:00',end:'21:00'}));icons();return
 case 'saveWindows':return save('settings',{daily_windows:all('.timeRow').map(r=>({start:r.children[0].value,end:r.children[1].value})),timezone:val('tz'),max_queue_posts:val('limit'),watch_interval_minutes:val('delay')})
 case 'addRange':{
  $('#ranges .empty')?.remove()
  const n=+(all('.range').at(-1)?.querySelectorAll('input')[1].value||0)+1
  $('#ranges').insertAdjacentHTML('beforeend',rangeLine({from:n,to:n,season:1,episode:all('.range').length+1}))
  icons();return
 }
 case 'ranges':return save('settings',{episode_ranges:all('.range').map(r=>Object.fromEntries(['from','to','season','episode'].map((s,i)=>[s,+r.querySelectorAll('input')[i].value])))})
 case 'insert':{
  const t=$('#template');t.setRangeText('{'+k+'}',t.selectionStart,t.selectionEnd,'end');t.focus();previewText();return
 }
 case 'saveText':return save('settings',{caption_templates:val('template').split(/\n---\n/).map(x=>x.trim()).filter(Boolean),hashtag_sets:val('tags').split('\n').filter(Boolean).map(s=>s.trim().split(/\s+/))})
 case 'copy':await navigator.clipboard.writeText((poll.lines||[]).join('\n'));toast('Журнал скопирован');return
 case 'clear':return api(a)
 case 'watch':case 'fill':case 'sync':case 'check':case 'stats':case 'plan':{
  if(['watch','fill'].includes(a)&&!confirm(current().name+' · '+(S.approval?'Подготовить видео для одобрения?':'Видео будут отправлены в Buffer без одобрения. Продолжить?')))return
  if(a==='sync'&&!confirm('Сверить статусы и применить правила очистки R2?'))return
  if(a==='watch'||a==='plan'||a==='check')render('logs')
  await api(a);await refresh();toast('Задача завершена');return
 }
 case 'cancel':case 'stop':await api(a);return toast('Остановка…')
 case 'clip':rememberCut();savedTime=0;clipId=k;editor();icons();return
 case 'forget':await api('forget',{id:k});return refresh()
 case 'play':case 'back':case 'forward':case 'seek':{
  const v=$('#player')
  if(!v.duration)return toast('Выбери видео для просмотра')
  if(a==='play')return v.paused?v.play():v.pause()
  v.currentTime=a==='seek'?Number(k):v.currentTime+(a==='back'?-5:5);return
 }
 case 'split':case 'splitAll':case 'resume':{
  if(!clipId&&a!=='resume')return toast('Сначала добавь видео')
  if(S.resume&&a!=='resume'&&!confirm('Заменить сохранённый прогресс предыдущей нарезки?'))return
  rememberCut()
  const n=await api('split',{...cut,...banners,ids:a==='splitAll'?S.library.map(f=>f.id):[clipId],resume:a==='resume'})
  await refresh();toast('Готово частей · '+n);return
 }
 case 'outputs':return modal('Передать в очередь · '+current().name,'<label class="row"><input type="checkbox" id="allOutputs">Выбрать все</label>'+S.exports.map(f=>`<label class="row"><input type="checkbox" data-out="${f.id}">${thumb(f)}${esc(f.name)}</label>`).join('')+b('transfer','send','Добавить выбранные','primary'))
 case 'transfer':{
  const ids=all('[data-out]:checked').map(n=>n.dataset.out)
  if(!ids.length)return
  const n=await api('transfer',{ids})
  drawer.close();await refresh('home');toast('Добавлено в очередь · '+n);return
 }
 }
}
document.onclick=async e=>{
 const t=e.target.closest('[data-act],[data-go]')
 if(!t||t.disabled||e.target.matches('input'))return
 if(t.dataset.go){render(t.dataset.go);return}
 if(t.dataset.act==='minus'){t.parentNode.remove();return}
 if(t.tagName==='BUTTON')t.disabled=true
 try{await action(t.dataset.act,t.dataset.key)}
 catch(e){error(e)}
 finally{t.disabled=false}
}
document.oninput=e=>{
 if(e.target.id==='find'){
  if(page==='logs')drawLogs().catch(error)
  else all('[data-search]').forEach(n=>n.hidden=!n.dataset.search.includes(val('find').toLowerCase()))
 }
 if(['tags','template'].includes(e.target.id))previewText()
 if(['length','start'].includes(e.target.id))timeline()
}
document.onchange=async e=>{
 const t=e.target
 if(t.id==='approval'){
  if(!t.checked&&!confirm('Разрешить автоматическую отправку без одобрения?')){t.checked=true;return}
  try{await api('approval',{value:t.checked});S.approval=t.checked}
  catch(e){t.checked=S.approval;error(e)}
 }
 if(t.dataset.select){t.checked?selected.add(t.dataset.select):selected.delete(t.dataset.select);$('#remove').disabled=!selected.size;$('#assignSeries').disabled=!selected.size}
 if(t.id==='allOutputs')all('[data-out]').forEach(n=>n.checked=t.checked)
}
document.onkeydown=e=>{
 if(drawer.open||e.target.matches('textarea,input:not([type=checkbox]),select'))return
 if(page==='montage')return mxKey(e)
 if(e.code==='Delete'&&page==='home')action('remove').catch(error)
 if(e.code==='Delete'&&page==='editor'&&clipId)action('forget',clipId).catch(error)
 if(e.code==='Space'&&page==='editor'&&!e.target.matches('video,button')){e.preventDefault();action('play').catch(error)}
}
document.ondragover=e=>{e.preventDefault();document.body.classList.add('drag')}
document.ondragleave=e=>{if(!e.relatedTarget)document.body.classList.remove('drag')}
document.ondrop=e=>{e.preventDefault();document.body.classList.remove('drag')}
$('#cancel').onclick=()=>api(poll.cut?'cancel':'stop')
$('#reload').onclick=()=>refresh().catch(error)
async function tick(){
 try{
 const prev=poll;poll=await api('poll')
 $('#status').textContent=poll.status||'Готово к работе'
 $('footer progress').hidden=!poll.cut;$('footer progress').value=poll.progress
 $('#cancel').hidden=!poll.cut&&!poll.watch.length
 $('#cancel').textContent=poll.cut?'Остановить':'Остановить WATCH'
 if(poll.watch.length&&['home','logs'].includes(page)&&!drawer.open&&!selected.size&&JSON.stringify(prev.lines)!==JSON.stringify(poll.lines)){
  S=await api('state')
  if(page==='home'&&!drawer.open)render('home')
 }
 if(String(S.watch)!==String(poll.watch)){
  S.watch=poll.watch;nav();icons()
  if(page==='home'&&!drawer.open)render('home')
 }
 if(page==='logs'&&JSON.stringify(prev.lines)!==JSON.stringify(poll.lines))await drawLogs()
 }catch(e){error(e)}
 setTimeout(tick,900)
}
async function startNext(){
 if(started)return
 started=true
 try{await refresh('home');tick();pcStart()}catch(e){main.textContent=e.message;error(e)}
}

