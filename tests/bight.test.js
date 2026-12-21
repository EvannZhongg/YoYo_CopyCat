import test from 'node:test'
import assert from 'node:assert/strict'
import manifest from '../models/manifest.json' with {type:'json'}
import {position,sampleCord as sample} from '../web/cord.js'
import {axleRadius,bearingAngles,bearingAt,cordRadius,surfaceCord} from '../web/groove.js'

const sampleCord=sample.bind(null,manifest.profiles[manifest.divisions['1A'].profile])

const distance=(a,b)=>Math.hypot(...a.map((x,i)=>x-b[i]))
const length=path=>path.slice(1).reduce((s,p,i)=>s+distance(p,path[i]),0)
const raw=f=>f.strings[0].map(k=>position(f,k))
const mix=(a,b,u)=>a.map((x,i)=>x+(b[i]-x)*u)
const radius=([x,y])=>Math.hypot(x,y)

// Keep just the final mount of frames 69 and 70. Millimetres relative
// to the axle make the sub-diameter tracking differences apparent.
function frame(ball,lead,loop) {
  const local=([x,y,z=0])=>[x,y,z].map((v,i)=>ball[i]+v/1000)
  return {phase:['normal'],balls:[ball],axes:[[0,0,1]],
    strings:[[local(lead),'Y0',...loop.map(local),'Y0']]}
}
const a=frame([.08995,-.23544,.56184],[-18.3003,32.3364,-4.8344],[
  [-21.6058,40.6014],[-39.5018,75.5037],[-51.2218,100.9694],
  [-39.4049,75.3655],[-21.5079,40.4556]
])
const b=frame([.05938,-.25391,.58392],[-10.2191,27.9804,-3.8758],[
  [-9.9171,42.8401],[-16.1674,82.1237],[-16.4266,114.1863],
  [-16.1191,81.9697],[-9.8661,42.6857]
])

function atRadius(path,r) {
  const i=path.findIndex(p=>radius(p)>=r)
  assert.ok(i>0,'strand must reach the section from inside')
  const a=path[i-1],b=path[i]
  return mix(a,b,(r-radius(a))/(radius(b)-radius(a)))
}

test('2.31 s and its neighbouring samples keep a visible, rounded return to the axle',()=>{
  const original=structuredClone([a,b])
  const turns=bearingAngles([a,b])
  for(const u of [(2.31-2.3)/(2.333333-2.3),...Array.from({length:33},(_,i)=>i/32)]){
    const ball=mix(a.balls[0],b.balls[0],u)
    const path=sampleCord(a,b,0,u)
    assert.ok(distance(path[0],mix(raw(a)[0],raw(b)[0],u))<1e-12)
    assert.ok(distance(path[1],ball)<1e-12 && distance(path.at(-1),ball)<1e-12)
    assert.ok(path.slice(1).every(p=>Math.abs(p[2]-ball[2])<1e-12))
    assert.ok(Math.abs(length(path)-((1-u)*length(raw(a))+u*length(raw(b))))<1e-6)
    const drawn=surfaceCord(path,ball,a.axes[0],manifest.profiles[manifest.divisions['1A'].profile],bearingAt(turns,0,u))
    const local=drawn.map(p=>p.map((x,i)=>x-ball[i]))
    assert.ok(Math.abs(radius(local.at(-1))-axleRadius-cordRadius)<1e-9)
    const mount=local.findIndex(p=>radius(p)<.005)
    assert.ok(mount>=0)
    const out=local.slice(mount),back=out.slice().reverse()
    for(const r of [.02,.04,.06,.08,.1]){
      assert.ok(distance(atRadius(out,r),atRadius(back,r))>4*cordRadius,'collapsed at '+r)
    }
    // Consecutive segments at the bight must not reverse in one sharp step.
    for(let i=2;i<path.length-1;i++){
      const v=path[i].map((x,j)=>x-path[i-1][j]),w=path[i+1].map((x,j)=>x-path[i][j])
      assert.ok(v.reduce((dot,x,j)=>dot+x*w[j],0)>0)
    }
  }
  assert.deepEqual([a,b],original)
})

test('one guide, remeshing and release agree at the shared frame in both directions',()=>{
  const f=frame([0,0,0],[100,0],[[0,100]])
  const g=frame([0,0,0],[100,0],[[0,30],[0,100],[0,75]])
  const h={phase:['normal'],balls:[[0,0,0]],strings:[[[.3,0,0],'Y0']]}
  const key=sampleCord(f,g,0,1)
  assert.ok(key.length>raw(g).length)
  assert.deepEqual(key,sampleCord(g,h,0,0))
  for(const [from,to,u] of [[f,g,1-1e-9],[g,h,1e-9],[h,g,1-1e-9]]){
    const path=sampleCord(from,to,0,u)
    assert.ok(Math.abs(length(path)-.3)<1e-6)
    for(const p of key)assert.ok(path.some(q=>distance(p,q)<1e-6))
  }
})

test('a finger, shared branch, existing width or depth keeps its measured geometry',()=>{
  const finger=frame([0,0,0],[120,0],[])
  finger.R={7:[0,.1,0]}
  finger.strings[0].splice(2,0,'R7')
  const branch=frame([0,0,0],[120,0],[[0,60],[0,100],[0,60]])
  const wide=frame([0,0,0],[120,0],[[-7,50],[0,100],[7,50]])
  const deep=frame([0,0,0],[120,0],[[0,100,3]])
  for(const f of [finger,branch,wide,deep]){
    for(const u of [0,.5,1])assert.deepEqual(sampleCord(f,f,0,u),raw(f))
  }
})
