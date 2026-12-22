// Use the same interpolation as the viewer, including changes of contact.
import { readFileSync } from 'node:fs'
import { sampleCord } from '../../../web/cord.js'
import { mountAngles, mountAt, surfacePath } from '../../../web/groove.js'

const {frames,queries,profile,surface,cord,pairedCords}=JSON.parse(readFileSync(0,'utf8'))
const turns=surface ? mountAngles(frames) : []
const results=queries.map(([i,j,t])=>{
  const a=frames[i], b=frames[j]
  const u=a.t===b.t ? 0 : (t-a.t)/(b.t-a.t)
  const foldKeys=pairedCords ? new Set() : undefined
  const path=sampleCord(profile,a,b,cord,u,foldKeys)
  const length=path.slice(1).reduce((sum,p,i)=>
    sum+Math.hypot(...p.map((v,d)=>v-path[i][d])),0)
  const result={path,length,u}
  if(surface){
    const keys=['balls','axes']
    if(a.body&&a.L&&a.R)keys.push('body','L','R')
    const pose=Object.fromEntries(keys.map(key=>
      [key,a[key].map((p,i)=>p.map((v,k)=>v+(b[key][i][k]-v)*u))]))
    const mounts=mountAt(turns,cord,i,u)
    result.turns=mounts.angles
    result.surface=surfacePath(path,cord,{...pose,foldKeys},profile,mounts)
  }
  return result
})
process.stdout.write(JSON.stringify(results))

