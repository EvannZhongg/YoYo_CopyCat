// Metres. Match dynamics.FINGER_CLEARANCE, including the cord radius.
import manifest from '../models/manifest.json' with {type:'json'}
const radius=manifest.geometry.fingerGuardMm/1000+manifest.cordDiameterMm/2000
const headGuard=manifest.rig.headRadius+manifest.cordDiameterMm/2000+.001
const headCenter=body=>lerp(body[3],body[4],.5)
const lerp=(a,b,t)=>a.map((v,i)=>v+t*(b[i]-v))
const clamp=x=>Math.max(0,Math.min(1,x))
const distance=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1],a[2]-b[2])

// Closest points on two finite segments, including nearly parallel edges.
// u lies on the bone, t on the string. AABB reject before the narrow phase.
function approach(a,b,c,d,pad){
  for(let k=0;k<3;k++){
    if(Math.min(a[k],b[k])-Math.max(c[k],d[k])>pad ||
       Math.min(c[k],d[k])-Math.max(a[k],b[k])>pad)return
  }
  const x=b[0]-a[0],y=b[1]-a[1],z=b[2]-a[2]
  const i=d[0]-c[0],j=d[1]-c[1],k=d[2]-c[2]
  const m=a[0]-c[0],n=a[1]-c[1],o=a[2]-c[2]
  const aa=x*x+y*y+z*z,bb=x*i+y*j+z*k,cc=i*i+j*j+k*k
  const dd=x*m+y*n+z*o,ee=i*m+j*n+k*o,det=aa*cc-bb*bb
  const s=det>1e-16?clamp((bb*ee-cc*dd)/det):0
  const t=clamp((bb*s+ee)/Math.max(cc,1e-15))
  const u=clamp((bb*t-dd)/Math.max(aa,1e-15))
  const normal=[t*i-u*x-m,t*j-u*y-n,t*k-u*z-o]
  const gap=Math.hypot(...normal)
  if(gap>=pad)return
  if(gap<1e-10){
    const perpendicular=[y*k-z*j,z*i-x*k,x*j-y*i]
    const size=Math.hypot(...perpendicular)
    return {t,u,gap,normal:size>1e-10?perpendicular.map(v=>v/size):[0,0,1]}
  }
  return {t,u,gap,normal:normal.map(v=>v/gap)}
}

function bones(from,to,index,x){
  const attached=new Set()
  for(const f of [from,to])for(const key of f.strings[index]){
    if(typeof key==='string' && /^[LR]\d+$/.test(key)){
      attached.add(key[0]+Math.floor((Number(key.slice(1))-1)/4))
    }
  }
  const result=[]
  for(const side of ['L','R']){
    if(from[side]?.length!==21||to[side]?.length!==21)continue
    for(let j=1;j<21;j+=4){
      if(attached.has(side+((j-1)/4)))continue
      let a=lerp(from[side][j],to[side][j],x)
      for(let i=j+1;i<j+4;i++){
        const b=lerp(from[side][i],to[side][i],x)
        result.push([a,b])
        a=b
      }
    }
  }
  return result
}

function contacts(path,digits){
  const hits=[]
  for(let j=0;j+1<path.length;j++)for(const [a,b] of digits){
    const hit=approach(a,b,path[j],path[j+1],radius+.00045)
    if(hit)hits.push({...hit,j})
  }
  return hits.sort((a,b)=>a.gap-b.gap)
}

// Reserve the ball's entry guides and the existing gap outside the tapered
// arm capsules. Each endpoint may move by at most the whole edge's margin.
function limits(path,pins,from,to,x,walls){
  const cap=.012*clamp(Math.min(x,1-x)*10)
  const balls=from.balls.map((p,i)=>lerp(p,to.balls[i],x))
  const free=path.map(p=>Math.max(0,Math.min(cap,...balls.map(b=>distance(p,b)-.043))))
  for(const i of pins)free[i]=0
  if(from.body&&to.body){
    const head=lerp(headCenter(from.body),headCenter(to.body),x)
    for(let i=1;i<path.length;i++){
      const h=approach(head,head,path[i-1],path[i],headGuard+cap)
      if(!h)continue
      const margin=Math.max(0,h.gap-headGuard)
      free[i-1]=Math.min(free[i-1],margin)
      free[i]=Math.min(free[i],margin)
    }
  }
  if(from.body&&to.body)for(const j of [5,6,7,8]){
    const a=lerp(from.body[j],to.body[j],x),b=lerp(from.body[j+2],to.body[j+2],x)
    const r=j<=6?.066:.059,s=j<=6?.050:.035
    for(let i=0;i+1<path.length;i++){
      const hit=approach(a,b,path[i],path[i+1],r+cap+.002)
      if(!hit)continue
      // A separating plane for the convex hull of the two end spheres
      // permits tangential sliding even along a tightly wrapped forearm.
      const size=distance(a,b),slope=(r-s)/size
      if(slope<1){
        const normal=hit.u>0&&hit.u<1
          ? hit.normal.map((v,k)=>v*Math.sqrt(1-slope*slope)+slope*(b[k]-a[k])/size)
          : hit.normal
        const dot=p=>p[0]*normal[0]+p[1]*normal[1]+p[2]*normal[2]
        const support=Math.max(dot(a)+r,dot(b)+s)+.0018
        const left=dot(path[i])-support,right=dot(path[i+1])-support
        if(left>=0&&right>=0){
          walls[i].push([normal,left])
          walls[i+1].push([normal,right])
          continue
        }
      }
      const margin=Math.max(0,hit.gap-r-(s-r)*hit.u-.002)
      free[i]=Math.min(free[i],margin)
      free[i+1]=Math.min(free[i+1],margin)
    }
  }
  return free
}

