'use strict'
let filmDraft
function filmPanel(){
 const id=clipId
 if(filmDraft?.id!==id)filmDraft={id,rows:[],length:300,speech:true}
 const draft=filmDraft
 const rows=draft.rows
 const hasResult=momentSession?.id===id&&momentSession.film
 bench('Фильм · сцены и титры',
  `<strong style="overflow-wrap:anywhere">${esc(clipNow().name)}</strong>${preview(id)}
   <div class="bar"><span id="filmTime">00:00:00</span><button id="filmAdd">${ic('plus')}Вставка с этой позиции</button></div>
   <div class="two">${choose('Предел для одной сцены','filmLimit',[['300','5 минут'],['240','4 минуты'],['180','3 минуты'],['120','2 минуты'],['90','90 секунд'],['60','1 минута']],String(draft.length))}
   ${check('filmSpeech','Учитывать диалоги',draft.speech)}</div>
   <small>Длина каждой сцены зависит от смен планов и пауз. Для диалогов используется черновик субтитров или локальный Whisper.</small>
   <button class="primary" id="filmFind">${ic('scan-search')}Найти сцены</button>
   ${hasResult?'<button id="filmBack">Вернуться к подборке</button>':''}`,
  `<div class="bar"><h3>Исключить из фильма</h3><span id="filmCount"></span></div>
   <button id="filmScan">${ic('scan-line')}Проверить заставки, вставки и титры</button>
   <small>Отметь лишние фрагменты. Поиск пропустит их в исходнике. Для сохранения фильма целиком без них выбери «Вырезать в копию».</small>
   <div id="filmRows" class="stack"></div>
   <button id="filmTrim" class="pine">${ic('scissors')}Вырезать в копию</button>`)
 const v=$('#screen'), box=$('#filmRows')
 let stopAt=null
 const checked=()=>rows.filter(r=>r.checked)
 function count(){
  $('#filmCount').textContent='Отмечено · '+checked().length
  $('#filmTrim').disabled=!checked().length
 }
 function draw(){
  box.innerHTML=rows.map((r,i)=>`<section class="filmCut stack">
   <div class="bar"><label class="row"><input type="checkbox" ${r.checked?'checked':''}>${esc(r.label)}</label>
   <button class="flat" title="Убрать из списка">${ic('x')}</button></div>
   <div class="two">${field('С','filmA'+i,momentTime(r.start))+field('До','filmB'+i,momentTime(r.end))}</div>
   <div class="actions"><button>Начать здесь</button><button>Закончить здесь</button><button>${ic('play')}Проверить</button></div>
  </section>`).join('')||`<small>${draft.scanned?'Эпизодов для удаления не найдено. Можно добавить отрезок вручную.':'Можно сразу искать сцены или сначала проверить фильм.'}</small>`
  Array.from(box.children).slice(0,rows.length).forEach((el,i)=>{
   const r=rows[i]
   el.querySelector('input').onchange=e=>{r.checked=e.target.checked;count()}
   const [remove,begin,end,play]=el.querySelectorAll('button')
   remove.onclick=()=>{rows.splice(i,1);draw()}
   function change(key,value){
    const input=key==='start'?$('#filmA'+i):$('#filmB'+i)
    const valid=Number.isFinite(value)&&value>=0&&value<=(draft.duration??v.duration)+.001
    if(valid){
     r[key]=value
     stopAt=null
     v.pause()
     v.currentTime=key==='start'?value:Math.max(0,value-2)
     $('#problem').textContent=''
    }else error(Error('Укажи время внутри фильма в формате ЧЧ:ММ:СС или в секундах.'))
    input.value=momentTime(r[key])
   }
   $('#filmA'+i).onchange=e=>change('start',momentSeconds(e.target.value))
   $('#filmB'+i).onchange=e=>change('end',momentSeconds(e.target.value))
   begin.onclick=()=>change('start',v.currentTime)
   end.onclick=()=>change('end',v.currentTime)
   play.onclick=()=>{
    if(r.end<=r.start)return error(Error('Конец должен быть позже начала.'))
    stopAt=r.end
    v.currentTime=r.start
    v.play().catch(error)
   }
  })
  count()
  icons()
 }
 v.ontimeupdate=()=>{
  if(!v.isConnected)return
  $('#filmTime').textContent=momentTime(v.currentTime)
  if(stopAt!==null&&v.currentTime>=stopAt){v.pause();stopAt=null}
 }
 $('#filmLimit').onchange=()=>draft.length=num('filmLimit')
 $('#filmSpeech').onchange=()=>draft.speech=on('filmSpeech')
 $('#filmAdd').onclick=()=>{
  if(!Number.isFinite(v.duration))return error(Error('Подожди загрузки видео.'))
  if(rows.length>=40)return error(Error('В списке уже 40 фрагментов.'))
  v.pause()
  stopAt=null
  rows.push({start:Math.min(v.currentTime,v.duration-.1),end:Math.min(v.duration,v.currentTime+10),checked:true,label:'Вставка'})
  draw()
  box.lastElementChild.scrollIntoView({block:'nearest'})
 }
 if(hasResult)$('#filmBack').onclick=()=>{v.pause();showMoments(momentSession)}
 async function perform(task){
  if(busyOp)return
  v.pause()
  stopAt=null
  $('#problem').textContent=''
  try{await task()}catch(e){error(e)}
 }
 $('#filmScan').onclick=()=>perform(async()=>{
  if(rows.length&&!confirm('Заменить список отрезков результатами проверки?'))return
  const result=await job('moments',{id,film:true,scan:true})
  rows.splice(0,rows.length,...result.rows)
  draft.duration=result.duration
  draft.scanned=true
  draw()
 })
 $('#filmFind').onclick=()=>perform(()=>searchMoments({id,film:true,rows:checked(),length:draft.length,speech:draft.speech}))
 $('#filmTrim').onclick=()=>perform(async()=>{
  await job('trim',{rows:[{id,filmCuts:checked()}]})
  await finish('Копия фильма добавлена в медиатеку и папку «Экспорт»')
 })
 draw()
}
