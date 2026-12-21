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
function fileLabel(value){
 const name=String(value??'')
 const suffix=name.match(/(?:s\d{1,3}e\d{1,4}|(?:^|[_ -])\d{1,5})\.[a-z0-9]{2,5}$/i)
 if(!suffix||!suffix.index)return esc(name)
 return `<span class="fileLabel"><span>${esc(name.slice(0,suffix.index))}</span><span>${esc(suffix[0])}</span></span>`
}
const thumb=f=>`<img loading="lazy" class="thumb" src="thumb/${f.id}" alt="">`
function toast(s){
 let t=$('#toast');t.textContent=s;t.hidden=false;clearTimeout(timer);timer=setTimeout(()=>t.hidden=true,4300)
}
const issueGuides=[
 ['JV-COVER','Проверка автообложки',/автообложк|для обложки/i,'Для {part} назови файл 37.mp4 или JoJo__37.mp4. Для {season} и {episode} задай диапазон в «Сезоны и серии». Для имён без номера выбери кадр, статичную картинку или текст без переменных. После исправлений проверь план.'],
 ['JV-CACHE','Архив предпросмотра',/архив кэша|кэш предпросмотра/i,'В «Главная → Ещё → Хранилище и диагностика» проверь список и перемести старые копии в архив. При необходимости верни их кнопкой восстановления. Архив занимает место до удаления вручную.'],
 ['JV-AUTO','Проверка автомонтажа',/проверка автомонтажа|проверь склейки/i,'Вернись к списку серий. Проверь доступность оригиналов, границы фрагментов и папку экспорта. Фон и луп необязательны. После изменения пресета создай новую пробу.'],
 ['JV-RESTORE','Восстановление проекта',/восстановлени|резервную копию|черновик монтажа/i,'После перезапуска открой «Восстановление» на главной. Для монтажа сохрани прежний порядок серий и настройки. Уже проверенные блоки используются повторно. Не перемещай файлы до завершения работы. Отмена в видеоредакторе — Ctrl+Z, повтор — Ctrl+Y или Ctrl+Shift+Z.'],
 ['JV-R2-404','R2 не нашёл бакет',/((r2|listobjects|бакет|s3).*(404|nosuchbucket)|nosuchbucket)/i,'Сверь имя бакета в Cloudflare и в «Подключениях». В S3 endpoint оставь адрес до .com без имени бакета. Адрес r2.dev укажи только в поле публичной ссылки. Сохрани и повтори проверку объёма.'],
 ['JV-R2','Доступ к хранилищу R2',/cloudflare|\br2\b|listobjects|бакет|s3 endpoint/i,'В «Подключениях» проверь адрес S3, имя бакета и ключи одной учётной записи. При 403 проверь права чтения списка и записи объектов в выбранный бакет. Не отправляй секретный ключ в поддержку.'],
 ['JV-SPACE','Мало свободного места',/enospc|no space|disk full|недостаточно места|не хватает места|winerror 112/i,'Проверь свободное место на диске JetVideo и в папке экспорта. Сохрани черновик и выбери другой диск для результата.'],
 ['JV-ACCESS','Файл недоступен',/0x80070005|permissionerror|access is denied|permission denied|winerror (5|32)\b|отказано в доступе|нет доступа|занят другим/i,'Закрой файл в проигрывателе и редакторе. Проверь, что файл полностью скачан и папка доступна для записи. Попробуй экспорт в новую локальную папку. Сохрани исходник.'],
 ['JV-FILE','Проверь исходный файл',/filenotfound|no such file|файл изменился|файл не найден|файл удалён|исходник.*недоступ/i,'Проверь, что диск подключён и путь не изменился. Верни оригинал в прежнюю папку или добавь заново и проверь границы фрагментов.'],
 ['JV-POST','Проверь статус публикации',/неизвестен|не удалось подтвердить|ответ сервиса не подтверждён|повтор заблокирован|неопределён|дубликат|уже отправ|повторн.*публикац/i,'Проверь очередь и опубликованные записи в сервисе, затем выполни синхронизацию. Пока статус не ясен, не отправляй ролик повторно.'],
 ['JV-BUSY','Задача уже выполняется',/текущую задачу|текущей задачи|останови watch|занят обработкой/i,'Посмотри текущую операцию внизу окна. Дождись завершения или останови её и дождись подтверждения. Для изменения аккаунтов сначала останови WATCH.'],
 ['JV-NET','Проверь соединение',/timeout|timed out|соединени|время ожидания|сеть|сети|network|connection/i,'Проверь доступность сервиса и подключение к интернету. Если ошибка возникла при отправке, сначала проверь очередь сервиса и историю, чтобы не создать дубль.'],
 ['JV-ACCOUNT','Подключение аккаунта',/buffer|zernio|post for me|канал tiktok|ключи|сервис публикац/i,'Проверь выбранный сервис и ключ в «Подключениях». В «Аккаунтах» загрузи каналы этого сервиса, выбери нужный и сохрани профиль.'],
 ['JV-VIDEO','Воспроизведение и экспорт',/кодек|ffmpeg|h\.264|nvenc|предпросмотр/i,'Проверь оригинал в проигрывателе. При проблеме с быстрой нарезкой попробуй точную нарезку в MP4 H.264 в другую папку. При сбое аппаратного экспорта выбери процессор.'],
 ['JV-SUB','Распознавание и субтитры',/whisper|cuda|субтитр|распознаван/i,'Проверь наличие модели и звуковой дорожки. При ошибке CUDA выбери процессор. Перед повторным распознаванием сохрани ручные правки в SRT.'],
 ['JV-HELP','Разбор ошибки',/ошибк|диагностик/i,'Сохрани текст ошибки и время события. Проверь журнал действий. В разделе «Главная → Ещё → Хранилище и диагностика» можно сохранить локальный отчёт. Если речь о публикации, перед повтором сверь очередь сервиса.']
]
function issueFor(msg){
 return issueGuides.find(g=>g[0]===msg.trim().toUpperCase())||issueGuides.find(g=>g[2].test(msg))||issueGuides.at(-1)
}
function guideResults(q){
 const key=q.trim().toLowerCase()
 const matched=issueGuides.filter(([code,title,re])=>!key||key==='ошибки'||(code+' '+title).toLowerCase().includes(key)||re.test(key))
 const first=issueFor(q)
 if(key&&matched.includes(first))matched.unshift(...matched.splice(matched.indexOf(first),1))
 return matched.map(([code,title,,body],i)=>'<details class="card pad" '+(key&&!i?'open':'')+'><summary>'+esc(code+' · '+title)+'</summary><p>'+esc(body)+'</p></details>').join('')
}
function showIssue(msg){
 const [code,title,,steps]=issueFor(msg)
 const help=document.createElement('dialog')
 help.className='issueHelp'
 help.innerHTML='<div class="bar"><h2>Справка · '+code+'</h2><button>Закрыть</button></div><div class="stack"><h3>'+esc(title)+'</h3><p>'+esc(steps)+'</p><small>Сообщение программы</small><div class="card pad">'+esc(msg)+'</div></div>'
 help.querySelector('button').onclick=()=>help.close()
 help.onclose=()=>help.remove()
 document.body.append(help);help.showModal()
}
document.addEventListener('click',e=>{
 const link=e.target.closest('[data-issue]')
 if(link)showIssue(link.dataset.issue)
})
function error(e){
 const msg=e?.message||String(e)
 let box=drawer.open?$('#problem'):$('#lastError')
 if(!box){
  box=document.createElement('div');box.id='lastError';box.setAttribute('role','alert');document.body.append(box)
 }
 box.innerHTML='<span>'+esc(msg)+'</span><button data-issue="'+esc(msg)+'">'+issueFor(msg)[0]+' · Как исправить</button> <button aria-label="Скрыть сообщение">Скрыть</button>'
 box.lastElementChild.onclick=()=>box.id==='lastError'?box.remove():box.replaceChildren()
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
 drawer.innerHTML=`<div class="bar"><h2 title="${esc(title)}">${esc(title)}</h2>${b('close','x','','flat')}</div><div class="stack">${html}<p id="problem" class="error"></p></div>`
 drawer.showModal();icons()
}
drawer.onclose=()=>{if(!drawer.open)drawer.replaceChildren()}
function nav(){
 side.hidden=page==='editor'||page==='montage'
 side.className=fold?'fold':''
 const a=current()
 side.innerHTML=`<button class="group" data-act="profiles" title="Выбрать аккаунт · ${esc(a.name)}"><div class="avatar">${esc(a.name[0])}</div><span class="clip"><b>${esc(a.name)}</b><small>${a.channel?'@'+esc(a.channel):'Выбрать канал'}</small></span>${ic('chevrons-up-down')}</button>`+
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
 if(page==='montage'){mxLeave();main.inert=false}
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
 const remote=a.remote
 const queueLabel=remote?'В JetVideo · '+a.scheduled+' · '+date(remote.at):'В JetVideo · '+a.scheduled+' · нет данных сервиса'
 return (a.folderError?'<p class="error">'+esc(a.folderError)+'</p>':'')+`<section class="card pad stack overview"><div class="bar"><div><div class="row"><h1>${esc(a.name)}</h1>${a.channel?'<small class="good">@'+esc(a.channel)+'</small>':b('profile','plug','Подключить канал','flat')}</div><p>Автопубликация · ${esc(S.cfg.timezone)}</p></div>
 ${isZ()?'<small>Zernio · Одобрение обязательно</small>':'<label class="row"><input type="checkbox" id="approval" '+(S.approval?'checked':'')+'>Одобрять перед отправкой</label>'}</div>
 <div class="actions">${b('pick','plus','Добавить видео')+b('fill','list-plus','Заполнить очередь','primary')+b('plan','calendar-clock','Проверить план','flat')+(watching?'':b('queueStatus','refresh-cw','Сверить очередь','flat'))}
 <div class="spacer"></div>${b(watching?'stop':'watch',watching?'square':'play',watching?'Остановить WATCH':'Включить WATCH','pine')+b('recoverWork','history','Восстановление','flat')+b('fxMore','ellipsis','Ещё')+b('folder','folder-open')}</div></section>
 ${metrics([['files',S.queue.length,'Файлов в ready'],['layers',(remote?remote.count:'—')+' / '+a.limit,esc(remote?.service||service())+'<small>'+esc(queueLabel)+'</small>'],['circle-check',sent.filter(h=>h.pid===a.id).length,'Опубликовано'],['clock',reviews().length,'На одобрении']])}
 <div class="grid"><section id="queue" class="card"><div class="bar pad"><h2>Очередь видео</h2><div class="actions">${isZ()?b('quickZ','list-checks','Быстрое одобрение · '+reviews().length,'primary'):''}${b('reviewOnly','filter',reviewOnly?'Все видео':'На одобрении',reviewOnly?'pine':'flat')}<button id="assignSeries" disabled data-act="assignSeries" class="flat">${ic('tag')}Новый выпуск</button><button id="remove" disabled data-act="remove" class="flat">${ic('list')}Действия</button></div></div>
 ${S.queue.length?`<div class="list">${S.queue.filter(f=>!reviewOnly||reviewing(f)).map(f=>{
 let r=reviewing(f)
 return `<div class="item" data-act="video" data-key="${f.id}"><input type="checkbox" data-select="${f.id}">${thumb(f)}<div class="clip" title="${esc(f.name)}">${fileLabel(f.name)}<small>${size(f.size)} · ${r?date(r.date):f.part?'Часть '+f.part:'Без номера'}</small></div><small class="${r?'warn':''}">${f.paused?'На паузе':r?'На одобрении':'В очереди'}</small>${ic('chevron-right')}</div>`
 }).join('')||empty('check','Нет видео на одобрении')}</div><div class="pad muted">Перетащи сюда MP4, MOV или WebM</div>`:`<div class="empty drop">${ic('cloud-upload')}<h3>Перетащи видео в очередь</h3><p>MP4, MOV или WebM · ${esc(a.name)}</p>${b('pick','folder-plus','Выбрать файлы')}</div>`}</section>
 <div class="stack"><section class="card pad"><h2>Ближайшая публикация</h2>${next?`<div class="nextPost"><h2 class="accent">${date(next.date)}</h2><p title="${esc(next.name)}">${esc(next.name).replaceAll("_","_<wbr>")}</p></div>`:empty('calendar-clock','Нет публикаций',S.cfg.daily_windows.map(w=>w.start+' – '+w.end).join('   ·   '))}${b('go','calendar-days','Расписание','flat','calendar')}</section>
 <section class="card"><div class="pad"><h2>Последние публикации</h2><p>Все аккаунты</p></div>${sent.slice(0,4).map(h=>`<div class="item">${ic('film')}<div class="clip" title="${esc(h.name)}">${esc(h.name)}<small>${esc(S.profiles.find(p=>p.id===h.pid)?.name)} · ${date(h.date)}</small></div></div>`).join('')||empty('send','Пока нет опубликованных видео')}</section></div></div>
 <section class="pipeline card pad row"><button class="flat" data-act="fxLink" data-key="JetVideo"><img src="logo.svg">JetVideo</button>${((pfm()||isZ())?[['layers',service()],['music-2','TikTok']]:[['cloud','Cloudflare R2'],['layers','Buffer'],['music-2','TikTok']]).map(([i,t])=>`<span class="line"></span><button class="flat" data-act="fxLink" data-key="${t}">${ic(i)}${t}</button>`).join('')}</section>`
}
function accounts(){
 return heading('У каждого аккаунта своя папка, подписи и расписание',b('fxArchived','archive','Архив')+b('new','plus','Новый аккаунт','primary'))+
 `<div class="two">${S.profiles.map(p=>`<section class="card pad stack"><div class="row"><h2 class="clip">${esc(p.name)}</h2>${p.id===S.selected?'<small class="good">Выбран</small>':b('select','user','Выбрать','',p.id)}</div><small>${esc(p.bufferName)}</small><p>${p.channel?'@'+esc(p.channel):'TikTok не подключён'}</p><div class="bar"><small>Ожидают · ${p.count}</small><small>В JetVideo · ${p.scheduled} · в сервисе · ${p.remote?.count??'—'} / ${p.limit}</small></div>${p.id===S.selected?b('profile','settings-2','Настроить профиль')+b('fxPaths','folder','Папки')+b('fxArchive','archive','В архив','flat',p.id):''}</section>`).join('')}</div>`
}
const pfm=()=>current().buffer==='pfm'
const isZ=()=>current().buffer==='zernio'
const service=()=>isZ()?'Zernio':pfm()?'Post for Me':'Buffer'
const zPanel='<div class="stack" id="zPanel">Проверяю настройки TikTok…</div>'
async function loadZOptions(options){
 const box=$('#zPanel')
 try{
  const info=options||await api('zernioOptions')
  if(!box.isConnected)return
  box.dataset.channel=info.channel
  const labels={allow_comment:'Комментарии',allow_duet:'Дуэты',allow_stitch:'Сшивание'}
  box.innerHTML='<h3>Zernio · @'+esc(current().channel)+'</h3>'+
   choose('Кто увидит видео','zPrivacy',[['','Выбери видимость'],...info.levels])+
   '<div class="stack zInteractions">'+info.toggles.map(k=>check(k,labels[k])).join('')+'</div>'+
   choose('Реклама','zBrand',[['none','Нет'],['brand_organic','Собственный бренд'],['brand_content','Партнёрская реклама']])+
   check('zPreview','Я просмотрел ролик и согласен на публикацию в TikTok')
 }catch(e){box.textContent=e.message}
}
function zChoice(){
 const box=$('#zPanel')
 if(!box?.dataset.channel||!$('#zPreview'))throw Error('Дождись проверки канала Zernio')
 if(!val('zPrivacy')||!on('zPreview'))throw Error('Выбери видимость и подтверди просмотр ролика')
 return {channel:box.dataset.channel,privacy:val('zPrivacy'),brand:val('zBrand'),preview:true,consent:true,
  allow_comment:!!$('#allow_comment')?.checked,allow_duet:!!$('#allow_duet')?.checked,allow_stitch:!!$('#allow_stitch')?.checked}
}

