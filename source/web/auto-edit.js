'use strict'
let flow=null
let flowIndex=0
let flowSaving=Promise.resolve()
let flowTimer
let flowBusy=false
const flowSteps=['Серии','Склейки','Оформление','Монтаж','Субтитры','Нарезка']
const flowTime=t=>stamp(t)+'.'+String(Math.floor(t*1000+0.001)%1000).padStart(3,'0')
const flowRow=()=>flow.rows[flowIndex]
const flowIntervals=row=>Object.entries(row.spans).filter(([,s])=>s.checked).sort((a,b)=>a[1].start-b[1].start)

function flowHeading(step){
 return `<div class="flowSteps">${flowSteps.map((label,i)=>
  `<span class="${i===step?'now':i<step?'past':''}">${ic(i<step?'check':'circle')}${label}</span>`).join('')}</div>`
}
function flowPage(step,body,actions){
 $('#flowPlayer')?.pause()
 modal('Автомонтаж',`<div class="flow">${flowHeading(step)}
  <div class="flowBody">${body}</div><div class="flowActions actions">${actions}</div></div>`)
 drawer.scrollTop=0
}
function flowSave(){
 clearTimeout(flowTimer)
 const state=structuredClone(flow)
 flowSaving=flowSaving.catch(()=>{}).then(()=>api('flowSave',{state}))
 return flowSaving
}
function flowChanged(){
 clearTimeout(flowTimer)
 flowTimer=setTimeout(()=>flowSave().catch(error),250)
}
async function flowNotify(stage){
 try{await api('flowNotify',{stage})}
 catch(e){toast('Уведомление Windows • '+e.message)}
}
async function flowCheckpoint(step,signal){
 flow.step=step
 await flowSave()
 if(signal)await flowNotify(signal)
}
function flowNew(){
 clearTimeout(flowTimer)
 const files=S.library.filter(f=>!S.exports.some(v=>v.id===f.id))
 flow={step:0,rows:files.map(f=>({...f,spans:{}})),project:mxTemplate(),localOnly:false}
 flowIndex=0
 flowOrder()
}
function flowIcon(act,icon,title,i){
 return b(act,icon,'','flat',i).replace('<button','<button title="'+title+'"')
}
function flowOrder(){
 const sourceList=S.library.filter(f=>!flow.rows.some(v=>v.id===f.id))
 const head=`<div class="bar"><h3>Порядок серий</h3><div class="actions">
  ${b('flowPick','plus','Видео')+b('flowFolder','folder','Папка')}</div></div>`
 const rows=flow.rows.map((row,i)=>`<div class="row flowSource">
  <small>${i+1}</small>${thumb(row)}
  <div class="clip" title="${esc(row.name)}">${esc(row.name)}<small>${size(row.size)}</small></div>
  ${flowIcon('flowUp','arrow-up','Раньше',i)+flowIcon('flowDown','arrow-down','Позже',i)+flowIcon('flowDelete','x','Убрать из списка',i)}
 </div>`).join('')
 const library=sourceList.length?`<details><summary>Добавить из медиатеки</summary>
  ${sourceList.map(f=>b('flowAdd','plus',f.name,'flat',f.id)).join('')}</details>`:''
 flowPage(0,`<div class="flowOrder stack">${head}<div class="pcBox" id="pcEstimate">Оцениваем длительность…</div>${rows||empty('film','Выбери серии')}${library}
 ${check('flowLocal','Только локальный поиск',flow.localOnly)}
 <small>JetVideo удалит подтверждённые опенинги и эндинги. Спорные фрагменты и повторы можно проверить на следующем шаге.</small></div>`,
 `<span class="spacer"></span>${b('flowScan','scan-search','Найти и вырезать','primary')}`)
 pcEstimate()
 $('#flowLocal').onchange=e=>{flow.localOnly=e.target.checked}
}
async function flowScan(onlySelected){
 if(!flow.rows.length)throw Error('Добавь серии')
 if(!onlySelected){
  delete flow.sample
  delete flow.mounted
  delete flow.burned
  await flowCheckpoint(0)
 }
 const ids=flow.rows.map(row=>row.id)
 const items=await api('mxMedia',{ids})
 if(items.length!==ids.length)throw Error('Обнови список исходных файлов')
 const found=await job('analyze',{ids,ordered:true,localOnly:flow.localOnly,neighbours:ids.length===1||onlySelected})
 const rows=flow.rows.map((row,i)=>{
  if(onlySelected&&i!==flowIndex)return row
  const analysis=found.find(item=>item.id===row.id)
  const spans=analysis?.spans||{}
  if(spans.recap)spans.recap.checked=false
  const parsed=row.name.match(/s(\d+)[ ._-]*e(\d+)/i)
  return {...items[i],spans,notice:analysis?.notice??'Поиск не дал результата. Проверь исходник и укажи границы.',
    episode:row.episode||String(parsed?Number(parsed[2]):i+1),season:row.season||String(parsed?Number(parsed[1]):1)}
 })
 if(!onlySelected)flowIndex=0
 flow.rows=rows
 delete flow.sample
 delete flow.mounted
 delete flow.burned
 await flowCheckpoint(1)
 await flowApply()
}
async function flowApply(){
 const changed=flow.rows.filter(row=>!row.review)
 if(changed.length){
  let output
  try{output=await job('flowReview',{rows:changed})}
  catch(e){flowReview(true);throw e}
  for(const row of changed)Object.assign(row,output.find(item=>item.id===row.id))
 }
 await flowCheckpoint(1,'review')
 flowReview()
}
function flowPlayer(id){
 return `<video id="flowPlayer" controls playsinline preload="metadata" src="video/${esc(id)}"></video>`
}
function flowTrack(row){
 let removed=0
 const cuts=flowIntervals(row)
 return `<div class="flowTrack">${cuts.map(([key,s])=>
  `<span title="${labels[key]}" style="left:${100*s.start/row.duration}%;width:${100*(s.end-s.start)/row.duration}%"></span>`).join('')}</div>
 <div class="bar"><small>Исходник · ${stamp(row.duration)}</small>
 <small>После вырезки · ${stamp(row.kept.reduce((n,s)=>n+s.end-s.start,0))}</small></div>`+
 (cuts.map(([key,s])=>{
  const join=s.start-removed
  removed+=s.end-s.start
  return `<div class="row flowJoin"><div><b>${labels[key]}</b><small>${flowTime(s.start)} – ${flowTime(s.end)}</small></div>
   <span class="spacer"></span>${b('flowSeek','play','Стык '+stamp(join),'',Math.max(0,join-4))}</div>`
 }).join('')||'<p class="warn">Серия целиком. Удалённых отрезков нет.</p>')
}
function flowReview(edit=false){
 const row=flowRow()
 edit=edit||!row.review
 const source=edit?row.view:row.review
 const tabs=choose('Серия','flowEpisode',flow.rows.map((r,i)=>[i,(i+1)+'. '+r.name]),flowIndex)
 const left=`<div class="stack">${flowPlayer(source)}
 ${edit?'<small>Исходник · установи границы по текущему кадру или введи секунды</small>':flowTrack(row)}</div>`
 let controls=''
 if(edit){
  controls=Object.entries(labels).map(([key,title])=>{
   const span=row.spans[key]||{start:0,end:0,checked:false}
   return `<div class="flowSpan stack" data-span="${key}">
    <div class="bar">${check('use'+key,title,span.checked)+b('flowWatch','play','Фрагмент','flat',key)}</div>
    <div class="two">${['start','end'].map((edge,i)=>field(i?'Конец, с':'Начало, с',key+edge,span[edge],'number')+
     b('flowEdge','map-pin',i?'Конец здесь':'Начало здесь','flat',key+edge)).join('')}</div></div>`
  }).join('')
 }else{
  controls=flow.rows.map((r,i)=>{
   const summary=flowIntervals(r).map(([key])=>labels[key]).join(' · ')
   return `<button class="flowStatus ${i===flowIndex?'active':''}" data-act="flowChoose" data-key="${i}">
    ${ic(r.review&&summary?'circle-check':'circle-alert')}<span class="clip">${esc(r.name)}
    <small>${r.review?summary||'Без вырезки':'Требует проверки'}</small></span></button>`
  }).join('')
 }
 const right=`<div class="stack flowSide">${tabs}${row.notice?'<small class="warn">'+esc(row.notice)+'</small>':''}${controls}</div>`
 const actions=edit?
  b('flowCancelEdit','arrow-left','Назад')+b('flowAgain','refresh-cw','Повторить поиск')+'<span class="spacer"></span>'+b('flowApply','scissors','Применить границы','primary'):
  b('flowOrder','arrow-left','Порядок')+b('flowEdit','scissors','Изменить вырезку')+b('flowAgain','refresh-cw','Проверить заново')+
  '<span class="spacer"></span>'+b('flowStyle','arrow-right','Продолжить','primary')
 flowPage(1,`<div class="flowGrid">${left}${right}</div>`,actions)
 $('#flowEpisode').onchange=e=>{flowIndex=+e.target.value;flowReview(edit)}
 const video=$('#flowPlayer')
 if(edit){
  for(const input of all('.flowSpan input[type=number]'))input.step='.001'
  video.onerror=async()=>{
   if(!video.isConnected||row.view!==row.id)return
   try{
    row.view=await job('mxProxy',{id:row.id})
    if(video.isConnected)video.src='video/'+row.view
   }catch(e){error(e)}
  }
 }
}
function flowBounds(){
 const spans={}
 for(const key of Object.keys(labels)){
  spans[key]={checked:on('use'+key),start:num(key+'start'),end:num(key+'end')}
 }
 return spans
}


