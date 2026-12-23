import test from 'node:test'
import assert from 'node:assert/strict'
import manifest from '../models/manifest.json' with {type:'json'}
import {axleRadius,bearingAngles,bearingAt,cordRadius,mountAngles,mountAt,surfaceCord,surfacePath} from '../web/groove.js'
import {position,sampleCord} from '../web/cord.js'
import {approach,fitSurfaceLength} from '../web/contact.js'

const spec=manifest.profiles[manifest.divisions["1A"].profile]
const center=[0,0,0], axis=[0,0,1]
const radians=degrees=>degrees*Math.PI/180
const ray=(degrees,z)=>[.1*Math.cos(radians(degrees)),.1*Math.sin(radians(degrees)),z]
const radius=p=>Math.hypot(p[0],p[1])
const bearing=p=>radius(p)<.0051

test('free bends absorb wrap length while all supports and rim guides stay fixed',()=>{
  const wrist=[-.21,.04,.03]
  const pose={body:Array(17).fill([1,1,1]),L:Array(21).fill([1,1,1]),R:Array(21).fill([1,1,1])}
  pose.L[7]=wrist
  const curve=[[-.55,0,.03],[-.46,.02,.03],[-.39,.09,.03],[-.3,.05,.03],
    wrist,[-.14,0,.03],[-.04,0,.005],[-.02,0,0],[.0048,0,0]]
  const copy=structuredClone(curve)
  const length=p=>p.slice(1).reduce((s,b,i)=>s+Math.hypot(...b.map((v,j)=>v-p[i][j])),0)
  for(const delta of [-.004,.002]){
    const target=length(curve)+delta
    const result=fitSurfaceLength(curve,[center,[target,0,0]],pose,center,null,null,.04)
    assert.ok(Math.abs(length(result)-target)<1e-6)
    for(const i of [0,4,6,7,8])assert.deepEqual(result[i],curve[i])
    assert.deepEqual(curve,copy)
  }
})

test('bearing compensation cannot use an outer finger layer as a movable bend',()=>{
  const L=Array(21).fill([1,1,1])
  for(let i=5;i<=8;i++)L[i]=[-.2,0,(i-7)*.02]
  const support=layer=>({joint:'L7',along:0,side:'up',layer,
    point:[-.2,manifest.geometry.fingerRadiiMm[1]/1000+(.5+layer)*2*cordRadius+.0002,0]})
  const pose={body:Array(17).fill([1,1,1]),L,R:Array(21).fill([1,1,1]),balls:[center],axes:[axis],
    strings:[['R10',support(1),[-.14,.05,0],[-.13,.08,0],support(0),[-.07,.07,0],'Y0']]}
  pose.R[10]=[-.3,.05,0]
  for(const u of [0,.5,1]){
    const pinKeys=new Set()
    const path=sampleCord(spec,pose,pose,0,u,{pinKeys})
    const visible=surfacePath(structuredClone(path),0,{...pose,pinKeys},spec)
    assert.equal(pinKeys.size,2)
    assert.deepEqual(visible.filter(p=>pinKeys.has(p.join(','))),[support(1).point,support(0).point])
    assert.ok(bearing(visible.at(-1)))
  }
})

test('a steep lead can slide outside the cup without cutting through the cap',()=>{
  const pose={body:Array(17).fill([1,1,1]),L:Array(21).fill([1,1,1]),R:Array(21).fill([1,1,1])}
  for(const sign of [-1,1]){
    const curve=[[.029,0,sign*.024],[.01,.01,sign*.024],[.012,0,sign*.045]]
    const fit=fitSurfaceLength(curve,[center,[.03,0,0]],pose,center,axis,.024,.04)
    assert.deepEqual(fit[0],curve[0])
    assert.deepEqual(fit.at(-1),curve.at(-1))
    assert.ok(fit.every(p=>p[2]*sign>=.024))
    const length=fit.slice(1).reduce((s,b,i)=>s+Math.hypot(...b.map((v,j)=>v-fit[i][j])),0)
    assert.ok(Math.abs(length-.03)<1e-6)
  }
})