const length=path=>path.reduce((l,p,i)=>i?l+distance(p,path[i-1]):l,0)

function matchLength(from,to,target,growing) {
  let lo=0,hi=1,step
  for(let i=0;i<20;i++){
    const t=(lo+hi)/2
    step=from.map((p,j)=>p===to[j]?p:lerp(p,to[j],t))
    const diff=length(step)-target
    if(Math.abs(diff)<1e-7)break
    if((diff>0)===growing)hi=t
    else lo=t
  }
  return step
}

// The bearing replaces an axle-centre visit with an arc. Pay for that
// difference from existing slack, leaving the hub, contacts and crossings
// intact. Limit each endpoint by the clearance of BOTH incident edges.
export function fitSurfaceLength(curve,source,pose,center) {
  if(!pose?.body||!pose.L||!pose.R||curve.length<3)return curve
  const target=length(source),error=length(curve)-target
  if(Math.abs(error)<1e-6)return curve
  const limit=error>0?.022:.006
  const free=curve.map(()=>limit)
  const anchors=new Set([0,curve.length-1])
  const head=headCenter(pose.body)
  const obstacles=[[head,head,headGuard]]
  for(const hand of [pose.L,pose.R]){
    for(let j=1;j<21;j+=4){
      const radius=j===1?.011:j===17?.008:.0095
      for(let k=j;k<j+3;k++)obstacles.push([hand[k],hand[k+1],radius+.001])
    }
  }
  for(let j=5;j<9;j++)obstacles.push([pose.body[j],pose.body[j+2],j<=6?.068:.061])
  const seen=new Map()
  for(let i=0;i<curve.length;i++){
    const key=curve[i].join(',')
    if(seen.has(key)){
      anchors.add(i)
      anchors.add(seen.get(key))
    }
    else seen.set(key,i)
    if(distance(curve[i],center)<.0051 ||
       pose.L.some(p=>distance(curve[i],p)<1e-7) ||
       pose.R.some(p=>distance(curve[i],p)<1e-7))anchors.add(i)
    if(!i)continue
    let margin=limit
    const bound=(a,b,r)=>{
      const h=approach(a,b,curve[i-1],curve[i],r+margin)
      if(h)margin=Math.max(0,h.gap-r)
    }
    bound(center,center,.04)
    for(const [a,b,r] of obstacles){
      if(!margin)break
      bound(a,b,r)
    }
    free[i-1]=Math.min(free[i-1],margin)
    free[i]=Math.min(free[i],margin)
  }
  for(const i of anchors)free[i]=0
  if(error>0){
    // Pull each movable point toward the chord between its neighbours.
    // Every accepted step shortens the curve. Alternating sweep order
    // keeps material from drifting along one direction of the string.
    const relaxed=curve.slice()
    for(let iteration=0;iteration<20;iteration++){
      const prior=relaxed.slice()
      const before=length(relaxed)
      for(let k=1;k<curve.length-1;k++){
        const i=iteration%2?k:curve.length-1-k
        if(!free[i])continue
        const a=relaxed[i-1],p=relaxed[i],b=relaxed[i+1]
        const left=distance(a,p),right=distance(p,b)
        const u=left/Math.max(1e-10,left+right)
        const chord=lerp(a,b,u)
        let q=lerp(p,chord,.8)
        const shift=distance(q,curve[i])
        if(shift>free[i])q=lerp(curve[i],q,free[i]/shift)
        if(distance(a,q)+distance(q,b)<left+right)relaxed[i]=q
      }
      const after=length(relaxed)
      if(after<=target)return matchLength(prior,relaxed,target,false)
      if(before-after<1e-6)break
    }
    return relaxed
  }
  // For an arc shorter than the hub-centre path, deepen the existing
  // bends only. A taut span with no observable bend stays straight.
  const s=[0]
  for(let i=1;i<curve.length;i++)s.push(s[i-1]+distance(curve[i-1],curve[i]))
  const deeper=curve.slice()
  for(let a=0,b=1;b<curve.length;b++){
    if(!anchors.has(b))continue
    for(let i=a+1;i<b;i++){
      if(!free[i])continue
      const chord=lerp(curve[a],curve[b],(s[i]-s[a])/Math.max(1e-10,s[b]-s[a]))
      const gain=Math.min(1,free[i]/Math.max(1e-10,distance(chord,curve[i])))
      deeper[i]=lerp(curve[i],chord,-gain)
    }
    a=b
  }
  const total=length(deeper)
  if(total<target)return total>target+error?deeper:curve
  return matchLength(curve,deeper,target,true)
}

