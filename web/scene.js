import * as T from 'three'
import {axleRadius,bearingAngles,bearingAt,cordRadius,surfaceCord} from './groove.js'
import {sampleCord} from './cord.js'
import {OrbitControls} from 'three/addons/controls/OrbitControls.js'
import {RoomEnvironment} from 'three/addons/environments/RoomEnvironment.js'

const vec = p => new T.Vector3(...p)
const up = vec([0,1,0])
const white = material(0xc5d0e1), joint = material(0x455268,.43), rim = material(0x9aaec9,.54)
const blue = material(0x1753f6,.52,.23), black = material(0x202c42,.3)
const porcelain = material(0xe6ebf3,.09,.45)
const orange = new T.MeshBasicMaterial({color:0xff6415})
const sphere = new T.SphereGeometry(1,32,20), cylinder = new T.CylinderGeometry(1,1,1,14)
function material(color,metalness=.13,roughness=.38) {
  return new T.MeshStandardMaterial({color,metalness,roughness})
}
function mesh(group,geometry,mat) {
  const obj = new T.Mesh(geometry,mat)
  group.add(obj)
  obj.castShadow = obj.receiveShadow = true
  return obj
}
function oval(group,mat,scale,pos=[0,0,0]) {
  const m=mesh(group,sphere,mat)
  m.scale.set(...scale); m.position.set(...pos)
  return m
}
function turn(points) {
  return new T.LatheGeometry(points.map(p=>new T.Vector2(...p)),64)
}
function between(m,a,b,r) {
  const d=b.clone().sub(a)
  m.position.lerpVectors(a,b,.5)
  m.scale.set(r,d.length(),r)
  if (d.lengthSq()>1e-10) m.quaternion.setFromUnitVectors(up,d.normalize())
  return m
}
function ring(group,radius,tube,y,mat) {
  const m=mesh(group,new T.TorusGeometry(radius,tube,10,64),mat)
  m.rotation.x=Math.PI/2; m.position.y=y
  return m
}