function signedTurn(points) {
  let sum=0
  for(let i=1;i<points.length;i++){
    const [x,y]=points[i-1], [a,b]=points[i]
    sum+=Math.atan2(x*b-y*a,x*a+y*b)
  }
  return sum
}

test('a steep mounted strand turns at the bearing, with room for the doubled side',()=>{
  for(const sign of [-1,1]){
    const guide=ray(0,sign*.024)
    const path=[[-.2,.1,.02],guide,center,ray(290,-sign*.04),guide,center]
    const input=structuredClone(path)
    const result=surfaceCord(path,center,axis,spec,radians(290))
    assert.deepEqual(path,input)
    assert.deepEqual(result.filter(p=>p[0]===guide[0]),[guide,guide])
    const first=result.findIndex(bearing)
    const end=result.findIndex((p,i)=>i>first && !bearing(p))
    const arc=result.slice(first,end), tail=result.slice(end).filter(bearing)
    assert.ok(Math.abs(signedTurn(arc)-radians(290))<1e-8)
    assert.ok(tail.length>=2)
    for(const p of tail)for(const q of arc){
      assert.ok(Math.hypot(...p.map((v,i)=>v-q[i]))>=2*cordRadius)
    }
    assert.ok(Math.abs(radius(result.at(-1))-axleRadius-cordRadius)<1e-10)
  }
})

test('a steep bearing lead rounds the rim without clipping a nearby phalanx',()=>{
  const guide=[.00458,.01652,-.04204]
  const a=[.01805,.01379,-.04684],b=[.00975,.02607,-.03197]
  const L=Array(21).fill([1,1,1])
  L.splice(9,4,a,a,a,b)
  const r=manifest.geometry.fingerRadiiMm[2]/1000+cordRadius
  const clips=points=>points.some((p,i)=>i&&approach(a,b,points[i-1],p,r-1e-7))
  for(const path of [[guide,center],[ray(180,0),center,guide,[0,0,-.1],ray(0,0),center]]){
    assert.ok(!clips(path))
    assert.ok(clips(surfaceCord(path,center,axis,spec)))
    const visible=surfaceCord(path,center,axis,spec,null,{L})
    assert.ok(!clips(visible))
    assert.ok(visible.includes(guide))
    assert.ok(Math.abs(radius(visible.at(-1))-axleRadius-cordRadius)<1e-10)
  }
})

test('a free cap crossing stays on the rim while an actual axle visit is retained',()=>{
  for(const sign of [-1,1]){
    const a=[.017,.008,.044*sign],b=[-.001,.004,-.046*sign]
    const tail=[b,[.1,0,-.06*sign],ray(0,0),center]
    const free=surfaceCord([a,[.007,.004,.014*sign],[.001,.002,-.015*sign],...tail],center,axis,spec)
    const crossing=free.slice(1,free.indexOf(b))
    assert.ok(crossing.length>=2)
    assert.ok(crossing.every(p=>radius(p)>spec.diameter/2000+cordRadius))
    const mounted=surfaceCord([a,center,...tail],center,axis,spec)
    assert.ok(mounted.slice(1,mounted.indexOf(b)).some(bearing))
  }
})

test('a crossing of the angle cut survives scrubbing and resets on release',()=>{
  const pose=d=>({axes:[axis],balls:[center],strings:[[ray(0,0),'Y0',ray(d,0),'Y0']]})
  const released={axes:[axis],balls:[center],strings:[[ray(0,0),'Y0']]}
  const angles=bearingAngles([pose(170),pose(-170),released,pose(-170)])
  assert.ok(Math.abs(bearingAt(angles,0,.5)-Math.PI)<1e-10)
  assert.equal(angles[2],null)
  assert.ok(Math.abs(angles[3]-radians(-170))<1e-10)
  assert.equal(bearingAt(angles,1,1),null)
  assert.equal(bearingAt(angles,2,1),angles[3])
  assert.ok(Math.abs(bearingAt(angles,0,.75)-radians(185))<1e-10)
})

const offstring=manifest.profiles[manifest.divisions['4A'].profile]

