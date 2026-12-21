'use strict'
function mxTemplate(mode='duo'){
 const layer=(y,h,extra={})=>({visible:true,x:0,y,w:1080,h,panX:50,panY:50,zoom:1,opacity:100,volume:100,mute:false,offset:0,...extra})
 const text={font:'Rubik',size:88,outline:7,color:'#f0ff00'}
 const big=mode==='wide'
 return {mode,clips:[],order:['bg','loop','main','title','label','music'],layers:{
  bg:layer(0,1920),
  main:layer(192,big?1040:870),
  loop:layer(big?1230:1060,big?514:684,{zoom:big?1:1.144,panX:51,panY:24,mute:true}),
  title:layer(0,192,{...text,text:'Название'}),
  label:layer(1742,178,{...text,size:78,text:'Серія {episode}\nСезон {season}'}),
  music:layer(0,0,{volume:18,fadeIn:2,fadeOut:3})
 }}
}


const mxNames={main:'Серии',loop:'Луп',bg:'Фон',music:'Музыка',title:'Заголовок',label:'Сезон и серия'}
const mxGlyph={main:'film',loop:'repeat',bg:'image',music:'music',title:'type',label:'captions'}
const mxMedia=new Map(), mxUndo=[],mxRedo=[]
document.addEventListener('drop',e=>{
 window.mxDropRole=e.target.closest('.mxFile')?.dataset.key||'auto'
},true)
let mxTab='files'
let mx=null,mxRole='main',mxPos=0,mxIndex=0,mxPlaying=false,mxTickId,mxSaveTimer,mxSaving=Promise.resolve(),mxLoadJob,mxClock,mxExporting=false,mxTextTimer
const mxClip=()=>mx.clips[mxIndex]
const mxLen=c=>Math.round((c.end-c.start)*60)/60
const mxStart=n=>mx.clips.slice(0,n).reduce((s,c)=>s+mxLen(c),0)
const mxTotal=()=>mxStart(mx.clips.length)
const mxAsset=r=>mxMedia.get(r==='main'?mxClip()?.id:mx.layers[r].id)
const mxTime=t=>[Math.floor(t/3600),Math.floor(t/60)%60,Math.floor(t)%60].map(v=>String(v).padStart(2,'0')).join(':')+'.'+String(Math.floor(t*100)%100).padStart(2,'0')
const mxBtn=(a,i,h,k='',cls='flat')=>b('mx'+a,i,'',cls,k).replace('<button','<button title="'+esc(h)+'" aria-label="'+esc(h)+'"')
function mxStore(){
 clearTimeout(mxSaveTimer)
 if(!mx)return
 const project=structuredClone(mx)
 const history=structuredClone({undo:mxUndo,redo:mxRedo,role:mxRole,pos:mxPos})
 const pending=mxSaving.catch(()=>{}).then(()=>api('mxSave',{project,history}))
 mxSaving=pending
 pending.catch(error)
 return pending
}
function mxDirty(){
 clearTimeout(mxSaveTimer)
 mxButtons()
 mxSaveTimer=setTimeout(mxStore,180)
}
function mxButtons(){
 for(const [name,list] of [['Undo',mxUndo],['Redo',mxRedo]]){
  const btn=$('[data-act="mx'+name+'"]')
  if(btn){
   btn.disabled=!list.length
   btn.title=(name==='Undo'?'Отменить · Ctrl+Z':'Повторить · Ctrl+Y')+' · '+list.length
  }
 }
}
function mxSnapshot(){
 return {project:structuredClone(mx),pos:mxPos,role:mxRole}
}
function mxMark(){
 mxUndo.push(mxSnapshot());if(mxUndo.length>50)mxUndo.shift()
 mxRedo.length=0
}
function mxLeave(){
 mxPause();mxStore();clearTimeout(mxTextTimer)
}
async function mxInit(){
 if(mx)return
 if(!mxLoadJob)mxLoadJob=api('mxLoad').then(data=>{
  mx=data?.project||mxTemplate()
  const state=data?.history||{}
  mxUndo.push(...(state.undo||[]).slice(-50));mxRedo.push(...(state.redo||[]).slice(-50))
  mxPos=state.pos||0;mxRole=state.role||'main'
  if(data?.backup)toast('Проект восстановлен из предыдущей копии')
  data?.items.forEach(m=>mxMedia.set(m.id,m))
  if(data?.missing.length)toast('Нужно заменить файлы • '+data.missing.join(', '))
 }).finally(()=>mxLoadJob=null)
 await mxLoadJob
}
async function openMontage(){
 main.innerHTML='<small>Открываем монтаж…</small>'
 await mxInit()
 if(page==='montage')mxDraw()
}
function mxFind(t){
 let end=0
 for(let i=0;i<mx.clips.length;i++){
  end+=mxLen(mx.clips[i])
  if(t<end-1e-7)return i
 }
 return Math.max(0,mx.clips.length-1)
}
function mxDraw(){
 if(page!=='montage')return
 mxPause()
 mxPos=Math.max(0,Math.min(mxPos,mxTotal()))
 mxIndex=mxFind(mxPos)
 main.innerHTML=`<div class="mxHead row">
  <strong>Монтаж</strong><select id="mxStyle" title="Раскладка"><option value="duo">Серия + луп</option><option value="wide">Крупная серия</option><option value="custom">Мой пресет</option></select>
  ${mxBtn('Preset','bookmark-plus','Сохранить раскладку, текст, фон, музыку и луп как мой пресет')}
  ${mxBtn('Reset','file-plus-2','Новый проект')}
  <span class="spacer"></span><small>1080 × 1920 · 60 fps · H.264</small>
  ${b('mxSample','film','Проба 10 с')+b('mxExport','upload',mxExporting?'Идёт экспорт':'Экспорт','primary')}
  </div>
  <div class="mxLeft" data-tab="${mxTab}">
   <div class="mxTabs row">${b('mxTab','folder','Файлы','flat','files')+b('mxTab','layers','Слои','flat','layers')}</div>
   <div class="mxMaterials">
   <div class="row"><strong>Материалы</strong><span class="spacer"></span>${mxBtn('Folder','folder-plus','Добавить папку')+mxBtn('Pick','plus','Добавить файлы','auto','pine')}</div>
   <div class="mxDrop" data-act="mxPick" data-key="auto">${ic('import')} Перетащи видео, луп и фон</div>
   <div id="mxFiles"></div>
   <button class="pine" data-act="mxBalls" id="mxBalls" title="15 сцен по 12 секунд на всю длину монтажа">${ic('shuffle')} Сгенерировать луп</button>
   ${b('mxPick','replace','Сменить серии','flat','series')}
   </div><div class="mxStack">
   <div class="row mxSub"><strong>Слои</strong><span class="spacer"></span>${mxBtn('Up','arrow-up','На слой выше')+mxBtn('Down','arrow-down','На слой ниже')}</div>
   <div id="mxLayers"></div></div>
  </div>
  <div class="mxCenter">
   <div id="mxStage"><div id="mxScreen"></div></div>
   <div class="row mxControl">${mxBtn('Play','play','Воспроизведение · пробел')}<span id="mxClock"></span><span class="spacer"></span><small id="mxTotal">${mxTime(mxTotal())}</small></div>
  </div>
  <div class="mxRight" id="mxInspect"></div>
  <div class="mxTimeline">
   <div class="row">${mxBtn('Undo','undo-2','Отменить · Ctrl+Z')+mxBtn('Redo','redo-2','Повторить · Ctrl+Y')}<i></i>
    ${b('mxSplit','scissors','Разделить','flat')+mxBtn('Trim','align-start-vertical','Начало клипа по курсору','start')+mxBtn('Trim','align-end-vertical','Конец клипа по курсору','end')+mxBtn('Remove','trash-2','Убрать клип или материал из проекта · Delete')}
    <span class="spacer"></span><small>Клип ${mx.clips.length?mxIndex+1:0} из ${mx.clips.length}</small>
    ${mxBtn('Prev','chevron-left','Предыдущий клип')+mxBtn('Next','chevron-right','Следующий клип')}
   </div>
   <div id="mxTracks"></div>
  </div>`
 $('#mxStyle').value=mx.mode
 $('#mxStyle').onchange=e=>mxAction('mxLayout',e.target.value).catch(err=>{error(err);$('#mxStyle').value=mx.mode})
 mxPanels();mxStage();mxTracks();mxSync(true);mxButtons();icons()
}
async function generateBalls(layer){
 const {media,order}=await api('mxBalls',{previous:layer.ballOrder})
 const fit=layer.zoom===1.144&&layer.panX===51&&layer.panY===24?{zoom:1,panX:50,panY:50}:{}
 return {media,options:{...fit,id:media.id,visible:true,offset:0,mute:true,ballOrder:order}}
}
function mxPanels(){
 $('#mxBalls').lastChild.textContent=mx.layers.loop.ballOrder?' Перемешать шарики':' Сгенерировать луп'
 $('#mxFiles').innerHTML=['main','loop','bg','music'].map(r=>{
  const m=mxAsset(r)
  return `<div class="mxFile row" data-act="mxPick" data-key="${r}" title="${esc(m?.name||mxNames[r])}">
  ${ic(mxGlyph[r])}<div class="clip"><b>${mxNames[r]}${r==='main'&&mx.clips.length?' · '+mx.clips.length:''}</b><small class="clip">${esc(m?.name||(mx.layers[r].id?'Файл недоступен':'Выбрать файл'))}</small></div>
  <span class="spacer"></span>${ic(!m||r==='main'?'plus':'replace')}</div>`
 }).join('')
 $('#mxLayers').innerHTML=mx.order.toReversed().map(r=>{
  const l=mx.layers[r]
  return `<div data-act="mxLayer" data-key="${r}" class="mxLayer row ${r===mxRole?'sel':''}">${ic(mxGlyph[r])}${mxNames[r]}<span class="spacer"></span>
   ${['main','loop','music'].includes(r)?mxBtn('Mute',l.mute?'volume-x':'volume-2',l.mute?'Включить звук':'Выключить звук',r):''}
   ${mxBtn('Hide',l.visible?'eye':'eye-off',l.visible?'Скрыть':'Показать',r)}</div>`
 }).join('')
 mxInspect()
}
function mxInspect(){
 const r=mxRole,l=mx.layers[r],c=mxClip(),m=mxAsset(r)
 const num=(key,name,min,max,step=1,v=l[key])=>`<label>${name}<input type="number" min="${min}" max="${max}" step="${step}" value="${+Number(v).toFixed(4)}" data-mx="${key}"></label>`
 const pair=(a,b)=>'<div class="mxPair">'+a+b+'</div>'
 let html=`<div class="row">${ic(mxGlyph[r])}<strong>${mxNames[r]}</strong><span class="spacer"></span>${mxBtn('Restore','rotate-ccw','Вернуть положение по пресету')}</div>`
 if(['main','label'].includes(r)&&c){
  html+=`<div class="clip" title="${esc(mxAsset('main')?.name)}">${esc(mxAsset('main')?.name||'Файл недоступен')}</div>`+
  pair(...['season','episode'].map((k,i)=>`<label>${i?'Серия':'Сезон'}<input data-mx="${k}" maxlength="40" value="${esc(c[k])}"></label>`))
 }
 if(r==='main'){
  if(c){
   html+=pair(num('start','Вход, с',0,m?.duration||c.end,.01,c.start),num('end','Выход, с',0,m?.duration||c.end,.01,c.end))
   html+=`<div class="row">${mxBtn('Swap','arrow-left','Сдвинуть влево','-1')+mxBtn('Swap','arrow-right','Сдвинуть вправо','1')+mxBtn('Clone','copy','Дублировать клип')+mxBtn('Remove','trash-2','Убрать клип')}<span class="spacer"></span>${mxBtn('Pick','replace','Заменить клип','replace')}</div>`
  }else html+=b('mxPick','plus','Добавить серии','pine','main')
 }
 if(['title','label'].includes(r)){
  html+=`<label>Текст<textarea data-mx="text" maxlength="400" rows="2">${esc(l.text)}</textarea></label>`+
   (r==='label'?'<small>{episode} и {season} меняются вместе с серией</small>':'')+
   `<div class="row"><select data-mx="font">${['Rubik','Inter','Montserrat','NotoSans','RobotoCondensed'].map(f=>`<option ${f===l.font?'selected':''}>${f}</option>`).join('')}</select><input type="color" data-mx="color" value="${l.color}" title="Цвет текста"></div>`+
   pair(num('size','Кегль до',10,300),num('outline','Обводка',0,24))
 }
 if(['music','loop','bg'].includes(r)){
  html+=`<div class="row">${b('mxPick','folder-open',m?'Заменить':'Выбрать','',''+r)}${l.id?mxBtn('Remove','trash-2','Убрать из проекта'):''}</div>`
  if(r!=='bg')html+=num('offset','Начать с секунды',0,m?.duration||86400,.01)
 }
 if(r!=='music'){
  html+='<strong>Расположение</strong>'+pair(num('x','X',-4000,4000),num('y','Y',-4000,4000))+pair(num('w','Ширина',8,3840,2),num('h','Высота',8,3840,2))
  if(!['title','label'].includes(r)){
   html+=num('zoom','Масштаб внутри рамки ×',1,4,.01)+pair(num('panX','Кадр X, %',0,100),num('panY','Кадр Y, %',0,100))
  }
  html+=num('opacity','Непрозрачность, %',0,100)
 }
 if(['main','music','loop'].includes(r)){
  html+=`<div class="row"><strong>Звук</strong><span class="spacer"></span>${mxBtn('Mute',l.mute?'volume-x':'volume-2',l.mute?'Включить звук':'Выключить звук',r)}</div>`+num('volume','Громкость, %',0,100)
  if(r==='music')html+=pair(num('fadeIn','Вход, с',0,3600,.1),num('fadeOut','Затухание, с',0,3600,.1))
 }
 const panel=$('#mxInspect')
 panel.innerHTML=html
 let editing=null
 panel.onfocusout=()=>{editing=null}
 panel.oninput=e=>{
  const el=e.target,k=el.dataset.mx
  if(!k)return
  let v=el.value
  if(el.type==='number'){
   if(!v||+v<+el.min||+v>+el.max)return
   v=+v
   if(['w','h'].includes(k))v=Math.round(v/2)*2
  }
  const before=['start','end','season','episode'].includes(k)?c[k]:l[k]
  if(before===v)return
  if((k==='start'&&v>c.end-1/60)||(k==='end'&&v<c.start+1/60))return
  if(editing!==el){mxMark();editing=el}
  mxPause()
  if(['start','end'].includes(k)){
   if(k==='start'?v>c.end-1/60:v<c.start+1/60)return
   c[k]=v;mxPos=mxStart(mxIndex)+(k==='end'?Math.max(0,mxLen(c)-1/60):0)
  }else if(['season','episode'].includes(k)){
   for(const part of mx.clips)if(part===c||(c.group&&part.group===c.group))part[k]=v
  }
  else l[k]=v
  mxDirty();mxPosition();mxTracks();mxSync(true)
  clearTimeout(mxTextTimer);mxTextTimer=setTimeout(mxText,100)
 }
 panel.onchange=e=>{
  editing=null
  const el=e.target,k=el.dataset.mx
  if(el.type==='number')el.value=+(Number(['start','end'].includes(k)?c[k]:l[k]).toFixed(4))
 }
}


