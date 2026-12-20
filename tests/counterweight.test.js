import test from 'node:test'
import assert from 'node:assert/strict'
import {Raycaster,Vector3} from 'three'
import {counterweight,poseCounterweight} from '../web/scene.js'
import {sampleCord} from '../web/cord.js'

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
