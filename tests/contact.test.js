import manifest from '../models/manifest.json' with {type:'json'}
import test from 'node:test'
import assert from 'node:assert/strict'
import {approach,fitSurfaceLength} from '../web/contact.js'
import {position,sampleCord as sample} from '../web/cord.js'

const sampleCord=sample.bind(null,manifest.profiles[manifest.divisions['1A'].profile])
const sampleWeightCord=sample.bind(null,manifest.profiles[manifest.divisions['5A'].profile])

const distance=(a,b)=>Math.hypot(...a.map((v,k)=>v-b[k]))
const length=path=>path.slice(1).reduce((l,p,i)=>l+distance(p,path[i]),0)
const raw=f=>f.strings[0].map(k=>position(f,k))

test('surface length compensation cannot cut back through a turning chest',()=>{
  for(const rotate of [p=>p,([x,y,z])=>[z,y,-x]]){
    const body=Array.from({length:17},()=>[0,-.49,0])
    body[5]=rotate([.19,0,0])
    body[6]=rotate([-.19,0,0])
    body[3]=body[4]=rotate([0,.18,.02])
    const hand=Array.from({length:21},()=>[2,2,2])
    const curve=[[-.075,-.085,.111],[0,-.085,.118],[.075,-.085,.111]].map(rotate)
    const result=fitSurfaceLength(curve,[curve[0],curve[2]],{body,L:hand,R:hand},[0,0,2],null,0,.04)
    const r=Math.max(...manifest.rig.chestProfile.map(p=>p[0]))
    assert.ok(distance(result[1],[0,-.085,0])>=r*manifest.rig.chestScaleZ+manifest.cordDiameterMm/2000)
  }
})

test('bearing compensation preserves bends over the turned waist, pelvis and legs',()=>{
  const rig=manifest.rig,hand=Array(21).fill([2,2,2])
  for(const rotate of [p=>p,([x,y,z])=>[z,y,-x]]){
    const body=Array(17).fill([0,0,0])
    body[3]=body[4]=[0,.18,0]
    const sections=[[0,-.493,rig.pelvisRadii[2]],[0,rig.waistOffsetY-.004,rig.waistRadii[2]]]
    for(let i=0;i<2;i++){
      const x=i?-.106:.106
      body[5+i]=rotate([i?-.19:.19,0,0])
      body[11+i]=rotate([x,-.493,0])
      body[13+i]=rotate([x,-.943,0])
      body[15+i]=rotate([x,-1.383,0])
      sections.push([x,-.493-.17*.45,rig.thighRadii[0]],[x,-.943-.17*.44,rig.shinRadii[0]])
    }
    const fit=curve=>fitSurfaceLength(curve,[curve[0],curve[2]],{body,L:hand,R:hand},[0,0,2],null,0,.04)
    for(const [x,y,z] of sections){
      const bend=[[-.075,-.004],[0,.0015],[.075,-.004]].map(([u,v])=>rotate([x+u,y,z+v]))
      assert.deepEqual(fit(bend),bend)
      const clear=bend.map(([a,b,c])=>[a+.8,b,c])
      assert.ok(length(fit(clear))<length(clear))
    }
  }
})

test('a strand rotating under a raised thigh clears the chord between frames',()=>{
  const profile=manifest.profiles[manifest.divisions['4A'].profile]
  const body=Array(17).fill([0,0,0])
  body[3]=body[4]=[0,.18,0]
  body[5]=[.2,0,0]
  body[6]=[-.2,0,0]
  body[11]=[0,-.493,0]
  body[13]=body[15]=[0,-.493,.45]
  body[12]=body[14]=body[16]=[-.212,-.493,0]
  const pose=(angle,r=.085,z=.11)=>{
    const c=Math.cos(angle),s=Math.sin(angle)
    const point=x=>[x*c+r*s,-.493+x*s-r*c,z]
    return {body,R:{10:point(-.12)},balls:[point(.12)],strings:[['R10','Y0',point(.22)]],unresolved:[.02]}
  }
  const a=pose(-.4),b=pose(.4),original=structuredClone([a,b])
  const mid=sample(profile,a,b,0,.5)
  assert.ok(mid.length>3)
  assert.ok(length(mid)<=.36+1e-7)
  const expected=.12*Math.cos(.4)
  assert.ok(Math.abs(mid[0][0]+expected)<1e-10 && mid.some(p=>Math.abs(p[0]-expected)<1e-10))
  assert.ok(radialGap(mid.map(([x,y])=>[x,y+.493]))>=manifest.rig.thighRadii[0]+manifest.cordDiameterMm/2000)
  assert.deepEqual([a,b],original)
  // This line would meet a constant-radius thigh, but clears the taper.
  const free=pose(0,.067,.39)
  assert.deepEqual(sample(profile,free,free,0,.5),raw(free))
  const cropped=pose(0,.02,0)
  cropped.body=body.slice().fill([0,-.493,0],11)
  assert.deepEqual(sample(profile,cropped,cropped,0,.5),raw(cropped))
})