test('4A retains the bearing turn up to release, without attaching the free tip',()=>{
  const frame=(d,mounted=true)=>({
    balls:[center],axes:[axis],R:{10:ray(0,0)},
    strings:[['R10',...(mounted?['Y0']:[]),ray(d,0)]]
  })
  const frames=[frame(170),frame(190),frame(60,false),frame(190)]
  const turns=mountAngles(frames)
  assert.ok(Math.abs(mountAt(turns,0,0,.5).angles[0]-Math.PI)<1e-10)
  assert.equal(mountAt(turns,0,1,1).angles[0],null)
  for(const i of [3,1,2,0]){
    const pose=frames[i],path=sampleCord(offstring,pose,pose,0,0)
    const visible=surfacePath(path,0,pose,offstring,mountAt(turns,0,i,0))
    assert.deepEqual(visible[0],path[0])
    assert.deepEqual(visible.at(-1),path.at(-1))
    if(i===2)assert.deepEqual(visible,path)
    else{
      const arc=visible.filter(bearing)
      assert.ok(arc.length>2)
      assert.ok(Math.abs(signedTurn(arc)-radians([170,190,0,-170][i]))<1e-8)
    }
  }
})

test('4A an occluded tip and a crossing without Y0 cannot create a bearing wrap',()=>{
  for(const guides of [[[.025,0,.025]],[center,[.02,0,-.1]]]){
    const pose={R:{10:[.02,0,.1]},balls:[center],axes:[axis],strings:[['R10',...guides]]}
    const mounts=mountAt(mountAngles([pose]),0,0,0)
    const path=sampleCord(offstring,pose,pose,0,0)
    const visible=surfacePath(path,0,pose,offstring,mounts)
    assert.equal(mounts.angles[0],null)
    assert.ok(visible.length>=2)
    assert.ok(!visible.some(bearing))
    if(guides.length>1){
      assert.ok(visible.slice(1,-1).every(p=>radius(p)>offstring.diameter/2000+cordRadius))
      assert.deepEqual(visible.at(-1),guides.at(-1))
    }
  }
})

test('4A preserves a rolling fingertip support and interpolates its release to a free point',()=>{
  const L=Array(21).fill([1,1,1])
  L.splice(5,4,...[-.06,-.04,-.02,.02].map(y=>[-.2,y,0]))
  const frame=(t,end)=>({t,L,R:{10:ray(30,0)},balls:[center],axes:[axis],
    unresolved:[.08],strings:[['R10','Y0',end]]})
  const held=sign=>({joint:'L7',along:.5,side:'auto',layer:0,point:[-.2,0,sign*.011]})
  const a=frame(0,held(1)),b=frame(1,held(-1)),c=frame(2,[-.18,0,-.03])
  const mid=sampleCord(offstring,a,b,0,.5)
  assert.ok(Math.abs(Math.hypot(mid.at(-1)[0]+.2,mid.at(-1)[2])-.011)<1e-10)
  const tip=sampleCord(offstring,b,c,0,.5).at(-1)
  assert.ok(Math.abs(tip[0]+.19)<1e-10 && Math.abs(tip[2]+.0205)<1e-10)
  assert.deepEqual(sampleCord(offstring,c,b,0,.5).at(-1),tip)
})

test('5A keeps the wrap side at 180 degrees without winding up every free orbit',()=>{
  const poses=[170,190,280,355,10,110,200,300,370].map(d=>({
    weight:ray(0,0),axes:[axis],balls:[center],strings:[['CW','Y0',ray(d,0),'Y0']]
  }))
  const angles=bearingAngles(poses)
  assert.ok(Math.abs(bearingAt(angles,0,.5)-Math.PI)<1e-10)
  assert.ok(angles.every(a=>Math.abs(a)<2*Math.PI))
  assert.ok(Math.abs(angles.at(-1)-radians(10))<1e-10)
})