function figure(scene) {
  const root=new T.Group(), chest=new T.Group(), head=new T.Group()
  root.add(chest,head); scene.add(root)
  const shell=mesh(chest,turn([[0,-.405],[.118,-.405],[.136,-.393],[.143,-.35],
    [.146,-.29],[.158,-.22],[.181,-.154],[.193,-.085],[.19,-.022],[.177,.013],
    [.139,.035],[.082,.058],[.065,.059],[0,.053]]),white)
  shell.scale.z=.595
  oval(chest,joint,[.138,.084,.089],[0,-.408,0])
  oval(chest,white,[.164,.119,.107],[0,-.493,0])
  oval(chest,joint,[.072,.107,.063],[0,.079,0])
  ring(chest,.076,.004,.055,rim).scale.y=.84
  mesh(head,turn([[0,-.117],[.037,-.113],[.06,-.094],[.076,-.056],[.087,-.011],
    [.088,.024],[.085,.052],[.077,.075],[.064,.092],[.046,.104],[.025,.111],[0,.114]]),porcelain).scale.z=1.15
  for(const side of [-1,1]){
    oval(head,rim,[.009,.029,.026],[side*.084,-.018,-.007])
    oval(head,joint,[.006,.023,.021],[side*.09,-.018,-.007])
    oval(head,white,[.004,.017,.016],[side*.095,-.018,-.007])
    oval(head,blue,[.003,.006,.006],[side*.098,-.018,-.007])
  }
  // Inlaid mark on the chest.
  for(let i=0;i<3;i++){
    const line=mesh(chest,new T.BoxGeometry(.007,.027-i*.005,.002),blue)
    line.position.set(.076+i*.011,-.089,.106-i*.003)
    line.rotation.z=-.45;line.rotation.y=.38
  }
  const segments=[]
  function limb(from,to,r1,r2,mat=white) {
    const g=new T.Group()
    root.add(g)
    mesh(g,turn([[0,-.475],[r1*.78,-.46],[r1*.94,-.424],[r1,-.33],[r1*.99,-.23],
      [r1*.94,-.09],[(r1+r2)/2,.08],[r2*1.04,.28],[r2,.381],[r2*.95,.42],[r2*.74,.437],[0,.439]]),mat)
    mesh(g,turn([[0,-.5],[r1*.79,-.5],[r1*.8,-.443],[r2*.81,.415],[r2*.81,.5],[0,.5]]),joint)
    mesh(g,turn([[r2*.995,.37],[r2*1.012,.38],[r2*1.003,.392],[r2*.98,.396]]),rim)
    const base=oval(root,joint,[r1*.81,r1*.81,r1*.81])
    segments.push(body=>{
      base.position.copy(body[from])
      between(g,body[from],body[to],1)
    })
  }
  const hands=[]
  for(let i=0;i<2;i++) {
    const shoulder=oval(root,porcelain,[.079,.079,.079])
    const cap=oval(root,rim,[.012,.043,.043])
    const inset=oval(root,white,[.012,.035,.035])
    segments.push(body=>{
      shoulder.position.copy(body[5+i])
      cap.position.copy(shoulder.position); cap.position.x+=i?-.07:.07
      inset.position.copy(cap.position); inset.position.x+=i?-.004:.004
    })
    limb(5+i,7+i,.061,.045)
    limb(7+i,9+i,.052,.031,porcelain)
    limb(11+i,13+i,.082,.057)
    limb(13+i,15+i,.06,.039)
    const shoe=oval(root,joint,[.056,.053,.125])
    segments.push(body=>{shoe.position.copy(body[15+i]);shoe.position.z+=.054})
    const wrist=oval(root,joint,[.031,.031,.031])
    const palm=oval(root,white,[.041,.061,.023])
    const bands=[mesh(root,cylinder,rim),mesh(root,cylinder,blue)]
    const digits=[]
    for(let j=1;j<21;j++){
      const base=j%4===1
      const radius=base?.012:(j<5?.011:j>16?.008:.0095)
      const knuckle=oval(root,j%4===0?porcelain:rim,[radius*.98,radius*.98,radius*.98])
      const bone=mesh(root,cylinder,porcelain)
      digits.push(h=>{
        knuckle.position.copy(h[j])
        const a=h[base?0:j-1],b=h[j]
        between(bone,a,b,radius)
        bone.scale.y*=base?1:.88
      })
    }
    hands.push((h,body)=>{
      wrist.position.copy(h[0])
      const forward=h[9].clone().sub(h[0]).normalize()
      const z=h[5].clone().sub(h[17]).cross(forward).normalize()
      palm.quaternion.setFromRotationMatrix(new T.Matrix4().makeBasis(forward.clone().cross(z),forward,z))
      palm.position.lerpVectors(h[0],h[9],.52)
      const a=body[7+i].clone().lerp(h[0],.84),b=a.clone().lerp(h[0],.36)
      between(bands[0],a,b,.032);between(bands[1],a,a.clone().lerp(b,.4),.033)
      digits.forEach(update=>update(h))
    })
  }
  return {root,pose({body,L,R,balls}){
    chest.position.lerpVectors(body[5],body[6],.5)
    const across=body[5].clone().sub(body[6]).normalize()
    const torsoUp=chest.position.clone().sub(body[11].clone().lerp(body[12],.5))
    const front=across.clone().cross(torsoUp).normalize()
    if(front.lengthSq()>0){
      chest.quaternion.setFromRotationMatrix(new T.Matrix4().makeBasis(
        across,front.clone().cross(across),front))
    }
    head.position.copy(chest.position).add(vec([0,.173,.025]).applyQuaternion(chest.quaternion))
    const tilt=body[0].clone().sub(chest.position)
    head.rotation.set(.27+T.MathUtils.clamp(-tilt.y+.12,-.1,.21),
      T.MathUtils.clamp(tilt.x*3+balls[0].x*.32,-.8,.8),chest.rotation.z*.5)
    segments.forEach(update=>update(body))
    hands[0](L,body);hands[1](R,body)
  }}
}

function yoyo(spec,profile,index) {
  const obj=new T.Group()
  const r=spec.diameter/2000, w=spec.width/2000, gap=spec.gap/2000
  const color=index?material(0x7439dd,.42):blue
  const axle=mesh(obj,cylinder,rim)
  axle.scale.set(axleRadius,w*2,axleRadius)
  for(const side of [-1,1]){
    const half=new T.Group()
    obj.add(half);half.rotation.z=side<0?Math.PI:0
    const mid=profile==='loop'?.94:profile==='wide'?.52:.66
    const wall=turn([[.003,gap],[r*.37,gap],[r*mid,w*.32],[r*.91,w*.55],
      [r*.99,w*.7],[r,w*.89],[r*.96,w],[r*.81,w],[r*.76,w*.94],[r*.73,w*.73],
      [r*.55,w*.55],[r*.32,w*.43],[r*.22,w*.78],[.003,w*.78],[.003,gap]])
    mesh(half,wall,color)
    ring(half,r*.94,.0011,w*.99,rim)
    ring(half,r*.65,.00065,w*.64,white)
    ring(half,r*.28,.0008,w*.71,rim)
    oval(half,black,[.004,.002,.004],[0,w*.81,0])
  }
  return obj
}