test('the taper minimum accounts for radius loss along the bone',()=>{
  const {legTaperStart,thighRadii:[r,s]}=manifest.rig
  const size=.45*(1-legTaperStart),slope=(r-s)/size
  const h=.06,z=size*.6
  const hit=approach([0,0,0],[0,0,size],[-.1,h,z],[.1,h,z],r,r-s)
  assert.ok(Math.abs(hit.gap-(h*Math.sqrt(1-slope*slope)+slope*z))<1e-10)
  assert.ok(Math.abs(hit.t-.5)<1e-10)
  assert.ok(hit.u<.6)
})

test('a swept strand clears either shoe at the toe after a pelvis turn',()=>{
  const {shoeRadii,shoeOffsetZ,shoeYaw}=manifest.rig
  for(const yaw of [0,Math.PI/2])for(const side of [1,-1]){
    const body=Array(17).fill([0,0,0])
    body[3]=body[4]=[0,.18,0]
    for(const i of [0,1]){
      const x=i?-.106:.106
      for(const [j,y] of [[11,-.493],[13,-.943],[15,-1.383]]){
        body[j+i]=[x*Math.cos(yaw),y,-x*Math.sin(yaw)]
      }
    }
    const ankle=body[side===1?15:16],angle=yaw+side*shoeYaw
    const c=Math.cos(angle),s=Math.sin(angle)
    const frame=(y,dz=-.004)=>{
      const z=shoeOffsetZ+shoeRadii[2]+dz
      const point=x=>[ankle[0]+c*x+s*z,ankle[1]+y,ankle[2]-s*x+c*z]
      return {body,R:{10:point(-.08)},balls:[point(.08)],strings:[['R10','Y0']],unresolved:[.04]}
    }
    const mid=sampleCord(frame(-.03),frame(.03),0,.5)
    const forward=([x,,z])=>s*(x-ankle[0])+c*(z-ankle[2])
    assert.ok(Math.max(...mid.map(forward))>=shoeOffsetZ+shoeRadii[2]+manifest.cordDiameterMm/2000)
    assert.ok(length(mid)<=.2+1e-7)
    const clear=frame(0,.004)
    assert.deepEqual(sampleCord(clear,clear,0,.5),raw(clear))
  }
})

test('bearing compensation keeps a projected double-cord fold where the two legs meet',()=>{
  const body=Array.from({length:17},()=>[0,1,0])
  const hand=Array.from({length:21},()=>[2,2,2])
  const center=[0,0,2],balls=[center,[1,0,2]]
  const fold=[.1,0,.4],source=[[-.1,0,.4],fold,[-.1,-.05,.4]]
  const curve=[source[0],fold,[0,-.045,.4],source[2]]
  const result=fitSurfaceLength(curve,source,{body,L:hand,R:hand,balls},center,[0,0,1],.02,.04)
  assert.deepEqual(result[1],fold)
  assert.ok(length(result)<length(curve))
})