test('2A approaches both narrow bearings from the tied hand on each side',()=>{
  const division=manifest.divisions['2A'], profile=manifest.profiles[division.profile]
  const pose={balls:[[-.2,0,.45],[.2,0,.45]],axes:[division.defaultAxis,division.defaultAxis],
    R:Array(21).fill([1,1,1]),L:Array(21).fill([1,1,1]),body:Array(17).fill([1,1,1]),
    strings:[['R10','Y0'],['L10','Y1']]}
  pose.R[10]=[-.1,.28,.33]
  pose.L[10]=[.1,.28,.33]
  const turns=mountAngles([pose])
  for(const i of [0,1]){
    const path=pose.strings[i].map(node=>position(pose,node))
    const visible=surfacePath(path,i,pose,profile,mountAt(turns,i,0,0))
    assert.deepEqual(visible[0],path[0])
    const [x,y,z]=visible.at(-1).map((v,k)=>v-pose.balls[i][k])
    assert.ok(Math.abs(x)+cordRadius<=profile.gap/2000)
    assert.ok(Math.abs(Math.hypot(y,z)-axleRadius-cordRadius)<1e-10)
  }
})

const paired=manifest.profiles[manifest.divisions['3A'].profile]

function interlock(u,mirror=1,extra=false){
  const d=2*cordRadius
  const shape=[[-4,3],[-.5,2.4],[.5,1.25],[.5,-1.25],[-.5,-2.4],[-4,-3]]
  if(extra)shape.splice(2,0,[.1,1.95])
  const c=[mirror*(.09*u-.05),-.08*u,.25+.03*u]
  const folds=[1,-1].map(sign=>shape.map(([a,b])=>
    [c[0]+mirror*sign*d*a,c[1]+(sign>0?d*b:0),c[2]+(sign<0?d*b:0)]))
  const strings=folds.map((fold,j)=>{
    const side=mirror*(j?1:-1)
    const lead=[[side*.24,.2,.31]]
    if((u===1)!==!!j)lead.push([side*.14,.08,.25])
    return [...lead,...fold,'Y'+j]
  })
  return {t:u,strings,folds,unresolved:[.2,.2],
    balls:[[-mirror*.24,-.21,.52],[mirror*.26,-.19,.52]],axes:[axis,axis],
    body:Array(17).fill([1,1,1]),L:Array(21).fill([1,1,1]),R:Array(21).fill([1,1,1])}
}

test('a paired bight retains both 3D turns through remeshing, scrubbing and bearing compensation',()=>{
  const gap=(a,b)=>Math.hypot(...a.map((v,i)=>v-b[i]))
  for(const mirror of [1,-1]){
    const pose=u=>interlock(u,mirror,mirror<0)
    const a=pose(0),b=pose(1),copy=structuredClone([a,b])
    const contacts={pairedCords:true,pinKeys:new Set()}
    for(const u of [.4,1,0,.75,.25])for(const j of [0,1]){
      const expected=pose(u).folds[j]
      const path=sampleCord(paired,a,b,j,u,contacts)
      assert.equal(contacts.pinKeys.size,expected.length)
      // The viewer converts coordinates through Vector3, unlike offline review.
      const surface=surfacePath(structuredClone(path),j,{...a,...contacts},paired)
      for(const points of [path,surface]){
        const first=points.findIndex(p=>gap(p,expected[0])<1e-10)
        assert.ok(first>=0)
        expected.forEach((p,i)=>assert.ok(gap(p,points[first+i])<1e-10))
      }
    }
    assert.deepEqual([a,b],copy)
  }
})

test('leaving the bearing and then the finger keeps the shared turns between frames',()=>{
  const frames=[interlock(0),interlock(.5),interlock(1)]
  for(const frame of frames)frame.L[7]=[.15,-.12,.38]
  frames[0].strings[1].splice(-1,0,'Y1','L7')
  frames[1].strings[1].splice(-1,0,'L7')
  for(const i of [0,1])for(const u of [.2,.6,.95]){
    const expected=interlock((i+u)/2)
    for(const j of [0,1]){
      const keys=new Set()
      const path=sampleCord(paired,frames[i],frames[i+1],j,u,{pairedCords:true,pinKeys:keys})
      const fold=path.filter(p=>keys.has(p.join(',')))
      assert.equal(fold.length,expected.folds[j].length)
      fold.forEach((p,k)=>p.forEach((v,d)=>assert.ok(Math.abs(v-expected.folds[j][k][d])<1e-10)))
    }
  }
})

