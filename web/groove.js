// Protocol contacts are axle centres. The visible cord touches the bearing
// surface and follows the open side of the flared gap between the two halves.
import manifest from '../models/manifest.json' with { type: 'json' }
import {position} from './cord.js'
import {fitSurfaceLength} from './contact.js'

export const cordRadius=manifest.cordDiameterMm/2000
export const axleRadius=manifest.geometry.axleRadiusMm/1000
export const throatRatio=manifest.geometry.throatRatio
const margin=manifest.geometry.grooveMarginMm/1000
const dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2]
const mix=(a,b,t)=>a.map((v,i)=>v+(b[i]-v)*t)
const sub=(a,b)=>a.map((v,i)=>v-b[i])
const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]]
const tau=2*Math.PI
const unwrap=(angle,prior)=>prior==null ? angle : angle+tau*Math.round((prior-angle)/tau)

// Lift the signed angle off the +/- pi cut for the duration of one mount.
// Derive this from the recording, never from the last rendered frame, so
// scrubbing, reverse playback and offline review all take the same arc.
export function bearingAngles(frames){
  let prior=null
  return frames.map(f=>{
    const route=f.strings[0], j=route.indexOf('Y0')
    if(j<1 || route.indexOf('Y0',j+1)!==route.length-1){
      prior=null
      return null
    }
    const axis=f.axes[0], n=axis.map(x=>x/Math.hypot(...axis))
    const a=sub(position(f,route[j-1]),f.balls[0])
    const b=sub(position(f,route[j+1]),f.balls[0])
    const angle=Math.atan2(dot(n,cross(a,b)),dot(a,b)-dot(a,n)*dot(b,n))
    prior=unwrap(angle,prior)
    // A flying counterweight can orbit the axle without storing line on
    // the bearing. Keep the signed side across the ±π cut, but do not
    // accumulate complete revolutions for a single freehand mount.
    if(route[0]==='CW' && Math.abs(prior)>=tau)prior=angle
    return prior
  })
}

export function bearingAt(angles,i,u){
  const a=angles[i],b=angles[i+1]
  if(u>=1 && i+1<angles.length)return b
  return a==null || b==null ? a : a+(b-a)*u
}