function flowProject(sample){
 const project=structuredClone(flow.project)
 project.clips=[]
 let remaining=sample?10:Infinity
 for(const row of flow.rows){
  for(const span of row.kept){
   const end=Math.min(row.duration,span.end,span.start+remaining)
   if(end-span.start<.016)continue
   project.clips.push({id:row.id,start:span.start,end,season:row.season,episode:row.episode})
   remaining-=end-span.start
  }
 }
 if(sample)project.sample=true
 return project
}
function flowInvalidate(){
 delete flow.sample
 delete flow.mounted
 delete flow.burned
 flow.step=2
 flowChanged()
 if($('#flowSample')){
  $('#flowSample').innerHTML=empty('clapperboard','Проверь первые 10 секунд','Пример обновится по кнопке «Создать пробу»')
  $('[data-act=flowRender]').disabled=true
  pcEstimate(flow.rows.reduce((t,r)=>t+r.kept.reduce((v,i)=>v+i.end-i.start,0),0))
  icons()
 }
}
function flowStyle(){
 const project=flow.project,l=project.layers
 const file=(role,title)=>`<div class="row flowFile">
  <span class="clip"><small>${title}</small>${esc(flow[role]||'Выбрать файл')}</span>
  ${role==='loop'?b('flowBalls','shuffle',l.loop.ballOrder?'Перемешать':'Сгенерировать','pine'):''}
  ${b('flowFile','folder-open','','',role)}
  ${l[role].id?b('flowClear','x','','flat',role):''}</div>`
 const text=(key,title)=>`<label>${title}<textarea rows="2" maxlength="400" id="flow_${key}">${esc(l[key].text)}</textarea></label>`
 const right=choose('Пресет','flowPreset',[['duo','Серия + луп'],['wide','Крупная серия'],['custom','Мой пресет']],project.mode)+
  file('bg','Фон')+file('loop','Луп · без звука')+text('title','Верхний текст')+text('label','Нижний текст · {season} и {episode}')+
  '<h3>Нумерация</h3>'+flow.rows.map((row,i)=>`<div class="row flowNumbers">
    <span class="clip" title="${esc(row.name)}">${esc(row.name)}</span>
    ${field('Сезон','fs'+i,row.season)+field('Серия','fe'+i,row.episode)}</div>`).join('')
 const sample=flow.sample?flowPlayer(flow.sample.id):empty('clapperboard','Проверь первые 10 секунд','Выбери файлы и создай пробу перед монтажом')
 const duration=flow.rows.reduce((total,r)=>total+r.kept.reduce((sum,i)=>sum+i.end-i.start,0),0)
 flowPage(2,`<div class="flowGrid">
  <div class="stack flowPreview"><div id="flowSample">${sample}</div>
  <div class="bar"><small>${flow.rows.length} сер. · ${stamp(duration)} · 1080 × 1920 · 60 fps</small>${b('flowSample','play','Создать пробу')}</div><div class="pcBox" id="pcEstimate">Оцениваем длительность…</div></div>
  <div class="stack flowSide">${right}</div></div>`,
  b('flowBackReview','arrow-left','Склейки')+'<span class="spacer"></span>'+b('flowRender','clapperboard','Смонтировать','primary'))
 pcEstimate(duration)
 $('[data-act=flowRender]').disabled=!flow.sample
 for(const key of ['title','label']){
  $('#flow_'+key).oninput=e=>{
   l[key].text=e.target.value
   l[key].visible=!!e.target.value.trim()
   flowInvalidate()
  }
 }
 flow.rows.forEach((row,i)=>{
  for(const [prefix,key] of [['fs','season'],['fe','episode']]){
   $('#'+prefix+i).oninput=e=>{row[key]=e.target.value.slice(0,40);flowInvalidate()}
  }
 })
 $('#flowPreset').onchange=async e=>{
  const mode=e.target.value
  try{
   if(mode==='custom'){
    const saved=await api('mxLoad',{slot:'preset'})
    if(!saved)throw Error('Сначала сохрани свой пресет в видеоредакторе')
    if(saved.missing.length)throw Error('Перемещены файлы пресета • '+saved.missing.join(', '))
    const layers=saved.project.layers
    flow.project={...saved.project,clips:[],mode}
    for(const role of ['bg','loop'])flow[role]=saved.items.find(m=>m.id===layers[role].id)?.name
    layers.loop.mute=true
   }else{
    const next=mxTemplate(mode)
    for(const role of ['title','label'])next.layers[role].text=l[role].text
    for(const role of ['loop','bg'])if(l[role].id)next.layers[role].id=l[role].id
    if(l.loop.ballOrder)Object.assign(next.layers.loop,{ballOrder:l.loop.ballOrder,zoom:1,panX:50,panY:50})
    flow.project=next
   }
   flowInvalidate();flowStyle()
  }catch(err){e.target.value=project.mode;error(err)}
 }
}
async function flowRender(sample){
 const project=flowProject(sample)
 if(!sample&&!flow.sample)throw Error('Сначала создай пробу')
 if(!project.layers.main.visible)throw Error('В пресете скрыта основная дорожка')
 if(!project.layers.bg.id||!project.layers.loop.id)throw Error('Выбери фон и добавь луп из файла или сгенерируй его')
 await flowSave()
 const now=performance.now()
 const result=await job('renderMontage',{project})
 if(sample){
  result.pcSpeed=Math.min(10,flow.rows.reduce((sum,r)=>sum+r.kept.reduce((t,i)=>t+i.end-i.start,0),0))*1000/Math.max(1,performance.now()-now)
  flow.sample=result
  flowStyle()
  $('#flowPlayer').play().catch(()=>{})
  return
 }
 flow.mounted=result
 delete flow.burned
 await flowCheckpoint(3,'mount')
 flowResult()
}
function flowResult(){
 const done=flow.step===5
 const output=done?flow.burned:flow.mounted
 const left=done?b('flowSub','arrow-left','Изменить субтитры'):b('flowSettings','arrow-left','Изменить монтаж')
 flowPage(done?4:3,`<div class="flowResult stack">${flowPlayer(output.id)}
  <div class="bar"><strong>${esc(output.name)}</strong><small>${size(output.size)}</small></div></div>`,
  left+'<span class="spacer"></span>'+(done?b('flowExport','download','Экспорт и нарезка','primary'):b('flowSub','arrow-right','Продолжить к субтитрам','primary')))
}
async function flowSub(){
 await flowCheckpoint(4)
 S=await api('state')
 clipId=flow.mounted.id
 await subtitlePanel(true)
}
function flowSubtitleControls(){
 drawer.querySelector('h2').textContent='Автомонтаж · Субтитры'
 const bar=document.createElement('div')
 bar.id='flowSub'
 bar.innerHTML=flowHeading(4)+`<div class="actions">${b('flowMountBack','arrow-left','К монтажу','flat')}
  <span class="spacer"></span>${b('flowTranscribe','captions','Распознать и наложить','pine')}</div>`
 drawer.querySelector('.stack').prepend(bar)

 icons()
}
async function flowBurned(result){
 flow.burned=result
 await flowCheckpoint(5,'burn')
 flowResult()
}
function flowSplit(){
 const prefs=flow.split||{length:'00:02:00',start:1,template:'часть {part}',fast:true}
 flowPage(5,`<div class="flowOrder stack">
  <h3>${esc(flow.burned.name)}</h3>
  <div class="two">${field('Длина части · ЧЧ:ММ:СС','flowDuration',prefs.length)+field('Начать с номера','flowFirst',prefs.start,'number')}</div>
  ${field('Шаблон имени','flowTemplate',prefs.template)}
  ${check('flowFast','Быстро по ключевым кадрам',prefs.fast)}
  <small>Полное видео сохранено в JetVideo Data/Экспорт. Последний короткий фрагмент тоже попадёт в выбранную папку. Для точной длины отключи быструю нарезку.</small>
  <div class="row flowFile"><span class="clip" id="flowDestination">${esc(flow.destination||'Папка для частей')}</span>
  ${b('flowDestination','folder','Выбрать папку')}</div></div>`,
  b('flowSubBack','arrow-left','Проверить видео')+'<span class="spacer"></span>'+b('flowSplit','scissors','Нарезать','primary'))
}
function flowDone(){
 flowPage(5,empty('circle-check','Нарезка завершена','Готово частей · '+flow.count)+'<p class="flowPath">'+esc(flow.destination)+'</p>',
  b('flowNew','plus','Новый проект')+'<span class="spacer"></span>'+b('flowShow','folder-open','Открыть папку','primary'))
}
async function flowResume(){
 await flowSaving.catch(()=>{})
 const saved=await api('flowLoad')
 if(!saved)throw Error('Сохранённого проекта нет')
 flow=saved.state
 flowIndex=0
 S=await api('state')
 delete flow.sample
 if(flow.step===0)return flowOrder()
 if(flow.step===1)return flowReview()
 if(flow.step===2)return flowStyle()
 if(flow.step===4)return flowSub()
 if(flow.step===6){delete flow.destination;return flowSplit()}
 if(flow.step===7)return flowDone()
 flowResult()
}


