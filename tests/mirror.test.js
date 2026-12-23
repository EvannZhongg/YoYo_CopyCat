import test from 'node:test'
import assert from 'node:assert/strict'
import {Group,PerspectiveCamera,Vector3} from 'three'
import {mirrorModel,counterweight,poseCounterweight} from '../web/scene.js'
import {fingerContacts} from '../web/cord.js'

test('mirror follows a hand close-up and reflects the CW without editing the source',()=>{
  const model=new Group(),camera=new PerspectiveCamera(),bead=counterweight()
  const controls={target:new Vector3(.22,.07,.31),update(){}}
  camera.position.set(.45,.2,1.4)
  const offset=camera.position.clone().sub(controls.target)
  const start=new Vector3(.15,.1,.3)
  poseCounterweight(bead,[start,controls.target])
  model.add(bead)
  for(const enabled of [true,true,false,false]){
    mirrorModel(model,camera,controls,enabled)
    const sign=enabled?-1:1
    assert.deepEqual(bead.getWorldPosition(new Vector3()).toArray(),[sign*.15,.1,.3])
    assert.deepEqual(bead.position.toArray(),[.15,.1,.3])
    assert.deepEqual(controls.target.toArray(),[sign*.22,.07,.31])
    assert.ok(camera.position.clone().sub(controls.target).distanceTo(offset)<1e-12)
  }
})

test('mirrored contact names follow the reflected hand, pins and cord order stay fixed',()=>{
  const support={joint:'L7',side:'front',along:.3,point:[0,0,.0101],layer:0}
  const paths=[['R10',support,'Y0'],['L10','Y1']]
  const original=fingerContacts(paths)
  const mirrored=fingerContacts(paths,true)
  assert.equal(mirrored.text,'左中指系绳 · 右食指托绳 / 右中指系绳')
  assert.deepEqual([...original.pins],['R10','L10'])
  assert.deepEqual(mirrored.pins,original.pins)
  assert.equal(fingerContacts([['CW',{...support,joint:'L9'},'Y0']],true).text,'右中指托绳')
  assert.deepEqual(fingerContacts(paths),original)
})
