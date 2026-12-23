import {expandMotion} from '../web/motion.js'
import test from 'node:test'
import assert from 'node:assert/strict'
import {existsSync,readFileSync} from 'node:fs'
import manifest from '../models/manifest.json' with {type:'json'}
import {sampleCord as sample,fingerContacts} from '../web/cord.js'

const sampleCord=sample.bind(null,manifest.profiles[manifest.divisions['1A'].profile])
const sampleWeightCord=sample.bind(null,manifest.profiles[manifest.divisions['5A'].profile])

test('all grips are labeled in order but only a tied knuckle is highlighted',()=>{
  const support=(joint,along=0)=>({joint,along,side:'auto',layer:0,point:[0,0,.011]})
  const {pins,text}=fingerContacts([['R10',support('L1'),support('L7',.3),[0,0,0],'Y0',
    support('L7'),support('L12'),support('L16'),support('L20'),'Y0']])
  assert.equal(text,'右中指系绳 · 左拇指托绳 · 左食指托绳 · 左食指托绳 · 左中指托绳 · 左无名指托绳 · 左小指托绳')
  assert.deepEqual([...pins],['R10'])
  const freehand=fingerContacts([['CW',support('R10',.5),'Y0']])
  assert.equal(freehand.text,'右中指托绳')
  assert.equal(freehand.pins.size,0)
  assert.equal(fingerContacts([['CW','Y0']]).text,'')
})

test('yoyo/4 preserves the radial order separately from the order along the cord',()=>{
  const hand=Array(20).fill([0,0,0]),body=Array(17).fill([0,0,0])
  const support=layer=>({joint:'L7',along:0,side:'front',layer,
    point:[0,0,(manifest.geometry.fingerRadiiMm[1]+(.5+layer)*manifest.cordDiameterMm)/1000]})
  const file=(...visits)=>({version:'yoyo/4',fps:30,frames:[
    {body,L:hand,R:hand,axes:[[0,0,1]],strings:[['R10',...visits,'Y0']]}
  ]})
  const source=file(support(1),'Y0',support(0))
  const {strings}=expandMotion(source).frames[0]
  assert.deepEqual(strings,source.frames[0].strings)
  assert.equal(fingerContacts(strings).text,'右中指系绳 · 左食指托绳（第 2 层） · 左食指托绳（第 1 层）')
  assert.equal(fingerContacts(strings,true,true).text,'L middle tie · R index support (layer 2) · R index support (layer 1)')
  assert.throws(()=>expandMotion({...source,version:'yoyo/3'}),/yoyo\/4/)
  assert.throws(()=>expandMotion(file('L7')),/系绳端/)
  for(const layer of [undefined,null,-1,.5,'1',true,2]){
    assert.throws(()=>expandMotion(file(support(0),support(layer))),/layer/)
  }
  assert.throws(()=>expandMotion(file(support(1))),/layer/)
  assert.throws(()=>expandMotion(file(support(0),support(1),support(1))),/layer/)
  assert.throws(()=>expandMotion(file(support(0),{...support(1),along:.1})),/layer/)
  const ordinary=file(support(0),{...support(0),side:'back'})
  assert.equal(fingerContacts(expandMotion(ordinary).frames[0].strings).text,'右中指系绳 · 左食指托绳 · 左食指托绳')
})

const distance=(a,b)=>Math.hypot(...a.map((v,i)=>v-b[i]))
const length=p=>p.slice(1).reduce((total,v,i)=>total+distance(v,p[i]),0)

test('axle interception keeps the trailing axle and the finger attached',()=>{
  const a={balls:[[1,0,0]],strings:[[[0,0,0],[1,1,0],'L7','Y0']],L:{7:[2,2,0]}}
  const b={balls:[[2,0,0]],strings:[[[0,0,0],'Y0','L7','Y0']],L:{7:[3,2,0]}}
  assert.deepEqual(sampleCord(a,b,0,.5),[[0,0,0],[1.5,.5,0],[2.5,2,0],[1.5,0,0]])
})

test('a disappearing bend reaches the moving straight strand continuously',()=>{
  const a={strings:[[[0,0,0],[1,1,0],'Y0']],balls:[[2,0,0]]}
  const b={strings:[[[0,0,0],'Y0']],balls:[[3,0,0]]}
  assert.deepEqual(sampleCord(a,b,0,.5),[[0,0,0],[1.25,.5,0],[2.5,0,0]])
  const flat={strings:[['Y0','Y0']],balls:[[1,0,0]]}
  assert.ok(sampleCord(a,flat,0,.5).flat().every(Number.isFinite))
})

