import test from 'node:test'
import assert from 'node:assert/strict'
import {position,sampleCord} from '../web/cord.js'

const distance=(a,b)=>Math.hypot(...a.map((v,k)=>v-b[k]))
const length=path=>path.slice(1).reduce((l,p,i)=>l+distance(p,path[i]),0)
const raw=f=>f.strings[0].map(k=>position(f,k))

function pose(z,x=.04){
  // The thumb sweeps through the middle of a long edge. Neither endpoint
  // of that edge is near the thumb, even at the time of closest approach.
  const L=Array.from({length:21},()=>[1,1,1])
  for(let j=1;j<5;j++)L[j]=[x,.004,z+(j-2.5)*.01]
  L[7]=[.125,0,.35]
  return {phase:['normal'],L,R:{10:[-.25,0,.35]},balls:[[.3,-.1,.38]],
    strings:[['R10',[-.125,0,.35],[0,0,.35],'L7',[.18,-.06,.30],'Y0']]}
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
    assert.ok(thumbGap(middle,x)>=.008)
    assert.deepEqual(middle[0],a.R[10])
    assert.ok(middle.some(p=>distance(p,a.L[7])<1e-10))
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

test('a finger bound at one end of a handoff remains available for release',()=>{
  const a=pose(.31),b=pose(.39)
  a.L[4]=a.L[7]
  a.strings[0][3]='L4'
  assert.deepEqual(sampleCord(a,b,0,.5),raw(a))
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
