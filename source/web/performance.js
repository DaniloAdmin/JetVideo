'use strict'
let pcReport=null,pcChoice={},pcBusy=false
const pcButton=$('#pcTest')
function pcDisplay(){
 const p=pcReport
 const row=(key,value)=>'<div class="pcLine"><span>'+esc(key)+'</span><strong>'+esc(value)+'</strong></div>'
 const ram=(total,free)=>total==null?'нет данных':(free==null?'':free+' из ')+total+' ГиБ'
 let body=''
 if(pcBusy)body='<progress></progress><p>Проверяем оборудование и обрабатываем тестовый ролик. Можно закрыть панель. Обработка файлов станет доступна после проверки.</p>'
 else if(!p)body='<p>Тест проверяет кодеки на синтетическом видео. Личные файлы не используются.</p>'
 else{
 const rec=p.suggest
 body='<small>Замер · '+esc(p.stamp)+' · свободно на момент теста</small>'+
 row('Процессор',p.cpu.trim())+row('ОЗУ',ram(p.ram,p.available))+
 (p.cards.map(card=>row('Видеокарта',card.name)+row('Видеопамять',ram(card.total,card.free))).join('')||row('Видеокарта','нет данных'))+
 row('Свободно · '+p.drive,p.space+' ГиБ')+
 '<h3>Ускорение</h3>'+Object.entries(p.modes).map(([key,v])=>row(key,v)).join('')+
 '<small>CUDA проверяется с Whisper Base. Тест видео использует H.264. AMF и Quick Sync проверяются только для справки. Недоступность в текущей сборке не исключает поддержку картой.</small>'+
 row('1080 × 1920 · 60 fps',p.speed?p.encoder+' · '+Math.round(p.speed*60)+' кадр/с':'нет замера')+
 '<div class="pcBox"><h3>Рекомендуем для субтитров</h3><p>Whisper '+esc(rec.model)+' · '+esc(rec.device.toUpperCase())+' · '+(rec.nvenc?'NVENC':'CPU')+'</p><small>Монтаж выбирает кодировщик автоматически. Рекомендации учитывают установленные модели и запас памяти.</small></div>'+
 '<div class="actions"><button class="primary" id="pcApply">Применить</button><button id="pcDefault">Сбросить выбор</button></div>'
 }
 modal('Производительность ПК','<div id="pcBody" class="stack">'+body+(pcBusy?'':'<button id="pcAgain">Запустить тест</button>')+'</div>')
 if($('#pcAgain'))$('#pcAgain').onclick=pcRun
 async function save(enabled){
  try{pcChoice=await api('pcApply',{enabled});drawer.close();toast(enabled?'Настройки применятся при открытии субтитров':'Выбор сброшен')}catch(e){error(e)}
 }
 if($('#pcApply')){
  $('#pcApply').onclick=()=>save(true)
  $('#pcDefault').onclick=()=>save(false)
 }
}
async function pcRun(){
 if(pcBusy)return
 pcBusy=true;pcButton.classList.add('pcActive')
 if(!drawer.open||$('#pcBody'))pcDisplay()
 let failure=''
 try{pcReport=await api('pcTest')}catch(e){failure=e.message}
 pcBusy=false;pcButton.classList.remove('pcActive')
 if($('#pcEstimate')&&flow?.step===0)pcEstimate()
 if($('#pcBody'))pcDisplay()
 else if(!failure)toast('Проверка завершена · результаты в «Производительность ПК»')
 if(failure)toast(failure)
}
async function pcStart(){
 try{
 pcReport=await api('pcState')
 pcChoice=await api('pcChoice')
 if(!pcReport&&!S.watch.length){
  await new Promise(resolve=>setTimeout(resolve,1200))
  if(!pcBusy&&!pcReport&&!drawer.open&&!poll.watch?.length&&!poll.cut&&!busyOp)await pcRun()
 }
 }catch(e){toast('Проверка ПК недоступна · '+e.message)}
}
pcButton.onclick=async()=>{
 if(pcBusy)return pcDisplay()
 try{pcReport=await api('pcState');pcDisplay()}catch(e){error(e)}
}
async function pcEstimate(duration=0){
 const el=$('#pcEstimate')
 if(!el)return
 if(!flow.rows.length){el.hidden=true;return}
 try{
 const result=await api('pcEstimate',{ids:duration?[]:flow.rows.map(r=>r.id)})
 if(!el.isConnected)return
 const sec=duration||result.seconds
 const sample=duration&&flow.sample?.pcSpeed
 const rate=sample||pcReport?.speed
 const min=sec/60/rate
 const space=Math.ceil(sec*(duration?0.006:0.008)+2)
 const text=rate?'≈ '+Math.max(1,Math.floor(min*.75))+'–'+Math.max(2,Math.ceil(min*1.65))+' мин':'нет замера скорости'
 el.innerHTML='<strong>Монтаж · '+text+'</strong> · запас на диске ≈ '+space+' ГиБ · свободно '+result.space+' ГиБ'+
 (result.space<space?'<div style="color:var(--err)">Свободного места меньше рекомендуемого запаса</div>':'')+
 '<small>Оценка '+(sample?'по пробе проекта':'по тесту ПК')+' для 1080p60. Время без поиска, распознавания речи и нарезки. Место с учётом промежуточных копий, зависит от битрейта.</small>'
 }catch(e){el.textContent='Оценка недоступна · '+e.message}
}
