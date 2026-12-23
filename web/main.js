import {t,en,translate,setLanguage} from './i18n.js'
import {expandMotion} from './motion.js'
import {mountLibrary} from './library.js'
import {studio} from './scene.js'
import {createIcons,Box,FolderOpen,CircleHelp,Upload,Power,Mouse,Scan,Plus,Minus,RotateCcw,
  StepBack,Play,Pause,StepForward,PictureInPicture2,ChevronDown,Repeat,Maximize,ListVideo,
  Repeat1,Layers,PersonStanding,Spline,Orbit,Grid3x3,X,FileVideo,FlipHorizontal,Download,Copy} from 'lucide'
const icons={Box,FolderOpen,CircleHelp,Upload,Power,Mouse,Scan,Plus,Minus,RotateCcw,StepBack,Play,Pause,
  StepForward,PictureInPicture2,ChevronDown,Repeat,Maximize,ListVideo,Repeat1,Layers,PersonStanding,Spline,Orbit,Grid3x3,X,FileVideo,FlipHorizontal,Download,Copy}
const paint=()=>createIcons({icons})
const $=s=>document.querySelector(s)
const all=s=>[...document.querySelectorAll(s)]
const click=(id,fn)=>$('#'+id).addEventListener('click',fn)
const esc=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const time=t=>[Math.floor(t/60),Math.floor(t%60)].map(n=>String(n).padStart(2,'0')).join(':')
const precise=t=>time(t)+'.'+String(Math.floor(t*100+.0001)%100).padStart(2,'0')
const modal=$('#modal'),content=$('#content'),video=$('#original'),seek=$('#seek')
let clip,id,models,viewer,now=0,active=-1,playing=false,loop='none',last=0,request,notice
paint()

