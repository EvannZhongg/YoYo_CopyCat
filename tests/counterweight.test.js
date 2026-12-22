import manifest from '../models/manifest.json' with {type:'json'}
import test from 'node:test'
import assert from 'node:assert/strict'
import {PerspectiveCamera,Raycaster,Vector3} from 'three'
import {counterweight,poseCounterweight,cordView} from '../web/scene.js'
import {sampleCord as sample} from '../web/cord.js'

const sampleCord=sample.bind(null,manifest.profiles[manifest.divisions['5A'].profile])

test('5A bead has a 20 mm spherical shell and an open 2 mm cylindrical bore',()=>{
  const bead=counterweight()
  const [shell,wall]=bead.children
  for(const mesh of [shell,wall]){
    const points=mesh.geometry.getAttribute('position')
    for(let i=0;i<points.count;i++){
      const p=new Vector3().fromBufferAttribute(points,i)
      const r=Math.hypot(p.x,p.z)
      assert.ok(r>=.001-1e-9)
      assert.ok(Math.abs(mesh===shell ? p.length()-.010 : r-.001)<1e-9)
    }
  }
  const ray=(origin,axis)=>new Raycaster(origin,axis).intersectObject(bead)
  for(const sign of [-1,1]){
    const axis=new Vector3(0,-sign,0)
    assert.equal(ray(new Vector3(.00099,sign*.02,0),axis).length,0)
    assert.ok(ray(new Vector3(.00101,sign*.02,0),axis).length)
  }
  const hit=ray(new Vector3(),new Vector3(1,0,0))[0]
  assert.equal(hit.object,wall)
  assert.ok(Math.abs(hit.distance-.001)<1e-9)
})

test('close-up fits a detached ball, a high flying CW or two full cords and both hands',()=>{
  const first=[new Vector3(-.2,.7,.65),new Vector3(-.48,.24,.6),new Vector3(.02,-.11,.43)]
  const second=[new Vector3(.13,0,.4),new Vector3(.86,.16,.52),new Vector3(.72,-.6,.47)]
  for(const strings of [[first],[first,second],[second]])for(const aspect of [.6,1.9]){
    const balls=strings[0]===second ? [new Vector3(-.5,1.2,.6)] : strings.map(s=>s.at(-1))
    const frame={L:[new Vector3(.13,0,.4)],R:[new Vector3(-.2,0,.35)],strings,balls}
    const camera=new PerspectiveCamera(32,aspect,.01,32)
    const {target,distance}=cordView(frame,camera)
    camera.position.copy(target)
    camera.position.z+=distance
    camera.updateMatrixWorld()
    for(const p of [...frame.L,...frame.R,...balls,...frame.strings.flat()]){
      const v=p.clone().project(camera)
      assert.ok(Math.max(Math.abs(v.x),Math.abs(v.y))<1)
    }
  }
})

test('the bore follows the interpolated CW exit, including coincident knots',()=>{
  const bead=counterweight()
  const frame=(weight,ball)=>({weight,balls:[ball],strings:[['CW','Y0']]})
  const a=frame([0,0,0],[0,-.4,0]),b=frame([.2,.1,.3],[.3,.4,.6])
  for(const u of [1,0,.5]){
    const [start,end]=sampleCord(a,b,0,u).map(p=>new Vector3(...p))
    poseCounterweight(bead,[start,start,end])
    assert.ok(bead.position.equals(start))
    const direction=new Vector3(0,1,0).applyQuaternion(bead.quaternion)
    assert.ok(direction.distanceTo(end.clone().sub(start).normalize())<1e-9)
  }
})
