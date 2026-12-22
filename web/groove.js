// Protocol contacts are axle centres. The visible cord touches the bearing
// surface and follows the open side of the flared gap between the two halves.
import manifest from '../models/manifest.json' with { type: 'json' }
import {position} from './cord.js'
import {approach,fingerCapsules,fitSurfaceLength} from './contact.js'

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
export function bearingAngles(frames,index=0,ball=index){
  const axle='Y'+ball
  let prior=null
  return frames.map(f=>{
    // Count only interior visits. A free tip, like a strand crossing to
    // another ball, has no permanent attachment at this bearing.
    const route=f.strings[index], j=route.indexOf(axle)
    const terminal=route.at(-1)===axle ? route.length-1 : -1
    if(j<1 || j===terminal || route.indexOf(axle,j+1)!==terminal){
      prior=null
      return null
    }
    const axis=f.axes[ball], n=axis.map(x=>x/Math.hypot(...axis))
    const a=sub(position(f,route[j-1]),f.balls[ball])
    const b=sub(position(f,route[j+1]),f.balls[ball])
    const angle=Math.atan2(dot(n,cross(a,b)),dot(a,b)-dot(a,n)*dot(b,n))
    prior=unwrap(angle,prior)
    // A flying counterweight or free tip can orbit without storing line.
    // Keep the side across ±π without accumulating complete revolutions.
    if((route[0]==='CW'||route.at(-1)!=='Y'+index) && Math.abs(prior)>=tau)prior=angle
    return prior
  })
}

export function bearingAt(angles,i,u){
  const a=angles[i],b=angles[i+1]
  if(u>=1 && i+1<angles.length)return b
  return a==null || b==null ? a : a+(b-a)*u
}

export function mountAngles(frames){
  return frames[0].strings.map((route,index)=>({
    freeEnd:route.at(-1)!=='Y'+index,
    tracks:frames[0].balls.map((_,ball)=>bearingAngles(frames,index,ball))
  }))
}

export function mountAt(turns,index,i,u){
  const {freeEnd,tracks}=turns[index]
  const angles=tracks.map(track=>bearingAt(track,i,u))
  // Ease the two seats apart while a cross mount is being picked up.
  // Keep playback independent of render order and direction.
  const shared=angles.map((_,ball)=>{
    const track=turns[1-ball]?.tracks[ball]
    if(!track)return 0
    const from=Number(track[i]!=null)
    const to=i+1<track.length ? Number(track[i+1]!=null) : from
    return from+(to-from)*u
  })
  return {angles,shared,freeEnd}
}

// Clear intermediate axles first. Only the owning bearing takes the
// terminal tangent, and both passes share the original material budget.
export function surfacePath(path,index,pose,spec,{angles=[],shared=[],freeEnd=false}={}){
  const {balls,axes}=pose
  const seat=ball=>(index===0 ? 1 : -1)*(shared[ball]||0)
  let curve=path
  for(let i=0;i<balls.length;i++){
    if(i!==index)curve=surfaceCord(curve,balls[i],axes[i],spec,angles[i],pose,{source:null,share:seat(i)})
  }
  return surfaceCord(curve,balls[index],axes[index],spec,angles[index],pose,{source:path,share:seat(index),freeEnd})
}