function toast(msg){
  clearTimeout(notice)
  $('#toast').textContent=msg;$('#toast').hidden=false
  notice=setTimeout(()=>$('#toast').hidden=true,3800)
}
async function api(path,options){
  const response=await fetch('/api/'+path,{cache:'no-store',...options})
  if(!response.ok){
    const info=await response.json().catch(()=>({}))
    const d=info.detail
    throw Error(t(typeof d==='string'?d:d?.[0]?.msg||'本地服务暂时不可用'))
  }
  return response.json()
}
function highlight(){
  const index=clip.steps.findLastIndex(s=>s.t<=now)
  if(active===index)return
  active=index
  $('#count').textContent=(active+1)+' / '+clip.steps.length
  const items=all('.step')
  items.forEach((item,i)=>item.classList.toggle('current',i===active))
  const parent=$('#steps'),item=items[active]
  const offset=item.getBoundingClientRect().top-parent.getBoundingClientRect().top
  if(offset<0||offset+item.offsetHeight>parent.clientHeight)parent.scrollTop+=offset-8
}
function sync(seekVideo=false){
  if(video.hidden)return
  // Frame timestamps are rounded to microseconds. Seek just inside the
  // selected frame to avoid displaying the previous one when stepping.
  if(seekVideo||!playing)video.currentTime=Math.min(clip.duration,now+1e-5)
  const rate=Number($('#rate').value)
  if(video.playbackRate!==rate)video.playbackRate=rate
  if(playing&&video.paused&&!video.error)video.play().catch(()=>{})
  if(!playing)video.pause()
}
function render(t){
  const wrapped=t<now
  now=Math.min(clip.duration,Math.max(t,0))
  seek.value=now
  $('#elapsed').textContent=precise(now)
  $('#fill').style.width=100*now/clip.duration+'%'
  highlight()
  viewer.show(now)
  sync(wrapped)
}
function animate(stamp){
  if(!playing)return
  // The preview owns the playback clock. Repeatedly seeking it towards a
  // capped animation delta can leave the two panels many frames apart.
  const comparing=!video.hidden&&!video.error&&(!video.paused||video.ended)
  let t=comparing ? (video.ended?clip.duration:Math.max(now,video.currentTime))
    : now+Math.max(0,stamp-last)/1000*Number($('#rate').value)
  last=stamp
  if(loop==='step'&&t>=(clip.steps[active+1]?.t??clip.duration))t=clip.steps[active].t
  if(t>=clip.duration){
    if(loop==='all')t=0
    else {pause();render(clip.duration);return}
  }
  render(t)
  request=requestAnimationFrame(animate)
}
function toggle(){
  if(playing)return pause()
  if(now>=clip.duration)render(loop==='step'?clip.steps[active].t:0)
  playing=true
  sync(true)
  $('#play').innerHTML='<i data-lucide="pause"></i>';paint()
  last=performance.now()
  request=requestAnimationFrame(animate)
}
function pause(){
  if(!playing)return
  playing=false;cancelAnimationFrame(request)
  sync(true)
  $('#play').innerHTML='<i data-lucide="play"></i>';paint()
}
function repeat(mode){
  loop=loop===mode?'none':mode
  $('#loop').classList.toggle('on',loop==='all')
  $('#segment').classList.toggle('on',loop==='step')
  $('#segment').lastChild.textContent=t(loop==='step'?'取消步骤循环':'循环当前步骤')
}
function step(dir){
  pause()
  const next=dir>0?clip.frames.find(f=>f.t>now+1e-6):clip.frames.findLast(f=>f.t<now-1e-6)
  render(next?.t??(dir>0?clip.duration:0))
}
function selectView(mode){
  all('[data-view]').forEach(el=>el.classList.toggle('selected',el.dataset.view===mode))
}
function mirror(enabled){
  $('#mirror').setAttribute('aria-pressed',String(enabled))
  $('#stepDirection').hidden=!enabled
  viewer.mirror(enabled)
}
async function load(key,original=false,at=0){
  pause()
  const data=expandMotion(await api('clips/'+key))
  modal.close()
  showClip(key,data,original,at)
}
function showClip(key,data,original=false,at=0){
  $('#empty').hidden=true
  id=key;clip=data;active=-1
  const url=new URL(location.href)
  if(url.searchParams.get('clip')!==id){
    url.searchParams.set('clip',id)
    url.searchParams.delete('t')
    url.searchParams.delete('view')
    history.replaceState(null,'',url)
  }
  repeat('none')
  video.pause();video.removeAttribute('src');video.load()
  $('#compare').hidden=!original;$('#compare').classList.toggle('on',original)
  video.hidden=!original
  if(original)video.src='/api/video/'+key
  setName(data.name)
  $('#division').textContent=data.division
  $('#subtitle').textContent=t(models.divisions[clip.division].label)+' · '+t(clip.source==='estimate'?'单目估算':'Agent 导入')
  if(clip.frames[0].unresolved)$('#subtitle').textContent+=' · '+t('按画面')
  $('#duration').textContent=precise(clip.duration)
  seek.max=clip.duration
  $('#steps').innerHTML=clip.steps.map((s,i)=>'<button class="step"><span class="number">'+(i+1)+'</span><b>'+esc(t(s.title))+'</b><time>'+precise(s.t)+'</time><small>'+esc(t(s.note))+'</small></button>').join('')
  all('.step').forEach((el,i)=>el.onclick=()=>{pause();render(clip.steps[i].t)})
  $('#markers').innerHTML=clip.steps.slice(1).map(s=>'<i style="left:'+100*s.t/clip.duration+'%"></i>').join('')
  const ticks=clip.duration===6?6:5
  $('#ruler').style.setProperty('--tick',100/(ticks*10)+'%')
  $('#ruler').innerHTML=Array.from({length:ticks+1},(_,i)=>{
    const t=clip.duration*i/ticks
    return '<span style="left:'+100*i/ticks+'%">'+(clip.duration<5?t.toFixed(1)+'s':time(t))+'</span>'
  }).join('')
  const start=Math.min(clip.duration,Math.max(0,at))
  mirror(false)
  viewer.load(clip,start);render(start);selectView('home')
  $('#player').removeAttribute('aria-busy')
}
function dialog(title,html){
  pause()
  $('#dialogTitle').textContent=t(title)
  content.innerHTML=html;translate(content);paint()
  if(!modal.open)modal.showModal()
}
function outsideLibrary(event){
  if(event.target!==modal||!content.querySelector('.clip-list'))return false
  const {left,right,top,bottom}=modal.getBoundingClientRect()
  return event.clientX<left||event.clientX>right||event.clientY<top||event.clientY>bottom
}
let pressedOutside=false
modal.addEventListener('pointerdown',event=>{pressedOutside=outsideLibrary(event)})
modal.addEventListener('click',event=>{
  if(pressedOutside&&outsideLibrary(event))modal.close()
  pressedOutside=false
})
function showError(err){
  
  dialog('无法完成操作','<p class="error">'+esc(err.message)+'</p><button class="primary" id="retry">重新选择文件</button>')
  click('retry',upload)
}
function upload(){
  dialog('上传招式视频',`
    <label class="drop" id="drop"><i data-lucide="file-video"></i><strong id="fileName">点击选择或拖入视频</strong>
    <small>建议正面拍摄，双手和球保持在画面内</small>
    <input id="file" type="file" accept="video/*" hidden></label>
    <div class="fields">
    <label>组别<select id="group">${Object.entries(models.divisions).map(([d,s])=>'<option value="'+d+'">'+d+' · '+t(s.label)+'</option>').join('')}</select></label>
    <label id="modeField">绳长模式<select id="lengthMode" aria-describedby="lengthHint">
      <option value="">自动</option><option value="adaptive">按画面</option><option value="fixed">严格守恒</option>
    </select></label>
    </div>
    <div id="lengthFields">
      <div class="fields">
        <label><span id="lengthLabel">整绳长度（米）</span>
          <input id="cordLength" type="number" inputmode="decimal" min="0" max="5" step="any" placeholder="标定或自动估计">
        </label>
        <label id="leftField">左手绳长（米）
          <input id="leftLength" type="number" inputmode="decimal" min="0" max="5" step="any" placeholder="留空与右手相同">
        </label>
      </div>
      <small id="lengthHint" aria-live="polite"></small>
    </div>
    <p>按原片方向解析，练习时可开启模型镜像。遮挡、深度和绕绳关系为估算。</p>
    <p>限 120 秒、256 MB 以内。原片和结果保存在本机。</p>
    <button class="primary" id="submit">开始解析</button>
    <footer><button class="link" id="import">导入 Agent JSON</button><a href="/api/schema" download="yoyo.schema.json">下载协议</a></footer>
    <input type="file" id="json" accept=".json" hidden>`)
  let file
  const group=$('#group'),mode=$('#lengthMode'),right=$('#cordLength'),left=$('#leftLength')
  function showLengthOptions(){
    const {lengthSolver:supported,count,freeEnd}=models.divisions[group.value]
    const dual=count===2
    $('#modeField').hidden=$('#lengthFields').hidden=!supported
    $('#lengthLabel').textContent=t(dual?'右手绳长（米）':'整绳长度（米）')
    $('#leftField').hidden=!dual
    const hint={
      '':'自动匹配原片和组别的本地标定，未指定模式时按画面还原绳路。',
      adaptive:'按可见绳路还原，未确认的余量不会强行弯成松圈。',
      fixed:'每帧用足放出的绳长。绳长估计偏大时，直线可能弯曲。'
    }[mode.value]
    $('#lengthHint').textContent=t(freeEnd?'绳长从系绳中指量到自由端，球离绳时绳长不变。':'')+t(hint)
  }
  group.onchange=mode.onchange=showLengthOptions
  showLengthOptions()
  const pick=f=>{file=f;$('#fileName').textContent=f?.name||t('点击选择或拖入视频')}
  $('#file').onchange=e=>pick(e.target.files[0])
  $('#drop').ondragover=e=>e.preventDefault()
  $('#drop').ondrop=e=>{e.preventDefault();pick(e.dataTransfer.files[0])}
  click('import',()=>$('#json').click())
  $('#json').onchange=async e=>{
    const file=e.target.files[0]
    if(!file)return
    try{
      const row=await api('clips',{method:'POST',headers:{'Content-Type':'application/json'},body:await file.text()})
      await load(row.id)
    }catch(e){showError(e)}
  }
  click('submit',async()=>{
    if(!file)return $('#file').click()
    if(file.size>256*1024**2)return showError(Error(t('请选择 256 MB 以内的视频')))
    const body=new FormData()
    body.set('video',file);body.set('division',group.value)
    if(!$('#lengthFields').hidden){
      if(mode.value)body.set('length_mode',mode.value)
      const dual=models.divisions[group.value].count===2
      right.required=dual&&left.value!==''
      for(const input of dual?[right,left]:[right]){
        input.setCustomValidity(input.valueAsNumber===0?t('绳长须大于 0 米'):'')
        if(!input.reportValidity())return
        if(input.value)body.append('cord_lengths',input.value)
      }
    }
    
    dialog('正在解析','<p id="phase">准备视频和模型…</p><progress max="100" value="0"></progress><p>可关闭窗口继续练习，完成后在「我的招式」中查看。</p>')
    const task=$('#phase'),bar=$('progress')
    try{
      const {id:key}=await api('analyze',{method:'POST',body})
      while(true){
        const row=await api('jobs/'+key)
        if(row.error)throw Error(t(row.error))
        if(row.clip){
          
          if(modal.open&&task.isConnected)await load(key,row.clip.video)
          else toast(t('解析完成，已保存到「我的招式」'))
          break
        }
        bar.value=row.progress
        task.textContent=t(row.progress===0?'等待解析':row.progress<90?'追踪人体、手指和球位':'重建绳路并生成回放')+' · '+row.progress+'%'
        await new Promise(r=>setTimeout(r,400))
      }
    }catch(err){
      
      if(modal.open&&task.isConnected)showError(err)
      else toast(err.message)
    }
  })
}
function setName(name){
  clip.name=name
  $('#name').textContent=$('#name').title=name
}
async function library(){
  try{
    const rows=await api('clips')
    dialog('我的招式',`
      <div class="division-filters" role="group" aria-label="按组别查看"></div>
      <ul class="clip-list" aria-label="招式列表"></ul>
      <p class="library-status" role="status"></p>
      <footer><a download="motion.json" ${id?'':'hidden'} href="/api/clips/${id}">导出当前动作 JSON</a><button class="link" id="add">上传或导入</button></footer>`)
    mountLibrary(content,{
      divisions:models.divisions,rows,current:id,precise,
      open:row=>load(row.id,row.video),
      async remove(row){
        const next=rows.find(r=>r.id!==row.id)
        await api('clips/'+row.id,{method:'DELETE'})
        if(row.id===id){
          if(next)showClip(next.id,expandMotion(await api('clips/'+next.id)),next.video)
          else empty()
          const link=content.querySelector('a[download="motion.json"]')
          if(link){
            link.hidden=!id
            link.href='/api/clips/'+id
          }
        }
        const url=new URL(location.href)
        if(url.searchParams.get('clip')===row.id){
          for(const key of ['clip','t','view'])url.searchParams.delete(key)
          history.replaceState(null,'',url)
        }
        return id
      },
      async rename(row,name){
        const saved=await api('clips/'+row.id,{
          method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({name})
        })
        if(id===saved.id)setName(saved.name)
        return saved.name
      }
    })
    click('add',upload)
  }catch(err){
    dialog('我的招式','<p class="error">'+esc(err.message)+'</p><button class="link" id="retry">重新加载</button>')
    click('retry',library)
  }
}
click('desk',()=>{modal.close();viewer.view();selectView('home')})
let state
function updateStatus(next){
  state=next
  const badge=$('#agentStatus')
  if(badge){
    badge.textContent=t(next.ready?'Agent 已就绪':'等待配置')
    badge.classList.toggle('ready',next.ready)
  }
  $('#update').hidden=!next.update
  if(next.update)$('#update').title=t('下载并安装更新')+' · '+next.update
}
function agentSetup(){
  dialog('连接你的 Agent',`
    <div class="agent-bar"><span id="agentStatus" role="status"></span><div class="languages">${$('.languages').innerHTML}</div></div>
    <p>将下面的提示复制给本机 Agent。它会检查模型并安装分析技能，完成后这里会自动更新。</p>
    <textarea readonly rows="4" id="prompt" aria-label="Agent prompt"></textarea>
    <button class="primary" id="copy"><i data-lucide="copy"></i><span>复制提示</span></button>
    <footer><small>稍后可在使用指南中重新打开。</small><button class="link" id="practice">开始练习</button></footer>`)
  updateStatus(state)
  const prompt=$('#prompt')
  prompt.value=en
    ? 'Read "'+state.bootstrap+'" and follow its steps to configure the bundled YoYo CopyCat CLI and install the analysis skill for this agent.'
    : '请阅读「'+state.bootstrap+'」，按步骤为当前环境配置随包安装的 YoYo CopyCat CLI 并安装分析 Skill。'
  click('copy',async()=>{
    try{
      await navigator.clipboard.writeText(prompt.value)
      $('#copy span').textContent=t('已复制')
    }catch{
      prompt.select()
      $('#copy span').textContent=t('已选中文本，请手动复制')
    }
  })
  click('practice',()=>modal.close())
  if(state.welcome)modal.addEventListener('close',()=>{
    api('preferences?welcomed=true',{method:'POST'}).catch(e=>toast(e.message))
  },{once:true})
}
document.addEventListener('click',async event=>{
  const lang=event.target.closest('[data-lang]')?.dataset.lang
  if(!lang||lang===state.language)return
  try{
    await api('preferences?language='+lang,{method:'POST'})
    const url=new URL(location.href)
    if(id){
      url.searchParams.set('clip',id)
      url.searchParams.set('t',now)
    }
    location.replace(url)
  }catch(error){toast(error.message)}
})
let stopping=false
click('quit',()=>{
  dialog('退出 YoYo CopyCat',`
    <p>退出会停止本地服务，正在解析的任务会先完成。只关闭网页可让服务继续运行。</p>
    <footer><button id="cancelQuit">取消</button><button id="confirmQuit" class="primary">退出</button></footer>`)
  click('cancelQuit',()=>modal.close())
  click('confirmQuit',async()=>{
    try{
      await api('stop',{method:'POST',headers:{'X-YoYo-Action':'stop'}})
      stopping=true
      dialog('正在退出','<p>可以关闭此标签页。下次使用时请重新启动 YoYo CopyCat。</p>')
      $('#close').hidden=true
      modal.oncancel=event=>event.preventDefault()
    }catch{toast(t('本地服务暂时不可用'))}
  })
})
click('update',async()=>{
  const button=$('#update')
  button.disabled=true
  toast(t('下载中…'))
  try{
    await api('update',{method:'POST',headers:{'X-YoYo-Action':'install'}})
    stopping=true
    dialog('下载并安装更新','<p>安装程序已启动，请在安装完成后重新打开应用。</p>')
  }catch{
    button.disabled=false
    toast(t('更新失败，请在解析结束后重试。'))
  }
})
function empty(){
  pause()
  id=clip=null
  video.pause()
  video.removeAttribute('src')
  video.load()
  $('#player').removeAttribute('aria-busy')
  $('#empty').hidden=false
  $('#steps').replaceChildren()
  $('#count').textContent=''
  $('#stepDirection').hidden=true
}
const groupNames=feature=>Object.entries(models?.divisions??{})
  .filter(([,spec])=>spec[feature]).map(([name])=>esc(name)).join(en?', ':'、')