// Conservative meridian for the 1A and 5A butterfly. The straight cone lies
// inside the open gap, with margins for cord thickness and chord error.
export function surfaceCord(path,center,axis,spec,turn=null,pose=null) {
  const source=path
  const radius=spec.diameter/2000, half=spec.width/2000, gap=spec.gap/2000
  const hub=axleRadius+cordRadius+.00022
  const rim=radius+cordRadius+margin, cap=half+.0011+cordRadius+margin
  const slot=gap-cordRadius-margin
  const flare=Math.min(.55,(half*.32-gap)/(radius*(.66-throatRatio)))
  const start=radius*throatRatio+margin, mouth=slot+(rim-start)*flare
  const bound=Math.hypot(rim,cap)
  const n=axis.map(v=>v/Math.hypot(...axis))
  // A doubled side has two visits to the same branch and the same axle.
  // Separate their tube centres along the bearing, easing in as the two
  // guides close. Keep the protocol positions and the holder unchanged.
  let tailZ=0
  if(turn!=null){
    const j=path.findIndex((p,i)=>i>1 && i<path.length-2 && Math.hypot(...sub(p,center))<1e-8)
    if(j>1){
      const distance=Math.hypot(...sub(path[j-1],path.at(-2)))
      const w=Math.max(0,Math.min(1,2-distance/radius))
      tailZ=Math.min(slot,cordRadius+.00012)*w*w*(3-2*w)
      if(tailZ>0){
        path=path.slice()
        // Route both visits through separate lanes at the throat. If the
        // guide is steep, projecting each visit independently to the
        // nearer cup would collapse their offset exactly at this point.
        for(const i of [path.length-1,j]){
          const dz=i===j ? -tailZ : tailZ
          const guide=polar(path[i-1])
          for(const h of [i-1,i])path[h]=path[h].map((v,k)=>v+n[k]*dz)
          if(guide.r>start){
            // Leave clearance for the transition onto the bearing as well.
            const slack=Math.max(0,slot-2*tailZ)
            const z=Math.max(-slack,Math.min(slack,guide.z*start/guide.r))
            path.splice(i,0,center.map((c,k)=>c+guide.dir[k]*start+n[k]*(z+dz)))
          }
        }
      }
    }
  }
  function polar(p) {
    const v=sub(p,center), z=dot(v,n)
    const offset=v.map((a,i)=>a-z*n[i]), r=Math.hypot(...offset)
    const clear=Math.abs(z)>=cap || r>=rim ||
      (r>=hub && Math.abs(z)<=slot+Math.max(0,r-start)*flare)
    return {p,r,z,dir:r>1e-10 ? offset.map(a=>a/r) : null,clear}
  }
  // An axial approach has no radial direction. Pick a deterministic
  // perpendicular so even a perfectly end-on strand goes around the rim.
  function perpendicular(){
    const v=cross(n,Math.abs(n[1])<.9 ? [0,1,0] : [1,0,0])
    const length=Math.hypot(...v)
    return v.map(x=>x/length)
  }
  const out=[]
  function wrap(a,b,reference=null) {
    // The radial lower bound is convex between the rim and cap levels.
    // Visit their corners in axial order to keep chords outside both cups.
    const stops=[a]
    const levels=[-cap,-mouth,-slot,slot,mouth,cap]
    if(b.z<a.z)levels.reverse()
    for(const z of levels){
      if(z<Math.min(a.z,b.z)||z>Math.max(a.z,b.z))continue
      if(Math.abs(z)===cap && Math.min(Math.abs(a.z),Math.abs(b.z))>=cap && a.z*b.z>0)continue
      stops.push({r:Math.abs(z)===slot ? start : rim,z})
    }
    stops.push(b)
    const dir=a.dir||b.dir||perpendicular()
    const lateral=cross(n,dir)
    const angle=b.dir ? unwrap(Math.atan2(dot(b.dir,lateral),dot(b.dir,dir)),reference) : 0
    const s=[0]
    for(let j=1;j<stops.length;j++){
      const p=stops[j-1],q=stops[j]
      s.push(s[j-1]+Math.hypot(p.r-q.r,p.z-q.z))
    }
    for(let j=1;j<stops.length;j++){
      const p=stops[j-1],q=stops[j]
      const from=s.at(-1)>1e-10?s[j-1]/s.at(-1):0
      const to=s.at(-1)>1e-10?s[j]/s.at(-1):1
      const count=Math.max(1,Math.ceil(Math.abs(angle*(to-from))/.14))
      for(let h=1;h<=count;h++){
        const u=h/count, theta=angle*(from+u*(to-from))
        const r=p.r+(q.r-p.r)*u, z=p.z+(q.z-p.z)*u
        out.push(center.map((c,k)=>c+n[k]*z+r*(dir[k]*Math.cos(theta)+lateral[k]*Math.sin(theta))))
      }
    }
  }
  let tailSeat=tailZ
  function mount(a,b) {
    // The signed turn belongs to the bearing. When one or both strands
    // hit the shells first, lead them radially through the gap before
    // turning. Spreading that turn over the shell would make a large loop
    // and lose the mount as soon as the exit strand cleared the shell.
    // A continued turn beyond 360 degrees must not trace the same circle
    // twice. Ease in one cord diameter of pitch per revolution before the
    // returning strand reaches the incoming one, bounded by the axial gap.
    const turns=turn==null ? 0 : Math.abs(turn)/tau
    const lift=Math.max(0,Math.min(1,(turns-.8)/.15))
    const lane=slot-.00004
    tailSeat=tailZ+(lane-tailZ)*lift
    const rise=Math.min(2*lane,turns*(2*cordRadius+.00008))*lift
    const entry={r:hub,z:-tailSeat,dir:a.dir||b.dir}
    const exit={r:hub,z:rise-tailSeat,dir:b.dir||a.dir}
    wrap(a,entry)
    wrap(entry,exit,turn)
    wrap(exit,b)
  }
  let last=polar(path[0]),inside=!last.clear,atAxle=false
  if(last.clear)out.push(last.p)
  for(let i=1;i<path.length;i++){
    const a=path[i-1], b=path[i], d=sub(b,a)
    const t=Math.max(0,Math.min(1,dot(sub(center,a),d)/Math.max(1e-18,dot(d,d))))
    const distance=Math.hypot(...sub(mix(a,b,t),center))
    const length=Math.hypot(...d)
    // Only subdivide the portion in the bounding sphere. Clear straight
    // runs retain their original endpoints and draw as a single cylinder.
    const span=Math.sqrt(Math.max(0,bound*bound-distance*distance))/Math.max(length,1e-12)
    const lo=Math.max(0,t-span),hi=Math.min(1,t+span)
    const steps=Math.ceil((hi-lo)*length/.0002)
    for(let j=0;j<=steps;j++){
      const point=polar(j===steps ? b : mix(a,b,lo+(hi-lo)*j/steps))
      if(!point.clear){
        if(point.r<1e-8 && Math.abs(point.z)<=slot)atAxle=true
        if(!inside && out.at(-1)!==last.p)out.push(last.p)
        inside=true
      }else{
        if(inside){
          if(!last.clear)out.push(point.p)
          else if(atAxle)mount(last,point)
          else wrap(last,point)
          atAxle=false
        }else if(j===steps)out.push(point.p)
        inside=false
        last=point
      }
    }
  }
  if(inside && last.clear){
    const dir=last.dir||perpendicular()
    wrap(last,{r:hub,z:tailSeat,dir})
    // The terminal segment ends tangent to the bearing. Its centreline
    // stops one cord radius from the metal rather than at the axle centre.
    const touch=axleRadius+cordRadius
    const angle=Math.acos(touch/hub), lateral=cross(n,dir)
    out.push(center.map((c,k)=>c+n[k]*tailSeat+touch*(dir[k]*Math.cos(angle)+lateral[k]*Math.sin(angle))))
  }
  return fitSurfaceLength(out,source,pose,center)
}
