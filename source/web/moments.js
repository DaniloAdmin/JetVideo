'use strict'
let momentSession
const momentModes = {mix:'Смешанный',action:'Экшен',story:'Сюжет',humor:'Юмор'}
function momentTime(t){
 const ms=Math.round(t*1000)
 return [Math.floor(ms/3600000),Math.floor(ms/60000)%60,Math.floor(ms/1000)%60]
  .map(n=>String(n).padStart(2,'0')).join(':')+'.'+String(ms%1000).padStart(3,'0')
}
function momentSeconds(value){
 const fields=value.trim().replace(',','.').split(':')
 if(!/^(?:\d+:){0,2}\d+(?:\.\d{1,3})?$/.test(fields.join(':'))||fields.slice(1).some(t=>+t>=60))return NaN
 return fields.reduce((v,n)=>v*60+Number(n),0)
}
function openMoments(){
 if(momentSession?.id===clipId)return showMoments(momentSession)
 momentSetup()
}
function momentSetup(){
 const id=clipId
 const prev=momentSession?.id===id?momentSession:null
 modal('Найти моменты',`<div class="stack momentSetup">
 <div class="row">${thumb(clipNow())}<strong class="clip">${esc(clipNow().name)}</strong></div>
 ${b('fxFilm','film','Фильм · целые сцены до 5 минут')}
 ${choose('Примерная длина фрагмента','momLength',['20','40','60','90'].map(s=>[s,s+' секунд']),String(prev?.length||40))}
 ${check('momSpeech','Учитывать диалоги',prev?.speech??true)}
 <small>Сначала используем черновик субтитров. Если он пустой, локальный Whisper распознает речь. Без диалогов доступны динамичные сцены.</small>
 ${check('momCatalog','Уточнить сезон в TVmaze по названию',prev?.catalog??false)}
 <small>В каталог отправляется только распознанное название сериала.</small>
 <button class="primary">${ic('scan-search')}Найти моменты</button>
 ${prev?'<button id="momBack">Вернуться к подборке</button>':''}
 </div>`)
 if(prev)$('#momBack').onclick=()=>showMoments(prev)
 const start=$('.momentSetup .primary')
 start.onclick=async()=>{
  if(busyOp)return
  const opts={id,length:num('momLength'),speech:on('momSpeech'),catalog:on('momCatalog')}
  $('.momentSetup').inert=true
  try{
   await searchMoments(opts)
  }catch(e){$('.momentSetup').inert=false;error(e)}
 }
}
async function searchMoments(opts){
 const result=await job('moments',opts)
 const shared=new Map()
 for(const rows of Object.values(result.groups)){
  rows.forEach((row,index)=>{
   const key=row.start+'-'+row.end
   if(!shared.has(key))shared.set(key,row)
   rows[index]=shared.get(key)
  })
 }
 momentSession={...opts,...result,mode:'mix',index:0}
 showMoments(momentSession)
}
function momentContext(row,edge,duration){
 const at=row[edge]
 return [Math.max(0,at-5),Math.min(duration,at+5)]
}
function momentConflict(row,other){
 return other!==row&&Math.min(row.end,other.end)-Math.max(row.start,other.start)>.8*Math.min(row.end-row.start,other.end-other.start)
}
function showMoments(session){
 const {id,groups,duration}=session
 const modes=Object.entries(momentModes).filter(([k])=>groups[k]?.length)
 bench(session.film?'Сцены фильма':'Моменты серии',
  `<div class="bar"><strong id="momName" class="clip"></strong><small id="momOrigin"></small></div>
  ${preview(id)}
  <div class="bar"><span id="momClock"></span><small id="momSpan"></small></div>
  <input type="range" id="momSeek" step="0.01" aria-label="Перемотка сцены">
  <div class="two momTimes">${field('Начало','momStart','')+field('Конец','momEnd','')}
  <button id="momIn">Начать отсюда</button><button id="momOut">Закончить здесь</button></div>
  <div class="two"><button id="momBefore">Начало ±5 с</button><button id="momAfter">Конец ±5 с</button></div>
  <div class="row"><button id="momPlay" class="pine">${ic('play')}С начала</button>
  <button id="momTail">Последние 3 с</button><button id="momReset" class="flat">Сбросить</button></div>`,
  `<div class="bar"><small>${esc(session.note)}</small><button id="momAgain" class="flat">${ic('settings-2')}Поиск</button></div>
  <div class="momModes">${modes.map(([k,v])=>`<button data-mode="${k}">${v}</button>`).join('')}</div>
  <div id="momList"></div>
  <div class="momSend stack"><small id="momSummary"></small><button class="primary" id="momCut"></button></div>
  <details id="momLookup"><summary>Уточнить аниме по кадрам</summary>
  <small>Отправить до трёх уменьшенных кадров на trace.moe и запросить название по ID в AniList. Результат приблизительный.</small>
  <button id="momOnline">Отправить кадры и найти</button></details>`)
 const video=$('#screen'), seek=$('#momSeek'), list=$('#momList')
 $('#momLookup').hidden=!!session.film
 video.closest('.workbench').classList.add('momBench')
 let contextEnd=null
 const rows=()=>groups[session.mode]
 const currentRow=()=>rows()[session.index]
 const chosen=()=>Array.from(new Set(Object.values(groups).flat())).filter(x=>x.selected)
 function identity(){
  const item=session.identity
  const season=item.season?'Сезон '+item.season:item.episode&&item.title?'Сезон не указан':''
  const name=[item.title,season,item.episode?'Серия '+item.episode:'',item.episodeName].filter(Boolean).join(' · ')
  $('#momName').textContent=name||clipNow().name
  $('#momName').title=name
  $('#momOrigin').textContent=item.origin||'Без метаданных'
  if(item.origin==='TVmaze')$('#momOrigin').title='Данные о серии · TVmaze.com · CC BY-SA'
 }
 identity()
 $('#momOnline').onclick=async()=>{
  video.pause()
  try{
   session.identity=await job('moments',{id,online:true})
   identity()
   $('#momLookup').open=false
   $('#problem').textContent=''
  }catch(e){error(e)}
 }
 $('#momAgain').onclick=()=>{video.pause();session.film?filmPanel():momentSetup()}
 function summary(){
  const n=chosen().length
  all('.momModes button').forEach(btn=>{
   const key=btn.dataset.mode
   const count=groups[key].filter(x=>x.selected).length
   btn.textContent=momentModes[key]+(count?' · '+count:'')
  })
  $('#momCut').disabled=!n
  $('#momCut').textContent=n?'Нарезать выбранные · '+n:'Отметь моменты для нарезки'
  $('#momSummary').textContent=(session.film?'По порядку в фильме':'По порядку в серии')+' · с № '+cut.start+' · '+cut.template+(banners.inserts.length?' · с баннерами':'')
 }
 function updateBounds(){
  const x=currentRow()
  $('#momSpan').title=x.caution?'Сцена могла выйти за предел длины или прерваться на реплике. Проверь начало и конец.':''
  $('#momStart').value=momentTime(x.start)
  $('#momEnd').value=momentTime(x.end)
  $('#momSpan').textContent='Длина · '+(x.end-x.start).toFixed(1)+' с'
  seek.min=Math.max(0,x.start-12)
  seek.max=Math.min(duration,x.end+12)
  const pct=t=>(t-Number(seek.min))/(seek.max-seek.min)*100+'%'
  seek.style.setProperty('--in',pct(x.start))
  seek.style.setProperty('--out',pct(x.end))
  seek.value=video.currentTime
  list.children[session.index].querySelector('strong').textContent=stamp(x.start)+' – '+stamp(x.end)
 }
 function select(index){
  video.pause()
  contextEnd=null
  session.index=index
  const row=currentRow()
  row.original??={start:row.start,end:row.end}
  Array.from(list.children).forEach((el,i)=>el.classList.toggle('active',index===i))
  updateBounds()
  video.currentTime=row.start
  $('#problem').textContent=''
 }
 function draw(){
  all('.momModes button').forEach(btn=>{
   btn.classList.toggle('on',btn.dataset.mode===session.mode)
   btn.onclick=()=>{session.mode=btn.dataset.mode;session.index=0;list.scrollTop=0;draw()}
  })
  list.innerHTML=rows().map((x,i)=>`<div class="momRow">
  <input type="checkbox" aria-label="Вырезать момент ${i+1}" ${x.selected?'checked':''}>
  <button><span class="bar"><strong></strong><small>${x.caution?'Проверь границы':esc(x.reason)}</small></span>
  ${x.quote?`<span class="clip">${esc(x.quote)}</span>`:''}</button></div>`).join('')
  Array.from(list.children).forEach((el,i)=>{
   el.querySelector('strong').textContent=stamp(rows()[i].start)+' – '+stamp(rows()[i].end)
   el.querySelector('button').onclick=()=>select(i)
   el.querySelector('input').onchange=e=>{
    const x=rows()[i]
    if(e.target.checked&&chosen().some(y=>momentConflict(x,y))){
     e.target.checked=false
     return error(Error('Похожий фрагмент уже отмечен. Проверь выбор в других режимах.'))
    }
    x.selected=e.target.checked
    $('#problem').textContent=''
    summary()
   }
  })
  summary()
  select(session.index)
 }
 function edit(start,end,position){
  video.pause()
  if(!(start>=0&&end<=duration+.001&&end-start>=.5)){
   updateBounds()
   return error(Error('Проверь время. Минимальная длина момента — 0,5 с.'))
  }
  const row=currentRow()
  if(row.selected&&chosen().some(other=>other!==row&&momentConflict({start,end},other))){
   updateBounds()
   return error(Error('После правки момент почти совпадёт с другим выбранным отрывком. Сними одну отметку.'))
  }
  contextEnd=null
  Object.assign(row,{start,end})
  updateBounds()
  video.currentTime=position
  $('#problem').textContent=''
 }
 $('#momStart').onchange=e=>{const a=momentSeconds(e.target.value);edit(a,currentRow().end,a)}
 $('#momEnd').onchange=e=>{const z=momentSeconds(e.target.value);edit(currentRow().start,z,Math.max(currentRow().start,z-3))}
 $('#momIn').onclick=()=>edit(video.currentTime,currentRow().end,video.currentTime)
 $('#momOut').onclick=()=>edit(currentRow().start,video.currentTime,video.currentTime)
 $('#momReset').onclick=()=>{const x=currentRow().original;edit(x.start,x.end,x.start)}
 function play(t,limit=null){
  contextEnd=limit
  video.currentTime=t
  video.play().catch(error)
 }
 $('#momPlay').onclick=()=>play(currentRow().start)
 $('#momBefore').onclick=()=>play(...momentContext(currentRow(),'start',duration))
 $('#momAfter').onclick=()=>play(...momentContext(currentRow(),'end',duration))
 $('#momTail').onclick=()=>play(Math.max(currentRow().start,currentRow().end-3))
 seek.oninput=()=>{video.pause();contextEnd=+seek.value>=currentRow().end?Number(seek.max):null;video.currentTime=+seek.value}
 function clock(){
  if(!video.isConnected)return
  const x=currentRow()
  $('#momClock').textContent=momentTime(video.currentTime)
  seek.value=video.currentTime
  const stop=contextEnd??x.end
  if(!video.paused&&video.currentTime>=stop){
   video.pause()
   contextEnd=null
   video.currentTime=stop
  }
 }
 video.ontimeupdate=clock
 video.onplay=()=>{
  if(video.currentTime>=(contextEnd??currentRow().end)){contextEnd=null;video.currentTime=currentRow().start}
  const step=()=>{if(!video.paused&&video.isConnected){clock();requestAnimationFrame(step)}}
  step()
 }
 drawer.addEventListener('close',()=>video.pause(),{once:true})
 $('#momCut').onclick=async()=>{
  const moments=chosen().map(({start,end})=>({start,end})).sort((a,b)=>a.start-b.start)
  if(!moments.length||busyOp)return
  video.pause()
  $('#momCut').disabled=true
  try{
   if((await api('state')).resume&&!confirm('Заменить сохранённый прогресс предыдущей нарезки?'))return
   const n=await job('split',{...cut,...banners,ids:[id],length:'00:01:00',fast:false,moments})
   await finish('Готово · '+n+' в папке «Экспорт»')
  }catch(e){
   error(e)
  }finally{
   if(video.isConnected)summary()
  }
 }
 draw()
 clock()
}
