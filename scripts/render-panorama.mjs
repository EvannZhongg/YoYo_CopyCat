import {readFileSync} from 'node:fs'
import {pipeline} from 'node:stream/promises'
import {chromium} from 'playwright-core'
import {createServer} from 'vite'

async function launch(preferred){
  const channels=preferred?[preferred]:['chrome','msedge']
  const errors=[]
  for(const channel of channels){
    try{
      return await chromium.launch({channel,args:['--enable-unsafe-swiftshader']})
    }catch(error){
      errors.push(error.message)
    }
  }
  throw Error(errors.join('\n'))
}

async function* frames({motion,width,fps,start,frameCount,position,yaw,pitch,firstPerson,browser:channel}){
  const server=await createServer({
    root:'web',configFile:false,logLevel:'error',appType:'mpa',
    optimizeDeps:{noDiscovery:true},
    server:{host:'127.0.0.1',port:0,hmr:false,watch:null}
  })
  let browser
  try{
    await server.listen()
    browser=await launch(channel)
    const page=await browser.newPage()
    page.on('pageerror',error=>console.error(error.message))
    await page.goto(new URL('/panorama.html',server.resolvedUrls.local[0]).href)
    await page.waitForFunction(()=>window.panorama)
    await page.evaluate(data=>window.panorama.load(data),motion)
    const viewpoint={position:position??undefined,yaw,pitch:pitch??undefined,firstPerson}
    for(let i=0;i<frameCount;i++){
      const png=await page.evaluate(({time,width,viewpoint})=>{
        const canvas=window.panorama.render(time,width,width/2,viewpoint)
        if(canvas.getContext('webgl2').isContextLost())throw Error('WebGL 上下文已丢失')
        const image=canvas.toDataURL('image/png')
        if(!image.startsWith('data:image/png;base64,'))throw Error('无法读取全景画面')
        return image.slice('data:image/png;base64,'.length)
      },{time:start+i/fps,width,viewpoint})
      yield Buffer.from(png,'base64')
      if((i+1)%fps===0)console.error(`已渲染 ${i+1}/${frameCount} 帧`)
    }
  }finally{
    try{await browser?.close()}finally{await server.close()}
  }
}

try{
  await pipeline(frames(JSON.parse(readFileSync(0,'utf8'))),process.stdout)
}catch(error){
  console.error(error.message)
  process.exitCode=1
}
