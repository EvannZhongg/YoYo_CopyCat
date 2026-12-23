import {t as localize,en} from './i18n.js'
import * as T from 'three'
import manifest from '../models/manifest.json' with {type:'json'}
import {axleRadius,throatRatio,mountAngles,mountAt,cordRadius,surfacePath} from './groove.js'
import {position,sampleCord,fingerContacts} from './cord.js'
import {OrbitControls} from 'three/addons/controls/OrbitControls.js'
import {RoomEnvironment} from 'three/addons/environments/RoomEnvironment.js'
import {DecalGeometry} from 'three/addons/geometries/DecalGeometry.js'

const vec = p => new T.Vector3(...p)
const up = vec([0,1,0])
const lateral = vec([1,0,0])
const white = material(0xc5d0e1), joint = material(0x455268,.43), rim = material(0x9aaec9,.54)
const blue = material(0x1753f6,.52,.23), black = material(0x202c42,.3)
const porcelain = material(0xe6ebf3,.09,.45)
const orange = new T.MeshBasicMaterial({color:0xff6415})
const cordsByIndex=[{name:'橙绳',color:orange.color},{name:'青绳',color:new T.Color(0x008981)}]
const sphere = new T.SphereGeometry(1,24,16), cylinder = new T.CylinderGeometry(1,1,1,14)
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
function turn(points,segments=48) {
  return new T.LatheGeometry(points.map(p=>new T.Vector2(...p)),segments)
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

// A single palm spans the metacarpals. The thumb saddle sits on its
// radial edge, and the visible phalanges taper from knuckle to fingertip.
const handShell=manifest.rig.handShell
const palmShell=turn(handShell.palmProfile)
const phalanx=turn([[0,-.46],[.78,-.46],[.98,-.39],[1,-.29],[.95,.08],
  [.91,.34],[.79,.44],[0,.45]],16)
function makeHand(root,i) {
  const wrist=oval(root,joint,handShell.wristRadii)
  const palm=mesh(root,palmShell,white)
  const thumb=mesh(root,sphere,white)
  const bands=[mesh(root,cylinder,rim),mesh(root,cylinder,blue)]
  const digits=[]
  for(let j=1;j<21;j++){
    const base=j%4===1, tip=j%4===0
    const radius=manifest.geometry.fingerRadiiMm[Math.floor((j-1)/4)]/1000*(tip?handShell.tipScale:1)
    const metal=tip||base?porcelain:rim
    const knuckle=oval(root,metal,[radius,radius,radius])
    const ref=(i?'R':'L')+j
    const bone=base?null:mesh(root,phalanx,porcelain)
    digits.push((h,pins)=>{
      knuckle.material=pins?.has(ref)?orange:metal
      knuckle.position.copy(h[j])
      if(bone)between(bone,h[j-1],h[j],radius)
    })
  }
  return (h,body,pins)=>{
    wrist.position.copy(h[0])
    const forward=h[9].clone().lerp(h[13],.5).sub(h[0]).normalize()
    const spread=h[5].clone().sub(h[17])
    const normal=spread.clone().cross(forward).normalize()
    if(normal.lengthSq()>0){
      palm.quaternion.setFromRotationMatrix(new T.Matrix4().makeBasis(
        forward.clone().cross(normal),forward,normal))
    }
    palm.position.copy(h[0])
    palm.scale.set(T.MathUtils.clamp(spread.length()/handShell.palmSpread,...handShell.widthScale),1,handShell.depthScale)
    const pad=h[1].clone().lerp(h[2],handShell.thumbAlong)
    between(thumb,h[0],pad,handShell.thumbRadius)
    thumb.scale.y*=handShell.thumbScale
    const a=body[7+i].clone().lerp(h[0],handShell.bandStart),b=a.clone().lerp(h[0],handShell.bandExtent)
    between(bands[0],a,b,handShell.bandRadii[0])
    between(bands[1],a,a.clone().lerp(b,handShell.bandTrim),handShell.bandRadii[1])
    digits.forEach(update=>update(h,pins))
  }
}

// Render a chain of capsules at the solver's exact nodes. Round joins
// close gaps at sharp bends without cutting a corner through a finger.
function makeCord(group) {
  const cap=new T.SphereGeometry(cordRadius,12,8)
  const material=new T.MeshBasicMaterial()
  const transform=new T.Object3D(),center=new T.Matrix4()
  let links,joints,capacity=0
  return paths=>{
    const count=paths.reduce((sum,p)=>sum+p.length,0)
    if(!capacity||count>capacity){
      for(const old of group.children.slice()){
        group.remove(old)
        old.dispose()
      }
      capacity=Math.max(count*2,128)
      links=new T.InstancedMesh(cylinder,material,capacity)
      joints=new T.InstancedMesh(cap,material,capacity)
      for(const mesh of [links,joints]){
        mesh.setColorAt(0,cordsByIndex[0].color)
        mesh.instanceMatrix.setUsage(T.DynamicDrawUsage)
        mesh.instanceColor.setUsage(T.DynamicDrawUsage)
        mesh.frustumCulled=false
        mesh.castShadow=true
        group.add(mesh)
      }
    }
    let n=0,m=0
    for(const [index,path] of paths.entries()){
      for(let i=1;i<path.length;i++){
        if(path[i].distanceToSquared(path[i-1])<1e-16)continue
        between(transform,path[i-1],path[i],cordRadius)
        transform.updateMatrix()
        links.setColorAt(n,cordsByIndex[index].color)
        links.setMatrixAt(n++,transform.matrix)
        if(i+1<path.length){
          joints.setColorAt(m,cordsByIndex[index].color)
          joints.setMatrixAt(m++,center.makeTranslation(path[i]))
        }
      }
    }
    links.count=n
    joints.count=m
    links.instanceMatrix.needsUpdate=joints.instanceMatrix.needsUpdate=true
    links.instanceColor.needsUpdate=joints.instanceColor.needsUpdate=true
  }
}

function makeBody(root,lettering) {
  const chest=new T.Group(), head=new T.Group()
  const eyes=new T.Vector3()
  root.add(chest,head)
  const rig=manifest.rig
  const shell=mesh(chest,turn(rig.chestProfile),white)
  shell.scale.z=rig.chestScaleZ
  oval(chest,joint,rig.waistRadii,[0,rig.waistOffsetY,0])
  const pelvis=oval(root,white,rig.pelvisRadii)
  const neck=mesh(root,sphere,joint)
  ring(chest,.076,.004,.055,rim).scale.y=.84
  mesh(head,turn([[0,-.117],[.037,-.113],[.06,-.094],[.076,-.056],[.087,-.011],
    [.088,.024],[.085,.052],[.077,.075],[.064,.092],[.046,.104],[.025,.111],[0,.114]]),porcelain).scale.z=1.15
  for(const side of [-1,1]){
    oval(head,rim,[.009,.029,.026],[side*.084,-.018,-.007])
    oval(head,joint,[.006,.023,.021],[side*.09,-.018,-.007])
    oval(head,white,[.004,.017,.016],[side*.095,-.018,-.007])
    oval(head,blue,[.003,.006,.006],[side*.098,-.018,-.007])
  }
  // Project onto the front half before the chest receives its animated pose.
  shell.updateMatrixWorld()
  const depth=Math.max(...rig.chestProfile.map(([radius])=>radius))*rig.chestScaleZ
  const width=.264
  const decal=new DecalGeometry(shell,vec([0,-.101,depth/2]),new T.Euler(),vec([width,width*1116/1986,depth]))
  const print=new T.Mesh(decal,lettering)
  print.receiveShadow=true
  chest.add(print)
  const segments=[]
  function limb(from,to,r1,r2,mat=white) {
    const g=new T.Group()
    root.add(g)
    const shell=rig.limbShell
    const surface=profile=>turn(profile.map(([a,b,y])=>[a*r1+b*r2,y]))
    mesh(g,surface(shell.outer),mat)
    mesh(g,surface(shell.inner),joint)
    mesh(g,surface(shell.rim),rim)
    const base=oval(root,joint,Array(3).fill(r1*shell.jointScale))
    segments.push(body=>{
      base.position.copy(body[from])
      between(g,body[from],body[to],1)
    })
  }
  for(let i=0;i<2;i++) {
    const sign=i?-1:1
    const shoulder=new T.Group()
    root.add(shoulder)
    oval(shoulder,porcelain,Array(3).fill(rig.shoulderRadius))
    oval(shoulder,rim,[.012,.043,.043],[sign*.07,0,0])
    oval(shoulder,white,[.012,.035,.035],[sign*.074,0,0])
    const clavicle=mesh(root,sphere,white)
    segments.push((body,across)=>{
      shoulder.position.copy(body[5+i])
      shoulder.quaternion.setFromUnitVectors(lateral,across)
      const collar=vec(rig.collar).setX(sign*rig.collar[0]).applyQuaternion(chest.quaternion).add(chest.position)
      between(clavicle,collar,shoulder.position,rig.clavicleRadius)
      clavicle.scale.y*=.63
    })
    limb(5+i,7+i,.061,.045)
    limb(7+i,9+i,...rig.forearmRadii,porcelain)
    limb(11+i,13+i,...rig.thighRadii)
    limb(13+i,15+i,...rig.shinRadii)
    const shoe=oval(root,joint,rig.shoeRadii)
    segments.push(body=>{
      shoe.quaternion.copy(pelvis.quaternion)
      shoe.rotateY(sign*rig.shoeYaw)
      shoe.position.set(0,0,rig.shoeOffsetZ).applyQuaternion(shoe.quaternion).add(body[15+i])
    })
  }
  function pose(body){
    chest.position.lerpVectors(body[5],body[6],.5)
    const across=body[5].clone().sub(body[6]).normalize()
    pelvis.position.lerpVectors(body[11],body[12],.5)
    pelvis.quaternion.setFromUnitVectors(lateral,body[11].clone().sub(body[12]).normalize())
    // Independent shoulder elevation should not rotate the pelvis off the legs.
    const torsoUp=chest.position.clone().sub(pelvis.position).normalize()
    const front=across.clone().cross(torsoUp).normalize()
    if(front.lengthSq()>0){
      chest.quaternion.setFromRotationMatrix(new T.Matrix4().makeBasis(
        torsoUp.clone().cross(front),torsoUp,front))
    }
    head.position.lerpVectors(body[3],body[4],.5)
    const headX=body[3].clone().sub(body[4]).normalize()
    // The fitted eyes are 6 mm above the ears, the nose 28 mm below.
    // Their weighted mean gives the head's forward axis without ball tracking.
    eyes.lerpVectors(body[1],body[2],.5)
    const gaze=eyes.clone().lerp(body[0],6/34).sub(head.position)
    const headUp=gaze.clone().cross(headX)
    if(headUp.lengthSq()>.001){
      headUp.normalize()
      head.quaternion.setFromRotationMatrix(new T.Matrix4().makeBasis(
        headX,headUp,headX.clone().cross(headUp)))
    }else{
      // Some clips have no tracked facial landmarks.
      head.position.copy(chest.position).add(vec([0,.173,.025]).applyQuaternion(chest.quaternion))
      head.quaternion.copy(chest.quaternion)
      head.rotateX(.27)
      eyes.copy(head.position)
    }
    between(neck,chest.position,head.position,manifest.rig.neckRadius)
    neck.scale.y*=.64
    neck.scale.z*=.9
    segments.forEach(update=>update(body,across))
  }
  return {pose,head,eyes}
}

function yoyo(spec,index) {
  const obj=new T.Group()
  const r=spec.diameter/2000, w=spec.width/2000, gap=spec.gap/2000
  const color=index?material(0x7439dd,.42):blue
  const axle=mesh(obj,cylinder,rim)
  axle.scale.set(axleRadius,w*2,axleRadius)
  for(const side of [-1,1]){
    const half=new T.Group()
    obj.add(half);half.rotation.z=side<0?Math.PI:0
    const wall=turn([[.003,gap],[r*throatRatio,gap],[r*spec.wallMidRatio,w*manifest.geometry.wallMidWidthRatio],[r*.91,w*.55],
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

// The CW anchor is the centre. Stop the spherical profile at the two
// bore rims, then revolve the inside wall in reverse for inward normals.
export function counterweight(){
  const {diameterMm,boreDiameterMm}=manifest.counterweight
  const radius=diameterMm/2000,bore=boreDiameterMm/2000
  const arc=Math.acos(bore/radius)
  const profile=Array.from({length:49},(_,i)=>{
    const angle=arc*(i/24-1)
    return [radius*Math.cos(angle),radius*Math.sin(angle)]
  })
  const group=new T.Group()
  mesh(group,turn(profile,64),blue)
  mesh(group,turn([profile.at(-1),profile[0]],64),joint)
  return group
}

export function poseCounterweight(group,path){
  const origin=path[0]
  group.position.copy(origin)
  const next=path.find(p=>p.distanceToSquared(origin)>1e-16)
  group.quaternion.setFromUnitVectors(up,next ? next.clone().sub(origin).normalize() : up)
}

// Reflect the complete solved pose in shoulder space. Keep the orbit offset
// so a zoomed-in or panned camera follows the same point on the model.
export function mirrorModel(model,camera,controls,enabled){
  const scale=enabled?-1:1
  if(model.scale.x===scale)return
  model.scale.x=scale
  camera.position.x-=2*controls.target.x
  controls.target.x*=-1
  controls.update()
}

// Include the flying weight or detached ball in a close-up. Use the actual
// interpolated paths so a paused subframe and a recorded frame fit alike.
export function cordView(frame,camera){
  const points=[...frame.L,...frame.R,...frame.balls,...frame.strings.flat()]
  const target=new T.Box3().setFromPoints(points).getCenter(new T.Vector3())
  const slope=Math.tan(T.MathUtils.degToRad(camera.fov/2))
  let distance=1.05
  for(const p of points){
    const span=Math.max((Math.abs(p.x-target.x)+.06)/camera.aspect,Math.abs(p.y-target.y)+.06)
    distance=Math.max(distance,span/slope+p.z-target.z)
  }
  return {target,distance}
}

function panoramaRenderer(scene,renderer,near,far,head,eyes){
  const gl=renderer.getContext()
  const [maxW,maxH]=gl.getParameter(gl.MAX_VIEWPORT_DIMS)
  const maxFace=gl.getParameter(gl.MAX_CUBE_MAP_TEXTURE_SIZE)
  const type=renderer.extensions.has('EXT_color_buffer_float')?T.HalfFloatType:T.UnsignedByteType
  const projection=new T.Scene(), camera=new T.Camera()
  const material=new T.ShaderMaterial({
    depthTest:false,depthWrite:false,
    uniforms:{faces:{value:null}},
    vertexShader:`
      varying vec2 vUv;
      void main(){
        vUv=uv;
        gl_Position=vec4(position.xy,0.0,1.0);
      }`,
    fragmentShader:`
      uniform samplerCube faces;
      varying vec2 vUv;
      void main(){
        float longitude=(vUv.x-.5)*6.28318530718;
        float latitude=(vUv.y-.5)*3.14159265359;
        float radius=cos(latitude);
        vec3 direction=vec3(sin(longitude)*radius,sin(latitude),-cos(longitude)*radius);
        gl_FragColor=vec4(textureCube(faces,direction).rgb,1.0);
        #include <colorspace_fragment>
      }`
  })
  const quad=new T.Mesh(new T.PlaneGeometry(2,2),material)
  quad.frustumCulled=false
  projection.add(quad)
  const cameraAngles=new T.Euler(0,0,0,'YXZ'), forward=new T.Vector3()
  let target,cube
  return (w,h,{position=[0,-.2,1.5],yaw=0,firstPerson=false,pitch=firstPerson?-45:0}={})=>{
    if(!Number.isInteger(h)||h<1||w!==2*h)throw Error('全景画面须为 2:1')
    if(position?.length!==3||!position.every(Number.isFinite)||!Number.isFinite(yaw)){
      throw Error('全景机位须为有限的 XYZ 坐标和偏航角')
    }
    if(!Number.isFinite(pitch)||Math.abs(pitch)>90)throw Error('全景俯仰角须在 −90° 到 90° 之间')
    const size=Math.ceil(w/Math.PI)
    if(w>maxW||h>maxH||size>maxFace){
      throw Error('全景分辨率超出 WebGL 上限')
    }
    if(target?.width!==size){
      target?.dispose()
      target=new T.WebGLCubeRenderTarget(size,{type})
      cube=new T.CubeCamera(near,far,target)
      material.uniforms.faces.value=target.texture
    }
    const canvas=renderer.domElement
    if(canvas.width!==w||canvas.height!==h)renderer.setSize(w,h,false)
    let heading=-T.MathUtils.degToRad(yaw)
    if(firstPerson){
      head.parent.localToWorld(cube.position.copy(eyes))
      head.getWorldQuaternion(cube.quaternion)
      // The rig looks along local +Z. Keep its horizontal heading and use
      // a level camera roll so the viewer can hold a steady viewport.
      forward.set(0,0,1).applyQuaternion(cube.quaternion)
      if(Math.hypot(forward.x,forward.z)<1e-4){
        forward.copy(lateral).applyQuaternion(cube.quaternion).cross(up)
      }
      heading+=Math.atan2(-forward.x,-forward.z)
    }else{
      cube.position.fromArray(position)
    }
    cube.quaternion.setFromEuler(cameraAngles.set(T.MathUtils.degToRad(pitch),heading,0))
    const headVisible=head.visible
    if(firstPerson)head.visible=false
    renderer.shadowMap.needsUpdate=true
    try{
      cube.update(renderer,scene)
    }finally{
      head.visible=headVisible
    }
    renderer.render(projection,camera)
    return canvas
  }
}

export function studio(container,models,{panorama=false}={}){
  const scene=new T.Scene(), camera=new T.PerspectiveCamera(32,1,.01,32)
  const renderer=new T.WebGLRenderer({antialias:true,alpha:true})
  container.prepend(renderer.domElement)
  renderer.setPixelRatio(panorama?1:Math.min(window.devicePixelRatio,2))
  renderer.shadowMap.enabled=true
  renderer.shadowMap.type=T.PCFShadowMap
  const env=new RoomEnvironment(), gen=new T.PMREMGenerator(renderer)
  scene.environment=gen.fromScene(env,.04).texture
  scene.environmentIntensity=.39
  env.dispose();gen.dispose()
  const key=new T.DirectionalLight(0xfffaff,1.62)
  key.position.set(1.8,3,1.55)
  key.castShadow=true;key.shadow.mapSize.set(1024,1024)
  Object.assign(key.shadow.camera,{left:-1,right:1,bottom:-1.1,top:1.1,near:.1,far:8})
  key.shadow.normalBias=.0015;key.shadow.bias=-.00015;key.shadow.radius=3
  const back=new T.DirectionalLight(0xcce4ff,1.62)
  back.position.set(-1,2,-2)
  scene.add(key,back,new T.HemisphereLight(0xebf4ff,0x899db3,.38))

  const grid=new T.GridHelper(16,80,0x97acc7,0xacbfd6)
  grid.position.y=-1.405
  grid.material.transparent=true; grid.material.opacity=.32
  scene.fog=new T.FogExp2(0xeff4f9,.11)
  if(panorama){
    scene.background=scene.fog.color
    renderer.shadowMap.autoUpdate=false
  }
  scene.add(grid)
  const model=new T.Group()
  scene.add(model)
  const body=new T.Group(), hands=new T.Group()
  model.add(body,hands)
  const lettering=new T.MeshStandardMaterial({color:black.color,roughness:.55,transparent:true,visible:false,
    depthWrite:false,polygonOffset:true,polygonOffsetFactor:-2,polygonOffsetUnits:-2})
  let resolveLettering,rejectLettering
  const ready=panorama?new Promise((resolve,reject)=>{
    resolveLettering=resolve
    rejectLettering=reject
  }):undefined
  const printMap=new T.TextureLoader().load(new URL('./chest-lettering.png',import.meta.url).href,()=>{
    lettering.visible=true
    draw()
    resolveLettering?.()
  },undefined,rejectLettering)
  printMap.colorSpace=T.SRGBColorSpace
  // Centre the visible lettering within the transparent image margins.
  printMap.center.set(.5,.5)
  printMap.offset.set(1049.5/1986-.5,.5-517.5/1116)
  lettering.map=printMap
  const {pose:poseBody,head,eyes}=makeBody(body,lettering)
  const poseLeftHand=makeHand(hands,0), poseRightHand=makeHand(hands,1)
  // Geometry starts at the origin. Keep it hidden until all joints have poses.
  body.visible=hands.visible=false
  const balls=new T.Group(), cords=new T.Group(), trails=new T.Group()
  model.add(balls,cords,trails)
  const drawCord=makeCord(cords)
  const weight=counterweight()
  model.add(weight)
  weight.visible=false
  const pool={}
  for(const profile in models.profiles)
    pool[profile]=[0,1].map(i=>yoyo(models.profiles[profile],i))
  const settings={rig:true,trail:true,cord:true,grid:true}
  const controls=new OrbitControls(camera,renderer.domElement)
  controls.enabled=!panorama
  controls.minDistance=.15;controls.maxDistance=6
  controls.zoomSpeed=.85;controls.enableDamping=false
  controls.addEventListener('change',draw)
  const axis=container.querySelector('.axis')
  function draw(){
    if(panorama)return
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
  let clip,current,division
  function view(mode='home'){
    let d=Math.max(1,1.13/camera.aspect)
    const target=vec([0,-.19,.21])
    let delta=vec([-.55,.28,1.84])
    if(mode==='front')delta=vec([0,0,1.95])
    if(mode==='side')delta=vec([1.95,.12,0])
    if(mode==='top')delta=vec([0,1.9,.001])
    if(mode==='back')delta=vec([0,.15,-1.95])
    if(mode==='hands'&&current) {
      if(division.counterweight||division.freeEnd||division.count>1){
        const focus=cordView(current,camera)
        target.copy(focus.target)
        delta=vec([0,0,focus.distance])
        d=1
      }else{
        const leftTie=clip.frames[0].strings[0][0]==='L10'
        target.copy(current.L[leftTie?10:7]).lerp(current.R[leftTie?7:10],.5).lerp(current.balls[0],.33)
        delta=vec([0,0,1.05])
      }
      target.x*=model.scale.x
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
        const points=[...f.balls,f.L[7],f.R[7],f.L[10],f.R[10]]
        if(f.weight)points.push(f.weight)
        if(division.freeEnd)for(const route of f.strings)for(const k of route)points.push(position(f,k))
        for(const point of points){
          p.fromArray(point).multiply(model.scale).sub(target)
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
  if(!panorama){
    new ResizeObserver(resize).observe(container)
    resize();view()
  }
  const trailMats=Array.from({length:32},(_,i)=>new T.MeshBasicMaterial({color:0x2565ff,transparent:true,opacity:(32-i)*.031}))
  let turns
  const fingers=container.querySelector('#fingerState')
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
    const f={}
    for(const k of ['body','L','R','balls','axes']){
      if(a[k])f[k]=a[k].map((p,i)=>blend(p,b[k]?.[i]))
    }
    f.contacts=a.strings.map(()=>({pairedCords:division.pairedCords,pinKeys:new Set()}))
    f.strings=a.strings.map((_,j)=>sampleCord(models.profiles[division.profile],a,b,j,x,f.contacts[j]).map(vec))
    return [f,lo,x]
  }
  function show(t){
    const [f,idx,x]=sample(t)
    const phase=clip.frames[idx+(t>clip.frames[idx].t && idx+1<clip.frames.length?1:0)].phase
    const label=container.querySelector('#cordState')
    if(label){
      const names={normal:'常态',throw:'发球',return:'回收'}
      const labels=division.freeEnd
        ? clip.frames[idx].strings.map((route,j)=>route.includes('Y'+j)?'搭绳':'离绳')
        : phase?.map(tag=>names[tag])
      const state=labels?.map((tag,j)=>{
        const points=f.strings[j]
        let length=0
        for(let i=1;i<points.length;i++)length+=points[i].distanceTo(points[i-1])
        const name=division.count>1 ? localize(cordsByIndex[j].name)+' ' : ''
        return name+localize(tag)+' '+Math.round(length*1000)/10+' cm'
      }).join(' / ')||''
      if(label.textContent!==state)label.textContent=state
    }
    current=f
    const active=settings.cord ? fingerContacts(clip.frames[idx].strings,model.scale.x<0,en) : null
    if(fingers && fingers.textContent!==(active?.text||''))fingers.textContent=active?.text||''
    body.visible=settings.rig
    if(body.visible||panorama)poseBody(f.body)
    poseLeftHand(f.L,f.body,active?.pins)
    poseRightHand(f.R,f.body,active?.pins)
    hands.visible=true
    grid.visible=settings.grid
    weight.visible=division.counterweight
    if(weight.visible)poseCounterweight(weight,f.strings[0])
    f.balls.forEach((p,i)=>{
      const obj=balls.children[i]
      obj.position.copy(p)
      obj.quaternion.setFromUnitVectors(up,f.axes[i].normalize())
    })
    cords.visible=settings.cord
    if(settings.cord){
      // Retain protocol lengths for the HUD. Apply the bearing radius
      // only to the display geometry after interpolation.
      if(division.surfacePlayback){
        const pose=Object.fromEntries(['body','L','R','balls','axes'].map(key=>
          [key,f[key].map(v=>v.toArray())]))
        drawCord(f.strings.map((route,j)=>surfacePath(route.map(p=>p.toArray()),j,{...pose,...f.contacts[j]},
          models.profiles[division.profile],mountAt(turns,j,idx,x)).map(vec)))
      }else drawCord(f.strings)
    }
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
  return {settings,show,view,ready,
    renderPanorama:panorama?panoramaRenderer(scene,renderer,camera.near,camera.far,head,eyes):undefined,
    mirror(enabled){
      printMap.repeat.x=enabled?-1:1
      mirrorModel(model,camera,controls,enabled)
    },
    zoom(n){
      camera.position.sub(controls.target).multiplyScalar(n).add(controls.target)
      controls.update()
    },
    load(data,t){
      clip=data
      division=models.divisions[data.division]
      turns=division.surfacePlayback ? mountAngles(data.frames) : []
      const {profile,count}=division
      balls.clear()
      balls.add(...pool[profile].slice(0,count))
      show(t)
      if(!panorama)view()
    }
  }
}

