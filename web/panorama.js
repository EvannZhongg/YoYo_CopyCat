import manifest from '../models/manifest.json' with {type:'json'}
import {setLanguage,t as localize} from './i18n.js'
import {expandMotion} from './motion.js'
import {studio} from './scene.js'

setLanguage(new URLSearchParams(location.search).get('lang'))
const $=selector=>document.querySelector(selector)
const input=$('#motion'), time=$('#time'), status=$('#status'), timeline=$('#timeline')
let viewer

window.panorama={
  async load(data){
    const clip=expandMotion(data)
    if(!viewer)viewer=studio($('#preview'),manifest,{panorama:true})
    await viewer.ready
    viewer.load(clip,clip.frames[0].t)
    return clip.duration
  },
  render(seconds,width,height,viewpoint){
    viewer.show(seconds)
    return viewer.renderPanorama(width,height,viewpoint)
  }
}

function preview(){
  const seconds=Number(time.value)
  window.panorama.render(seconds,1280,640)
  $('output').textContent=`${seconds.toFixed(3)} s`
}

time.addEventListener('input',preview)
input.addEventListener('change',async()=>{
  const [file]=input.files
  if(!file)return
  input.disabled=true
  status.hidden=timeline.hidden=true
  try{
    time.max=await window.panorama.load(JSON.parse(await file.text()))
    time.value=0
    preview()
    timeline.hidden=false
  }catch(error){
    status.textContent=`${localize('加载失败')} · ${error.message}`
    status.hidden=false
  }finally{
    input.disabled=false
  }
})