export function studio(container,models){
  const scene=new T.Scene(), camera=new T.PerspectiveCamera(32,1,.01,32)
  const renderer=new T.WebGLRenderer({antialias:true,alpha:true})
  container.prepend(renderer.domElement)
  renderer.setPixelRatio(Math.min(window.devicePixelRatio,2))
  renderer.shadowMap.enabled=true
  renderer.shadowMap.type=T.PCFShadowMap
  const env=new RoomEnvironment(), gen=new T.PMREMGenerator(renderer)
  scene.environment=gen.fromScene(env,.04).texture
  scene.environmentIntensity=.39
  env.dispose();gen.dispose()
  const key=new T.DirectionalLight(0xfffaff,1.62)
  key.position.set(1.8,3,1.55)
  key.castShadow=true;key.shadow.mapSize.set(2048,2048)
  Object.assign(key.shadow.camera,{left:-1,right:1,bottom:-1.1,top:1.1,near:.1,far:8})
  key.shadow.normalBias=.0015;key.shadow.bias=-.00015;key.shadow.radius=3
  const back=new T.DirectionalLight(0xcce4ff,1.62)
  back.position.set(-1,2,-2)
  scene.add(key,back,new T.HemisphereLight(0xebf4ff,0x899db3,.38))

  const grid=new T.GridHelper(16,80,0x97acc7,0xacbfd6)
  grid.position.y=-1.405
  grid.material.transparent=true; grid.material.opacity=.32
  scene.fog=new T.FogExp2(0xeff4f9,.11)
  scene.add(grid)
  const rig=figure(scene)
  // Geometry starts at the origin. Keep it hidden until all joints have poses.
  rig.root.visible=false
  const balls=new T.Group(), cords=new T.Group(), trails=new T.Group()
  scene.add(balls,cords,trails)
  const weight=oval(scene,blue,[.016,.016,.016])
  weight.visible=false
  const pool={}
  for(const profile in models.profiles)
    pool[profile]=[0,1].map(i=>yoyo(models.profiles[profile],profile,i))
  const settings={rig:true,trail:true,cord:true,grid:true}
  const controls=new OrbitControls(camera,renderer.domElement)
  controls.minDistance=.15;controls.maxDistance=6
  controls.zoomSpeed=.85;controls.enableDamping=false
  controls.addEventListener('change',draw)
  const axis=container.querySelector('.axis')
  function draw(){
    renderer.render(scene,camera)
    if(axis){
      const ctx=axis.getContext('2d')
      ctx.clearRect(0,0,160,160)
      ;[[1,0,0,'#ed6561','X'],[0,1,0,'#30ad82','Y'],[0,0,1,'#487dff','Z']].map(a=>{
        const p=vec(a).applyQuaternion(camera.quaternion.clone().invert())
        return {x:80+47*p.x,y:80-47*p.y,z:p.z,color:a[3],letter:a[4]}
      }).sort((a,b)=>a.z-b.z).forEach(({x,y,color,letter})=>{
        ctx.beginPath();ctx.moveTo(80,80);ctx.lineTo(x,y);ctx.strokeStyle=color;ctx.lineWidth=4;ctx.stroke()
        ctx.beginPath();ctx.arc(x,y,14,0,Math.PI*2);ctx.fillStyle=color;ctx.fill()
        ctx.fillStyle='white';ctx.font='bold 18px Arial';ctx.textAlign='center';ctx.fillText(letter,x,y+6)
      })
    }
  }
  let clip,current
  function view(mode='home'){
    let d=Math.max(1,1.13/camera.aspect)
    const target=vec([0,-.19,.21])
    let delta=vec([-.55,.28,1.84])
    if(mode==='front')delta=vec([0,0,1.95])
    if(mode==='side')delta=vec([1.95,.12,0])
    if(mode==='top')delta=vec([0,1.9,.001])
    if(mode==='back')delta=vec([0,.15,-1.95])
    if(mode==='hands'&&current) {
      target.copy(current.L[7]).lerp(current.R[10],.5).lerp(current.balls[0],.33)
      delta=vec([0,0,1.05])
    }
    controls.target.copy(target)
    // Fit the complete hand and ball motion, including a sideways throw
    // near the camera. Keep the explicit hand close-up independent.
    if(clip && mode!=='hands'){
      const toward=delta.clone().normalize()
      const right=up.clone().cross(toward).normalize()
      const vertical=toward.clone().cross(right)
      const slope=Math.tan(T.MathUtils.degToRad(camera.fov/2))
      const p=new T.Vector3()
      for(const f of clip.frames){
        for(const point of [...f.balls,f.L[7],f.R[7],f.L[10],f.R[10]]){
          p.fromArray(point).sub(target)
          const extent=Math.max((Math.abs(p.dot(right))+.065)/camera.aspect,
            Math.abs(p.dot(vertical))+.065)
          d=Math.max(d,(extent/slope+p.dot(toward))/delta.length())
        }
      }
    }
    camera.position.copy(target).addScaledVector(delta,d)
    controls.update();draw()
  }
  function resize(){
    const {clientWidth:w,clientHeight:h}=container
    if(!w||!h)return
    camera.aspect=w/h;camera.updateProjectionMatrix()
    renderer.setSize(w,h,false);draw()
  }
  new ResizeObserver(resize).observe(container)
  resize();view()
  const trailMats=Array.from({length:32},(_,i)=>new T.MeshBasicMaterial({color:0x2565ff,transparent:true,opacity:(32-i)*.031}))
  let turns
  function sample(t){
    const frames=clip.frames
    let lo=0,hi=frames.length
    while(lo+1<hi){
      const mid=(lo+hi)>>1
      if(frames[mid].t<=t)lo=mid
      else hi=mid
    }
    const a=frames[lo], b=frames[lo+1]||a
    const x=a===b?0:(t-a.t)/(b.t-a.t)
    const blend=(p,q)=>vec(p).lerp(vec(q||p),x)
    const f={weight:a.weight&&blend(a.weight,b.weight),turn:bearingAt(turns,lo,x)}
    for(const k of ['body','L','R','balls','axes']){
      if(a[k])f[k]=a[k].map((p,i)=>blend(p,b[k]?.[i]))
    }
    f.strings=a.strings.map((_,j)=>sampleCord(a,b,j,x).map(vec))
    return [f,lo]
  }
  function show(t){
    const [f,idx]=sample(t)
    const phase=clip.frames[idx+(t>clip.frames[idx].t && idx+1<clip.frames.length?1:0)].phase
    const label=container.querySelector('#cordState')
    if(label){
      const names={normal:'常态',throw:'发球',return:'回收'}
      const state=phase?.map((tag,j)=>{
        const points=f.strings[j]
        let length=0
        for(let i=1;i<points.length;i++)length+=points[i].distanceTo(points[i-1])
        return names[tag]+' '+Math.round(length*100)+' cm'
      }).join(' / ')||''
      if(label.textContent!==state)label.textContent=state
    }
    current=f
    rig.root.visible=settings.rig;rig.pose(f)
    grid.visible=settings.grid
    weight.visible=!!f.weight
    if(f.weight)weight.position.copy(f.weight)
    f.balls.forEach((p,i)=>{
      const obj=balls.children[i]
      obj.position.copy(p)
      const axis=f.axes?.[i]||vec(clip.division==='2A'?[1,0,0]:[.08,0,1])
      obj.quaternion.setFromUnitVectors(up,axis.normalize())
    })
    let n=0
    cords.visible=settings.cord
    for(const route of f.strings){
      // Retain protocol lengths for the HUD. Apply the bearing radius
      // only to the display geometry after interpolation.
      const path=clip.division==='1A' && f.axes
        ? surfaceCord(route.map(p=>p.toArray()),f.balls[0].toArray(),f.axes[0].toArray(),
            models.profiles[models.divisions[clip.division].profile],f.turn).map(vec)
        : route
      for(let i=1;i<path.length;i++){
        if(path[i].distanceToSquared(path[i-1])<1e-16)continue
        const part=cords.children[n++]||mesh(cords,cylinder,orange)
        part.visible=true
        between(part,path[i-1],path[i],cordRadius)
      }
    }
    for(;n<cords.children.length;n++)cords.children[n].visible=false
    trails.visible=settings.trail
    let used=0
    if(settings.trail){
      f.balls.forEach((pos,i)=>{
        let prev=pos,dist=0,j=0
        for(let k=idx;k>=0&&j<32&&t-clip.frames[k].t<1.25;k--){
          const next=vec(clip.frames[k].balls[i])
          const delta=prev.distanceTo(next)
          for(;dist<delta&&j<32;dist+=.022){
            const dot=trails.children[used++]||mesh(trails,sphere,trailMats[j])
            dot.visible=true;dot.material=trailMats[j++]
            dot.position.lerpVectors(prev,next,dist/delta)
            dot.scale.setScalar(.0033*(1-j/50))
          }
          dist-=delta; prev=next
        }
      })
    }
    for(;used<trails.children.length;used++)trails.children[used].visible=false
    draw()
  }
  return {settings,show,view,
    zoom(n){
      camera.position.sub(controls.target).multiplyScalar(n).add(controls.target)
      controls.update()
    },
    load(data,t){
      clip=data
      turns=data.division==='1A' ? bearingAngles(data.frames) : []
      const {profile,count}=models.divisions[clip.division]
      balls.clear()
      balls.add(...pool[profile].slice(0,count))
      show(t);view()
    }
  }
}

