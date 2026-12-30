'use strict'
let banners={mode:'overlay',audio:false,bannerVolume:100,originalVolume:20,duckVolume:20,inserts:[]}
const check=(id,text,on=false,off=false)=>`<label class="row"><input type="checkbox" id="${id}" ${on?'checked':''} ${off?'disabled':''}>${esc(text)}</label>`
const choose=(label,key,items,active)=>`<label>${esc(label)}<select id="${key}">${items.map(v=>{
 const [id,title]=Array.isArray(v)?v:[v,v]
 return `<option value="${esc(id)}" ${id===active?'selected':''}>${esc(title)}</option>`
}).join('')}</select></label>`
const on=id=>$('#'+id).checked
const num=id=>{if(!val(id)||!Number.isFinite(+val(id)))throw Error('Проверь числовые поля');return +val(id)}
const clipNow=()=>S.library.find(x=>x.id===clipId)
const requireClip=()=>{if(!clipNow())throw Error('Сначала выбери видео в медиатеке');$('#player').pause();rememberCut()}
const preview=id=>`<div class="monitor"><video controls preload="metadata" id="screen" src="video/${id}"></video><div id="overlay"></div></div>`
function bench(title,left,right){
 modal(title,`<div class="workbench"><div class="stack">${left}</div><div class="stack inspector">${right}</div></div>`)
 const v=$('#screen')
 v.onloadedmetadata=()=>{v.closest('.monitor').style.aspectRatio=v.videoWidth+'/'+v.videoHeight}
 v.onerror=()=>{if(v.isConnected)error(Error('Предпросмотр недоступен для этого кодека. Попробуй MP4 H.264.'))}
}
let busyOp=false
async function job(cmd,data){
 if(busyOp)throw Error('Сначала заверши текущую задачу')
 if(flow?.projectId&&($('#flowSub')||$('.flow'))&&['speech','burn','flowReview','renderMontage','analyze','split'].includes(cmd))data={...data,flowKey:flow.projectId}
 const panel=$('dialog>.stack')
 const info=document.createElement('div')
 const canStop=['speech','burn','analyze','trim','music','split','flowReview','renderMontage','moments'].includes(cmd)
 info.className='task row'
 info.innerHTML='<progress></progress><span></span>'+(canStop?b('fxCancel','square','Остановить'):'')
 panel.prepend(info);drawer.scrollTop=0;icons();busyOp=true
 const content=panel.querySelector('.flow,.workbench')
 if(content)content.inert=true
 const startedAt=Date.now()
 let changedAt=startedAt,last=''
 const label=({flowPreflight:'Проверка параметров',mxMedia:'Проверка исходников',speech:'Распознавание речи',burn:'Наложение субтитров',analyze:'Поиск фрагментов',trim:'Удаление фрагментов',flowReview:'Подготовка проверки',renderMontage:'Монтаж',moments:'Поиск моментов',split:'Нарезка',targets:'Поиск каналов',publish:'Отправка ролика',music:'Проверка музыки',spell:'Проверка текста'})[cmd]||'Обработка'
 info.querySelector('span').textContent=label
 const timer=setInterval(()=>{
  const percent=poll.cut&&poll.progress>0?Math.min(100,poll.progress):0
  const progress=info.querySelector('progress')
  if(percent){progress.max=100;progress.value=percent}
  else progress.removeAttribute('value')
  if(info.dataset.stopping)return
  const note=poll.cut&&poll.status&&poll.status!=='Выполняется…'?poll.status:''
  const state=note+' '+percent
  if(last!==state){last=state;changedAt=Date.now()}
  info.querySelector('span').textContent=label+' · '+stamp((Date.now()-startedAt)/1000)+(note?' · '+note:'')+(percent&&!note.includes('%')?' · '+percent+'%':'')+(Date.now()-changedAt>60000?' · Больше минуты без новых данных. Не запускай задачу повторно.':'')
 },200)
 try{
  if((cmd==='speech'||cmd==='burn')&&$('#cueList'))await persist(true)
  return await api(cmd,data)
 }
 finally{clearInterval(timer);info.remove();if(content)content.inert=false;busyOp=false}
}
drawer.addEventListener('cancel',e=>{
 if(busyOp||flowBusy||$('#cueList')||$('.flow'))e.preventDefault()
 if(!busyOp&&!flowBusy&&($('#cueList')||$('.flow')))action('close').catch(error)
})
async function finish(message,id){
 if(id)clipId=id
 drawer.close();await refresh();toast(message)
}
$('#help').onclick=()=>{
 modal('Справка JetVideo',`<input id="ask" type="search" placeholder="Тема, код или текст ошибки"><small>Поиск по инструкциям на этом компьютере</small><div class="stack" id="answers"></div>`)
 const input=$('#ask'),list=$('#answers')
 async function search(){
  const q=input.value
  const rows=await api('guide',{q})
  if(input.value!==q)return
  const tips=guideResults(q)
  list.innerHTML=(q.trim()?tips:"")+rows.map(([,title,link,body],i)=>`<details class="card pad" ${q&&!tips&&i===0?'open':''}><summary>${esc(title)}</summary><p>${esc(body)}</p>${b('fxGo','arrow-right','Открыть раздел','pine',link)}</details>`).join('')+(!q.trim()?tips:'')||empty('search','Тема не найдена','Попробуй «субтитры», «ключ R2» или «расписание».')
  icons()
 }
 input.oninput=()=>search().catch(error);input.focus();input.oninput()
}
async function featureAction(a,k){
 if(a==='fxCancel')return stopTask('cancel')
 if(busyOp)return toast('Дождись завершения задачи')
 if($('#problem'))$('#problem').textContent=''
 switch(a){
 case 'fxLink':return api('links',{name:k})
 case 'fxBind':{
  const buffer=val('profileBuffer')
  const accounts=await job('targets',{buffer})
  if(buffer!==val('profileBuffer'))return
  if(!accounts.length)throw Error('Нет подключённых каналов TikTok в выбранном сервисе')
  $('#targetList').innerHTML=choose('Выбери канал TikTok','selectTarget',[['','Выбери канал'],...accounts.map((r,n)=>[n,r.organization_name+' · '+(r.username||r.display_name)])])
  $('#selectTarget').onchange=()=>{
   const account=accounts[val('selectTarget')]
   $('#channel').dataset.cid=account?.channel_id||'';if(!account)$('#channel').value=''
   if(account){$('#org').value=account.organization_name;$('#channel').value=account.username||account.display_name}
  }
  return
 }
 case 'fxReview':{
  const row=S.reviews.find(r=>r.id===k)
  if(!row)throw Error('Черновик больше недоступен')
  if(S.selected!==row.pid)await api('select',{pid:row.pid})
  S=await api('state');nav();icons()
  return action('reviewAt',k)
 }
 case 'fxGo':drawer.close();return render(k)
 case 'fxSub':requireClip();return subtitlePanel()
 case 'fxSeason':requireClip();return seasonPanel()
 case 'fxMoments':requireClip();return openMoments()
 case 'fxFilm':requireClip();return filmPanel()
 case 'fxBanner':requireClip();return bannerPanel()
 case 'fxMore':return modal('Действия · '+current().name,
  b('fxSingle','send','Разовая публикация','primary')+b('fxMusic','music','Проверить музыку в очереди')+b('fxMusicKeys','settings','Настроить ACRCloud')+b('fxFolders','folder-cog','Управление файлами')+b('fxStorage','hard-drive','Хранилище и диагностика')+b('fxPrefs','settings-2','Фоновая работа')+
  (S.watch.length?'':b('fxWatch','radio','WATCH для всех аккаунтов')))
 case 'fxRemoveAccount':{
  const acc=S.archived.find(p=>p.id===k)
  if(confirm('Удалить из списка аккаунт «'+acc.name+'»? Привязка исчезнет. Файлы останутся на диске.')){
   const path=await api('removeProfile',{id:k})
   await finish('Файлы сохранены · '+path)
  }return
 }
 case 'fxPaths':{
  const paths=await api('profileFolders')
  modal('Папки · '+current().name,paths.map((s,i)=>'<label>'+['Очередь · ready','По расписанию · scheduled','Опубликованы · posted'][i]+'<div class="row"><input readonly id="dir'+i+'" value="'+esc(s)+'">'+b('fxPickPath','folder-open','','',i)+'</div></label>').join('')+'<p>Выбирай отдельные папки. Существующие видео останутся на прежнем месте. В scheduled храни только файлы программы.</p>'+b('fxSetPaths','save','Сохранить папки','primary'))
  return
 }
 case 'fxPickPath':{
  const dir=await api('pickPath')
  if(dir)$('#dir'+k).value=dir
  return
 }
 case 'fxSetPaths':{
  if(confirm('Применить новые папки? Содержимое ready попадёт в очередь.'))return save('saveFolders',{paths:[0,1,2].map(n=>val('dir'+n))})
  return
 }
 case 'fxPrefs':{
  const p=await api('preferences')
  return modal('Фоновая работа',check('toTray','При сворачивании убирать в трей',p.tray)+check('autoStart','Запускать при входе в Windows',p.startup)+check('resumeWatch','Возобновлять WATCH после сбоя',p.resume)+'<p>Программа восстановит наблюдение за теми же профилями после аварийного завершения, если их настройки не изменились. При обычном выходе WATCH остановится.</p>'+b('fxSavePrefs','check','Сохранить','primary'))
 }
 case 'fxSavePrefs':await api('configure',{tray:on('toTray'),startup:on('autoStart'),resume:on('resumeWatch')});return finish('Настройки сохранены')
 case 'fxArchive':case 'fxRestoreAccount':{
  if(a==='fxArchive'&&!confirm('Перенести аккаунт в архив? Его файлы и настройки сохранятся.'))return
  await api('archive',{archive:a==='fxArchive',id:k});return finish('Список аккаунтов обновлён')
 }
 case 'fxArchived':return modal('Архив аккаунтов',S.archived.map(p=>'<div class="bar">'+b('fxRestoreAccount','archive-restore','Вернуть · '+p.name,'',p.id)+b('fxRemoveAccount','trash-2','Удалить','flat error',p.id)+'</div>').join('')||empty('archive','Архив пуст'))
 case 'fxWatch':{
  S=await api('state')
  const ready=S.profiles.filter(p=>p.channel&&!p.folderError)
  const summary=S.profiles.map(p=>p.name+' · '+(p.folderError||(!p.channel?'пропуск, канал не выбран':'@'+p.channel))).join('\n')
  if(!ready.length)throw Error('Нет готовых аккаунтов. Проверь каналы и папки.')
  if(confirm(summary+'\n\nЗапустить WATCH для '+ready.length+' из '+S.profiles.length+'? '+(S.approval?'Потребуется одобрение.':'Buffer и Post for Me отправляют автоматически. Для Zernio требуется одобрение.'))){
   drawer.close();await api('watch',{all:true,include:ready.map(p=>p.id)});await refresh()
  }return
 }
 case 'fxStorage':{
  const fmt=n=>n>=1073741824?(n/1073741824).toFixed(2)+' ГиБ':size(n)
  modal('Хранилище и диагностика','<div id="storageInfo">Проверка кэша…</div><h3>Диагностика</h3><small>Версия, память, модули, последние 50 операций и типы ошибок. Без текста журнала, названий файлов, аккаунтов и ключей. Отчёт сохраняется только на этом компьютере.</small>'+b('fxReport','file-down','Сохранить отчёт')+'<p id="reportLocation" style="overflow-wrap:anywhere"></p>')
  const box=$('#storageInfo')
  const stats=await api('storage')
  if(!box.isConnected)return
  box.innerHTML='<h3>Свободно · '+fmt(stats.free)+'</h3><p>Экспорт и пробы · '+fmt(stats.exports)+'<br>Блоки монтажа · '+fmt(stats.render)+'<br>Кэш предпросмотра · '+fmt(stats.total)+'<br>Архив кэша · '+fmt(stats.archived)+'</p>'+
   '<small>В архив попадут неиспользуемые миниатюры и копии видео старше 7 дней. Экспорт, блоки монтажа и файлы проектов останутся на месте. Архив занимает место на диске, пока ты не удалишь его содержимое вручную.</small>'+
   (stats.warning?'<p class="error">'+esc(stats.warning)+'</p>':'')+
   (stats.count?'<details><summary>В архив · '+stats.count+' файлов · '+fmt(stats.available)+'</summary><small style="display:block;max-height:130px;overflow:auto;overflow-wrap:anywhere">'+stats.names.map(esc).join('<br>')+'</small></details>'+b('fxArchiveCache','archive','В архив','',stats.token):'')+
   (stats.saved?b('fxRestoreCache','undo-2','Вернуть из архива','',stats.token)+b('fxCacheFolder','folder','Открыть архив'):'')+
   (!stats.count&&!stats.warning?'<p>Нет старых файлов для архива.</p>':'')
  return
 }
 case 'fxCacheFolder':return api('cacheFolder')
 case 'fxArchiveCache':case 'fxRestoreCache':{
  const restore=a==='fxRestoreCache'
  if(!confirm(restore?'Вернуть файлы из архива без замены существующих?':'Переместить перечисленные копии в архив кэша?'))return
  let result
  try{result=await job(restore?'cacheRestore':'cacheArchive',{token:k})}
  catch(e){await featureAction('fxStorage');throw e}
  await featureAction('fxStorage')
  $('#storageInfo')?.insertAdjacentHTML('afterbegin','<p>Перемещено · '+result.moved+' · пропущено '+result.skipped+'</p>')
  return
 }
 case 'fxReport':{
  const where=$('#reportLocation')
  where.textContent=await api('diagnostics')
  return
 }
 case 'fxFolders':return modal('Локальные файлы',`<h3>Папка scheduled</h3><p>Копии из истории JetVideo перемещаются в scheduled/removed. Расписание сохраняется. Чтобы освободить место, проверь и удали архив вручную.</p>${b('fxClear','trash-2','Очистить · '+current().name,'error')+b('fxClear','trash-2','Очистить для всех профилей','error','all')}<h3>Вернуть части в ready</h3><p>Сначала сверь статусы с Buffer, чтобы не отправить ролик повторно.</p>${field('Номера или коды частей через запятую','parts','')+b('fxRestore','rotate-ccw','Восстановить')}`)
 case 'fxClear':{
  const ids=k?S.profiles.map(p=>p.id):[S.selected]
  const locations=await api('scheduledPreview',{all:!!k,ids})
  const files=locations.files
  if(!files.length)return toast('Нет локальных копий с записью в истории')
  modal('Проверка scheduled','<p>Переместить в removed · '+files.length+' файлов · '+size(files.reduce((n,f)=>n+f.size,0))+'</p><div style="max-height:42vh;overflow:auto">'+files.map(f=>'<p style="overflow-wrap:anywhere">'+esc(f.name)+' · '+size(f.size)+'</p>').join('')+'</div><small>Файлы можно вернуть из scheduled/removed. Место на диске пока не освободится.</small><button id="archiveScheduled">Переместить в архив</button>')
  $('#archiveScheduled').onclick=async e=>{
   e.target.disabled=true
   try{
    const [n,errs]=await api('clearScheduled',{all:!!k,ids,locations:{token:locations.token}})
    modal('В архив перенесено · '+n,errs.map(s=>'<p>'+esc(s)+'</p>').join('')||'<p>Готово. Копии в scheduled/removed.</p>')
   }catch(err){error(err)}
  }
  return
 }
 case 'fxRestore':{
  const parts=val('parts').split(/[,\s]+/)
  if(!parts[0])throw Error('Укажи номер или код части, например JoJo-P1__1')
  if(confirm('Вернуть выбранные части в ready?')){const result=await api('restoreParts',{parts});await finish('Возвращено · '+(result.restored||[]).length)}return
 }
 case 'fxCompare':{
  const rows=await api('compare')
  return modal('Расхождения с сервисом',rows.map(r=>`<div class="card pad"><h3>Часть ${esc(r.part)}</h3>JetVideo · ${esc(statuses[r.local]||r.local)} → ${service()} · ${esc(statuses[r.remote]||r.remote)}<small>${esc(r.post_id)}</small></div>`).join('')||empty('check','Расхождений нет'))
 }
 case 'fxMusicKeys':{
  const settings=await api('tools')
  return modal('Проверка музыки · ACRCloud',choose('Регион','region',['eu-west-1','us-west-2','ap-southeast-1'],settings.region)+field('ID контейнера','container',settings.container)+field('Personal Access Token · оставь пустым для сохранения','token','','password')+check('musicWatch','Проверять музыку перед отправкой в WATCH',settings.musicWatch)+'<p>Проверка отправляет аудио в ACRCloud. Действуют лимиты твоего тарифа.</p>'+b('fxSaveMusic','save','Сохранить','primary'))
 }
 case 'fxSaveMusic':await api('musicKeys',{ACRCLOUD_TOKEN:val('token'),ACRCLOUD_CONTAINER_ID:val('container'),ACRCLOUD_REGION:val('region'),watch:on('musicWatch')});return finish('Настройки ACRCloud сохранены')
 case 'fxMusic':{
  if(!S.queue.length)throw Error('Очередь пуста')
  if(confirm('Передать аудио из очереди в ACRCloud? Файлов · '+S.queue.length)){
   const lines=await job('music',{ids:S.queue.map(v=>v.id)})
   modal('Результаты проверки',lines.map(s=>'<div class="card pad">'+esc(s)+'</div>').join('')||'Проверка остановлена')
  }return
 }
 case 'fxSingle':{
  const file=await api('pickSingle')
  if(file)return singlePanel(file)
  return
 }
 default:return editorAction(a,k)
 }
}