async function quickZ(firstId){
 const pid=S.selected
 const fresh=await api('state')
 if(pid!==S.selected||pid!==fresh.selected)return
 S=fresh
 if(!isZ())return
 const items=reviews().sort((a,b)=>Date.parse(a.date)-Date.parse(b.date)).map(review=>({
  review,file:S.queue.find(f=>f.name===review.name),caption:review.caption,
  due:zoneTime(review.date),settings:{},status:'open',problem:''
 }))
 if(!items.length){render(page);return toast('Нет роликов на одобрении')}
 modal('Быстрое одобрение · '+current().name,`<section id="quickZ">
  <div class="qSidebar"><div class="bar"><strong>Видео</strong><small id="qCount" aria-live="polite"></small></div>
   <div id="qList"></div></div>
  <div id="qPreview"></div>
  <div class="qSide"><div id="qFields" class="stack"></div>
   <div id="qNotice" role="status"></div>
   <button class="primary" id="qSend" disabled>Одобрить и перейти дальше</button>
  </div></section>`)
 const panel=$('#quickZ')
 const list=$('#qList')
 const submit=$('#qSend')
 const labels={open:'На проверке',queued:'Ожидает отправки',sending:'Отправляется…',done:'Передано Zernio',failed:'Ошибка отправки'}
 let active=null
 let options
 const pending=[]
 const buttons=items.map(item=>{
  const button=document.createElement('button')
  button.title=item.review.name
  button.onclick=()=>selectItem(item)
  list.append(button)
  return button
 })
 function draw(){
  $('#qCount').textContent=items.filter(i=>i.status==='done').length+' из '+items.length+' отправлено'
  items.forEach((item,i)=>{
   const button=buttons[i]
   button.className=item.status
   button.setAttribute('aria-current',String(active===item))
   button.innerHTML=`<strong>${fileLabel(item.review.name)}</strong><small>${esc(item.due.replace('T',' '))}</small><span>${item.file?labels[item.status]:'Файл отсутствует'}</span>`
  })
 }
 function remember(){
  if(!active||!$('#qDue'))return
  active.due=val('qDue')
  active.caption=$('#qCaption').value
  for(const el of all('#zPanel select,#zPanel input')){
   active.settings[el.id]=el.type==='checkbox'?el.checked:el.value
  }
 }
 function selectItem(item){
  remember()
  active=item
  draw()
  buttons[items.indexOf(item)].scrollIntoView({block:'nearest'})
  $('#qPreview').innerHTML=item.file&&item.status==='open'
   ?`<video controls playsinline preload="metadata" src="video/${esc(item.file.id)}"></video>`
   :`<p>${item.file?labels[item.status]:'Проверь файл в ready'}</p>`
  const fields=$('#qFields')
  fields.innerHTML=''
  $('#qNotice').textContent=item.problem
  submit.disabled=true
  if(!item.file||item.status!=='open'||!options)return
  submit.textContent=items.some(i=>i!==item&&i.file&&i.status==='open')?'Одобрить и перейти дальше':'Одобрить и отправить'
  fields.innerHTML=field('Публикация · '+S.cfg.timezone,'qDue',item.due,'datetime-local')+
   `<label>Подпись и хештеги<textarea id="qCaption" rows="3">${esc(item.caption)}</textarea></label>`+zPanel
  loadZOptions(options)
  for(const el of all('#zPanel select,#zPanel input')){
   if(!(el.id in item.settings))continue
   if(el.type==='checkbox')el.checked=item.settings[el.id]
   else el.value=item.settings[el.id]
  }
  fields.scrollTop=0
  submit.disabled=false
 }
 async function drain(){
  busyOp=true
  try{
   while(pending.length){
    const item=pending.shift()
    item.status='sending'
    draw()
    try{
     await api('approve',item.payload)
     item.status='done'
    }catch(e){
     item.status='failed'
     item.problem=e.message+' Проверь историю и статус в Zernio перед повторной отправкой.'
     for(const waiting of pending.splice(0)){
      waiting.status='open'
      waiting.settings.zPreview=false
      waiting.problem='Отправка приостановлена. Подтверди ролик заново.'
     }
     selectItem(item)
     break
    }
    if(active===item)selectItem(item)
    else draw()
   }
  }finally{
   busyOp=false
   draw()
  }
 }
 submit.onclick=()=>{
  if(active.status!=='open'||submit.disabled)return
  remember()
  try{
   const consent=zChoice()
   if(!active.due||!$('#qDue').checkValidity())throw Error('Укажи дату и время')
   if(!active.caption.trim())throw Error('Заполни подпись')
   if(consent.brand==='brand_content'&&consent.privacy==='SELF_ONLY')throw Error('Проверь видимость партнёрской рекламы')
   if(items.some(i=>i!==active&&i.due===active.due&&['queued','sending','done'].includes(i.status)))throw Error('На это время уже одобрен другой ролик')
   active.payload={pid,id:active.review.id,caption:active.caption.trim(),date:active.due,consent}
  }catch(e){$('#qNotice').textContent=e.message;return}
  active.status='queued'
  pending.push(active)
  const index=items.indexOf(active)
  const next=items.slice(index+1).concat(items.slice(0,index)).find(i=>i.file&&i.status==='open')
  selectItem(next||active)
  if(!busyOp)drain().catch(error)
 }
 drawer.addEventListener('close',()=>refresh().catch(error),{once:true})
 selectItem(items.find(i=>i.review.id===firstId)||items[0])
 $('#qNotice').textContent='Загружаю настройки TikTok…'
 try{
  options=await api('zernioOptions',{pid})
  if(panel.isConnected)selectItem(active)
 }catch(e){if(panel.isConnected)$('#qNotice').textContent=e.message}
}

