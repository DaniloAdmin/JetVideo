function coversPage(){
 const opts=S.cfg.cover||{}
 const variable=name=>`<button type="button" data-variable="${name}">${({part:'Часть',season:'Сезон',episode:'Серия'})[name]}</button>`
 const range=(key,label,value,min,max)=>`<label>${label} <output>${value}</output><input type="range" id="${key}" min="${min}" max="${max}" value="${value}"></label>`
 return heading(current().name+' · '+current().bufferName,'<button id="cvSave" class="primary">'+ic('save')+'Сохранить</button>')+
 `<div id="cvPanel" data-image="${esc(opts.image||'')}">
 <div class="card pad stack cvSettings">
 ${choose('Обложка для Buffer','cvMode',[['frame','Кадр из видео'],['static','Своя картинка'],['dynamic','Картинка с текстом']],opts.mode||'frame')}
 <div id="cvFrame">${field('Время кадра, сек.','cvOffset',(opts.offset??S.cfg.thumbnail_offset_ms??1000)/1000,'number')}</div>
 <div id="cvArt" class="stack">
 <button id="cvPick">${ic('image-plus')}<span>${opts.image?'Заменить картинку':'Выбрать картинку'}</span></button>
 <div class="cvPair">${choose('Расположение','cvPosition',[['end','В конце'],['start','В начале']],opts.position||'end')}
 ${field('Длительность, сек.','cvDuration',(opts.duration??500)/1000,'number')}</div>
 <small>Картинка будет видна при воспроизведении. JetVideo добавит её в копию для публикации.</small>
 <div id="cvText" class="stack">
 <label>Текст обложки<textarea id="cvTemplate" rows="3" maxlength="240">${esc(opts.template||'Часть {part}')}</textarea></label>
 <div class="actions">${['part','season','episode'].map(variable).join('')}</div>
 <small>Номер части берётся из имени файла. Сезон и серия задаются в разделе «Сезоны и серии».</small>
 ${choose('Шрифт','cvFont',['Rubik','Inter','Montserrat','RobotoCondensed','NotoSans'],opts.font||'Rubik')}
 <div class="cvPair">${field('Цвет текста','cvColor',opts.color||'#ffffff','color')}${field('Обводка','cvOutline',opts.outline||'#101018','color')}</div>
 <div class="cvPair">${range('cvSize','Размер',opts.size??112,24,280)}${range('cvStroke','Толщина',opts.stroke??6,0,24)}</div>
 <div class="cvPair">${range('cvX','По горизонтали',opts.x??50,0,100)}${range('cvY','По вертикали',opts.y??72,0,100)}</div>
 </div></div></div>
 <div class="card pad stack cvPreview">
 <h2>Предпросмотр</h2>
 <div class="cvPair">${choose('Видео','cvVideo',[...S.queue.map(f=>[f.id,f.name]),['','Макет 9 × 16']])}
 <div id="cvExample">${field('Пример части','cvPart',S.queue[0]?.part??1,'number')}</div></div>
 <button id="cvChooseVideo">${ic('folder-open')}Выбрать видео с диска</button>
 <div class="cvCanvas"><img hidden alt="Предпросмотр обложки"><p></p></div>
 <small id="cvNotice"></small>
 </div></div>`
}

function bindCovers(){
 const panel=$('#cvPanel'),picture=$('.cvCanvas img'),message=$('.cvCanvas p')
 const pid=S.selected
 const choices=[...S.queue]
 let timer,revision=0
 for(const id of ['cvOffset','cvDuration']){
  const input=$('#'+id)
  input.step='0.1'
  input.min=id==='cvDuration'?'0.3':'0'
  input.max=id==='cvDuration'?'5':'86400'
 }
 function payload(){
  const mode=val('cvMode')
  const video=val('cvVideo')
  const number=video?choices.find(f=>f.id===video)?.part:Number(val('cvPart'))
  if(!video&&mode==='dynamic'&&(!Number.isInteger(number)||number<0||!val('cvPart')))throw Error('Введи номер части для примера')
  const cover={mode,image:panel.dataset.image,position:val('cvPosition'),
   duration:Math.round(num('cvDuration')*1000),offset:Math.round(num('cvOffset')*1000),
   template:val('cvTemplate'),font:val('cvFont'),color:val('cvColor'),outline:val('cvOutline'),
   size:num('cvSize'),stroke:num('cvStroke'),x:num('cvX'),y:num('cvY')}
  return {pid,cover,number,video}
 }
 function status(text){
  picture.hidden=true
  message.textContent=text
 }
 function update(){
  const rev=++revision
  clearTimeout(timer)
  const frame=val('cvMode')==='frame',dynamic=val('cvMode')==='dynamic'
  $('#cvFrame').hidden=!frame
  $('#cvArt').hidden=frame
  $('#cvText').hidden=!dynamic
  $('#cvExample').hidden=!dynamic
  const video=choices.find(f=>f.id===val('cvVideo'))
  $('#cvPart').disabled=!!video
  if(video)$('#cvPart').value=video.part??''
  else if(!val('cvPart'))$('#cvPart').value=1
  $('#cvNotice').textContent=dynamic?'При отправке номер подставится отдельно для каждого файла.':''
  for(const range of panel.querySelectorAll('input[type=range]'))range.previousElementSibling.value=range.value
  if(!frame&&!panel.dataset.image)return status('Выбери картинку PNG, JPEG или WebP')
  if(frame&&!video)return status('Добавь видео в очередь, чтобы увидеть кадр')
  timer=setTimeout(async()=>{
   if(!panel.isConnected)return
   try{
    const src=await api('coverPreview',payload())
    if(rev!==revision||!panel.isConnected)return
    message.textContent=''
    picture.src=src
    picture.hidden=false
   }catch(e){if(rev===revision)status(e.message)}
  },180)
 }
 panel.oninput=update
 for(const button of panel.querySelectorAll('[data-variable]'))button.onclick=()=>{
  const input=$('#cvTemplate')
  input.setRangeText('{'+button.dataset.variable+'}',input.selectionStart,input.selectionEnd,'end')
  input.focus()
  update()
 }
 $('#cvChooseVideo').onclick=async()=>{
  try{
   const file=await api('pickCoverVideo',{pid})
   if(!file||!panel.isConnected)return
   const menu=$('#cvVideo')
   if(!choices.some(item=>item.id===file.id)){
    choices.push(file)
    menu.add(new Option(file.name,file.id))
   }
   menu.value=file.id
   update()
  }catch(e){error(e)}
 }
 $('#cvPick').onclick=async()=>{
  try{
   const id=await api('pickCover',{pid})
   if(!id||!panel.isConnected)return
   panel.dataset.image=id
   $('#cvPick span').textContent='Заменить картинку'
   update()
  }catch(e){error(e)}
 }
 $('#cvSave').onclick=async()=>{
  try{await save('coverSave',payload(),'Обложка сохранена · '+current().name)}
  catch(e){error(e)}
 }
 update()
}