test('slack correction preserves both visits to a moving measured junction',()=>{
  const pose=sign=>{
    const junction=[.04*sign,.03,.4]
    return {phase:['normal'],weight:[-.2,0,.4],balls:[[.23,0,.4]],strings:[[
      'CW',junction,[.06,.13*sign,.4],[.1,.03,.4],junction,'Y0']]}
  }
  const a=pose(-1),b=pose(1)
  for(const u of [.25,.5,.75,.875]){
    const p=sampleWeightCord(a,b,0,u),junction=[.04*(2*u-1),.03,.4]
    assert.equal(p.filter(q=>distance(q,junction)<1e-10).length,2)
    const target=(1-u)*length(sampleWeightCord(a,b,0,0))+u*length(sampleWeightCord(a,b,0,1))
    assert.ok(Math.abs(length(p)-target)<1e-7)
  }
})

const file=new URL('./fixtures/motion.json',import.meta.url)
test('3.05 s keeps the two tower junctions and the unjoined diagonal crossing',
  {skip:!existsSync(file)},()=>{
  const {frames}=expandMotion(JSON.parse(readFileSync(file,'utf8')))
  const a=frames[91],b=frames[92]
  const p=sampleCord(a,b,0,(3.05-a.t)/(b.t-a.t))
  const xy=p.map(([x,y])=>[227+338*(x-p.at(-1)[0]),643-338*(y-p.at(-1)[1])])
  // Exterior wraps add a variable number of knots between the junctions.
  const repeated=p.flatMap((pt,j)=>p.slice(j+1).some(q=>distance(q,pt)<1e-8)?[j]:[])
  const [axle,first,second]=repeated
  assert.ok(distance(xy[first],[247,611])<3)
  assert.ok(distance(xy[second],[242,633])<3)
  assert.ok(xy.slice(first,second).some(pt=>distance(pt,[275,629])<4))
  assert.ok(xy.slice(1,axle).some(pt=>distance(pt,[223,574])<3))
  assert.ok(Math.abs(length(p)-1.16)<1e-5)
  for(let i=89;i<100;i++){
    for(let h=1;h<8;h++){
      const curve=sampleCord(frames[i],frames[i+1],0,h/8)
      const pairs=curve.filter((point,j)=>curve.slice(j+1).some(q=>distance(q,point)<1e-8))
      assert.equal(pairs.length,3,'two junctions plus the repeated axle at '+i)
    }
  }
})

test('4.36 s retains the branch, two long sides and the short closing edge',
  {skip:!existsSync(file)},()=>{
  const {frames}=expandMotion(JSON.parse(readFileSync(file,'utf8')))
  const a=frames[130],b=frames[131]
  const p=sampleCord(a,b,0,(4.36-a.t)/(b.t-a.t))
  const xy=p.map(([x,y])=>[318.8+338*(x-p.at(-1)[0]),665-338*(y-p.at(-1)[1])])
  const branch=p.findIndex(pt=>distance(pt,p.at(-2))<1e-8)
  assert.ok(branch>0&&branch+1<p.length-2)
  assert.deepEqual(p[branch+1],p.at(-1))
  // Both source exposures specify a four-pixel line tolerance.
  assert.ok(distance(xy[branch],[294.4,638.2])<4)
  assert.ok(distance(xy[branch],xy[branch+1])>34)
  assert.ok(Math.max(...xy.slice(branch+2,-3).map(p=>p[0]))-xy.at(-3)[0]>15)
  assert.ok(Math.abs(length(p)-1.16)<1e-5)
})

test('no boundary jump in the corrected recording',{skip:!existsSync(file)},()=>{
  const {frames}=expandMotion(JSON.parse(readFileSync(file,'utf8')))
  for(let i=1;i<frames.length;i++){
    const a=frames[i-1],b=frames[i]
    for(let h=0;h<=8;h++){
      const curve=sampleCord(a,b,0,h/8)
      assert.ok(Math.abs(length(curve)-1.16)<.00001,'length drift at '+i)
      const depths=[...sampleCord(a,b,0,0),...sampleCord(a,b,0,1)].map(p=>p[2])
      const low=Math.min(...depths),high=Math.max(...depths)
      // A roll can sweep outside the depth range of the two exposed
      // surfaces. The correction remains local to one inflated diameter.
      const pad=(2*Math.max(...manifest.geometry.fingerRadiiMm)+manifest.cordDiameterMm)/1000
      assert.ok(curve.every(p=>p[2]>=low-pad && p[2]<=high+pad))
      assert.equal(a.strings.length,1)
    }
    for(const t of [0,1]){
      const limit=sampleCord(a,b,0,t===0?1e-8:1-1e-8)
      const pose=sampleCord(a,b,0,t)
      assert.ok(Math.abs(length(pose)-length(limit))<1e-6,'length jump at '+i)
      for(const p of pose)assert.ok(limit.some(q=>distance(p,q)<1e-6),'corner lost at '+i)
    }
  }
  // Follow the material location of the new axle visit over the remesh.
  const atContact=sampleCord(frames[45],frames[46],0,1)
  const run=length(atContact.slice(frames[46].strings[0].indexOf('Y0')))
  const approach=x=>{
    const p=sampleCord(frames[45],frames[46],0,x)
    const gap=j=>Math.abs(length(p.slice(j))-run)
    const knot=p.reduce((i,_,j)=>gap(j)<gap(i)?j:i,0)
    return distance(p[knot],p.at(-1))
  }
  assert.ok(approach(.3)>.05)
  assert.ok(approach(.9)<.015)
  assert.equal(approach(1),0)
  const lengths=Array.from({length:111},(_,ms)=>{
    const t=1.51+ms/1000
    const i=frames.findLastIndex(f=>f.t<=t),a=frames[i],b=frames[i+1]
    return length(sampleCord(a,b,0,(t-a.t)/(b.t-a.t)))
  })
  assert.ok(Math.max(...lengths)-Math.min(...lengths)<.00001)
})