test('pickup and release preserve one-sided fold knots after remeshing and surface fitting',()=>{
  const free=interlock(0),held=interlock(1)
  free.strings=free.strings.map(([start],j)=>{
    const side=j?1:-1
    return [start,[side*.09,.01,.31],[side*.13,-.11,.37],'Y'+j]
  })
  const distance=(a,b)=>Math.hypot(...a.map((v,k)=>v-b[k]))
  const length=p=>p.slice(1).reduce((s,q,i)=>s+distance(q,p[i]),0)
  for(const adaptive of [true,false]){
    if(!adaptive)for(const f of [free,held]){
      delete f.unresolved
      f.phase=['throw','throw']
    }
    for(const j of [0,1]){
      const lengths=[free,held].map(f=>length(f.strings[j].map(p=>position(f,p))))
      const keys=new Set()
      function sample(a,b,u){
        const contacts={pairedCords:true,pinKeys:keys}
        const path=sampleCord(paired,a,b,j,u,contacts)
        const surface=surfacePath(structuredClone(path),j,{...a,...contacts},paired)
        const kept=surface.filter(p=>keys.has(p.join(',')))
        assert.equal(kept.length,keys.size)
        return {kept,length:length(path)}
      }
      for(const u of [.5,.99,1,0,.1,1-1e-7]){
        const forward=sample(free,held,u),reverse=sample(held,free,1-u)
        const target=lengths[0]*(1-u)+lengths[1]*u
        assert.ok(adaptive ? forward.length<=target+1e-7 : Math.abs(forward.length-target)<1e-6)
        assert.equal(forward.kept.length,u===0?0:held.folds[j].length)
        assert.equal(reverse.kept.length,forward.kept.length)
        forward.kept.forEach((p,i)=>{
          assert.ok(distance(p,reverse.kept[i])<1e-9)
          if(u>=1-1e-7)assert.ok(distance(p,held.folds[j][i])<1e-6)
        })
        if(u===.1)assert.ok(distance(forward.kept[0],held.folds[j][0])>.01)
      }
    }
  }
})

test('a separated pair, parallel folds, or outward turns keep normal free-span playback',()=>{
  for(const kind of ['depth','parallel','outward']){
    const frames=[interlock(0),interlock(1)]
    for(const f of frames){
      const middle=f.folds[1][0][2]-6*cordRadius
      for(const p of f.folds[1]){
        if(kind==='depth')p[2]+=.015
        if(kind==='parallel'){
          p[1]+=p[2]-middle
          p[2]=middle
        }
        if(kind==='outward')p[0]+=4*cordRadius
      }
    }
    for(const j of [0,1]){
      const keys=new Set(['stale'])
      const path=sampleCord(paired,...frames,j,.4,{pairedCords:true,pinKeys:keys})
      assert.equal(keys.size,0)
      assert.deepEqual(path,sampleCord(paired,...frames,j,.4))
    }
  }
})

test('3A opposite mounts cross the angle cut independently and end at their own bearing',()=>{
  const balls=[center,[0,.3,0]],axes=[axis,[1,0,0]]
  const frame=d=>{
    const [y,z]=ray(180-d,0)
    return {balls,axes,strings:[[[0,.3+y,z],'Y1','Y0'],[ray(90+d,0),'Y0','Y1']]}
  }
  const released={balls,axes,strings:[[ray(0,0),'Y0'],frame(190).strings[1]]}
  const frames=[frame(170),frame(190),released]
  const original=structuredClone(frames),turns=mountAngles(frames)
  for(const j of [0,1]){
    const sign=j===0?1:-1
    const mid=mountAt(turns,j,0,.5)
    assert.equal(mid.angles[j],null)
    assert.deepEqual(mid.shared,[1,1])
    assert.ok(Math.abs(mid.angles[1-j]-sign*Math.PI)<1e-10)
    const pose=frames[1],route=pose.strings[j].map(k=>position(pose,k))
    const result=surfacePath(route,j,pose,paired,mountAt(turns,j,0,1))
    const relative=(p,k)=>p.map((v,d)=>v-balls[k][d])
    const arc=result.map(p=>relative(p,1-j)).filter(p=>Math.hypot(...p)<axleRadius+2*cordRadius)
    const angle=signedTurn(arc.map(p=>j===0 ? p.slice(1) : p))
    assert.ok(Math.abs(angle-sign*radians(190))<1e-8)
    const tail=relative(result.at(-1),j)
    const axial=j===0 ? 2 : 0
    assert.ok(Math.abs(Math.hypot(...tail.filter((_,i)=>i!==axial))-axleRadius-cordRadius)<1e-10)
    assert.ok(sign*tail[axial]>cordRadius)
    assert.ok(arc.every(p=>sign*p[j===0 ? 0 : 2]>cordRadius))
  }
  assert.deepEqual(mountAt(turns,0,2,0),{angles:[null,null],shared:[1,0],freeEnd:false})
  assert.deepEqual(mountAt(turns,0,1,.5).shared,[1,.5])
  assert.ok(Math.abs(mountAt(turns,1,2,0).angles[0]+radians(190))<1e-8)
  assert.deepEqual(frames,original)
})