// Conservative meridian for the selected profile. The straight cone lies
// inside the open gap, with margins for cord thickness and chord error.
export function surfaceCord(path,center,axis,spec,turn=null,pose=null,{source=path,share=0,freeEnd=false}={}) {
  const radius=spec.diameter/2000, half=spec.width/2000, gap=spec.gap/2000
  const hub=axleRadius+cordRadius+.00022
  const rim=radius+cordRadius+margin, cap=half+.0011+cordRadius+margin
  const slot=gap-cordRadius-margin
  const rise=half*manifest.geometry.wallMidWidthRatio-gap
  const flare=Math.min(manifest.geometry.maxFlareSlope,rise/(radius*(spec.wallMidRatio-throatRatio)))
  const start=radius*throatRatio+margin, mouth=slot+(rim-start)*flare
  const bound=Math.hypot(rim,cap)
  const n=axis.map(v=>v/Math.hypot(...axis))
  // A doubled side has two visits to the same branch and the same axle.
  // Separate their tube centres along the bearing, easing in as the two
  // guides close. Keep the protocol positions and the holder unchanged.
  let tailZ=0
  const tied=source && !freeEnd
  if(tied && turn!=null){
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
          // A remote guide can be a finger support. Only separate the
          // lanes locally at the throat.
          path[i]=path[i].map((v,k)=>v+n[k]*dz)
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
  // A steep approach rounds a cup before reaching the bearing. Its new
  // rim guides can strike a finger even when the measured path was clear.
  // Rotate the entire meridian, leaving both endpoints and the signed
  // bearing turn unchanged. The last chord stays outside the hub for
  // cos(angle) >= hub/start, wholly within the open slot.
  const fingers=fingerCapsules(pose)
  function clearEdge(a,b){
    return !fingers.some(([p,q,r])=>approach(p,q,a,b,r-1e-7))
  }
  function capLead(outer,inner){
    const dir=outer.dir||inner.dir||perpendicular(), lateral=cross(n,dir), sign=Math.sign(outer.z)
    const seat=center.map((c,k)=>c+n[k]*inner.z+hub*dir[k])
    // Prefer a taut lead directly to the rim. Retain the sampled cap
    // intersection as a bend if a finger blocks that chord.
    const via=outer.guide&&sign*dot(sub(outer.guide,center),n)>=cap ? outer.guide : outer.p
    function route(guide,angle){
      const at=(r,z)=>center.map((c,k)=>c+n[k]*z*sign+
        r*(dir[k]*Math.cos(angle)+lateral[k]*Math.sin(angle)))
      const p=at(rim,cap),q=at(rim,mouth),s=at(start,slot)
      if(clearEdge(guide,p)&&clearEdge(p,q)&&clearEdge(q,s)&&clearEdge(s,seat))
        return [guide,p,q,s,seat]
    }
    for(const guide of via===outer.p?[via]:[via,outer.p]){
      for(let i=0;i<=40;i++){
        const step=i%2?-.05:.05, angle=step*Math.ceil(i/2)
        if(Math.cos(angle)<hub/start)break
        let lead=route(guide,angle)
        if(!lead)continue
        // Resolve the edge of a contact smoothly between angle samples.
        let hi=angle,lo=angle-step
        for(let h=0;i&&h<6;h++){
          const mid=(hi+lo)/2,candidate=route(guide,mid)
          if(candidate){hi=mid;lead=candidate}
          else lo=mid
        }
        return lead
      }
    }
  }
  const out=[]
  // A free span cutting across both caps must pass over the rim. Testing
  // each shell separately can produce a spurious dive to the bearing in
  // the narrow gap between them. Stop at any real axle visit or exposed
  // guide so this shortcut never erases a mount or an external support.
  function acrossCaps(a,i){
    const sign=Math.sign(a.z),z=sign*cap
    const first=polar(path[i])
    if(first.z*sign>=cap)return
    let previous=a,b=first
    while(!b.clear){
      if((b.r<1e-8 && (!freeEnd || turn!=null)) || i+1===path.length)return
      previous=b
      b=polar(path[++i])
    }
    if(b.z*sign>-cap)return
    const entry=polar(mix(a.p,first.p,(z-a.z)/(first.z-a.z)))
    const exit=polar(mix(previous.p,b.p,(-z-previous.z)/(b.z-previous.z)))
    if(Math.max(entry.r,exit.r)>=rim)return
    const dir=polar(mix(entry.p,exit.p,.5)).dir||entry.dir||perpendicular()
    const p=center.map((c,k)=>c+dir[k]*rim+n[k]*z)
    const q=center.map((c,k)=>c+dir[k]*rim-n[k]*z)
    if(!clearEdge(a.p,p)||!clearEdge(p,q)||!clearEdge(q,b.p))return
    out.push(p,q,b.p)
    return {i,b}
  }
  function wrap(a,b,reference=null) {
    if(!b.p&&b.r===hub&&Math.abs(a.z)>=cap){
      const lead=capLead(a,b)
      if(lead){
        if(lead[0]!==a.p)out.pop()
        out.push(...lead.slice(1))
        return
      }
    }
    if(!a.p&&a.r===hub&&Math.abs(b.z)>=cap){
      const lead=capLead(b,a)
      if(lead){
        out.push(...lead.slice(0,-1).reverse())
        return
      }
    }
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
  const lane=slot-.00004
  let tailSeat=tailZ,coil=0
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
    coil=lift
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
    if(!inside&&distance<bound&&Math.abs(last.z)>=cap){
      const crossing=acrossCaps(last,i)
      if(crossing){
        i=crossing.i
        last=crossing.b
        continue
      }
    }
    // Only subdivide the portion in the bounding sphere. Clear straight
    // runs retain their original endpoints and draw as a single cylinder.
    const span=Math.sqrt(Math.max(0,bound*bound-distance*distance))/Math.max(length,1e-12)
    const lo=Math.max(0,t-span),hi=Math.min(1,t+span)
    const steps=Math.ceil((hi-lo)*length/.0002)
    for(let j=0;j<=steps;j++){
      const point=polar(j===steps ? b : mix(a,b,lo+(hi-lo)*j/steps))
      if(!point.clear){
        if(point.r<1e-8 && Math.abs(point.z)<=slot && (!freeEnd || turn!=null))atAxle=true
        if(!inside && out.at(-1)!==last.p){
          last.guide=out.at(-1)
          out.push(last.p)
        }
        inside=true
      }else{
        if(inside){
          if(!last.clear)out.push(point.p)
          else if(atAxle){
            point.guide=b
            mount(last,point)
            if(out.at(-1)===b){
              last=polar(b)
              inside=atAxle=false
              break
            }
          }else wrap(last,point)
          atAxle=false
        }else if(j===steps)out.push(point.p)
        inside=false
        last=point
      }
    }
  }
  // An overlapping pair of balls cannot be cleared by stealing the
  // terminal point from its owner. Preserve it for the next pass.
  if(!source&&inside)return path
  if(tied && inside && last.clear){
    const dir=last.dir||perpendicular()
    wrap(last,{r:hub,z:tailSeat,dir})
    // The terminal segment ends tangent to the bearing. Its centreline
    // stops one cord radius from the metal rather than at the axle centre.
    const touch=axleRadius+cordRadius
    const angle=Math.acos(touch/hub), lateral=cross(n,dir)
    out.push(center.map((c,k)=>c+n[k]*tailSeat+touch*(dir[k]*Math.cos(angle)+lateral[k]*Math.sin(angle))))
  }
  // At a shared bearing, keep both incoming leads in their own half
  // of the throat. Taper the displacement to zero at the rim. If the
  // cord winds more than once, take up the lost pitch radially.
  const inset=cordRadius+.00008
  if(share && slot>=inset)for(let i=1;i<out.length;i++){
    const {r,z,dir}=polar(out[i])
    if(!dir || r>=rim || Math.abs(z)>=cap || pose?.foldKeys?.has(out[i].join(',')))continue
    const weight=Math.abs(share)*Math.min(1,(rim-r)/(rim-start))
    const ratio=(slot-inset)/(2*slot)
    const target=Math.sign(share)*(slot+inset)/2+ratio*Math.max(-slot,Math.min(slot,z))
    const dz=weight*(target-z)
    const spread=Math.max(0,Math.min(1,(start-r)/(start-hub)))
    const dr=weight*spread*coil*Math.max(0,lane+(source ? -z : z))
    out[i]=out[i].map((v,k)=>v+dz*n[k]+dr*dir[k])
  }
  return source ? fitSurfaceLength(out,source,pose,center,n,cap,bound) : out
}