test('rotation correction leaves a planar strand in its measured plane',()=>{
  const pose=(end,tag)=>({strings:[[[0,0,.42],end]],phase:[tag]})
  const a=pose([1,0,.42],'normal')
  for(const [tag,len] of [['normal',1],['return',.4],['throw',1.2]]){
    const b=pose([0,len,.42],tag)
    const p=sampleCord(a,b,0,.5)
    assert.ok(p.every(v=>v[2]===.42))
    assert.ok(Math.abs(length(p)-(1+len)/2)<1e-5)
  }
})

test('adaptive straight spans rotate with their anchors even at zero unresolved length',()=>{
  const a={phase:['normal'],weight:[-.2,0,.4],L:{7:[0,0,.4]},balls:[[.4,0,.4]],
    strings:[['CW','L7','Y0']],unresolved:[0]}
  const b={...a,weight:[0,-.2,.4],balls:[[0,.4,.4]]}
  for(const u of [.25,.5,.75]){
    const path=sampleWeightCord(a,b,0,u)
    assert.equal(path.length,3)
    assert.deepEqual(path[1],a.L[7])
    assert.ok(distance(path[0],[-.2*(1-u),-.2*u,.4])<1e-12)
    assert.ok(distance(path[2],[.4*(1-u),.4*u,.4])<1e-12)
    assert.ok(Math.abs(length(path)-.6*Math.hypot(1-u,u))<1e-10)
    const fixed=sampleWeightCord({...a,unresolved:null},{...b,unresolved:null},0,u)
    assert.ok(Math.abs(length(fixed)-.6)<1e-7)
  }
})

test('adaptive projection pairs uneven guides by image distance and preserves depth',()=>{
  const a={unresolved:[0],strings:[[[0,0,0],[.2,0,.1],[.2,0,.3],[1,0,0]]]}
  const b={unresolved:[.2],strings:[[[0,0,0],[0,.65,.2],[0,.8,-.1],[0,1,0]]]}
  for(const u of [1e-9,.25,.5,.75,1-1e-9]){
    const path=sampleCord(a,b,0,u)
    assert.ok(path.every(([x,y])=>Math.abs(x*u-y*(1-u))<1e-10))
    const reverse=sampleCord(b,a,0,1-u)
    assert.ok(path.every((p,i)=>distance(p,reverse[i])<1e-10))
    if(Math.min(u,1-u)<1e-8){
      for(const p of (u<.5?a:b).strings[0])assert.ok(path.some(q=>distance(p,q)<1e-8))
    }
  }
})

test('adaptive transport retains a rotating loop beside a shortening chord',()=>{
  const pose=sign=>({unresolved:[.1],phase:['normal'],R:{10:[.2*sign,.1,.4]},
    L:{7:[0,0,.4]},balls:[[-.2,-.1,.4]],
    strings:[['R10','L7',[.08*sign,.04*sign,.4],[.18*sign,0,.4],
      [.08*sign,-.04*sign,.4],'L7','Y0']]})
  const a=pose(1),b=pose(-1)
  const path=sampleCord(a,b,0,.5)
  assert.deepEqual(path[0],[0,.1,.4])
  assert.deepEqual(path[1],a.L[7])
  assert.deepEqual(path.at(-2),a.L[7])
  assert.deepEqual(path.at(-1),a.balls[0])
  assert.ok(path.some(p=>distance(p,[0,-.18,.4])<1e-7))
  assert.ok(Math.abs(length(path.slice(1,-1))-length(sampleCord(a,b,0,0).slice(1,-1)))<1e-7)

  // A separate double visit must not make the rotation collapse.
  const junction=[-.1,-.05,.4]
  for(const frame of [a,b])frame.strings=[[...frame.strings[0].slice(0,-1),
    junction,[-.07,-.1,.4],junction,'Y0']]
  const linked=sampleCord(a,b,0,.5)
  assert.ok(linked.some(p=>distance(p,[0,-.18,.4])<1e-7))
  assert.equal(linked.filter(p=>distance(p,junction)<1e-8).length,2)
})