test('3A a free strand clears the opposite cup without turning it into a mount',()=>{
  const pose={balls:[center,[0,0,.2]],axes:[axis,axis],
    body:Array(17).fill([1,1,1]),L:Array(21).fill([1,1,1]),R:Array(21).fill([1,1,1])}
  const path=[[.01,.007,-.12],[.01,.007,.12],pose.balls[1]]
  const curve=surfacePath(path,1,pose,paired)
  const crossing=curve.filter(p=>Math.abs(p[2])<paired.width/1000)
  assert.ok(crossing.length>=2)
  assert.ok(crossing.every(p=>radius(p)>paired.diameter/2000+cordRadius))
  assert.ok(Math.abs(radius(curve.at(-1))-axleRadius-cordRadius)<1e-10)
})

test('an end-on approach clears the rim and reaches a tangent on the bearing',()=>{
  for(const n of [axis,[0,1,0],[1,0,0]]){
    const path=[n.map(x=>x*.1),center]
    const result=surfaceCord(path,center,n,spec)
    assert.ok(result.flat().every(Number.isFinite))
    assert.ok(result.some(p=>Math.hypot(...p.map((v,i)=>v*(1-n[i])))>spec.diameter/2000))
    const p=result.at(-1),q=result.at(-2)
    assert.ok(Math.abs(Math.hypot(...p)-axleRadius-cordRadius)<1e-10)
    assert.ok(Math.abs(p.reduce((sum,v,i)=>sum+v*(q[i]-v),0))<1e-10)
  }
})

test('one and a half laps on the bearing do not trace the same centreline twice',()=>{
  const path=[ray(0,.05),center,ray(180,-.04),ray(90,0),center]
  const result=surfaceCord(path,center,axis,spec,3*Math.PI)
  const first=result.findIndex(bearing)
  const end=result.findIndex((p,i)=>i>first && !bearing(p))
  const arc=result.slice(first,end)
  assert.ok(Math.abs(signedTurn(arc)-3*Math.PI)<1e-8)
  // At this angle the arc has passed the initial radial direction twice.
  const next=arc.find((p,i)=>signedTurn(arc.slice(0,i+1))>=2*Math.PI)
  assert.ok(next[2]-arc[0][2]>=2*cordRadius)
  assert.ok(arc.every(p=>Math.abs(p[2])+cordRadius<spec.gap/2000))
})

test('a shared bearing leaves space for the other strand through a full revolution',()=>{
  const balls=[[.25,.06,0],center], axes=[axis,axis]
  const route=[ray(0,0),center,ray(180,0),balls[0]]
  const result=surfacePath(route,0,{balls,axes},paired,{angles:[null,3*Math.PI],shared:[0,1]})
  const throat=result.filter(p=>radius(p)<paired.diameter*manifest.geometry.throatRatio/2000)
  assert.ok(throat.length>40)
  assert.ok(throat.every(p=>p[2]>cordRadius && p[2]+cordRadius<paired.gap/2000))
  const radii=throat.map(radius)
  const arc=throat.slice(radii.indexOf(Math.min(...radii)))
  const next=arc.find((p,i)=>signedTurn(arc.slice(0,i+1))>=2*Math.PI)
  assert.ok(next && radius(next)-radius(arc[0])>=2*cordRadius)
})