async function flowAction(a,k){
 if(busyOp||flowBusy)return
 flowBusy=true
 try{
  const player=$('#flowPlayer')
  if(player){player.pause();player.ontimeupdate=null}
  if($('#problem'))$('#problem').textContent=''
  switch(a){
  case 'flowOpen':{
   $('#player')?.pause()
   await flowSaving.catch(()=>{})
   S=await api('state')
   drawer.addEventListener('close',()=>{
    if(page==='editor'&&!drawer.open)refresh('editor').catch(error)
   },{once:true})
   if(S.autoDraft){
    return modal('Автомонтаж',b('flowResume','history','Продолжить сохранённый проект','primary')+b('flowNew','plus','Начать из медиатеки')+'<small>Поиск заставок в новом проекте заменит последний черновик автомонтажа.</small>')
   }
   return flowNew()
  }
  case 'flowResume':return await flowResume()
  case 'flowNew':return flowNew()
  case 'flowOrder':flowIndex=0;flowOrder();return
  case 'flowPick':case 'flowFolder':case 'flowDropped':{
   const ids=a==='flowDropped'?k:await api(a==='flowPick'?'flowPick':'flowFolderPick')
   S=await api('state')
   for(const id of ids){
    const file=S.library.find(f=>f.id===id)
    if(file&&!flow.rows.some(r=>r.id===id))flow.rows.push({...file,spans:{}})
   }
   return flowOrder()
  }
  case 'flowAdd':flow.rows.push({...S.library.find(f=>f.id===k),spans:{}});return flowOrder()
  case 'flowUp':case 'flowDown':{
   const other=+k+(a==='flowUp'?-1:1)
   if(flow.rows[other])[flow.rows[k],flow.rows[other]]=[flow.rows[other],flow.rows[k]]
   return flowOrder()
  }
  case 'flowDelete':flow.rows.splice(+k,1);return flowOrder()
  case 'flowScan':return await flowScan(false)
  case 'flowAgain':return await flowScan(true)
  case 'flowSeek':player.currentTime=+k;return await player.play()
  case 'flowWatch':{
   const s=flowBounds()[k]
   if(!(s.start>=0&&s.end>s.start&&s.end<=flowRow().duration+.1))throw Error('Укажи начало и конец фрагмента')
   player.currentTime=s.start
   player.ontimeupdate=()=>{if(player.currentTime>=s.end){player.pause();player.ontimeupdate=null}}
   return await player.play()
  }
  case 'flowEdge':$('#'+k).value=player.currentTime.toFixed(3);return
  case 'flowChoose':flowIndex=+k;return flowReview()
  case 'flowEdit':return flowReview(true)
  case 'flowCancelEdit':return flowRow().review?flowReview():flowOrder()
  case 'flowApply':{
   const row=flowRow(),spans=flowBounds()
   const before=flowIntervals({...row,spans})
   let end=0
   for(const [,s] of before){
    if(!(s.start>=end&&s.end>s.start&&s.end<=row.duration+.05))throw Error('Границы выходят за пределы видео или пересекаются')
    end=s.end
   }
   row.spans=spans
   row.notice=''
   delete flow.mounted
   delete flow.burned
   delete row.review
   delete flow.sample
   await flowCheckpoint(1)
   return await flowApply()
  }
  case 'flowStyle':
   const incomplete=flow.rows.findIndex(row=>!row.review)
   if(incomplete>=0){flowIndex=incomplete;flowReview(true);throw Error('Проверь границы этой серии')}
   if(!flow.styled){
    flow.project.layers.title.text=flow.rows[0].name.replace(/\.[^.]+$/,'').replace(/[ ._-]*s\d+e\d+.*$/i,'').replaceAll('_',' ')
    flow.styled=true
   }
   await flowCheckpoint(2)
   return flowStyle()
  case 'flowBackReview':await flowCheckpoint(1);return flowReview()
  case 'flowBalls':{
   const {media,options}=await generateBalls(flow.project.layers.loop)
   Object.assign(flow.project.layers.loop,options)
   flow.loop=media.name
   flowInvalidate();flowStyle()
   toast('Шарики · смена сцены каждые 12 секунд')
   return
  }
  case 'flowFile':{
   const media=await api('pickMontage')
   if(!media.length)return
   if(media.length!==1||media[0].kind!==(k==='bg'?'image':'video'))throw Error(k==='bg'?'Выбери одну картинку':'Выбери один видеофайл')
   delete flow.project.layers[k].ballOrder
   Object.assign(flow.project.layers[k],{id:media[0].id,visible:true,offset:0})
   flow[k]=media[0].name
   flowInvalidate()
   return flowStyle()
  }
  case 'flowClear':delete flow.project.layers[k].ballOrder;delete flow.project.layers[k].id;delete flow[k];flowInvalidate();return flowStyle()
  case 'flowSample':return await flowRender(true)
  case 'flowRender':return await flowRender(false)
  case 'flowSettings':await flowCheckpoint(2);return flowStyle()
  case 'flowMountBack':$('#screen').pause();await persist(true);await flowCheckpoint(3);return flowResult()
  case 'flowSub':return await flowSub()
  case 'flowTranscribe':{
   if(subtitles.cues.length&&!confirm('Распознать заново и заменить текущие фразы?'))return
   const v=$('#screen')
   v.pause()
   const cues=await job('speech',{id:subtitles.id,model:val('model'),device:val('device'),language:val('language')})
   if(!cues.length)throw Error('Речь не найдена. Проверь язык или импортируй SRT.')
   subtitles.cues=cues
   listCues()
   await persist(true)
   return await editorAction('fxBurn')
  }
  case 'flowExport':
   await flowCheckpoint(6,'split')
   return flowSplit()
  case 'flowSubBack':await flowCheckpoint(5);return flowResult()
  case 'flowDestination':{
   const path=await api('pickPath')
   if(path){flow.destination=path;$('#flowDestination').textContent=path}
   return
  }
  case 'flowSplit':{
   if(!flow.destination)throw Error('Выбери папку для готовых частей')
   flow.split={length:val('flowDuration'),start:val('flowFirst'),template:val('flowTemplate'),fast:on('flowFast')}
   if(!flow.split.template.includes('{part}'))throw Error('Добавь {part} в шаблон имени')
   if(!/^\d+$/.test(flow.split.start)||+flow.split.start<1)throw Error('Проверь первый номер')
   if((await api('state')).resume&&!confirm('Заменить прогресс незавершённой нарезки?'))return
   await flowSave()
   flow.count=await job('split',{...flow.split,ids:[flow.burned.id],destination:flow.destination})
   await flowCheckpoint(7,'done')
   S=await api('state')
   return flowDone()
  }
  case 'flowShow':return await api('flowFolder',{target:flow.destination})
  }
 }catch(e){
  if(['flowScan','flowAgain','flowRender','flowTranscribe','flowSplit'].includes(a))await flowNotify('error')
  throw e
 }finally{flowBusy=false}
}