test('a moving neck can deflect a free span within the exposed length',()=>{
  const r=manifest.rig.neckRadius+manifest.cordDiameterMm/2000
  const make=x=>{
    const body=Array.from({length:17},()=>[0,-1,0])
    body[3]=body[4]=[x,.21,0]
    body[5]=[x+.2,0,0]
    body[6]=[x-.2,0,0]
    const a=[-.12,.05,-r+.004],b=[.12,.05,-r+.004]
    return {body,R:{10:a},balls:[b],strings:[['R10',[0,.05,a[2]],'Y0']],unresolved:[.04]}
  }
  const a=make(-.23),b=make(.23),before=JSON.stringify([a,b])
  const mid=sampleCord(a,b,0,.5)
  assert.ok(length(mid)<=.280001)
  assert.ok(mid.some(p=>p[2]<-r))
  assert.equal(JSON.stringify([a,b]),before)
})

function pose(z,x=.04){
  // The thumb sweeps through the middle of a long edge. Neither endpoint
  // of that edge is near the thumb, even at the time of closest approach.
  const L=Array.from({length:21},()=>[1,1,1])
  for(let j=1;j<5;j++)L[j]=[x,.004,z+(j-2.5)*.01]
  for(let j=5;j<9;j++)L[j]=[.125,.01005,.35+(j-7)*.01]
  const contact={joint:'L7',point:[.125,0,.35],side:'down',along:0,layer:0}
  return {phase:['normal'],L,R:{10:[-.25,0,.35]},balls:[[.3,-.1,.38]],
    strings:[['R10',[-.125,0,.35],[0,0,.35],contact,[.18,-.06,.30],'Y0']]}
}

function thumbGap(path,x){
  // Lower bound using the infinite vertical bone through the thumb.
  return Math.min(...path.slice(1).map(([u,v],i)=>{
    const [a,b]=path[i],dx=u-a,dy=v-b
    const t=Math.max(0,Math.min(1,((x-a)*dx+(.004-b)*dy)/(dx*dx+dy*dy)))
    return Math.hypot(a+t*dx-x,b+t*dy-.004)
  }))
}

test('a sweeping unbound digit deflects the strand without moving pins or changing its length',()=>{
  for(const x of [.04,-.208]){
    const a=pose(.31,x),b=pose(.39,x),source=structuredClone([a,b])
    const initial=raw(a)
    assert.ok(thumbGap(initial,x)<.008)
    const middle=sampleCord(a,b,0,.5)
    assert.ok(thumbGap(middle,x)>=.01155)
    assert.deepEqual(middle[0],a.R[10])
    assert.ok(middle.some(p=>distance(p,a.strings[0][3].point)<1e-10))
    assert.deepEqual(middle.at(-1),a.balls[0])
    for(let i=0;i<=32;i++){
      const line=sampleCord(a,b,0,i/32)
      assert.ok(Math.abs(length(line)-length(initial))<1e-7)
      assert.ok(line.every(p=>p[2]>=.3&&p[2]<=.38))
    }
    assert.deepEqual(sampleCord(a,b,0,0),initial)
    assert.deepEqual(sampleCord(a,b,0,1),raw(b))
    assert.deepEqual(sampleCord(a,b,0,.5),middle)
    assert.deepEqual([a,b],source)
  }
})

test('a releasing finger still deflects the strand until its tip clears',()=>{
  const a=pose(.35),b=pose(.392)
  for(const f of [a,b]){
    f.unresolved=[.03]
    f.strings=[['R10','Y0']]
    f.balls=[[.3,0,.35]]
  }
  a.strings[0].splice(1,0,{joint:'L2',along:.5,side:'down',layer:0,point:[.04,-.00755,.35]})
  const middle=sampleCord(a,b,0,.25)
  assert.ok(thumbGap(middle,.04)>=.011549)
  assert.deepEqual(middle,sampleCord(a,b,0,.25))
  assert.deepEqual(sampleCord(a,b,0,1),raw(b))
})

test('adaptive contact can use just enough spare length to clear a passing finger',()=>{
  const frame=z=>{
    const {L,R}=pose(z)
    L[7]=[1,1,1]
    return {L,R,balls:[[.3,0,.35]],strings:[['R10','Y0']],unresolved:[.2]}
  }
  const a=frame(.31),b=frame(.39)
  const middle=sampleCord(a,b,0,.5)
  assert.ok(thumbGap(middle,.04)>=.008)
  assert.deepEqual(middle[0],a.R[10])
  assert.deepEqual(middle.at(-1),a.balls[0])
  assert.ok(length(middle)>.55 && length(middle)<.551)
  assert.deepEqual(sampleCord(a,b,0,.1),raw(a))
  assert.deepEqual(sampleCord(a,b,0,.9),raw(b))
})

