// Use the same interpolation as the viewer, including changes of contact.
import { readFileSync } from 'node:fs'
import { sampleCord } from '../../../web/cord.js'

const queries=JSON.parse(readFileSync(0,'utf8'))
const results=queries.map(({a,b,t})=>{
  const u=a.t===b.t ? 0 : (t-a.t)/(b.t-a.t)
  const path=sampleCord(a,b,0,u)
  const length=path.slice(1).reduce((sum,p,i)=>
    sum+Math.hypot(...p.map((v,d)=>v-path[i][d])),0)
  return {path,length,u}
})
process.stdout.write(JSON.stringify(results))

