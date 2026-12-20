// Use the same interpolation as the viewer, including changes of contact.
import { readFileSync } from 'node:fs'
import { sampleCord } from '../../../web/cord.js'
import { bearingAngles, bearingAt, surfaceCord } from '../../../web/groove.js'
import manifest from '../../../models/manifest.json' with {type:'json'}

const {frames,queries,surface}=JSON.parse(readFileSync(0,'utf8'))
const turns=surface ? bearingAngles(frames) : []
const results=queries.map(([i,j,t])=>{
  const a=frames[i], b=frames[j]
  const u=a.t===b.t ? 0 : (t-a.t)/(b.t-a.t)
  const path=sampleCord(a,b,0,u)
  const length=path.slice(1).reduce((sum,p,i)=>
    sum+Math.hypot(...p.map((v,d)=>v-path[i][d])),0)
  const result={path,length,u}
  if(surface){
    const blend=key=>a[key][0].map((v,k)=>v+(b[key][0][k]-v)*u)
    const pose=a.body&&a.L&&a.R?Object.fromEntries(['body','L','R'].map(key=>
      [key,a[key].map((p,i)=>p.map((v,k)=>v+(b[key][i][k]-v)*u))])):null
    result.surface=surfaceCord(path,blend('balls'),blend('axes'),manifest.profiles[manifest.divisions['1A'].profile],
                               bearingAt(turns,i,u),pose)
  }
  return result
})
process.stdout.write(JSON.stringify(results))