let subtitles,spellErrors=[],saver=Promise.resolve(),saveTimer
function persist(now=false){
 const draft=subtitles,id=draft.id
 clearTimeout(saveTimer);saveTimer=null
 const save=()=>{
  saveTimer=null
  const data=structuredClone(draft)
  saver=saver.catch(()=>{}).then(()=>api('draft',{id,data}))
  const pending=saver
  const status=message=>{if($('#autosave')&&subtitles===draft&&pending===saver&&!saveTimer)$('#autosave').textContent=message}
  saver.then(()=>status('Черновик сохранён'),e=>{status('Не удалось сохранить черновик');error(e)})
  return saver
 }
 if(now)return save()
 if($('#autosave'))$('#autosave').textContent='Сохранение…'
 saveTimer=setTimeout(save,400)
}
function paintCaption(){
 const v=$('#screen'),el=$('#overlay')
 if(!v||!el||!$('#cueList'))return
 const ms=Math.round(v.currentTime*1000)
 const {style:s,cues}=subtitles
 const i=cues.findIndex(c=>ms>=c.start&&ms<c.end)
 const row=cues[i]
 if(el.dataset.active!=i){
  $('#cueList .playing')?.classList.remove('playing')
  $('#cue'+i)?.classList.add('playing')
  el.dataset.active=i
 }
 el.textContent=row?.text||''
 Object.assign(el.style,{left:s.x+'%',top:s.y+'%',fontFamily:s.font+',Inter',fontSize:s.size*v.clientHeight/100+'px',width:s.width+'%',color:s.color,background:s.background&&row?'#000b':'transparent',textShadow:'0 1px '+s.outline+'px black'})
}
function listCues(i=-1){
 const list=$('#cueList')
 $('#cueCount').textContent='Фразы · '+subtitles.cues.length
 list.innerHTML=subtitles.cues.map((c,j)=>`<div class="cue" id="cue${j}" data-n="${j}">
 <div class="row">${b('fxJump','play',String(j+1),'flat',j)}
 <input type="number" min="0" step=".01" data-prop="start" aria-label="Начало в секундах" value="${c.start/1000}">→<input type="number" min="0" step=".01" data-prop="end" aria-label="Конец в секундах" value="${c.end/1000}">
 ${b('fxDropCue','x','','flat',j)}</div><textarea rows="2" data-prop="text">${esc(c.text)}</textarea></div>`).join('')||empty('captions','Добавь субтитры','Распознай речь, открой SRT или добавь фразу вручную.')
 list.oninput=e=>{
  const input=e.target,c=subtitles.cues[+input.closest('.cue').dataset.n]
  c[input.dataset.prop]=input.dataset.prop==='text'?input.value:Math.round(input.value*1000)
  c.word_starts=[];$('#fixes').replaceChildren();persist();paintCaption()
 }
 if(i>=0)$('#cue'+i)?.scrollIntoView({block:'nearest'})
 delete $('#overlay').dataset.active
 icons();paintCaption()
}
async function subtitlePanel(guided=false){
 const id=clipId
 if(saveTimer&&subtitles)await persist(true)
 await saver.catch(()=>{})
 const [tools,data]=await Promise.all([api('tools'),api('draft',{id})])
 const style={font:'Inter',size:5,width:84,x:50,y:72,color:'#ffffff',accent:'#ffe15c',highlight:false,background:false,outline:3,...data.style}
 subtitles={id,style,cues:data.cues||[]}
 bench('Субтитры · '+clipNow().name,preview(id)+
 `<div class="bar"><small id="autosave">Черновик на компьютере</small>${b('fxUndoCues','undo-2','Вернуть фразы')}${b('fxAddCue','plus','Фраза здесь')}</div>
 <details class="card pad" ${innerHeight>700?"open":""}><summary>Оформление</summary><div class="three">
 ${choose('Шрифт','font',tools.fonts,style.font)+[['Размер, %','size'],['Ширина, %','width'],['Центр X, %','x'],['Центр Y, %','y'],['Обводка','outline'],['Текст','color'],['Акцент','accent']].map(([label,key])=>field(label,key,style[key],['color','accent'].includes(key)?'color':'number')).join('')}</div>
 <div class="actions">${check('background','Подложка',style.background)+check('highlight','Подсветка слов',style.highlight)}</div></details>
 <div class="actions">${b('fxSrt','file-down','Сохранить SRT')+check('nvenc',tools.nvenc?'NVENC':'NVENC · нужен Setup',tools.nvenc&&pcChoice.nvenc!==false,!tools.nvenc)+b('fxBurn','film',guided?'Наложить субтитры':'Создать видео','primary')}</div>`,
 `<div class="three">${choose('Whisper','model',tools.models,pcChoice.model)+choose('Язык','language',[['auto','Авто'],['ru','Русский'],['uk','Украинский']])+choose('Устройство','device',[['auto','Авто'],['cpu','CPU'],...(tools.cuda?[['cuda','CUDA']]:[])],pcChoice.device)}</div>
 <div class="actions">${b('fxSpeech','audio-lines','Распознать речь','primary')+b('fxImport','file-up','Открыть SRT')}</div>
 <div class="bar"><h3 id="cueCount"></h3>${b('fxSpell','spell-check','Проверить текст','flat')}</div><div id="fixes"></div><small>Начало и конец в секундах</small><div id="cueList"></div>`)
 const preferences=data.recognition||{}
 for(const name of ['model','device','language']){
  const select=$('#'+name)
  if(Array.from(select.options).some(o=>o.value===preferences[name]))select.value=preferences[name]
 }
 if(tools.nvenc&&typeof preferences.nvenc==='boolean')$('#nvenc').checked=preferences.nvenc
 const rememberRecognition=()=>{
  subtitles.recognition={model:val('model'),device:val('device'),language:val('language'),nvenc:on('nvenc')}
 }
 rememberRecognition()
 for(const name of ['model','device','language','nvenc'])$('#'+name).onchange=()=>{rememberRecognition();persist()}
 if(guided)flowSubtitleControls()
 const v=$('#screen'),el=$('#overlay')
 v.controls=false
 v.onclick=()=>v.paused?v.play():v.pause()
 v.parentElement.insertAdjacentHTML('afterend','<div class="row">'+b('fxPlaySub','play','')+'<input type="range" min="0" max="1" step=".01" id="subSeek" value="0"><small class="mono" id="subStamp"></small></div>')
 $('#subSeek').oninput=()=>{v.currentTime=+val('subSeek')}
 v.onplay=v.onpause=()=>{const btn=$('[data-act=fxPlaySub]');if(btn){btn.innerHTML=ic(v.paused?'play':'pause');icons()}}
 v.ontimeupdate=()=>{paintCaption();$('#subSeek').max=v.duration||1;$('#subSeek').value=v.currentTime;$('#subStamp').textContent=stamp(v.currentTime)}
 v.onloadeddata=()=>v.ontimeupdate()
 v.onseeked=paintCaption;v.onresize=paintCaption
 for(const key in style){
  const input=$('#'+key)
  input.oninput=()=>{
   style[key]=typeof style[key]==='boolean'?input.checked:typeof style[key]==='number'?+input.value:input.value
   paintCaption();persist()
  }
 }
 el.onpointerdown=e=>el.setPointerCapture(e.pointerId)
 el.onpointermove=e=>{
  if(!el.hasPointerCapture(e.pointerId))return
  const r=v.getBoundingClientRect()
  for(const [k,n] of [['x',(e.clientX-r.x)/r.width],['y',(e.clientY-r.y)/r.height]]){
   $('#'+k).value=Math.min(100,Math.max(0,Math.round(100*n)));$('#'+k).oninput()
  }
 }
 listCues()
 const opened=subtitles
 drawer.addEventListener('close',()=>{if(opened===subtitles&&saveTimer)persist(true).catch(error)},{once:true})
}
async function changeCues(s,next,index=-1){
 if(busyOp||s!==subtitles)return
 const list=$('#cueList')
 const panel=list.closest('.workbench')||list
 panel.inert=true;busyOp=true
 try{
  await persist(true)
  await api('draft',{id:s.id,backup:true,data:{cues:s.cues}})
  s.cues=next
  $('#fixes').replaceChildren();listCues(index)
  await persist(true)
 }finally{panel.inert=false;busyOp=false}
}
async function editorAction(a,k){
 if($('#bannerOptions'))return bannerAction(a,k)
 if($('#episodesList'))return seasonAction(a,k)
 if($('#singleForm'))return publishAction(a,k)
 const s=subtitles,v=$('#screen')
 switch(a){
 case 'fxPlaySub':return v.paused?v.play():v.pause()
 case 'fxJump':v.currentTime=s.cues[+k].start/1000;return v.play()
 case 'fxAddCue':{
  const start=Math.round(v.currentTime*1000),end=Math.min(start+2000,Math.floor(v.duration*1000))
  if(!(end>start))throw Error('Выбери момент внутри видео')
  const c={start,end,text:''}
  s.cues.push(c);s.cues.sort((a,b)=>a.start-b.start)
  const i=s.cues.indexOf(c)
  listCues(i);$('#cue'+i+' textarea').focus();persist();return
 }
 case 'fxDropCue':return changeCues(s,s.cues.filter((_,i)=>i!==+k),Math.max(0,+k-1))
 case 'fxUndoCues':{
  const old=await api('draft',{id:s.id,backup:true})
  if(!Array.isArray(old.cues))throw Error('Пока нет копии фраз. Она создаётся перед удалением, импортом и повторным распознаванием.')
  if(s===subtitles&&$('#cueList')&&confirm('Вернуть фразы из предыдущей копии ('+old.cues.length+')? Текущие фразы сохранятся для обратного переключения.'))return changeCues(s,old.cues)
  return
 }
 case 'fxImport':case 'fxSpeech':{
  if(s.cues.length&&!confirm('Заменить текущие фразы?'))return
  const cues=a==='fxImport'?await api('pickSrt'):await job('speech',{id:s.id,model:val('model'),device:val('device'),language:val('language')})
  if(cues?.length&&s===subtitles&&v.isConnected){
   if(s.cues.length)await changeCues(s,cues)
   else{s.cues=cues;$('#fixes').replaceChildren();listCues();await persist(true)}
   v.currentTime=cues[0].start/1000
  }
  return
 }
 case 'fxSpell':{
  spellErrors=await job('spell',{cues:s.cues,lang:val('language')==='uk'?'uk':'ru'})
  $('#fixes').innerHTML=spellErrors.map((p,j)=>`<div class="actions">${b('fxJump','play',p.word,'flat',p.i)+p.choices.map((v,n)=>b('fxFix','',v,'',j+'-'+n)).join('')}</div>`).join('')||'<small>Ошибок не найдено</small>'
  icons();return
 }
 case 'fxFix':{
  const [j,n]=k.split('-'),p=spellErrors[j],c=s.cues[p.i]
  c.text=c.text.replace(p.word,p.choices[n]);c.word_starts=[];listCues(p.i);persist();$('#fixes').replaceChildren();return
 }
 case 'fxBurn':case 'fxSrt':{
  v.pause();await persist(true)
  const result=await job(a==='fxBurn'?'burn':'srt',{...s,nvenc:on('nvenc')})
  if(a==='fxBurn'&&$('#flowSub'))return flowBurned(result)
  if(a==='fxBurn')return finish('Готово · '+result.name,result.id)
  $('#autosave').textContent='Экспорт · '+result;return
 }
 }
}


