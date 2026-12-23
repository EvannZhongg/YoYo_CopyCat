import {readFileSync} from 'node:fs'
import test from 'node:test'
import assert from 'node:assert/strict'
import manifest from '../models/manifest.json' with {type:'json'}
import lessons from '../web/lessons.json' with {type:'json'}
import {fingerContacts} from '../web/cord.js'

test('English instructions cover every packaged step without unused translations',()=>{
  const keys=new Set()
  for(const division of Object.keys(manifest.divisions)){
    const file=new URL('../resources/examples/'+division+'.json',import.meta.url)
    for(const {title,note} of JSON.parse(readFileSync(file)).steps){
      for(const key of [title,note]){
        keys.add(key)
        assert.ok(lessons[key]?.trim())
        assert.doesNotMatch(lessons[key],/\p{Script=Han}/u)
      }
    }
  }
  assert.deepEqual(new Set(Object.keys(lessons)),keys)
})

test('English finger labels respect the mirror without changing anchors',()=>{
  const strings=[['R10',{joint:'L7',layer:0},'Y0']]
  const normal=fingerContacts(strings,false,true)
  const mirror=fingerContacts(strings,true,true)
  assert.equal(normal.text,'R middle tie · L index support')
  assert.equal(mirror.text,'L middle tie · R index support')
  assert.deepEqual(normal.pins,mirror.pins)
})