function mxStage(){
 $('#mxScreen').innerHTML=mx.order.map(r=>{
  const m=mxAsset(r),l=mx.layers[r]
  if(!l.visible)return ''
  if(['title','label'].includes(r))return `<div data-layer="${r}"><img alt=""></div>`
  if(!m)return ''
  const tag=r==='bg'?'img':r==='music'?'audio':'video'
  return `<div data-layer="${r}"><${tag} src="video/${m.view}" preload="auto" playsinline ${r==='loop'||r==='music'?'loop':''}>${tag==='img'?'':'</'+tag+'>'}</div>`
 }).join('')+(!mxClip()?`<button class="mxAdd" data-act="mxPick" data-key="main">${ic('plus')} Добавить серию</button>`:'')
 for(const el of all('#mxScreen video')){
  const role=el.parentNode.dataset.layer,m=mxAsset(role)
  el.onerror=async()=>{
   if(m.view!==m.id||!el.isConnected)return
   mxPause()
   toast('Готовлю копию для просмотра · '+m.name)
   try{
    m.view=await api('mxProxy',{id:m.id})
    if(el.isConnected){el.src='video/'+m.view;mxSync(true);toast('Предпросмотр готов')}
   }catch(e){error(e)}
  }
 }
 mxPosition();mxText()
 const screen=$('#mxScreen')
 screen.onpointerdown=e=>{
  const node=e.target.closest('[data-layer]')
  if(!node||e.button!==0)return
  const r=node.dataset.layer,l=mx.layers[r],x=e.clientX,y=e.clientY,ox=l.x,oy=l.y
  let moved=false
  const scale=1080/screen.clientWidth
  screen.setPointerCapture(e.pointerId)
  screen.onpointermove=ev=>{
   if(!moved&&Math.hypot(ev.clientX-x,ev.clientY-y)<4)return
   if(!moved){mxPause();mxMark();mxRole=r;moved=true;node.classList.add('moving')}
   l.x=Math.round(ox+(ev.clientX-x)*scale);l.y=Math.round(oy+(ev.clientY-y)*scale)
   if(Math.abs(l.x)<12)l.x=0
   mxPosition()
  }
  screen.onpointerup=screen.onpointercancel=()=>{
   screen.onpointermove=screen.onpointerup=screen.onpointercancel=null
   if(moved){node.classList.remove('moving');mxPanels();mxDirty();icons()}
   else if(mxRole!==r){mxRole=r;mxPanels();icons()}
   else mxPlay()
  }
 }
}
function mxPosition(){
 for(const el of all('#mxScreen [data-layer]')){
  const r=el.dataset.layer,l=mx.layers[r],m=mxAsset(r)
  if(r==='music'){el.hidden=true;continue}
  Object.assign(el.style,{left:l.x/10.8+'%',top:l.y/19.2+'%',width:l.w/10.8+'%',height:l.h/19.2+'%',opacity:l.opacity/100})
  if(!m)continue
  const scale=Math.max(l.w/m.width,l.h/m.height)*l.zoom
  const w=2*Math.ceil(m.width*scale/2-1e-8),h=2*Math.ceil(m.height*scale/2-1e-8)
  Object.assign(el.firstChild.style,{width:w/l.w*100+'%',height:h/l.h*100+'%',left:-Math.floor((w-l.w)*l.panX/100)/l.w*100+'%',top:-Math.floor((h-l.h)*l.panY/100)/l.h*100+'%'})
 }
}
let mxTextRev=0
function mxText(){
 const rev=++mxTextRev
 for(const r of ['title','label']){
  const img=$(`[data-layer="${r}"] img`)
  if(img)api('mxText',{layer:mx.layers[r],clip:mxClip()||{season:'1',episode:'1'}}).then(id=>{
   if(rev===mxTextRev&&img.isConnected)img.src='video/'+id
  }).catch(error)
 }
}
function mxTracks(){
 const total=mxTotal()||1
 const tracks=$('#mxTracks')
 const clips=mx.clips.map((c,i)=>`<div class="${i===mxIndex?'sel':''}" style="width:${100*mxLen(c)/total}%" title="${esc(mxMedia.get(c.id)?.name)} · ${mxTime(mxLen(c))}">${esc(c.episode)}　${esc(mxMedia.get(c.id)?.name||'Нет файла')}</div>`).join('')
 const row=(r,html)=>`<div class="mxTrack ${mx.layers[r].visible?'':'off'}" data-role="${r}"><b data-act="mxLayer" data-key="${r}">${mxNames[r]}</b><div>${html}</div></div>`
 tracks.innerHTML=`<div class="mxRuler">${[0,.25,.5,.75,1].map(t=>'<span>'+mxTime(t*mxTotal()).slice(0,8)+'</span>').join('')}</div>`+
 row('main',clips)+row('label',mx.clips.map(c=>`<div style="width:${100*mxLen(c)/total}%">${esc(mx.layers.label.text.replaceAll('{episode}',c.episode).replaceAll('{season}',c.season))}</div>`).join(''))+
 ['loop','music'].filter(r=>mxAsset(r)).map(r=>row(r,'<div>'+esc(mxAsset(r).name)+'</div>')).join('')+'<div class="mxLine"><span></span></div>'
 $('#mxTotal').textContent=mxTime(mxTotal())
 tracks.onpointerdown=e=>{
  if(!mxClip()||e.target.closest('b'))return
  mxPause()
  const rect=$('.mxRuler').getBoundingClientRect()
  const role=e.target.closest('[data-role]')?.dataset.role
  if(role)mxRole=role
  tracks.setPointerCapture(e.pointerId)
  const scrub=ev=>mxSeek((ev.clientX-rect.left)/rect.width*mxTotal())
  tracks.onpointermove=scrub
  tracks.onpointerup=tracks.onpointercancel=()=>{tracks.onpointermove=tracks.onpointerup=tracks.onpointercancel=null;mxPanels();icons()}
  scrub(e)
 }
 mxClockUpdate()
}
function mxClockUpdate(){
 $('#mxClock').textContent=mxTime(mxPos)
 $('.mxLine span').style.left=mxPos/(mxTotal()||1)*100+'%'
}
function mxSync(force=false){
 mxClockUpdate()
 for(const el of all('#mxScreen video,#mxScreen audio')){
  const r=el.parentNode.dataset.layer,l=mx.layers[r],m=mxAsset(r)
  let changed=false
  if(r==='loop'&&l.ballOrder&&m.ballViews){
   const pos=Math.floor((Number(l.offset)+mxPos)/m.duration)%l.ballOrder.length
   const view=m.ballViews[parseInt(l.ballOrder[pos],16)]
   if(el.dataset.view!==view){
    el.dataset.view=view
    el.src='video/'+view
    changed=true
   }
  }
  const t=r==='main'?mxClip().start+mxPos-mxStart(mxIndex):(l.offset+mxPos)%m.duration
  let level=l.volume/100
  if(r==='music'){
   if(l.fadeIn)level*=Math.min(1,mxPos/l.fadeIn)
   if(l.fadeOut)level*=Math.min(1,(mxTotal()-mxPos)/l.fadeOut)
  }
  el.muted=l.mute;el.volume=Math.min(1,Math.max(0,level))
  if(force||changed||(!el.seeking&&Math.abs(el.currentTime-t)>.18))el.currentTime=Math.min(t,m.duration-.001)
  if(mxPlaying&&el.paused&&!el.ended)el.play().catch(()=>{})
 }
}
function mxSeek(t){
 mxPos=Math.max(0,Math.min(t,mxTotal()))
 const i=mxFind(mxPos)
 if(i!==mxIndex){
  mxIndex=i;mxPanels();mxStage();mxTracks();icons()
  $('.mxTimeline .row small').textContent='Клип '+(i+1)+' из '+mx.clips.length
 }
 mxSync(true)
}
function mxPause(){
 mxPlaying=false;cancelAnimationFrame(mxTickId)
 all('#mxScreen video,#mxScreen audio').forEach(el=>el.pause())
 const btn=$('[data-act="mxPlay"]')
 if(btn&&btn.dataset.running){delete btn.dataset.running;btn.innerHTML=ic('play');icons()}
}
function mxPlay(){
 if(mxPlaying)return mxPause()
 if(!mxClip())return toast('Добавь серию')
 if(!mxAsset('main'))return toast('Замени недоступный файл серии')
 if(mxPos>=mxTotal()-1/60)mxSeek(0)
 mxPlaying=true
 const btn=$('[data-act="mxPlay"]')
 btn.innerHTML=ic('pause');btn.dataset.running=1;icons()
 mxClock=performance.now();mxSync(true)
 function advance(now){
  if(!mxPlaying)return
  const player=$('[data-layer="main"] video')
  const step=Math.min(.2,(now-mxClock)/1000)
  mxClock=now
  if(player?.error){mxPause();return}
  if(player&&player.readyState<2&&!player.ended){mxTickId=requestAnimationFrame(advance);return}
  const t=player&&player.ended?mxStart(mxIndex+1):player?mxStart(mxIndex)+Math.max(0,player.currentTime-mxClip().start):mxPos+step
  if(t>=mxTotal()-.001){mxPause();mxSeek(mxTotal());return}
  if(mxFind(t)!==mxIndex)mxSeek(t)
  else {mxPos=t;mxSync()}
  mxTickId=requestAnimationFrame(advance)
 }
 mxTickId=requestAnimationFrame(advance)
}