let season=[],episode=0,stopAt=Infinity
const labels={recap:'Повтор',op:'Опенинг',ed:'Эндинг'}
function seasonPanel(){
 const ids=new Set(S.library.map(v=>v.id))
 season=season.filter(r=>ids.has(r.id))
 for(const f of S.library)if(!season.some(r=>r.id===f.id))season.push({...f,spans:{}})
 episode=Math.max(0,season.findIndex(r=>r.id===clipId))
 bench('Заставки и повторы',preview(clipId)+`<div class="actions">${field('Позиция, сек','jump',0,'number')+b('fxStart','play','Воспроизвести')+b('fxPause','pause','Пауза')}</div>
 <div class="actions">${b('fxScan','scan-search','Найти отрезки','primary')+b('fxTrim','scissors','Вырезать отмеченные','pine')+b('mxRanges','clapperboard','В монтаж')}</div><small>Поиск проверяет главы, эталоны и серии. Для онлайн-поиска используются AniList и AniSkip. Видеофайлы остаются на компьютере.</small>
 ${check('localOnly','Только на компьютере')}
 ${season.length===1?check('nearby','Сравнить с соседними сериями в папке')+'<details class="card pad"><summary>Если название не распознано</summary>'+field('ID сериала на MyAnimeList','malId','','number')+'<small>Укажи число из ссылки myanimelist.net/anime/… Номер серии возьмём из имени файла.</small></details>':'<small>Серии одного сезона сравниваются по кадрам.</small>'}`,
 `<div id="episodesList"></div><div id="ranges" class="stack"></div>`)
 $('#localOnly').onchange=()=>{if($('#malId'))$('#malId').closest('details').hidden=on('localOnly')}
 const v=$('#screen')
 v.onpause=()=>{if($('#jump')&&document.activeElement!==$('#jump'))$('#jump').value=v.currentTime.toFixed(3)}
 v.ontimeupdate=()=>{if(v.currentTime>=stopAt){v.pause();stopAt=Infinity}}
 v.onseeked=()=>{if(v.paused)$('#jump').value=v.currentTime.toFixed(2)}
 $('#jump').onchange=()=>{v.pause();stopAt=Infinity;v.currentTime=num('jump')}
 selectEpisode(episode)
}
function selectEpisode(i){
 episode=i;stopAt=Infinity
 const r=season[i],v=$('#screen')
 v.pause();v.src='video/'+r.id;$('#jump').value=0
 $('#episodesList').innerHTML=choose('Серия · '+season.length,'episodeChoice',season.map((s,n)=>[n,(n+1)+'. '+s.name+'  ·  '+Object.values(s.spans).filter(x=>x.checked).length]),i)
 $('#episodeChoice').onchange=()=>selectEpisode(+val('episodeChoice'))
 const ranges=$('#ranges')
 ranges.innerHTML=`<small>${esc(r.notice||'Отметь, что вырезать. Границы указаны в секундах.')}</small>`+Object.entries(labels).map(([key,label])=>{
  const span=r.spans[key]||{start:0,end:0}
  return `<section data-range="${key}" class="card pad stack"><div class="bar">${check('enable'+key,label+(span.end&&!span.checked?' · проверить':''),span.checked)+b('fxSpan','play','Просмотр','flat',key)}</div>
  <div class="two">${field('От',key+'start',span.start,'number')+field('До',key+'end',span.end,'number')}</div>
  <div class="actions">${b('fxEdge','arrow-left-from-line','Начало здесь','flat',key+'start')+b('fxEdge','arrow-right-from-line','Конец здесь','flat',key+'end')}</div></section>`
 }).join('')
 ranges.oninput=e=>{
  const key=e.target.closest('[data-range]').dataset.range
  r.spans[key]={checked:on('enable'+key),start:+val(key+'start'),end:+val(key+'end')}
  $('#episodeChoice').selectedOptions[0].textContent=(i+1)+'. '+r.name+' · '+Object.values(r.spans).filter(x=>x.checked).length
 }
 icons()
}
async function seasonAction(a,k){
 const v=$('#screen')
 if(a==='fxPause'){v.pause();$('#jump').value=v.currentTime.toFixed(3);return}
 if(a==='fxEdge'){
  const el=$('#'+k);el.value=v.currentTime.toFixed(3);el.dispatchEvent(new Event('input',{bubbles:true}));return
 }
 if(a==='fxStart'||a==='fxSpan'){
  const t=num(k?k+'start':'jump'),end=k?num(k+'end'):Infinity
  if(!(t>=0&&t<v.duration&&end>t))throw Error('Проверь позицию и границы')
  stopAt=end;v.currentTime=t;return v.play()
 }
 v.pause()
 if(a==='fxScan'){
  if(season.some(r=>Object.keys(r.spans).length)&&!confirm('Заменить текущую разметку результатами анализа?'))return
  const rows=await job('analyze',{ids:season.map(r=>r.id),neighbours:!!$('#nearby')?.checked,localOnly:on('localOnly'),malId:$('#malId')?.value||''})
  const missed=season.filter(r=>!rows.some(v=>v.id===r.id))
  season=rows.concat(missed.map(r=>({...r,notice:'Не удалось проанализировать. Укажи границы вручную.'})))
  selectEpisode(0);return
 }
 if(a==='fxTrim'){
  const rows=season.filter(r=>Object.values(r.spans).some(s=>s.checked))
  if(!rows.length)throw Error('Отметь отрезки для удаления')
  if(!confirm('Сохранить серии без отмеченных фрагментов? Файлов · '+rows.length))return
  const n=await job('trim',{rows})
  return finish('Обработано серий · '+n)
 }
}
let layoutDraft, bannerListen
function stopBannerListen(){
 const active=bannerListen
 if(!active)return
 bannerListen=null
 active.context.close()
 active.button.textContent='Послушать'
}
async function listenToBanner(index){
 const button=$('[data-act=fxListenBanner][data-key="'+index+'"]')
 if(bannerListen?.button===button)return stopBannerListen()
 stopBannerListen()
 $('#screen').pause()
 const context=new AudioContext()
 bannerListen={context,button}
 button.textContent='Подготовка…'
 try{
  await context.resume()
  const data=await api('previewBannerAudio',{...layoutDraft,id:clipId,inserts:[layoutDraft.inserts[index]]})
  if(bannerListen?.context!==context)return
  const buffer=await context.decodeAudioData(Uint8Array.from(atob(data),ch=>ch.charCodeAt(0)).buffer)
  if(bannerListen?.context!==context)return
  const node=context.createBufferSource()
  node.buffer=buffer;node.connect(context.destination)
  node.onended=()=>{if(bannerListen?.context===context)stopBannerListen()}
  button.textContent='Остановить';node.start()
 }catch(e){
  if(bannerListen?.context!==context)return
  stopBannerListen();throw e
 }
}
function bannerPanel(){
 layoutDraft=structuredClone(banners)
 const volume=(id,label,value,max)=>`<label class="bannerLevel"><span>${label}</span>
 <input id="${id}" type="range" min="1" max="${max}" value="${value}">
 <output for="${id}">${value}%</output></label>`
 const mode=banners.originalVolume===0?'mute':banners.originalVolume===100?'keep':'duck'
 bench('Баннеры',preview(clipId)+`<small>Макет положения. Синий фон убирается при экспорте.</small>
 ${choose('Режим','bmode',[['overlay','Поверх видео'],['freeze','Вставить на стоп-кадре']],banners.mode)+check('baudio','Включить звук баннера',banners.audio)}
 <div id="bannerMix" hidden>
 ${volume('bannerVolume','Громкость баннера',banners.bannerVolume,150)}
 ${choose('Звук основного видео во время баннера','originalMode',[['duck','Приглушить'],['mute','Выключить'],['keep','Оставить как есть']],mode)}
 ${volume('duckVolume','Оставить от исходного',banners.duckVolume,99)}
 <small id="bannerMixHint"></small>
 </div>
 <div class="actions">${b('fxApply','check','Применить к нарезке','primary')+b('fxWhole','video','На весь ролик')}</div>`,
 `<div class="bar"><h3>Вставки</h3>${b('fxPickBanner','plus','Изображение или видео')}</div><div id="bannerOptions" class="stack"></div>`)
 const updateMix=()=>{
  $('#bannerMix').hidden=!on('baudio')||val('bmode')!=='overlay'
  $('#duckVolume').closest('label').hidden=val('originalMode')!=='duck'
  $('#bannerMixHint').textContent=val('originalMode')==='keep'?'Обе дорожки звучат одновременно.':'После баннера громкость восстановится автоматически.'
 }
 for(const id of ['bmode','baudio','originalMode'])$('#'+id).onchange=updateMix
 for(const input of all('#bannerMix input'))input.oninput=()=>{input.nextElementSibling.value=input.value+'%'}
 drawer.addEventListener('close',stopBannerListen,{once:true})
 $('#screen').onplay=stopBannerListen
 $('#bannerMix').closest('.workbench').addEventListener('input',stopBannerListen)
 updateMix()
 bannerList()
}
function bannerList(){
 const rows=layoutDraft.inserts,box=$('#bannerOptions')
 box.innerHTML=rows.map((r,i)=>`<section class="stack card pad" data-banner="${i}">
 <div class="bar"><strong class="clip">${esc(r.name)}</strong>${b('fxDropBanner','trash-2','','flat',i)}</div>
 ${r.image||r.hasAudio===false?'<small>Без аудиодорожки. Звук ролика останется прежним при наложении.</small>':''}
 <div class="two">${Object.entries({time:'Секунда',duration:'Длина, сек',x:'Слева, %',y:'Сверху, %',width:'Ширина, %',height:'Высота, %',opacity:'Непрозрачность, %'}).map(([k,l])=>field(l,k+i,k==='opacity'?Math.round(100*r[k]):r[k],'number')).join('')}</div>
 <div class="bar">${check('blue'+i,'Убрать синий фон',r.blue)}
 ${r.hasAudio?b('fxListenBanner','','Послушать','',i):''}</div></section>`).join('')||empty('layers','Нет вставок','Выбери PNG, JPG или видео.')
 const show=i=>{
  const r=rows[i],overlay=$('#overlay')
  if(!r){overlay.replaceChildren();return}
  const tag=r.image?'img':'video'
  overlay.innerHTML=`<${tag} src="video/${r.id}" muted autoplay loop></${tag}>`
  Object.assign(overlay.style,{left:r.x+'%',top:r.y+'%',width:r.width+'%',height:r.height+'%',opacity:r.opacity,transform:'none'})
  $('#screen').currentTime=r.time
 }
 box.onfocusin=e=>{if(e.target.closest('[data-banner]'))show(+e.target.closest('[data-banner]').dataset.banner)}
 box.oninput=e=>{
  const i=+e.target.closest('[data-banner]').dataset.banner
  for(const k of ['time','duration','x','y','width','height','opacity'])rows[i][k]=+val(k+i)/(k==='opacity'?100:1)
  rows[i].blue=on('blue'+i);show(i)
 }
 show(rows.length-1);icons()
}
async function bannerAction(a,k){
 const rows=layoutDraft.inserts
 if(a!=='fxListenBanner')stopBannerListen()
 if(a==='fxPickBanner'){
  const r=await api('pickBanner')
  if(r){rows.push({...r,time:1,duration:r.mediaDuration||3,x:5,y:5,width:30,height:20,opacity:1,blue:false});bannerList()}
  return
 }
 if(a==='fxDropBanner'){rows.splice(+k,1);return bannerList()}
 if(rows.some(r=>r.time<0||r.duration<=0||r.width<=0||r.height<=0||r.x<0||r.y<0||r.x+r.width>100||r.y+r.height>100||r.opacity<0||r.opacity>1))throw Error('Проверь время, размер и положение баннера внутри кадра')
 layoutDraft.mode=val('bmode');layoutDraft.audio=on('baudio')
 layoutDraft.bannerVolume=num('bannerVolume');layoutDraft.duckVolume=num('duckVolume')
 layoutDraft.originalVolume=val('originalMode')==='keep'?100:val('originalMode')==='mute'?0:layoutDraft.duckVolume
 if(a==='fxListenBanner')return listenToBanner(Number(k))
 if(a==='fxApply'){banners=layoutDraft;drawer.close();render('editor');return}
 if(!rows.length)throw Error('Добавь баннер')
 if(S.resume&&!confirm('Заменить прогресс незавершённой нарезки?'))return
 await job('split',{...layoutDraft,ids:[clipId],length:999999,template:'{source}_banner_{part}',start:1,fast:false})
 return finish('Видео с баннером в папке «Экспорт»')
}