// Resolve a unilateral contact without changing a source frame. All
// constraints are reconstructed for this time, independent of play order.
export function avoidDigits(path,pins,from,to,index,x,before,after,limit=null){
  const digits=bones(from,to,index,x)
  let hits=contacts(path,digits)
  if(!hits.length)return path
  // A straight adaptive span can consist of its two anchors alone.
  // Give a sweeping finger one movable point at the closest approach.
  if(limit!=null && limit>length(path)+1e-8){
    const insert=new Map()
    for(const {j,t} of hits){
      if(!insert.has(j) && pins.includes(j) && pins.includes(j+1) && t>0 && t<1){
        insert.set(j,lerp(path[j],path[j+1],t))
      }
    }
    if(insert.size){
      path=path.slice()
      for(const [j,p] of [...insert].sort(([a],[b])=>b-a)){
        path.splice(j+1,0,p)
        pins=pins.map(i=>i>j?i+1:i)
      }
      hits=contacts(path,digits)
    }
  }
  // The first segment pivots at the tie. For a close pass near this
  // fulcrum add one local degree of freedom instead of levering the
  // distant end through the hand.
  if(hits.some(h=>h.j===0)&&distance(path[0],path[1])>.03&&!pins.includes(1)){
    path=[path[0],lerp(path[0],path[1],.5),...path.slice(1)]
    pins=pins.map(i=>i?i+1:0)
    hits=contacts(path,digits)
  }
  const walls=path.map(()=>[])
  const free=limits(path,pins,from,to,x,walls)
  const depth=[...before,...after].map(p=>p[2])
  const low=Math.min(...depth),high=Math.max(...depth)
  const target=limit??length(path)
  const p=path.map(v=>v.slice())
  function move(i,d,amount){
    if(!free[i])return
    const q=p[i],a=path[i]
    for(let k=0;k<3;k++)q[k]+=amount*d[k]
    q[2]=Math.max(low,Math.min(high,q[2]))
    for(const [normal,margin] of walls[i]){
      const h=normal.reduce((s,v,k)=>s+v*(a[k]-q[k]),0)-margin
      if(h>0)for(let k=0;k<3;k++)q[k]+=h*normal[k]
    }
    q[2]=Math.max(low,Math.min(high,q[2]))
    const gap=distance(q,a)
    if(gap>free[i])for(let k=0;k<3;k++)q[k]=a[k]+(q[k]-a[k])*free[i]/gap
  }
  // Newton projection onto total arc length. Only movable guides can
  // relieve tension, not a hand, repeated junction or protected rim.
  function restore(){
    for(let it=0;it<24;it++){
      const residual=target-length(p)
      if(Math.abs(residual)<1e-8 || (limit!=null && residual>0))return true
      const dir=p.slice(1).map((v,i)=>{
        const d=Math.max(1e-10,distance(v,p[i]))
        return v.map((a,k)=>(a-p[i][k])/d)
      })
      const grad=dir.slice(1).map((v,i)=>{
        const h=i+1,limited=distance(p[h],path[h])>=free[h]-1e-9
        return v.map((a,k)=>{
          const delta=dir[i][k]-a
          if(k===2&&((p[h][2]<=low&&delta*residual<0)||
                     (p[h][2]>=high&&delta*residual>0)))return 0
          if(limited&&delta*residual*(p[h][k]-path[h][k])>0)return 0
          return delta
        })
      })
      let w=0
      for(let i=0;i<grad.length;i++)if(free[i+1])w+=Math.hypot(...grad[i])**2
      if(w<1e-10)return false
      for(let i=0;i<grad.length;i++)move(i+1,grad[i],residual/w)
    }
    return false
  }
  const score=rows=>rows.reduce((s,h)=>s+(radius+.00045-h.gap)**2,0)
  let active=hits,best=path,cost=score(active)
  for(let it=0;it<24&&active.length;it++){
    const {j,t,normal,gap}=active[0]
    const left=free[j]?1-t:0,right=free[j+1]?t:0
    const w=left*left+right*right
    if(w<1e-6)break
    const push=(radius+.00055-gap)/w
    move(j,normal,push*left)
    move(j+1,normal,push*right)
    if(left)move(j-1,normal,push*left*.4)
    if(right)move(j+2,normal,push*right*.4)
    if(!restore())break
    active=contacts(p,digits)
    const error=score(active)
    if(error<cost){
      best=p.map(v=>v.slice())
      cost=error
    }
  }
  return best
}