click('help',()=>{
  dialog('使用指南',`
    <div class="agent-bar"><button class="link" id="setup">Agent 设置</button><span id="agentStatus"></span></div>
    ${en?`
    <p><b>Explore the trick</b><br>Drag to rotate, right-drag to pan and scroll to zoom. On touchscreens, pinch or pan with two fingers. Use the frame icon to focus on the hands and the curved arrow to reset.</p>
    <p><b>Mirror practice</b><br>Mirror flips the model, string, trails and finger labels. The video, instructions and exported motion keep their original orientation. Opening another replay resets the mirror.</p>
    <p><b>Slow practice</b><br>Pick a step to jump to it. Use Space to play or pause, arrow keys to step through frames and Loop step to repeat a move.</p>
    <p><b>String length</b><br>For ${groupNames('lengthSolver')}, include string wound on the axle. Left and right follow the original skeleton. Match video shows the reconstructed 3D length and records unexplained slack separately.</p>
    <p><b>${groupNames('freeEnd')} offstring</b><br>Measure from the tied middle finger to the free end. The label shows whether the axle touches the string. Focus on the hands to follow the catch.</p>
    <p><b>Read the replay</b><br>Orange and teal distinguish strings. Only the tied middle finger lights up. Blue dots trace the yo-yo. Check inferred contacts, depth, wraps and axle direction against the video.</p>`:`
  <p><b>观察动作</b><br>拖动旋转，右键拖动平移，滚轮缩放。触屏可双指缩放和平移。点击取景框聚焦双手，点击回转箭头复位。</p>
  <p><b>镜像练习</b><br>点击「镜像」左右翻转模型、球、配重、绳和轨迹。左上角的手指提示跟随模型。原片、步骤和导出数据保持原方向。打开另一条回放时恢复原方向。</p>
  <p><b>慢放练习</b><br>点击步骤跳转，按空格播放或暂停，方向键逐帧查看。开启步骤循环可反复练习一个动作。</p>
  <p><b>绳长设置</b><br>上传 ${groupNames('lengthSolver')} 视频时可填整绳长度，包含轴上卷绕的部分。双绳按原片骨架区分左右手。选择「按画面」时，左上角只显示已还原的三维绳路长度，未确认的余量单独记录。</p>
  <p><b>${groupNames('freeEnd')} 离绳</b><br>上传时会按原片和组别匹配本地标定。整绳长度从系绳中指量到自由端。回放标记了球轴接触时，左上角显示「搭绳」，其余时刻显示「离绳」。点击取景框可同时查看双手、整绳和球。</p>
  <p><b>阅读结果</b><br>绳线以橙色显示，只有系绳的中指关节会高亮。左上角按绳序列出系绳和托绳的手指。蓝色虚线是球的历史轨迹。遮挡处的指位、深度、球轴与绕法为估计，可打开原片核对。</p>
`}
    <p><b>联系作者</b><br><span>可将动作 JSON 和对应视频打包后发至</span> <a href="mailto:${esc(state.email)}">${esc(state.email)}</a>${en?'. ':'。'}<span>请先确认文件中没有需要保密的信息。</span></p>
    <footer><a href="${esc(state.repository)}" target="_blank" rel="noopener">GitHub · v${esc(state.version)}</a><a href="/api/schema" download="yoyo.schema.json">下载 JSON Schema</a><a href="/docs" target="_blank">本地 API 文档</a></footer>`)
  updateStatus(state)
  click('setup',agentSetup)
})