function mxClips(items,spans=[],base=0){
 const clips=[]
 for(const [i,m] of items.entries()){
  const parts=m.name.replace(/\.[^.]+$/,'').match(/s(\d+)\s*e(\d+)|(?:серия|серія|episode|[-_ ])\s*(\d+)\s*$|^(\d+)$/i)
  const episode=String(+(parts?.[2]||parts?.[3]||parts?.[4]||base+i+1)),season=String(+(parts?.[1]||mxClip()?.season||1))
  let start=0
  const group=crypto.randomUUID()
  const add=end=>{if(end-start>=1/60)clips.push({id:m.id,start,end,season,episode,group})}
  for(const cut of Object.values(spans[i]||{}).filter(z=>z.checked).sort((a,b)=>a.start-b.start)){
   if(!(cut.start>=0&&cut.end>cut.start&&cut.end<=m.duration+.05))throw Error('Проверь границы отрезка • '+m.name)
   add(cut.start);start=Math.max(start,cut.end)
  }
  add(m.duration)
 }
 if(items.length&&!clips.length)throw Error('Указанные отрезки закрывают всё видео')
 return clips
}
function mxDrop(items,role='auto'){
 if(page!=='montage'||!items.length)return
 if(mxExporting)return toast('Дождись завершения экспорта')
 if(!mx)return mxInit().then(()=>mxDrop(items,role)).catch(error)
 mxPause()
 items.forEach(m=>mxMedia.set(m.id,m))
 const videos=items.filter(m=>m.kind==='video').sort((a,b)=>a.name.localeCompare(b.name,'ru',{numeric:true}))
 const kind={series:'video',bg:'image',music:'audio',loop:'video',replace:'video',main:'video'}
 if(role!=='auto'&&(items.some(m=>m.kind!==kind[role])||(!['main','series'].includes(role)&&items.length>1)))return toast('Для этого слоя выбери '+({image:'картинку',video:'видео',audio:'аудиофайл'})[kind[role]])
 mxMark()
 if(role==='auto'){
  const loop=videos.find(v=>/физические игры|ring escape|(?:^|[\s_-])(луп|loop)(?:[\s_.-]|$)/i.test(v.name))
  if(loop){delete mx.layers.loop.ballOrder;mx.layers.loop.visible=true;videos.splice(videos.indexOf(loop),1);mx.layers.loop.id=loop.id;mx.layers.loop.offset=0}
  for(const [k,t] of [['bg','image'],['music','audio']]){
   const file=items.find(v=>v.kind===t)
   if(file)Object.assign(mx.layers[k],{id:file.id,visible:true})
  }
  if(items.filter(m=>m.kind==='image').length>1||items.filter(m=>m.kind==='audio').length>1)toast('Выбраны первая картинка и первый аудиофайл. Их можно заменить в материалах.')
 }
 if(role==='series'){
  mx.clips=mxClips(videos);mxPos=0;mxRole='main';mx.layers.main.visible=true
 }else if(role==='main'||role==='auto'){
  if(videos.length){
   mxPos=mxTotal();mx.clips.push(...mxClips(videos,[],mx.clips.length))
   mxRole='main';mx.layers.main.visible=true
  }
 }else if(role==='replace'){
  const c=mxClip()
  Object.assign(c,{id:items[0].id,group:crypto.randomUUID(),start:0,end:items[0].duration});mxPos=mxStart(mxIndex)
 }else{
  if(role==='loop')delete mx.layers.loop.ballOrder
  mxRole=role;Object.assign(mx.layers[role],{id:items[0].id,visible:true,offset:0})
 }
 mxDraw();mxDirty()
}
async function mxAction(a,k){
 if(mxExporting)return toast('Дождись завершения экспорта')
 if(['mxUse','mxRanges'].includes(a)){
  if(busyOp)throw Error('Дождись завершения анализа')
  await mxInit()
  const rows=a==='mxUse'?[{id:clipId}]:season
  if(!rows[0]?.id)throw Error('Добавь видео')
  const files=await api('mxMedia',{ids:rows.map(r=>r.id)})
  if(files.length!==rows.length)throw Error('Не все серии доступны')
  const clips=mxClips(files,rows.map(r=>r.spans))
  if(mx.clips.length&&!confirm('Заменить серии в монтаже? Луп, музыка, фон и оформление сохранятся.'))return
  files.forEach(v=>mxMedia.set(v.id,v))
  mxMark();mx.clips=clips;mxPos=mxIndex=0;mxRole='main';mx.layers.main.visible=true
  if(drawer.open)drawer.close()
  render('montage');return mxStore()
 }
 if(a==='mxResult'){
  drawer.close();clipId=k.slice(1);await refresh('editor')
  if(k[0]==='s')return action('fxSub','')
  return
 }
 if(!mx)return
 if(a==='mxTab'){mxTab=k;$('.mxLeft').dataset.tab=k;return}
 if(a==='mxPlay')return mxPlay()
 mxPause()
 const c=mxClip(),r=mxRole,l=mx.layers[r],i=mx.order.indexOf(r)
 const go=n=>mxSeek(mxStart(Math.max(0,Math.min(n,mx.clips.length-1))))
 switch(a){
 case 'mxBalls':{
  const project=mx
  const {media,options}=await generateBalls(mx.layers.loop)
  if(project!==mx||page!=='montage')return
  mxMark();mxMedia.set(media.id,media);Object.assign(mx.layers.loop,options);mxRole='loop'
  toast('Шарики · 15 сцен по 12 секунд на всю длину видео')
  break
 }
 case 'mxPick':case 'mxFolder':return mxDrop(await api(a==='mxFolder'?'folderMontage':'pickMontage'),k||'auto')
 case 'mxPrev':return go(mxIndex-1)
 case 'mxNext':return go(mxIndex+1)
 case 'mxLayer':mxRole=k;mxPanels();$('#mxInspect').scrollTop=0;icons();return
 case 'mxUndo':case 'mxRedo':{
  const [from,to]=a==='mxUndo'?[mxUndo,mxRedo]:[mxRedo,mxUndo]
  if(!from.length)return
  to.push(mxSnapshot())
  const state=from.pop()
  mx=state.project;mxPos=state.pos;mxRole=state.role
  break
 }
 case 'mxReset':
  if(!confirm('Очистить проект? Исходные файлы и сохранённый пресет останутся.'))return
  mxMark();mx=mxTemplate();mxRole='main';mxPos=0;break
 case 'mxPreset':
  await api('mxSave',{slot:'preset',project:{...mx,clips:[]}})
  return toast('Мой пресет сохранён без серий')
 case 'mxLayout':{
  if(k==='custom'){
   const data=await api('mxLoad',{slot:'preset'})
   if(!data)throw Error('Сначала сохрани свой пресет кнопкой рядом со списком')
   data.items.forEach(m=>mxMedia.set(m.id,m))
   if(data.missing.length)throw Error('Не найдены файлы пресета • '+data.missing.join(', '))
   mxMark();mx={...data.project,mode:k,clips:mx.clips}
  }else{
   mxMark();mx.mode=k
   for(const role of ['main','loop','title','label','bg']){
    const preset=mxTemplate(k).layers[role]
    if(role==='loop'&&mx.layers.loop.ballOrder)Object.assign(preset,{zoom:1,panX:50,panY:50})
    for(const prop of ['x','y','w','h','zoom','panX','panY'])mx.layers[role][prop]=preset[prop]
   }
  }
  break
 }
 case 'mxRestore':{
  mxMark()
  const p=mxTemplate(mx.mode).layers[r]
  for(const prop of ['x','y','w','h','zoom','panX','panY','opacity'])l[prop]=p[prop]
  break
 }
 case 'mxUp':case 'mxDown':{
  if(r==='music')return
  const j=i+(a==='mxUp'?1:-1)
  if(!mx.order[j]||mx.order[j]==='music')return
  mxMark();mx.order.splice(i,1);mx.order.splice(j,0,r);break
 }
 case 'mxMute':mxMark();mx.layers[k].mute=!mx.layers[k].mute;break
 case 'mxHide':mxMark();mx.layers[k].visible=!mx.layers[k].visible;break
 case 'mxClone':if(!c)return;mxMark();mx.clips.splice(mxIndex+1,0,{...c,group:crypto.randomUUID()});mxPos=mxStart(mxIndex+1);break
 case 'mxSwap':{
  const dest=mxIndex+Number(k)
  if(!mx.clips[dest])return
  mxMark();mx.clips.splice(mxIndex,1);mx.clips.splice(dest,0,c);mxPos=mxStart(dest);break
 }
 case 'mxRemove':
  if(r==='main'&&c){mxMark();mxPos=mxStart(mxIndex);mx.clips.splice(mxIndex,1)}
  else if(l.id){mxMark();delete l.id;delete l.ballOrder;l.offset=0}
  else if(['title','label'].includes(r)){mxMark();l.visible=false}
  else return
  break
 case 'mxSplit':case 'mxTrim':{
  if(!c)return
  const start=mxStart(mxIndex),t=c.start+Math.round((mxPos-start)*60)/60
  if(Math.min(t-c.start,c.end-t)<.016)throw Error('Поставь курсор внутри клипа')
  mxMark();mxRole='main'
  if(!c.group)c.group=crypto.randomUUID()
  if(a==='mxSplit'){mx.clips.splice(mxIndex+1,0,{...c,start:t});c.end=t;mxPos=mxStart(mxIndex+1)}
  else {c[k]=t;mxPos=start+(k==='end'?mxLen(c)-1/60:0)}
  break
 }
 case 'mxSample':case 'mxExport':{
  if(mxExporting)return
  if(!c)throw Error('Добавь серию')
  if(!mx.layers.main.visible||!mx.layers.loop.id||!mx.layers.bg.id){
   if(!confirm('Серия скрыта или отсутствует фон или луп. Экспортировать как в предпросмотре?'))return
  }
  const project=structuredClone(mx)
  if(a==='mxSample'){
   const start=mxPos>=mxTotal()-.02?0:mxPos,end=Math.min(mxTotal(),start+10)
   project.clips=mx.clips.flatMap((clip,index)=>{
    const at=mxStart(index),a=Math.max(start,at)-at,b=Math.min(end,at+mxLen(clip))-at
    return b-a>=.016?[{...clip,start:clip.start+a,end:Math.min(clip.end,clip.start+b)}]:[]
   })
   for(const key of ['loop','music'])project.layers[key].offset+=start
   project.sample=true
  }
  mxExporting=true
  main.inert=true
  try{
   await mxStore()
   const f=await api('renderMontage',{project})
   if(page!=='montage'||drawer.open)return toast('Готово в папке «Экспорт» • '+f.name)
   modal('Монтаж готов',`<p>${esc(f.name)} · ${size(f.size)}</p><small>Файл в папке «Экспорт» и медиатеке. Можно продолжить обработку.</small><div class="row">${b('mxResult','captions','К субтитрам','primary','s'+f.id)+b('mxResult','scissors','К нарезке','','c'+f.id)}</div>`)
  }finally{main.inert=false;mxExporting=false;const btn=$('[data-act="mxExport"]');if(btn)btn.innerHTML=ic('upload')+'Экспорт';icons()}
  return
 }
 default:return
 }
 mxDraw();mxDirty()
}
function mxKey(e){
 const a=({Space:'Play',Delete:'Remove',KeyZ:e.ctrlKey?(e.shiftKey?'Redo':'Undo'):'',KeyY:e.ctrlKey?'Redo':'',KeyB:e.ctrlKey?'Split':''})[e.code]
 if(e.repeat&&a==='Remove')return
 if(a){e.preventDefault();mxAction('mx'+a).catch(error)}
 if(['ArrowLeft','ArrowRight'].includes(e.code)){
  e.preventDefault();mxPause();mxSeek(mxPos+(e.code==='ArrowLeft'?-1:1)*(e.shiftKey?5:1/60))
 }
}

