import test from 'node:test'
import assert from 'node:assert/strict'
import manifest from '../models/manifest.json' with {type:'json'}
import {axleRadius,bearingAngles,bearingAt,cordRadius,surfaceCord} from '../web/groove.js'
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
    const result=fitSurfaceLength(curve,[center,[target,0,0]],pose,center)
    assert.ok(Math.abs(length(result)-target)<1e-6)
    for(const i of [0,4,6,7,8])assert.deepEqual(result[i],curve[i])
    assert.deepEqual(curve,copy)
  }
})

test('a steep lead can slide outside the cup without cutting through the cap',()=>{
  const pose={body:Array(17).fill([1,1,1]),L:Array(21).fill([1,1,1]),R:Array(21).fill([1,1,1])}
  for(const sign of [-1,1]){
    const curve=[[.029,0,sign*.024],[.01,.01,sign*.024],[.012,0,sign*.045]]
    const fit=fitSurfaceLength(curve,[center,[.03,0,0]],pose,center,axis,.024)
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

test('5A keeps the wrap side at 180 degrees without winding up every free orbit',()=>{
  const poses=[170,190,280,355,10,110,200,300,370].map(d=>({
    weight:ray(0,0),axes:[axis],balls:[center],strings:[['CW','Y0',ray(d,0),'Y0']]
  }))
  const angles=bearingAngles(poses)
  assert.ok(Math.abs(bearingAt(angles,0,.5)-Math.PI)<1e-10)
  assert.ok(angles.every(a=>Math.abs(a)<2*Math.PI))
  assert.ok(Math.abs(angles.at(-1)-radians(10))<1e-10)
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