// In these fixtures a single straight digit runs along Z through (0,0).
// Check interiors too: testing just the knots would miss a chord through it.
function radialGap(path){
  return Math.min(...path.slice(1).map(([x,y],i)=>{
    const [a,b]=path[i],dx=x-a,dy=y-b
    const t=Math.max(0,Math.min(1,(-a*dx-b*dy)/(dx*dx+dy*dy||1)))
    return Math.hypot(a+t*dx,b+t*dy)
  }))
}

test('4A a free tip sweeps around the index during pickup and release',()=>{
  const profile=manifest.profiles[manifest.divisions['4A'].profile]
  const radius=(manifest.geometry.fingerRadiiMm[1]+manifest.cordDiameterMm/2)/1000
  const L=Array.from({length:21},()=>[1,1,1])
  for(let i=5;i<=8;i++)L[i]=[0,0,(i-7.5)*.02]
  const frame=(t,tip)=>{
    const f={t,L,R:{10:[.0103,.15,0]},balls:[[.3,.3,.3]],strings:[['R10',tip]]}
    f.unresolved=[.19-length(raw(f))]
    return f
  }
  const held=frame(0,{joint:'L7',along:.5,side:'right',layer:0,point:[.0103,0,0]})
  const free=frame(1,[-.018,.021,0])
  const source=structuredClone([held,free])
  for(const [a,b] of [[held,free],[free,held]]){
    assert.deepEqual(sample(profile,a,b,0,0),raw(a))
    assert.deepEqual(sample(profile,a,b,0,1),raw(b))
    let tip=raw(a).at(-1)
    for(let i=1;i<=64;i++){
      const path=sample(profile,a,b,0,i/64)
      assert.deepEqual(path[0],a.R[10])
      assert.ok(radialGap(path)>=radius-1e-7)
      assert.ok(length(path)<=.19+1e-7)
      assert.ok(distance(tip,path.at(-1))<.002)
      tip=path.at(-1)
    }
  }
  assert.deepEqual([held,free],source)
})

test('a rolling 5A strand slides across a knuckle without cutting the finger',()=>{
  const frame=(theta,j)=>{
    const L=Array.from({length:21},()=>[1,1,1])
    for(let i=5;i<9;i++)L[i]=[0,0,(i-6.5)*.04]
    const point=(angle,d=0)=>{
      const c=Math.cos(theta+angle),s=Math.sin(theta+angle)
      return [.0102*c-d*s,.0102*s+d*c,.04*(j-6)]
    }
    const support={joint:'L'+j,point:point(0),along:.5,side:'auto',layer:0}
    const guides=[.2,.4,.6,.8,1]
    return {t:j,phase:['normal'],L,weight:point(-1,-.25),balls:[point(1,.22)],
      strings:[['CW',...guides.toReversed().map(p=>point(-p)),support,
        ...guides.map(p=>point(p)),'Y0']]}
  }
  for(const adaptive of [true,false]){
    const a=frame(0,6),b=frame(Math.PI/2,7)
    if(adaptive)a.unresolved=b.unresolved=[.01]
    const original=structuredClone([a,b])
    assert.deepEqual(sampleWeightCord(a,b,0,0),raw(a))
    assert.deepEqual(sampleWeightCord(a,b,0,1),raw(b))
    for(let i=1;i<32;i++){
      const u=i/32,curve=sampleWeightCord(a,b,0,u)
      const expected=[.0102*Math.cos(u*Math.PI/2),.0102*Math.sin(u*Math.PI/2),.04*u]
      assert.ok(curve.some(p=>distance(p,expected)<1e-9))
      assert.ok(radialGap(curve)>=.010049)
      if(adaptive)assert.ok(length(curve)<=length(raw(a))+.01)
      else assert.ok(Math.abs(length(curve)-length(raw(a)))<1e-6)
    }
    assert.deepEqual([a,b],original)
  }
})