let postFile,creator,lastPublish
async function singlePanel(file){
 const tools=await api('tools')
 postFile=file;creator=null
 bench('Разовая публикация',preview(file.id)+`<h3>${esc(file.name)}</h3><div class="actions">${field('Обложка, сек','cover',0,'number')+b('fxCover','scan','Текущий кадр')}</div><small>Выбор времени использует часовой пояс компьютера · ${esc(Intl.DateTimeFormat().resolvedOptions().timeZone)}</small>`,
 `<section class="stack" id="singleForm"><label>Описание и хештеги<textarea rows="4" maxlength="2200" id="postText">${esc(file.name.replace(/\.[^.]+$/,''))}</textarea></label>
 <div class="actions">${b('fxTargets','layers','Выбрать канал · '+service(),'primary')+(tools.auth?b('fxSignIn','user','Войти в TikTok'):'' )}</div><div class="stack" id="postOptions"><p>Для публикации укажи ключи в «Подключениях». Прямой режим TikTok доступен при настроенном сервере авторизации.</p></div></section>`)
 $('#cover').onchange=()=>{$('#screen').currentTime=num('cover')}
}
async function publishAction(a){
 const v=$('#screen'),box=$('#postOptions')
 const send=b('fxSend','send','Отправить','primary')
 if(a==='fxCover'){$('#cover').value=v.currentTime.toFixed(3);return}
 if(a==='fxTargets'){
  const targets=await job('targets',{})
  if(!targets.length)throw Error('Нет подключённых каналов TikTok в выбранном сервисе')
  creator=null
  box.innerHTML=choose('Канал TikTok','channel',[['','Выбери канал'],...targets.map(t=>[t.channel_id,t.organization_name+' · '+(t.username||t.display_name)])])+(isZ()?zPanel:pfm()?'<small>Видимость · '+esc(({public:'Все',private:'Только я',friends:'Друзья',followers:'Подписчики'})[S.cfg.pfm_privacy])+'</small>':choose('Публикация','method',[['automatic','Автоматически'],['notification','По уведомлению']]))+field('Дата и время · оставь пустым для отправки сейчас','publishTime','','datetime-local')+check('useProfileCover','Использовать обложку аккаунта, если настроена',true)+send
  if(isZ())loadZOptions()
 }else if(a==='fxSignIn'){
  const t=await job('signIn',{});creator=t
  const levels={PUBLIC_TO_EVERYONE:'Все',SELF_ONLY:'Только я',MUTUAL_FOLLOW_FRIENDS:'Друзья',FOLLOWER_OF_CREATOR:'Подписчики'}
  box.innerHTML=`<div class="bar"><h3>${esc(t.nickname)} · @${esc(t.username)}</h3>${b('fxSignOut','log-out','Выйти')}</div>`+
   choose('Кто увидит видео','privacy',[['','Выбери конфиденциальность'],...t.privacy_options.map(p=>[p,levels[p]||p])])+
   check('comments','Комментарии',false,t.comment_disabled)+check('duets','Дуэты',false,t.duet_disabled)+check('stitch','Сшивание',false,t.stitch_disabled)+check('own','Продвигаю свой бренд')+check('ad','Реклама другого бренда')+check('aiVideo','Контент создан ИИ')+check('musicConsent','Согласен с правилами использования музыки TikTok и условиями для рекламного контента, если он есть')+send
 }else if(a==='fxSignOut'){
  await job('signOut',{});creator=null;box.replaceChildren();return
 }else if(a==='fxStatus'){
  const r=await job('postStatus',{publishId:lastPublish})
  $('#postResult').textContent=r.status+' '+(r.fail_reason||'');return
 }else if(a==='fxSend'){
  v.pause()
  const payload={id:postFile.id,caption:val('postText'),cover:Math.round(num('cover')*1000),confirmed:true}
  let who
  if(creator){
   if(!on('musicConsent')||!val('privacy'))throw Error('Выбери видимость и подтверди условия')
   who=creator.username
   Object.assign(payload,{target:'direct',options:{privacy_level:val('privacy'),expected_creator_username:who,allow_comment:on('comments'),allow_duet:on('duets'),allow_stitch:on('stitch'),brand_organic:on('own'),brand_content:on('ad'),is_aigc:on('aiVideo')}})
  }else{
   if(!val('channel'))throw Error('Выбери канал')
   who=$('#channel').selectedOptions[0].textContent
   Object.assign(payload,{target:'buffer',useCover:on('useProfileCover'),channel:val('channel'),consent:isZ()?zChoice():null,type:(pfm()||isZ())?'automatic':val('method'),when:val('publishTime')?new Date(val('publishTime')).toISOString():''})
  }
  if(!confirm('Отправить '+postFile.name+' → '+who+' · '+(payload.when?new Date(payload.when).toLocaleString():'сейчас')+'?'))return
  const result=await job('publish',payload)
  lastPublish=result.publishId
  $('#singleForm').innerHTML=`<h3>Передано в ${creator?'TikTok':service()}</h3><p id="postResult">${esc(result.status||lastPublish)}</p>${creator?b('fxStatus','refresh-cw','Проверить статус'):''}`
 }
 icons()
}