function profile(add){
 const c=S.cfg
 modal(add?'Новый аккаунт':'Параметры аккаунта',field('Название','name',add?'':current().name)+choose('Сервис публикации','profileBuffer',[...Object.entries(S.buffers).map(([k,v])=>[k,'Buffer · '+v]),['pfm','Post for Me'+(S.pfmKey?'':' · нужен ключ')],['zernio','Zernio'+(S.zernioKey?'':' · нужен ключ')]],current().buffer)+field('Канал TikTok','channel',add?'':c.target_tiktok_channel)+field('Организация Buffer','org',add?'':c.buffer_organization_name)+
 '<div id="brandBox">'+check('brandOrganic','Власний бренд · продвижение своего продукта',!add&&c.buffer_brand_organic===true)+'<small>Для всех новых автоматических публикаций Buffer на этом аккаунте, включая WATCH.</small></div>'+
 choose('Видимость TikTok','pfmPrivacy',[['','Выбери видимость'],['private','Только я'],['friends','Друзья'],['followers','Подписчики'],['public','Все']],add?'':c.pfm_privacy)+b('fxBind','layers','Загрузить каналы TikTok')+'<div id="targetList"></div><p>Сохрани ключ в «Подключениях» и загрузи каналы. При смене сервиса заверши очередь и одобрения. Для Zernio видимость выбирается при одобрении каждого ролика.</p>'+b(add?'create':'update','check','Сохранить','primary'))
 function providerFields(){
  const isPfm=val('profileBuffer')==='pfm'
  const remote=isPfm||val('profileBuffer')==='zernio'
  $('#brandBox').hidden=remote
  $('#channel').readOnly=remote
  $('#org').parentElement.style.display=remote?'none':''
  $('#pfmPrivacy').parentElement.style.display=isPfm?'':'none'
 }
 providerFields()
 $('#channel').dataset.cid=add?'':c.target_tiktok_channel_id||''
 $('#profileBuffer').onchange=()=>{
  providerFields()
  $('#brandOrganic').checked=false
  $('#channel').dataset.cid=''
  $('#channel').value=''
  $('#org').value=''
  $('#targetList').replaceChildren()
 }
}
function archivePage(){
 return heading(current().name,'<input id="find" placeholder="Поиск по названию">')+`<section class="card">${hist().map((h,i)=>`<div class="item" data-search="${esc(h.name.toLowerCase())}">${ic('film')}<div class="clip" title="${esc(h.name)}">${esc(h.name)}<small>${esc(h.caption)}</small></div><small>${date(h.date)}</small><span class="${h.state==='sent'?'good':h.state==='error'?'error':'accent'}">${esc(statuses[h.state]||h.state)}</span>${b('details','chevron-right','','flat',i)}</div>`).join('')||empty('history','История пока пуста','Здесь появятся отправленные и запланированные видео')}</section>`
}
function stats(){
 let rows=S.report||[],sum=k=>rows.some(r=>r.metrics[k]!=null)?rows.reduce((n,r)=>n+(r.metrics[k]||0),0).toLocaleString('ru'):'—'
 let data=rows.filter(r=>r.metrics.views!=null).sort((a,b)=>a.date.localeCompare(b.date)).slice(-30)
 let max=Math.max(1,...data.map(r=>r.metrics.views))
 if(pfm()||isZ())return heading(current().name+' · '+service())+empty('chart-column','Метрики '+service()+' пока недоступны','Статусы роликов доступны в истории публикаций.')
 return heading(current().name+' · '+service(),b('stats','refresh-cw','Получить статистику','primary'))+metrics([['eye',sum('views'),'Просмотры'],['heart',sum('reactions'),'Реакции'],['message-circle',sum('comments'),'Комментарии'],['share',sum('shares'),'Отправки']])+
 `<div class="card pad stack"><h2>Просмотры последних публикаций</h2>${data.length?`<div class="chart">${data.map(r=>`<div style="height:${Math.max(1,r.metrics.views/max*100)}%" title="${esc(date(r.date)+' · '+r.metrics.views+' · '+r.text)}"></div>`).join('')}</div>`:empty('chart-column','Нет данных о просмотрах','Настрой подключение и запроси статистику')}</div>`+reportList(rows)
}
function connections(){
 const keys=Object.keys(S.keys)
 const inputs=ks=>ks.map(k=>field(k.replaceAll('_',' ') + (S.keys[k]?' · сохранено':''),k,'','password')).join('')
 return heading('Для Buffer настрой R2. Для Zernio и Post for Me нужны только ключи выбранных сервисов. Сервис выбирается в параметрах аккаунта.',b('keys','save','Сохранить Buffer и R2','primary'))+
 `<div class="two"><div class="card pad stack"><h2 class="row">${ic('cloud')}Cloudflare R2</h2>${inputs(keys.slice(1))}
 ${b('r2Usage','hard-drive','Проверить объём бакета')}
 ${b('r2Preview','trash-2','Очистить опубликованные видео')}
 <small>Автоочистка при запуске и каждые 30 минут, пока работает JetVideo. Удаляются облачные копии с подтверждением Buffer.</small>
 <div id="r2Meter" aria-live="polite"></div>
 <small>JetVideo проверяет бакет перед каждой загрузкой. Порог 10 ГБ. Другие бакеты и месячный расход не учитываются.</small></div><div class="stack"><div class="card pad stack"><div class="bar"><h2>Zernio</h2>${b('fxLink','external-link','Сайт','flat','Zernio')}</div><small>Без R2 · ${S.zernioKey?'Ключ сохранён':'Нет ключа'} · С одобрением роликов</small>
 ${field('API-ключ Zernio','zernioToken','','password')+b('zernioKey','check','Проверить и сохранить ключ','primary')}</div><div class="card pad stack"><div class="bar"><h2>Post for Me</h2>${b('fxLink','external-link','Сайт','flat','Post for Me')}</div><small>Прямая загрузка без R2 · ${S.pfmKey?'Ключ сохранён':'Нет ключа'}</small>
 ${field('API-ключ проекта','pfmToken','','password')+b('pfmKey','check','Проверить и сохранить ключ','primary')}</div><div class="card pad stack"><h2 class="row">${ic('layers')}Buffer</h2>${inputs(keys.slice(0,1))}
 <small>Основное подключение · ${esc(S.buffers.main)}</small>
 ${Object.entries(S.buffers).map(([id,name])=>b('bufferEdit','settings-2',name+' · '+S.profiles.filter(p=>p.buffer===id).length+' акк.','',id)).join('')}
 ${b('bufferEdit','plus','Добавить Buffer')}
 ${b('check','activity','Проверить выбранный аккаунт')}</div><div class="card pad stack"><h2>TikTok</h2><p>Выбери сервис и подключённый к нему канал в профиле JetVideo.</p>${b('profile','user','Параметры канала')+'</div><div class="card pad stack"><h2>ACRCloud</h2>'+b('fxMusicKeys','music','Настроить проверку музыки')}</div></div></div>`
}
function sync(){
 return heading(current().name)+`<section class="card pad stack"><h2>Сверка с ${service()}</h2><p>Обновляет статусы ранее отправленных роликов. Очистка R2 применяется только к Buffer.</p><div>${b('sync','refresh-cw','Синхронизировать','primary')+b('fxCompare','list-checks','Сравнить записи')}</div></section><section class="card pad stack"><h2>Локальные папки</h2><p>Файлы Next хранятся отдельно от JetVideo 1.2.0.</p><div class="row">${b('folder','folder','Очередь')+b('out','folder','Экспорт')+b('fxFolders','folder-cog','Управление')}</div></section>`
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
 for(const el of all('.day button')){
  el.title=el.textContent
  const label=el.textContent.slice(6)
  el.innerHTML='<b>'+esc(el.textContent.slice(0,5))+'</b><span>'+esc(label)+'</span>'
 }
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
 modal('Автоматизация',field('Часовой пояс','tz',c.timezone)+field('Лимит очереди','limit',c.max_queue_posts,'number')+field('Интервал WATCH, минут','delay',c.watch_interval_minutes,'number')+'<h3>Ежедневные окна</h3><div id="times" class="stack">'+c.daily_windows.map(windowLine).join('')+'</div>'+b('addWindow','plus','Добавить окно')+b('saveWindows','check','Сохранить','primary'))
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
 (r?field('Дата и время · '+S.cfg.timezone,'due',(day||zoneTime(r.date).slice(0,10))+zoneTime(r.date).slice(10),'datetime-local')+`<label>Подпись и хештеги<textarea rows="5" id="caption">${esc(r.caption)}</textarea></label>`+(isZ()?zPanel:'')+b('review','save','Сохранить правки','',r.id)+b('approve','send','Одобрить и отправить','primary',r.id):'<p>Заполни очередь с одобрением, чтобы проверить подпись и время отправки.</p>')+b('remove','list','Действия с видео','flat',f.id))
 if(r&&isZ())loadZOptions()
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
 main.innerHTML=`<section class="stack" id="mediaList"><div class="bar"><h2>Медиатека</h2>${S.canRestoreClip?b('restoreClip','undo-2','Вернуть'):''}<small>Файлов · ${S.library.length}</small></div>
 <div class="actions">${b('pick','plus','Видео','primary')+b('pickFolder','folder','Папка')}</div>
 ${b('flowOpen','wand-sparkles','Автомонтаж','pine')}
 ${b('fxMoments','scan-search','Найти моменты')}
 ${b('fxFilm','film','Фильм · сцены и титры')}
 ${S.library.map(m=>`<div class="item ${m===f?'active':''}" data-act="clip" data-key="${m.id}">${thumb(m)}<div class="clip" title="${esc(m.name)}">${fileLabel(m.name)}<small>${size(m.size)}</small></div>${b('forget','x','','flat',m.id)}</div>`).join('')||empty('film','Перетащи видео сюда','Или выбери папку с сериями')}
 </section><section class="stage"><div class="row"><span class="clip">${esc(f?.name||'Предпросмотр')}</span><select id="speed">${[0.5,1,1.5,2].map(v=>`<option ${v===1?'selected':''} value="${v}">${v}×</option>`).join('')}</select></div>
 <video id="player" controls preload="metadata" ${f?'src="video/'+f.id+'"':''}></video>
 <div class="bar"><span class="mono" id="clock">00:00:00</span><div class="actions">${b('back','rotate-ccw','5')+b('play','play')+b('forward','rotate-cw','5')}</div><small id="resolution"></small></div></section>
 <section class="stack toolsPanel"><div class="actions">${b('mxUse','clapperboard','В монтаж')+b('fxSub','captions','Субтитры')+b('fxSeason','film','Заставки')+b('fxBanner','layers','Баннеры'+(banners.inserts.length?' · '+banners.inserts.length:''))}</div>
 <h2 class="row">${ic('scissors')}Нарезка</h2>
 <div class="two">${field('Длина части','length',cut.length)+field('С номера','start',cut.start,'number')}</div>${field('Шаблон имени','filename',cut.template)}
 <label class="row"><input type="checkbox" id="fast" ${banners.inserts.length?"disabled":cut.fast?'checked':''}>По ключевым кадрам</label>
 <small>${banners.inserts.length?'Баннеры применятся к каждой части с перекодированием.':'Последний короткий фрагмент сохраняется. В быстром режиме границы приблизительные.'}</small>
 ${b('split','scissors','Нарезать выбранное','primary')+(S.library.length>1?b('splitAll','layers','Выбрать несколько'):'' )+(S.resume?b('resume','rotate-cw','Продолжить нарезку','pine'):'')}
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
 v.onerror=()=>{
  if($('#player')!==v||!f)return
  $('#resolution').textContent='Предпросмотр недоступен'
  api('info',{id:f.id}).then(m=>{if($('#player')===v&&m)timeline(m.duration)}).catch(e=>{if($('#player')===v)error(e)})
 }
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
 case 'recoverWork':return recoveryPanel()
 case 'recoverEdit':drawer.close();return render('montage')
 case 'recoverFlow':return flowAction('flowResume',k)
 case 'recoverSub':{
  clipId=await api('restoreSource',{id:k})
  drawer.close();await refresh('editor');return action('fxSub','')
 }
 case 'recoverSplit':{
  const {split}=await api('workRecovery')
  if(!split||split.token!==k)throw Error('Задача нарезки изменилась. Повтори проверку.')
  if(!confirm('Продолжить нарезку в прежнюю папку?\n'+split.folder))return
  const n=await job('split',{resume:true,token:k,flowKey:split.key,length:'00:02:00',start:1,template:'{part}',fast:false})
  drawer.close();await refresh('editor');toast('Нарезка завершена · '+n)
  return
 }
 case 'go':return render(k)
 case 'close':{
  if($('#quickZ')&&busyOp)return toast('Дождись отправки одобренных роликов')
  if(busyOp||flowBusy)return
  if($('.flow')&&flowTimer)await flowSave()
  if($('#cueList')){
   busyOp=true
   try{await persist(true)}finally{busyOp=false}
  }
  drawer.close();return
 }
 case 'fold':fold=!fold;nav();icons();return
 case 'profiles':return modal('Аккаунты',S.profiles.map(p=>b('select','user',p.name+' · '+p.bufferName,p.id===S.selected?'pine':'',p.id)).join('')+b('new','plus','Добавить аккаунт','primary'))
 case 'select':reviewOnly=false;return save('select',{pid:k},'Аккаунт выбран')
 case 'new':case 'profile':return profile(a==='new')
 case 'create':case 'update':return save(a==='create'?'new':'profile',{name:val('name'),channel:val('channel'),org:val('org'),buffer:val('profileBuffer'),cid:$('#channel').dataset.cid,privacy:val('pfmPrivacy'),brandOrganic:on('brandOrganic')})
 case 'zernioKey':case 'pfmKey':{
  const n=await api(a,{token:val(a==='pfmKey'?'pfmToken':'zernioToken')})
  await refresh()
  toast(n?'Ключ сохранён · Каналов TikTok: '+n:'Ключ сохранён. Подключи TikTok на сайте сервиса')
  return
 }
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
 case 'quickZ':return quickZ()
 case 'reviewOnly':reviewOnly=!reviewOnly;selected.clear();return render('home')
 case 'video':return video(S.queue.find(f=>f.id===k))
 case 'reviewAt':{
  let r=reviews().find(r=>r.id===k),f=S.queue.find(f=>f.name===r.name)
  if(f)return isZ()?quickZ(k):video(f)
  return toast('Видео отсутствует в очереди')
 }
 case 'details':{
  const h=hist()[k]
  return modal(h.name,`<h3>${esc(statuses[h.state]||h.state)} · ${date(h.date)}</h3><p style="white-space:pre-wrap">${esc(h.caption)}</p><small>ID поста · ${esc(h.post||'—')}</small>`)
 }
 case 'review':case 'approve':
  const consent=a==='approve'&&isZ()?zChoice():null
  if(a==='approve'&&!confirm('Отправить эту публикацию через выбранный сервис?'))return
  return save(a,{id:k,consent,caption:val('caption'),date:val('due')},a==='review'?'Правки сохранены':'Передано сервису')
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
  const ids=k?[k]:[...selected]
  if(!ids.length)return
  const pid=S.selected
  const files=S.queue.filter(f=>ids.includes(f.id))
  if(files.length!==ids.length)throw Error('Обнови очередь и выбери видео заново')
  const canReturn=files.some(f=>f.paused||reviewing(f))
  modal('Действия с видео · '+ids.length,`
    <p>На паузе файл остаётся в ready. WATCH пропустит его до возврата в очередь.</p>
    <button id="holdReady">Пропустить · поставить на паузу</button>
    ${canReturn?'<p>Возврат снимает паузу и одобрение. При следующем запуске WATCH заново назначит время. Правки подписи будут сброшены.</p><button id="backReady">Вернуть в очередь</button>':''}
    <p>Архив снимает видео с одобрения и перемещает файл в папку ready/removed.</p>
    <button id="archiveReady" class="error">Переместить в архив</button>`)
  async function applyMode(mode,message){
   if(mode==='archive'&&!confirm('Переместить в ready/removed файлов · '+ids.length+'?'))return
   if(mode!=='archive'&&files.some(reviewing)&&!confirm('Снять с одобрения и сбросить правки подписей и времени?'))return
   await save('remove',{ids,pid,mode},message)
  }
  $('#holdReady').onclick=()=>applyMode('pause','Видео на паузе').catch(error)
  if(canReturn)$('#backReady').onclick=()=>applyMode('ready','Видео возвращены в очередь').catch(error)
  $('#archiveReady').onclick=()=>applyMode('archive','Видео перенесены в ready/removed').catch(error)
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
 case 'queueStatus':case 'watch':case 'fill':case 'sync':case 'check':case 'stats':case 'plan':{
  if(['watch','fill'].includes(a)&&!confirm(current().name+' · '+((S.approval||isZ())?'Подготовить видео для одобрения?':'Видео будут отправлены без одобрения. Продолжить?')))return
  if(a==='sync'&&!confirm(isZ()||pfm()?'Сверить статусы публикаций?':'Сверить статусы и применить правила очистки R2?'))return
  if(a==='watch'||a==='plan'||a==='check')render('logs')
  await api(a);await refresh();toast('Задача завершена');return
 }
 case 'cancel':case 'stop':return stopTask(a)
 case 'clip':rememberCut();savedTime=0;clipId=k;editor();icons();return
 case 'forget':if(await api('forget',{id:k})){await refresh();toast('Убрано из медиатеки. Файл остался на диске. Вернуть — Ctrl+Z')}return
 case 'restoreClip':clipId=await api('restoreClip');return refresh()
 case 'play':case 'back':case 'forward':case 'seek':{
  const v=$('#player')
  if(!v.duration)return toast('Выбери видео для просмотра')
  if(a==='play')return v.paused?v.play():v.pause()
  v.currentTime=a==='seek'?Number(k):v.currentTime+(a==='back'?-5:5);return
 }
 case 'splitAll':{
  const exports=new Set(S.exports.map(f=>f.id))
  return modal('Выбери видео для нарезки',S.library.map(f=>`<label class="row"><input type="checkbox" data-split="${f.id}" ${exports.has(f.id)?'':'checked'}>${thumb(f)}${esc(f.name)}${exports.has(f.id)?' · экспорт':''}</label>`).join('')+b('splitSelection','scissors','Нарезать отмеченные','primary'))
 }
 case 'resume':return recoveryPanel()
 case 'split':case 'splitSelection':{
  const ids=a==='splitSelection'?all('[data-split]:checked').map(n=>n.dataset.split):[clipId]
  if(!ids.length)throw Error('Выбери хотя бы одно видео')
  if(!clipId)return toast('Сначала добавь видео')
  if(S.resume&&!confirm('Заменить сохранённый прогресс предыдущей нарезки?'))return
  rememberCut()
  if(a==='splitSelection')drawer.close()
  const n=await api('split',{...cut,...banners,ids,resume:false})
  await refresh();toast('Готово частей · '+n);return
 }
 case 'outputs':{
  const parts=new Set(S.latestParts),latest=S.exports.filter(f=>parts.has(f.id)),others=S.exports.filter(f=>!parts.has(f.id))
  const rows=files=>files.map(f=>`<label class="row"><input type="checkbox" data-out="${f.id}" ${parts.has(f.id)?'data-latest':''}>${thumb(f)}${esc(f.name)} · ${size(f.size)}</label>`).join('')
  return modal('Передать в очередь · '+current().name,
    (latest.length?`<label class="row"><input type="checkbox" id="allOutputs">Последняя нарезка · выбрать все (${latest.length})</label>`+rows(latest):'<small>В этой папке нет частей последней нарезки. Выбери файлы вручную.</small>')+
    (others.length?`<details><summary>Другие файлы · ${others.length}</summary><p>Здесь могут быть пробы, полные видео и старые части.</p>${rows(others)}</details>`:'')+b('transfer','send','Добавить выбранные','primary'))
 }
 case 'transfer':{
  const ids=all('[data-out]:checked').map(n=>n.dataset.out)
  if(!ids.length)return
  const other=S.exports.filter(f=>ids.includes(f.id)&&!S.latestParts.includes(f.id))
  if(other.length&&!confirm('Добавить в очередь файлы вне последней нарезки? Проверь, нет ли среди них проб и полных видео.\n'+other.map(f=>f.name).join('\n')))return
  const n=await api('transfer',{ids,confirmedOther:other.length>0})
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
  if(!t.checked&&!confirm('Разрешить автоматическую отправку через Buffer и Post for Me без одобрения?')){t.checked=true;return}
  try{await api('approval',{value:t.checked});S.approval=t.checked}
  catch(e){t.checked=S.approval;error(e)}
 }
 if(t.dataset.select){t.checked?selected.add(t.dataset.select):selected.delete(t.dataset.select);$('#remove').disabled=!selected.size;$('#assignSeries').disabled=!selected.size}
 if(t.id==='allOutputs')all('[data-latest]').forEach(n=>n.checked=t.checked)
}
document.onkeydown=e=>{
 if($('dialog[open]')||e.target.matches('textarea,input:not([type=checkbox]),select'))return
 if(page==='montage')return mxKey(e)
 if(page==='editor'&&S.canRestoreClip&&e.ctrlKey&&e.code==='KeyZ'&&!e.repeat){e.preventDefault();return action('restoreClip').catch(error)}
 if(e.repeat&&e.code==='Delete')return
 if(e.code==='Delete'&&page==='home')action('remove').catch(error)
 if(e.code==='Delete'&&page==='editor'&&clipId)action('forget',clipId).catch(error)
 if(e.code==='Space'&&page==='editor'&&!e.target.matches('video,button')){e.preventDefault();action('play').catch(error)}
}
document.ondragover=e=>{e.preventDefault();document.body.classList.add('drag')}
document.ondragleave=e=>{if(!e.relatedTarget)document.body.classList.remove('drag')}
document.ondrop=e=>{e.preventDefault();document.body.classList.remove('drag')}
async function stopTask(cmd){
 if(cmd==='cancel'&&!confirm('Остановить обработку? Незавершённый этап может потребоваться запустить заново.'))return
 await api(cmd)
 if(drawer.open&&$('.task span')){$('.task').dataset.stopping='1';$('.task span').textContent='Остановка…'}
 else toast('Запрошена остановка')
}
$('#cancel').onclick=()=>stopTask(poll.cut?'cancel':'stop').catch(error)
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
async function recoveryPanel(startup=false){
 const r=await api('workRecovery')
 if(startup&&(page!=='home'||drawer.open||(!r.task&&!r.split&&!r.splitError)))return
 const labels={analyze:'Поиск заставок',flowReview:'Проверка склеек',renderMontage:'Монтаж',speech:'Распознавание',burn:'Наложение субтитров',split:'Нарезка'}
 let html=''
 if(r.task&&r.task!=='split'){
  const link=r.key?b('recoverFlow','history','Открыть автомонтаж','primary',r.key):r.task==='renderMontage'?b('recoverEdit','history','Открыть видеоредактор','primary'):b('recoverSub','captions','Открыть субтитры','primary',r.id)
  const note=r.task==='renderMontage'?'Запусти экспорт с теми же настройками. Готовые блоки пройдут проверку, повреждённые будут созданы заново.':'Проверь сохранённые настройки и запусти незаконченный этап повторно.'
  html+='<h3>'+esc(labels[r.task])+' · работа прервалась</h3><p>'+note+'</p>'+link
 }
 if(r.task==='split'&&!r.split&&!r.splitError)html+='<p>Нарезка прервалась без сохранённого прогресса. Проверь папку с готовыми частями перед повторным запуском.</p>'
 if(r.split)html+='<h3>Незавершённая нарезка</h3><p>Сохранено частей · '+r.split.parts+'</p><small style="overflow-wrap:anywhere">'+esc(r.split.folder)+'</small>'+b('recoverSplit','scissors','Продолжить нарезку','pine',r.split.token)
 if(r.splitError)html+='<p>Не удалось прочитать прогресс нарезки. Проверь готовые файлы перед повторным запуском.</p>'
 if(!html)html='<p>Нет прерванных задач. Открыть последний проект можно в видеоредакторе или в списке автомонтажа.</p>'
 modal('Восстановление',html+b('close','','Закрыть','flat'))
}
async function startNext(){
 if(started)return
 started=true
 try{await refresh('home');tick();pcStart();recoveryPanel(true).catch(error)}catch(e){main.textContent=e.message;error(e)}
}