test('the tie only exempts the departure, including after remeshing',()=>{
  const pose=z=>{
    const R=Array.from({length:21},()=>[1,1,1])
    for(let j=9;j<=12;j++)R[j]=[0,0,(j-10)*.025]
    return {R,unresolved:[.1],balls:[[-.15,.004,z]],strings:[[
      'R10',[.001,0,0],[.07,0,0],[.07,.004,z],[-.07,.004,z],'Y0']]}
  }
  const a=pose(-.055),b=pose(.095)
  const curve=sampleCord(a,b,0,.5)
  assert.deepEqual(curve[0],a.R[10])
  assert.ok(radialGap(curve.slice(2))>=.010049)
  assert.ok(length(curve)<=length(raw(a))*.5+length(raw(b))*.5+.1)
})

test('remeshing the tie preserves the first exit on the way to a source frame',()=>{
  const R=Array.from({length:21},()=>[1,1,1])
  for(let j=9;j<=12;j++)R[j]=[0,(j-10)*.025,0]
  const pose=y=>({R,balls:[[.18,.026,0]],unresolved:[.1],
    strings:[['R10',[.012,y,0],[.045,.026,0],'Y0']]})
  const a=pose(0),b=pose(.026)
  const radius=(manifest.geometry.fingerRadiiMm[2]+manifest.cordDiameterMm/2)/1000
  for(const u of [.998, .9999, 1-1e-7]){
    for(const curve of [sampleCord(a,b,0,u),sampleCord(b,a,0,1-u)]){
      assert.deepEqual(curve[0],R[10])
      assert.ok(curve.slice(1).every(p=>p[0]>=radius-1e-7))
      assert.ok(distance(curve[1],b.strings[0][1])<.1*(1-u))
    }
  }
})

test('releasing one of two visits retains the other station across a remesh',()=>{
  const L=Array.from({length:21},()=>[1,1,1])
  for(let i=5;i<9;i++)L[i]=[0,0,(i-6.5)*.04]
  const early={joint:'L6',point:[.0102,0,-.02],side:'right',along:0,layer:0}
  const retained={joint:'L8',point:[.0102,0,.06],side:'right',along:0,layer:0}
  const a={t:0,L,weight:[.2,0,-.02],balls:[[.2,0,.06]],unresolved:[.2],
    strings:[['CW',early,[.035,0,.02],retained,'Y0']]}
  const b={...a,t:1,strings:[['CW',retained,[.03,0,.06],[.06,0,.06],[.13,0,.06],'Y0']]}
  for(const u of [.25,.5,.75]){
    const curve=sampleWeightCord(a,b,0,u)
    assert.ok(curve.some(p=>distance(p,retained.point)<1e-10))
    assert.ok(radialGap(curve)>=.010049)
  }
})

const diameter=manifest.cordDiameterMm/1000
const indexRadius=manifest.geometry.fingerRadiiMm[1]/1000+diameter/2
function layers(t,order,angle=0){
  const L=Array(21).fill([1,1,1])
  for(let i=5;i<9;i++)L[i]=[0,0,(i-6.5)*.04]
  const support=layer=>{
    const r=indexRadius+.0002+layer*diameter
    return {joint:'L'+(6+t),along:.5,side:'auto',layer,point:[r*Math.cos(angle),r*Math.sin(angle),.04*t]}
  }
  const path=['CW']
  for(const layer of order){
    if(path.length>1)path.push([.06,.04*layer,.02])
    path.push(support(layer))
  }
  return {t,L,weight:[.1,-.06,.02],balls:[[.2,.06,.02]],strings:[[...path,'Y0']],unresolved:[.3]}
}

