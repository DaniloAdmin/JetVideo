'use strict';
function startUpdates(current, automatic, installed) {
 const button=$('#updates')
 const note=document.createElement('section')
 note.id='updateNote'
 note.hidden=true
 document.body.append(note)
 let latest=null,ready=false,working=false
 function label(){
  button.textContent=latest?'Обновление · '+latest.version:'JetVideo Next · '+current
  button.classList.toggle('available',!!latest)
 }
 function show(title,body,action='',fn=null){
  note.innerHTML='<div class="bar"><strong>'+esc(title)+'</strong><span class="spacer"></span><button class="flat" aria-label="Закрыть">×</button></div><p>'+esc(body)+'</p>'
  note.querySelector('button').onclick=()=>note.hidden=true
  if(action){
   const row=document.createElement('div')
   row.className='actions'
   for(const [title,handler] of [[action,fn],['Позже',()=>note.hidden=true]]){
    const el=document.createElement('button')
    el.textContent=title
    if(handler===fn)el.className='primary'
    el.onclick=handler
    row.append(el)
   }
   note.append(row)
  }
  note.hidden=false
 }
 function offer(){
  if(latest.manual)return show('Доступна версия '+latest.version,'Для этой версии нужен полный установщик.','Открыть GitHub',()=>api('updatePage'))
  if(ready)return show('Обновление готово','Сохрани изменения. JetVideo закроется и откроется снова. Профили, настройки и модели останутся на месте.','Установить и перезапустить',restart)
  show('Доступна версия '+latest.version,'Установлена '+current+'. Загрузка с GitHub · '+size(latest.size)+'. Можно продолжать работу.','Скачать обновление',download)
 }
 async function check(silent){
  if(working)return
  working=true
  if(!silent)show('Проверяем обновления…','JetVideo Next · '+current)
  try{
   const state=await api('updateCheck')
   latest=state.latest;ready=state.ready;label()
   if(latest && (!silent || !drawer.open))offer()
   else if(!silent && !latest)show('Новых обновлений нет','JetVideo Next · '+current)
  }catch(e){if(!silent)show('GitHub недоступен','Проверь подключение к интернету и повтори проверку.','Повторить',()=>check(false))}
  finally{working=false}
 }
 async function download(){
  if(working)return
  working=true
  show('Загружаем обновление','0 %')
  const p=note.querySelector('p')
  const timer=setInterval(async()=>{try{p.textContent=(await api('updateProgress'))+' % · '+size(latest.size)}catch{}},450)
  try{ready=await api('updateDownload');offer()}
  catch(e){show('Не удалось скачать обновление',e.message,'Повторить',download)}
  finally{working=false;clearInterval(timer)}
 }
 async function restart(){
  if(working)return
  try{
   if(drawer.open||busyOp||flowBusy||pcBusy||poll.cut||poll.watch?.length)throw Error('Заверши активные задачи, останови WATCH и закрой панели настроек.')
   working=true
   await api('updateInstall')
   show('Перезапускаем JetVideo…','Устанавливаем версию '+latest.version)
  }catch(e){working=false;show('Установка отложена',e.message,'Повторить',restart)}
 }
 label()
 button.onclick=()=>{if(working)note.hidden=false;else if(latest)offer();else check(false)}
 if(installed)show('JetVideo обновлён','Установлена версия '+current)
 if(automatic){
  setTimeout(()=>check(true),4000)
  setInterval(()=>{if(!latest)check(true)},12*60*60*1000)
 }
}