function reportList(rows){
 const labels={views:'Просмотры',reactions:'Реакции',comments:'Комментарии',shares:'Поделились',reposts:'Репосты',reach:'Охват'}
 return rows.length?`<div class="two">${rows.map(r=>`<section class="card pad stack"><small>${esc(date(r.date))}</small><strong>${esc(r.text||r.id)}</strong><div class="three">${Object.entries(labels).map(([k,t])=>`<div><small>${t}</small><h3>${r.metrics[k]?.toLocaleString('ru')??'—'}</h3></div>`).join('')}</div></section>`).join('')}</div>`:''
}
let logSerial=0
function logs(){
 return heading('События по аккаунтам','<input id="find" placeholder="Поиск событий">'+b('copy','copy','Копировать')+b('clear','eraser','Очистить экран'))+
 `<div class="actions" id="filters">${[['','Все'],['publication','Публикации'],['queue','Очередь'],['error','Ошибки']].map(([k,n])=>`<button data-filter="${k}" class="${k?'flat':'pine'}">${n}</button>`).join('')}</div><div class="lanes"></div><section class="card pad stack"><h2>Системные события</h2><div id="events"></div></section>`
}
async function drawLogs(){
 const seq=++logSerial,items=await api('events')
 if(seq!==logSerial||page!=='logs')return
 $('#filters').onclick=e=>{
  if(!e.target.matches('button'))return
  all('#filters button').forEach(el=>el.className=el===e.target?'pine':'flat')
  drawLogs().catch(error)
 }
 const filter=$('#filters .pine').dataset.filter,q=val('find').toLowerCase()
 const lines=items.reverse().filter(r=>(!filter||filter===r.kind)&&(r.message+' '+r.profile).toLowerCase().includes(q))
 function entries(list){
  const grouped=[]
  for(const item of list){
   const last=grouped.at(-1)
   if(item.repeat&&last?.message===item.message&&last.profile===item.profile)last.count++
   else grouped.push({...item,count:1})
  }
  return grouped.map(r=>`<article class="event ${r.tone}"><small>${esc(r.time)} ${r.count>1?' × '+r.count:''}</small><span>${esc(r.message)}</span>${r.kind==="error"?'<button data-issue="'+esc(r.message)+'">Как исправить</button>':""}</article>`).join('')||'<small>Нет событий</small>'
 }
 const prev=all('.lane').map(l=>l.scrollTop)
 $('.lanes').innerHTML=S.profiles.map(p=>{
  const posts=S.history.filter(h=>h.pid===p.id&&h.state==='sent').slice(0,3)
  const pending=S.reviews.filter(r=>r.pid===p.id)
  const list=lines.filter(l=>l.profile===p.name)
  const [count,limit]=p.remote?[p.remote.count,p.limit]:items.find(l=>l.profile===p.name&&l.queue)?.queue||[p.scheduled,p.limit]
  return `<section class="lane card pad"><div class="bar"><h2 class="clip">${esc(p.name)}</h2>${S.watch.includes(p.id)?'<small class="good">WATCH</small>':''}</div>
  <p class="laneSource"><span>${esc(p.bufferName)}</span><span>${esc(p.channel||'Без канала')}</span></p><div class="bar"><small>Очередь</small>${count}/${limit}</div><progress style="width:100%" value="${count}" max="${limit}"></progress>
  <h3>На одобрении · ${pending.length}</h3>${pending.map(r=>`<button class="pending" title="${esc(r.name)}" data-act="fxReview" data-key="${esc(r.id)}"><span class="clip">${fileLabel(r.name)}<small>${date(r.date)}</small></span>${ic('chevron-right')}</button>`).join('')}
  ${posts.length?'<h3>Последние публикации</h3>'+posts.map(r=>`<p class="clip" title="${esc(r.name)}">${fileLabel(r.name)}<small>${date(r.date)}</small></p>`).join(''):''}
  <h3>События</h3>${entries(list)}</section>`
 }).join('')
 all('.lane').forEach((l,i)=>{if(prev[i])l.scrollTop=prev[i]})
 $('#events').innerHTML=entries(lines.filter(l=>!S.profiles.some(p=>p.name===l.profile)))
 icons()
}