click('emptyAdd',upload)
click('upload',upload);click('library',library);click('close',()=>modal.close())
click('prev',()=>step(-1));click('next',()=>step(1));click('play',toggle)
click('loop',()=>repeat('all'));click('segment',()=>repeat('step'))
click('compare',()=>{video.hidden=!video.hidden;$('#compare').classList.toggle('on',!video.hidden);if(video.hidden)video.pause();else sync(true)})
click('mirror',()=>{
  if(!clip)return
  mirror($('#mirror').getAttribute('aria-pressed')!=='true')
  viewer.show(now)
})
click('expand',async()=>{if(document.fullscreenElement)await document.exitFullscreen();else await $('#player').requestFullscreen()})
seek.oninput=()=>{pause();render(Number(seek.value))}
all('[data-view]').forEach(el=>el.onclick=()=>{selectView(el.dataset.view);viewer.view(el.dataset.view)})
all('[data-layer]').forEach(el=>el.onchange=()=>{viewer.settings[el.dataset.layer]=el.checked;if(clip)viewer.show(now)})
click('zoomIn',()=>viewer.zoom(.8));click('zoomOut',()=>viewer.zoom(1.25))
click('hands',()=>{selectView('home');viewer.view('hands')})
click('reset',()=>{selectView('home');viewer.view()})
$('#stage').addEventListener('pointermove',e=>{if(e.buttons&&e.target.tagName==='CANVAS')selectView('home')})
window.addEventListener('keydown',e=>{
  if(!clip||modal.open||e.target.tagName==='SELECT'||e.altKey||e.ctrlKey)return
  if(e.code==='Space'&&(e.target.id==='mirror'||e.target.matches('[data-layer]')))return
  if(['Space','ArrowRight','ArrowLeft'].includes(e.code)){
    e.preventDefault()
    if(e.code==='Space')toggle()
    else step(e.code==='ArrowRight'?1:-1)
  }
})
async function init(){
  const [prefs,catalog,rows]=await Promise.all([api('status'),api('models'),api('clips')])
  models=catalog
  setLanguage(prefs.language)
  all('[data-lang]').forEach(el=>el.setAttribute('aria-pressed',String(el.dataset.lang===prefs.language)))
  updateStatus(prefs)
  viewer=studio($('#stage'),models)
  const params=new URLSearchParams(location.search)
  const key=params.get('clip')
  const selected=rows.find(row=>row.id===key)
  const first=selected||rows[0]
  if(first){
    await load(first.id,first.video,selected?Number(params.get('t'))||0:0)
    if(selected&&params.get('view')==='hands')viewer.view('hands')
  }else empty()
  if(key&&!selected)toast(t('未找到指定记录'))
  if(state.welcome)agentSetup()
  let pending
  async function refresh(){
    if(stopping)return
    try{
      const next=await api('status')
      if(next.published?.id!==state.published?.id)pending=next.published
      updateStatus(next)
      if(pending&&!modal.open&&!playing){
        const row=pending
        pending=null
        await load(row.id,row.video)
      }
    }catch(error){console.warn(error.message)}
    setTimeout(refresh,2000)
  }
  setTimeout(refresh,2000)
}
init().catch(e=>{console.error(e);toast(t('加载失败')+' · '+e.message)})