test('three layers roll and slide across a knuckle at one cord diameter per layer',()=>{
  const order=[2,0,1],a=layers(0,order),b=layers(1,order,Math.PI/3)
  const original=structuredClone([a,b])
  for(const u of [.5,1,0,.2,.8,.5]){
    for(const [from,to,time] of [[a,b,u],[b,a,1-u]]){
      const pinKeys=new Set()
      const curve=sampleWeightCord(from,to,0,time,{pinKeys})
      const pins=curve.filter(p=>pinKeys.has(p.join(',')))
      assert.equal(pins.length,order.length)
      order.forEach((layer,i)=>{
        const r=indexRadius+.0002+layer*diameter
        assert.ok(distance(pins[i],[r*Math.cos(u*Math.PI/3),r*Math.sin(u*Math.PI/3),.04*u])<1e-10)
      })
    }
  }
  assert.deepEqual([a,b],original)
})

test('a neighbour blocking only the outside moves both layers to the same clear normal',()=>{
  const a=layers(0,[1,0]),b=layers(1,[1,0])
  const middleRadius=manifest.geometry.fingerRadiiMm[2]/1000+diameter/2
  const x=indexRadius+middleRadius+diameter*.6
  for(const frame of [a,b])for(let i=9;i<=12;i++)frame.L[i]=[x,(frame.t-.5)*.1,(i-10)*.04]
  const pinKeys=new Set()
  const path=sampleWeightCord(a,b,0,.5,{pinKeys})
  const [outer,inner]=path.filter(p=>pinKeys.has(p.join(',')))
  assert.ok(Math.abs(distance(outer,inner)-diameter)<1e-10)
  assert.ok(Math.abs(inner[0]*outer[1]-inner[1]*outer[0])<1e-12)
  assert.ok(Math.hypot(outer[0]-x,outer[1])>=middleRadius-1e-7)
  assert.ok(Math.abs(inner[1])>0)
})

test('picking up or releasing the first visit cannot steal a later inner layer',()=>{
  const a=layers(0,[1,0]),b=layers(1,[0])
  b.strings[0].splice(2,0,[.05,.02,.04],[.07,.04,.04])
  const pinKeys=new Set()
  for(const u of [.2,.5,.75]){
    for(const path of [sampleWeightCord(a,b,0,u,{pinKeys}),sampleWeightCord(b,a,0,1-u,{pinKeys})]){
      assert.equal(pinKeys.size,1)
      assert.ok(path.some(p=>distance(p,[indexRadius+.0002,0,.04*u])<1e-10))
    }
  }
})

test('a sliding stack keeps its base at the release station of an independent strand',()=>{
  for(const order of [[0,1],[1,0]]){
    const a=layers(0,order),b=layers(1,order)
    const single=structuredClone(b.strings[0].find(p=>p.layer===0))
    const guide=[.08,-.03,.04]
    // The extra layer-zero visit is closer to the new base than the old
    // base is. It can occur on either side of the stack in material order.
    if(order[0]===0)a.strings[0].splice(1,0,single,guide)
    else a.strings[0].splice(-1,0,guide,single)
    for(const u of [.25,.5,.8]){
      for(const [from,to,time] of [[a,b,u],[b,a,1-u]]){
        const pinKeys=new Set()
        const curve=sampleWeightCord(from,to,0,time,{pinKeys})
        const pins=curve.filter(p=>pinKeys.has(p.join(',')))
        assert.equal(pins.length,2)
        order.forEach((layer,i)=>{
          assert.ok(distance(pins[i],[indexRadius+.0002+layer*diameter,0,.04*u])<1e-10)
        })
      }
    }
  }
})

test('a held free tip can become the inner support of a new stack',()=>{
  const profile=manifest.profiles[manifest.divisions['4A'].profile]
  const a=layers(0,[0]),b=layers(1,[0,1])
  for(const f of [a,b]){
    f.R={10:f.weight}
    f.strings[0][0]='R10'
    f.strings[0].pop()
    delete f.weight
  }
  for(const u of [.2,.5,.9,1-1e-6]){
    const forward=sample(profile,a,b,0,u),reverse=sample(profile,b,a,0,1-u)
    assert.equal(forward.length,reverse.length)
    forward.forEach((p,i)=>assert.ok(distance(p,reverse[i])<1e-9))
    assert.ok(forward.slice(1,-1).some(p=>distance(p,[indexRadius+.0002,0,.04*u])<1e-10))
    assert.ok(distance(forward.at(-1),forward[1])>diameter*u-1e-9)
  }
})
