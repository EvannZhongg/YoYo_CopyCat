import test from 'node:test'
import assert from 'node:assert/strict'
import manifest from '../models/manifest.json' with {type:'json'}
import {position,sampleCord} from '../web/cord.js'
import {wristContacts,fitSurfaceLength} from '../web/contact.js'

const {rig}=manifest
const division=manifest.divisions['2A'],profile=manifest.profiles[division.profile]
const steps=rig.wristSegments
const radians=a=>a*Math.PI/180
const mix=(a,b,u)=>a.map((x,i)=>x+(b[i]-x)*u)
const sub=(a,b)=>a.map((x,i)=>x-b[i])
const dot=(a,b)=>a.reduce((s,v,i)=>s+v*b[i],0)
const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`)
const guard=along=>rig.armGuardRadii[1][0]*(1-along)+rig.armGuardRadii[1][1]*along

// The two strings pass around opposite forearms, in opposite material
// directions. Only their ordinary yoyo/3 coordinate knots reach the player.
function frame(t,turn,{tilt=0,slide=0}={}){
  const body=Array(17).fill([2,2,2]),strings=[],balls=[],R={},L={}
  for(const j of [0,1]){
    const sign=j?-1:1,angle=radians(sign*tilt)
    const elbow=body[7+j]=[sign*.25,-.2,.2]
    const wrist=body[9+j]=[elbow[0]+rig.forearm*Math.sin(angle),elbow[1],elbow[2]+rig.forearm*Math.cos(angle)]
    const along=(j ? .76 : .28)+sign*slide,center=mix(elbow,wrist,along)
    const point=(i,r)=>{
      const a=radians(sign*(turn+160*i/steps))
      return [center[0]+r*Math.cos(a)*Math.cos(angle),center[1]+r*Math.sin(a),
        center[2]-r*Math.cos(a)*Math.sin(angle)]
    }
    const knots=Array.from({length:steps+1},(_,i)=>point(i,guard(along)+.006))
    const tie=j?'L10':'R10',hand=j?L:R
    hand[10]=point(0,.12)
    strings.push([tie,...knots,'Y'+j])
    balls.push(point(steps,.16))
  }
  return {t,body,L,R,balls,strings,unresolved:[.3,.3],axes:balls.map(()=>division.defaultAxis)}
}

function checkArc(a,b,j,u,along){
  const path=sampleCord(profile,a,b,j,u,new Set())
  const elbow=mix(a.body[7+j],b.body[7+j],u),wrist=mix(a.body[9+j],b.body[9+j],u)
  const center=mix(elbow,wrist,along),axis=sub(wrist,elbow)
  const knots=path.slice(1,-1)
  assert.equal(knots.length,steps+1)
  const unit=axis.map(v=>v/Math.hypot(...axis))
  const right=[unit[2],0,-unit[0]]
  let sweep=0,prior
  for(const point of knots){
    const radial=sub(point,center)
    close(dot(radial,unit),0)
    close(Math.hypot(...radial),guard(along)+.006)
    const x=dot(right,radial),y=radial[1]
    if(prior){
      const [px,py]=prior
      sweep+=Math.atan2(px*y-py*x,px*x+py*y)
      // Check the chord as well as its endpoints.
      assert.ok(Math.hypot(px+x,py+y)/2>guard(along)+manifest.cordDiameterMm/2000)
    }
    prior=[x,y]
  }
  close(sweep,radians(j?-160:160))
  return path
}

test('paired wrist arcs slide and turn independently during out-of-order sampling',()=>{
  const a=frame(0,0,{tilt:-16}),b=frame(1,138,{tilt:16,slide:.2})
  const original=structuredClone([a,b])
  for(const u of [.5,.85,.15,.5])for(const j of [1,0]){
    checkArc(a,b,j,u,j ? .76-.2*u : .28+.2*u)
  }
  for(const j of [0,1])for(const f of [a,b]){
    assert.deepEqual(sampleCord(profile,a,b,j,f.t,new Set()),f.strings[j].map(k=>position(f,k)))
  }
  assert.deepEqual([a,b],original)
})

test('a half turn cannot flatten the wrap through the forearm',()=>{
  const a=frame(0,0),b=frame(1,180)
  for(const j of [0,1]){
    const mid=checkArc(a,b,j,.5,j ? .76 : .28)
    const reverse=checkArc(b,a,j,.5,j ? .76 : .28)
    mid.forEach((p,i)=>close(Math.hypot(...sub(p,reverse[i])),0))
  }
})

test('an unbound bend near the wrist receives no circular contact pins',()=>{
  const a=frame(0,0),b=frame(1,125)
  for(const f of [a,b]){
    // A nearly circular free span leaves the section partway through.
    f.strings[0][1+Math.floor(steps/2)][2]+=.003
    f.strings[1]=['L10','Y1']
    for(const route of f.strings){
      const keys=route.slice()
      const hits=wristContacts(f.body,route.map(k=>position(f,k)),keys)
      assert.equal(hits?.size??0,0)
      assert.deepEqual(keys,route)
    }
  }
  for(const j of [0,1]){
    const free=sampleCord(profile,a,b,j,.5)
    assert.deepEqual(sampleCord(profile,a,b,j,.5,new Set()),free)
  }
})

test('a fold retracing an equal-radius arc is not a single wrist wrap',()=>{
  const f=frame(0,0)
  const route=f.strings[0],points=route.map(k=>position(f,k))
  points[steps+1]=points[steps-1]
  const keys=points.slice()
  assert.equal(wristContacts(f.body,points,keys).size,0)
  assert.deepEqual(keys,points)
})

test('bearing compensation protects an unwrapped palm with and without fold keys',()=>{
  const {palmProfile,depthScale}=rig.handShell
  const [radius,y]=palmProfile[5]
  const clearance=radius*depthScale+manifest.cordDiameterMm/2000
  const pose=palmSweep(.5,.01),wrist=pose.body[9]
  const point=(x,z)=>[wrist[0]+x,wrist[1]+y,wrist[2]+z]
  const a=point(-.11,.007),b=point(.11,.007)
  const curve=[a,point(-.05,clearance+.002),point(.05,clearance+.002),b]
  for(const foldKeys of [undefined,new Set()]){
    const path=fitSurfaceLength(curve,[a,b],{...pose,foldKeys},[1,1,1],[0,0,1],.02,.04)
    assert.deepEqual(path[0],a)
    assert.deepEqual(path.at(-1),b)
    assert.ok(path.slice(1,-1).every(p=>p[2]-wrist[2]>=clearance))
  }
})

// The lead crosses the other palm between clear exposures. Its endpoints
// and every sleeve knot stay fixed while the free portion clears the hand.
function palmSweep(t,offset){
  const f=frame(t,0,{slide:.5})
  const wrist=f.body[9],shell=rig.handShell
  const points=Array.from({length:21},(_,i)=>i<5 ? wrist.slice() :
    [wrist[0],wrist[1]+rig.palm,wrist[2]])
  points[5][0]+=shell.palmSpread/2
  points[17][0]-=shell.palmSpread/2
  f.L=points
  f.R=Array(21).fill(f.body[10])
  const y=wrist[1]+.06,z=wrist[2]+offset+(t-.5)*.12
  f.R[10]=[wrist[0]-.11,y,z]
  f.strings[0].splice(1,0,[wrist[0]+.11,y,z],[wrist[0]+.11,wrist[1],f.strings[0][1][2]])
  f.strings[1]=['L10','Y1']
  return f
}

test('a wrist lead clears deep and shallow palm crossings within its material budget',()=>{
  const shell=rig.handShell
  const length=path=>path.slice(1).reduce((sum,p,i)=>sum+Math.hypot(...sub(p,path[i])),0)
  for(const offset of [.006,.0198,.028]){
    const a=palmSweep(0,offset),b=palmSweep(1,offset)
    const mid=sampleCord(profile,a,b,0,.5,new Set())
    const source=f=>f.strings[0].map(k=>position(f,k))
    const budget=(length(source(a))+length(source(b)))/2+a.unresolved[0]
    assert.ok(length(mid)<=budget+1e-7)
    assert.deepEqual(mid[0],mix(a.R[10],b.R[10],.5))
    assert.deepEqual(mid.at(-1),a.balls[0])
    const knots=a.strings[0].slice(3,-1)
    for(let i=0;i<knots.length;i++){
      close(Math.hypot(...sub(knots[i],mid.at(i-knots.length-1))),0)
    }
    // Compare against the actual ellipse at each profile height. Finger
    // capsules alone miss the middle of this flat part of the hand.
    for(let i=1;i<mid.length;i++)for(let k=0;k<=64;k++){
      const [x,y,z]=sub(mix(mid[i-1],mid[i],k/64),a.body[9])
      const j=shell.palmProfile.findIndex(([,h])=>y<=h)
      if(j<=0)continue
      const [r0,h0]=shell.palmProfile[j-1],[r1,h1]=shell.palmProfile[j]
      const radius=r0+(r1-r0)*(y-h0)/(h1-h0)
      assert.ok(Math.hypot(x,z/shell.depthScale)>radius+manifest.cordDiameterMm/2000)
    }
    if(offset>.025)close(mid[1][2],a.body[9][2]+offset)
  }
})

test('a swept lead can leave the forearm even when its initial interpolation cuts through it',()=>{
  const frames=[0,1].map(t=>{
    const f=palmSweep(t,.028)
    f.body[5]=[.25,-.2,-.1]
    f.body[6]=[-.25,-.2,-.1]
    const [x,y,z]=f.body[7]
    const point=d=>[x+d,y+.02+(t-.5)*.2,z+.3*rig.forearm]
    f.R[10]=point(-.11)
    f.strings[0][1]=point(.11)
    return f
  })
  const [a,b]=frames,path=sampleCord(profile,a,b,0,.5,new Set())
  assert.deepEqual(path[0],mix(a.R[10],b.R[10],.5))
  for(let i=1;i<path.length;i++)for(let k=0;k<=64;k++){
    const [x,y,z]=sub(mix(path[i-1],path[i],k/64),a.body[7])
    assert.ok(Math.hypot(x,y)>guard(z/rig.forearm)+manifest.cordDiameterMm/2000)
  }
})