test('a rotating loop retains its material without pulling on a neighbouring span',()=>{
  const frame=(angle,split=false)=>{
    const c=Math.cos(angle),s=Math.sin(angle)
    const loop=[[.08,.04],[.18,0],[.08,-.04]]
    if(split)loop.unshift([.04,.02])
    const guides=loop.map(([x,y])=>[c*x-s*y,s*x+c*y,.5])
    return {phase:['normal'],strings:[['R10',[.13,.12,.5],'L7',...guides,'L7','Y0']],
      L:{7:[0,0,.5]},R:{10:[.3,.1,.5]},balls:[[-.2,-.1,.5]]}
  }
  const turn=Math.PI*.95
  const a=frame(0),b=frame(turn,true),source=structuredClone([a,b])
  const target=length(sampleCord(a,b,0,0))
  for(const u of [.5,.99,.01,.75,.25,.5]){
    const path=sampleCord(a,b,0,u)
    const expected=[.18*Math.cos(turn*u),.18*Math.sin(turn*u),.5]
    assert.ok(path.some(p=>distance(p,expected)<1e-7))
    assert.deepEqual(path[1],a.strings[0][1])
    assert.deepEqual(path[2],a.L[7])
    assert.deepEqual(path.at(-2),a.L[7])
    assert.ok(path.every((p,i)=>!i||distance(p,path[i-1])>1e-8))
    assert.ok(Math.abs(length(path)-target)<1e-7)
    const reverse=sampleCord(b,a,0,1-u)
    assert.ok(path.every((p,i)=>distance(p,reverse[i])<1e-7))
  }
  assert.deepEqual([a,b],source)
})

test('a rotating straight chord forms a smooth sag even as its ends coincide',()=>{
  const pose=x=>({phase:['normal'],strings:[[[0,0,.4],[x,0,.4]]]})
  const sample=u=>sampleCord(pose(-1),pose(1),0,u)
  const middle=sample(.5)
  assert.ok(middle.length>4)
  for(const u of [.25,.5-1e-8,.5,.5+1e-8,.75]){
    const path=sample(u)
    assert.ok(Math.abs(length(path)-1)<1e-7)
    assert.ok(path.every(p=>p[2]===.4 && p[1]<=0))
    if(Math.abs(.5-u)<1e-6)assert.ok(path.every((p,i)=>distance(p,middle[i])<1e-6))
    for(let i=1;i<path.length-1;i++){
      const a=path[i-1],b=path[i],c=path[i+1]
      assert.ok((b[0]-a[0])*(c[0]-b[0])+(b[1]-a[1])*(c[1]-b[1])>0)
    }
  }
})

test('coincident material ends remain fixed through an exact half-turn',()=>{
  const pose=x=>({phase:['normal'],strings:[[[0,0,0],[x,0,0],[0,0,0]]]})
  const a=pose(-.4),b=pose(.4)
  for(const u of [.1,.25,.5,.75,.9]){
    const path=sampleCord(a,b,0,u),reverse=sampleCord(b,a,0,1-u)
    assert.ok(path.every((p,i)=>distance(p,reverse[i])<1e-7))
    assert.deepEqual(path[0],[0,0,0])
    assert.deepEqual(path.at(-1),path[0])
    assert.ok(path[1][1]<0)
    assert.ok(Math.abs(length(path)-.8)<1e-7)
  }
})

test('compact records restore wrists and tracks without inheriting confidence or explicit time',()=>{
  const hand=Array.from({length:20},(_,i)=>[i+1,0,0])
  const body=Array.from({length:17},(_,i)=>[0,i,0])
  const base={L:hand,R:hand,body,strings:[['R10','Y0']]}
  const file={version:'yoyo/4',fps:30,frames:[
    {...base,axes:[[0,0,1]],wound:[0],confidence:[.8]},
    {...base,t:.035,phase:['return'],wound:[.01]},
    {...base}
  ]}
  const [first,second,last]=expandMotion(file).frames
  assert.deepEqual(first.L[0],body[9])
  assert.deepEqual(last.R[0],body[10])
  assert.deepEqual(last.R[10],hand[9])
  assert.deepEqual(first.phase,['normal'])
  assert.equal(second.t,.035)
  assert.equal(last.t,.066667)
  assert.deepEqual(last.axes,first.axes)
  assert.deepEqual(last.wound,[.01])
  assert.deepEqual(last.phase,['return'])
  assert.equal(last.confidence,undefined)
  assert.equal(hand.length,20)
})
