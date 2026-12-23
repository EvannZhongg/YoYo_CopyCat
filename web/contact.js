// Metres. Inflate the displayed phalanges by the cord radius.
import manifest from '../models/manifest.json' with {type:'json'}
const radii=manifest.geometry.fingerRadiiMm.map(mm=>(mm+manifest.cordDiameterMm/2)/1000)
const cordRadius=manifest.cordDiameterMm/2000
const guardPad=cordRadius+.0015
const headCenter=body=>lerp(body[3],body[4],.5)
const shoulderCenter=body=>lerp(body[5],body[6],.5)
function headAndNeck(body){
  const head=headCenter(body),base=shoulderCenter(body)
  return [[head,head,manifest.rig.headRadius+guardPad],[base,head,manifest.rig.neckRadius+guardPad]]
}
function chestAxes(body){
  const axis=sub(shoulderCenter(body),lerp(body[11],body[12],.5))
  const facing=cross(sub(body[5],body[6]),axis)
  if(Math.hypot(...facing)<1e-8)return
  const up=unit(axis),front=unit(facing)
  return [cross(up,front),up,front]
}

function ovalGuard(p,axes,radii,pad){
  const extent=Math.max(...radii)
  const scaled=axes.map((axis,i)=>axis.map(v=>v/radii[i]))
  return {a:p,b:p,radius:extent+pad,centers:[],wide:true,
    extent,scaled,short:radii.indexOf(Math.min(...radii))}
}

// Match the piecewise leg profile and local ellipsoid frames used by
// physics/armcord.py. The pelvis can turn independently of the chest.
function lowerObstacles(body){
  const pad=guardPad
  const guards=[]
  for(let j=11;j<=14;j++){
    const a=body[j],b=body[j+2]
    if(!a||!b||distance(a,b)<1e-8)continue
    const [r,s]=j<13?rig.thighRadii:rig.shinRadii
    const bend=lerp(a,b,rig.legTaperStart)
    guards.push({a,b:bend,radius:r+pad,centers:[],wide:true},
      {a:bend,b,radius:r+pad,taper:r-s,centers:[],wide:true})
  }
  if(!body[11]||!body[12])return guards
  function oval(p,axes,radii){
    guards.push(ovalGuard(p,axes,radii,pad))
  }
  if(distance(body[11],body[12])>1e-8){
    const [x,y,z]=unit(sub(body[11],body[12]))
    const k=1+x<1e-14?0:1/(1+x)
    const pelvis=k ? [[x,y,z],[-y,1-y*y*k,-y*z*k],[-z,-y*z*k,1-z*z*k]] : [[-1,0,0],[0,1,0],[0,0,-1]]
    oval(lerp(body[11],body[12],.5),pelvis,rig.pelvisRadii)
    // The renderer yaws each shoe about the pelvis's local Y axis, then
    // offsets the centre of its ellipsoid forward from the ankle.
    for(let i=0;i<2;i++){
      const ankle=body[15+i],knee=body[13+i]
      if(!ankle||!knee||distance(knee,ankle)<1e-8)continue
      const c=Math.cos(rig.shoeYaw),s=(i?-1:1)*Math.sin(rig.shoeYaw)
      const right=pelvis[0].map((v,j)=>c*v-s*pelvis[2][j])
      const front=pelvis[2].map((v,j)=>c*v+s*pelvis[0][j])
      oval(ankle.map((v,j)=>v+rig.shoeOffsetZ*front[j]),[right,pelvis[1],front],rig.shoeRadii)
    }
  }
  const axes=chestAxes(body)
  if(axes)oval(shoulderCenter(body).map((v,i)=>v+rig.waistOffsetY*axes[1][i]),axes,rig.waistRadii)
  return guards
}
const lerp=(a,b,t)=>a.map((v,i)=>v+t*(b[i]-v))
const clamp=x=>Math.max(0,Math.min(1,x))
const distance=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1],a[2]-b[2])
const sub=(a,b)=>a.map((v,i)=>v-b[i])
const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]]
// Uniformly sample candidate detour directions on a Fibonacci sphere.
const directions=Array.from({length:64},(_,i)=>{
  const z=1-(2*i+1)/64,r=Math.sqrt(1-z*z),angle=i*Math.PI*(3-Math.sqrt(5))
  return [r*Math.cos(angle),r*Math.sin(angle),z]
})
// Face normals and corners of a cube, used only if the local solve stalls.
const exits=[[0,0,1],[0,0,-1],[0,1,0],[0,-1,0],[1,0,0],[-1,0,0]]
for(const x of [1,-1])for(const y of [1,-1])for(const z of [1,-1]){
  exits.push([x,y,z].map(v=>v/Math.sqrt(3)))
}

// Closest points on two finite segments, including nearly parallel edges.
// u lies on the bone, t on the string. AABB reject before the narrow phase.
// With a taper, gap includes the radius lost along the bone. Subtract
// the proximal radius to obtain clearance, as for a uniform capsule.
export function approach(a,b,c,d,pad,taper=0){
  for(let k=0;k<3;k++){
    if(Math.min(a[k],b[k])-Math.max(c[k],d[k])>pad ||
       Math.min(c[k],d[k])-Math.max(a[k],b[k])>pad)return
  }
  const x=b[0]-a[0],y=b[1]-a[1],z=b[2]-a[2]
  const i=d[0]-c[0],j=d[1]-c[1],k=d[2]-c[2]
  const m=a[0]-c[0],n=a[1]-c[1],o=a[2]-c[2]
  const aa=x*x+y*y+z*z,bb=x*i+y*j+z*k,cc=i*i+j*j+k*k
  const dd=x*m+y*n+z*o,ee=i*m+j*n+k*o,det=aa*cc-bb*bb
  let t,u
  if(taper){
    // Minimize distance + taper*u against the infinite strand first.
    // If its projection lies beyond an end, solve against that end.
    const minimum=(speed2,along,offset2)=>{
      if(speed2<=taper*taper)return 0
      const h2=Math.max(0,offset2-along*along/speed2)
      return clamp(-along/speed2-taper*Math.sqrt(h2/(speed2*(speed2-taper*taper))))
    }
    const offset=m*m+n*n+o*o,inv=cc>1e-15?1/cc:0
    u=minimum(aa-bb*bb*inv,dd-bb*ee*inv,offset-ee*ee*inv)
    const projection=(bb*u+ee)*inv
    t=clamp(projection)
    if(t!==projection)u=minimum(aa,dd-bb*t,offset+t*(cc-2*ee))
  }else{
    const s=det>1e-14*aa*cc?clamp((bb*ee-cc*dd)/det):0
    t=clamp((bb*s+ee)/Math.max(cc,1e-15))
    u=clamp((bb*t-dd)/Math.max(aa,1e-15))
  }
  const normal=[t*i-u*x-m,t*j-u*y-n,t*k-u*z-o]
  const size=Math.hypot(...normal),gap=size+taper*u
  if(gap>=pad)return
  if(size<1e-10){
    const perpendicular=[y*k-z*j,z*i-x*k,x*j-y*i]
    const size=Math.hypot(...perpendicular)
    return {t,u,gap,normal:size>1e-10?perpendicular.map(v=>v/size):[0,0,1]}
  }
  return {t,u,gap,normal:normal.map(v=>v/size)}
}

// One stack per annotated station, in radial order regardless of traversal.
// Multiple ordinary visits at a station can have independent normals.
export function supportStacks(path){
  const groups=new Map()
  for(const node of path){
    if(!node.joint)continue
    if(!Number.isInteger(node.layer)||node.layer<0)throw Error('支点 layer 必须为非负整数')
    const key=[node.joint,node.along,node.side].join(':')
    if(!groups.has(key))groups.set(key,[])
    groups.get(key).push(node)
  }
  const stacks=[]
  for(const group of groups.values()){
    if(!group.some(node=>node.layer>0))continue
    group.sort((a,b)=>a.layer-b.layer)
    if(group.some((node,i)=>node.layer!==i))throw Error('叠层 layer 须从 0 连续且不重复')
    stacks.push(group)
  }
  return stacks
}

// Rotate the normal of the innermost strand once for the whole stack.
// Sliding to clear a neighbouring digit must carry every retained layer.
function supportPoints(from,to,a,b,x,digits,count){
  const side=a.joint[0],j=Number(a.joint.slice(1)),k=Number(b.joint.slice(1))
  const start=1+4*Math.floor((j-1)/4)
  const at=(hand,i,u)=>u ? lerp(hand[i],hand[i+1],u) : hand[i]
  const pos=j+a.along+x*(k+b.along-j-a.along)
  const hand=[]
  for(let i=start;i<start+4;i++)hand[i]=lerp(from[side][i],to[side][i],x)
  const center=at(hand,Math.floor(pos),pos%1)
  const u=sub(a.point,at(from[side],j,a.along)),v=sub(b.point,at(to[side],k,b.along))
  const left=Math.hypot(...u),right=Math.hypot(...v)
  const radius=(1-x)*left+x*right
  const axis=sub(hand[Math.min(start+3,Math.floor(pos)+1)],hand[Math.max(start,Math.ceil(pos)-1)])
  const angle=Math.atan2(Math.hypot(...cross(u,v)),u.reduce((s,w,i)=>s+w*v[i],0))
  const turn=(n,m,t)=>n.map((w,i)=>Math.cos(t)*w+Math.sin(t)*m[i])
  const unit=p=>{
    const norm=Math.max(Math.hypot(...p),1e-12)
    return p.map(v=>v/norm)
  }
  const tangent=n=>{
    const t=cross(axis,n)
    return unit(Math.hypot(...t)>1e-10 ? t : cross(n,Math.abs(n[1])<.9?[0,1,0]:[1,0,0]))
  }
  let normal=unit(u)
  if(angle>1e-7){
    // Resolve exact half rolls in a deterministic order when scrubbing.
    const d=Math.PI-angle<1e-7 ? tangent(unit(from.t<=to.t?u:v)) : unit(cross(cross(u,v),u))
    normal=turn(normal,d,x*angle)
  }
  const place=n=>Array.from({length:count},(_,layer)=>
    center.map((c,i)=>c+(radius+2*cordRadius*layer)*n[i]))
  const clear=points=>points.every(p=>!digits.some(d=>approach(d.a,d.b,p,p,d.radius-1e-7)))
  const points=place(normal)
  if(clear(points))return points
  // A flexed joint or a neighbouring digit can occlude part of the ring.
  // Prefer a slide around the ring before moving toward a rounded end.
  const across=tangent(normal),along=cross(across,normal)
  for(let i=1;i<=36;i++){
    for(const roll of [0,4,1,3,5,7,2,6]){
      const candidate=place(turn(normal,turn(across,along,roll*Math.PI/4),i*Math.PI/36))
      if(clear(candidate))return candidate
    }
  }
  return points
}

export function supportPins(from,to,pairs,left,right,x,digits){
  const pins=new Map()
  for(const stack of left){
    const base=stack[0],next=right.find(s=>s[0]===pairs.get(base))
    if(!next)continue
    let count=1
    while(count<stack.length && count<next.length && pairs.get(stack[count])===next[count])count++
    const points=supportPoints(from,to,base,next[0],x,digits,count)
    points.forEach((p,i)=>pins.set(stack[i],p))
  }
  for(const [a,b] of pairs){
    if(!pins.has(a))pins.set(a,supportPoints(from,to,a,b,x,digits,1)[0])
  }
  return pins
}

export function bones(from,to,index,x){
  const root=from.strings[index][0]
  // The preliminary hand-pose fitter samples the path before the surface
  // solve. Only its internal, unresolved pins can still be joint strings.
  const pending=from.strings[index].slice(1).filter(k=>typeof k==='string'
    && /^[LR]\d+$/.test(k) && to.strings[index].includes(k,1))
  const result=[]
  for(const side of ['L','R']){
    if(from[side]?.length!==21||to[side]?.length!==21)continue
    for(let j=1;j<21;j+=4){
      const radius=radii[(j-1)/4],tie=j===9 && root===side+'10'
      const centers=[]
      for(const key of pending){
        const h=Number(key.slice(1))
        if(key[0]===side&&h>=j&&h<j+4)centers.push(lerp(from[side][h],to[side][h],x))
      }
      let a=lerp(from[side][j],to[side][j],x)
      for(let i=j+1;i<j+4;i++){
        const b=lerp(from[side][i],to[side][i],x)
        result.push({a,b,radius,tie,centers})
        a=b
      }
    }
  }
  return result
}

const shell=manifest.rig.handShell
const palmRadius=Math.max(...shell.palmProfile.map(([r])=>r))
const palmLines=shell.palmProfile.slice(1).map(([r,y],i)=>{
  const [r0,y0]=shell.palmProfile[i],size=Math.hypot(y-y0,r-r0)
  const a=(y-y0)/size,b=(r0-r)/size
  return [a,b,a*r0+b*y0]
})
const identity=[[1,0,0],[0,1,0],[0,0,1]]

// The wrist and thumb saddle are ellipsoids. The palm is an elliptical
// lathe in the same moving basis as scene.js and armcord.hand_shell_gaps.
function handGuards(hand,tied){
  const wrist=hand[0],spread=sub(hand[5],hand[17])
  const forward=sub(lerp(hand[9],hand[13],.5),wrist),normal=cross(spread,forward)
  const valid=Math.hypot(...normal)>1e-12
  const up=valid?unit(forward):identity[1],front=valid?unit(normal):identity[2]
  const width=Math.min(shell.widthScale[1],Math.max(shell.widthScale[0],Math.hypot(...spread)/shell.palmSpread))
  const palm=[cross(up,front).map(v=>v/width),up,front.map(v=>v/shell.depthScale)]
  const ring=([,h])=>wrist.map((v,i)=>v+h*up[i])
  const extent=palmRadius*Math.max(width,shell.depthScale)
  const pad=cordRadius+.00025
  const guards=[ovalGuard(wrist,identity,shell.wristRadii,pad),
    {a:ring(shell.palmProfile[0]),b:ring(shell.palmProfile.at(-1)),radius:extent+pad,
      extent,palm,wrist,wide:true,centers:[]}]
  const thumb=lerp(hand[1],hand[2],shell.thumbAlong),length=distance(wrist,thumb)
  if(length>1e-10){
    const axis=unit(sub(thumb,wrist))
    const transverse=unit(cross(axis,Math.abs(axis[0])<.9?identity[0]:identity[1]))
    guards.push(ovalGuard(lerp(wrist,thumb,.5),[axis,transverse,cross(axis,transverse)],
      [length*shell.thumbScale,shell.thumbRadius,shell.thumbRadius],pad))
  }
  if(tied)for(const g of guards)g.departure=true
  return guards
}

// Enter only after the enclosing capsule has hit. Minimize the convex
// meridian margin on the whole edge, including a crossing between clear ends.
function palmHit({palm,wrist,extent,radius},p,q,pad){
  const start=sub(p,wrist),edge=sub(q,p)
  const x=dot(start,palm[0]),y=dot(start,palm[1]),z=dot(start,palm[2])
  const dx=dot(edge,palm[0]),dy=dot(edge,palm[1]),dz=dot(edge,palm[2])
  let nx,ny,nz,margin
  function slope(t){
    const a=x+t*dx,b=y+t*dy,c=z+t*dz,r=Math.hypot(a,c)
    margin=-Infinity
    let radial
    for(let i=0;i<palmLines.length;i++){
      const line=palmLines[i],gap=line[0]*r+line[1]*b-line[2]
      if(gap>margin){margin=gap;radial=line[0];ny=line[1]}
    }
    nx=r<1e-12?0:radial*a/r
    nz=r<1e-12?radial:radial*c/r
    return dx*nx+dy*ny+dz*nz
  }
  let t=0
  if(slope(0)<0){
    t=1
    if(slope(1)>0){
      let lo=0,hi=1
      for(let i=0;i<24;i++){
        t=(lo+hi)/2
        if(slope(t)<0)lo=t
        else hi=t
      }
      t=(lo+hi)/2
      slope(t)
    }
  }
  const n=palm[0].map((v,k)=>nx*v+ny*palm[1][k]+nz*palm[2][k])
  const scale=Math.hypot(...n),gap=extent+margin/scale
  if(gap<radius+pad)return {t,gap,normal:n.map(v=>v/scale)}
}

function guardHit(guard,p,q,pad){
  const {a,b,radius,taper,scaled}=guard
  const hit=approach(a,b,p,q,radius+pad,taper)
  if(hit&&guard.palm)return palmHit(guard,p,q,pad)
  if(!hit||!scaled)return hit
  // An enclosing sphere is only a broad-phase test. Evaluate the actual
  // tangent-plane clearance at the closest point in unit-sphere space.
  const origin=sub(p,a),edge=sub(q,p)
  const v=scaled.map(n=>dot(n,origin)),w=scaled.map(n=>dot(n,edge))
  const t=clamp(-dot(v,w)/Math.max(1e-16,dot(w,w)))
  const closest=v.map((x,i)=>x+t*w[i]),size=Math.hypot(...closest)
  const gradient=size<1e-12 ? scaled[guard.short] : closest.map((_,i)=>
    (closest[0]*scaled[0][i]+closest[1]*scaled[1][i]+closest[2]*scaled[2][i])/size)
  const scale=Math.hypot(...gradient),gap=guard.extent+(size-1)/scale
  if(gap<radius+pad)return {t,gap,normal:gradient.map(v=>v/scale)}
}

function contacts(path,digits,pad=0){
  const hits=[]
  // Only the short, contiguous departure from the tied knuckle is inside
  // a digit. Every later return and every supported span must stay outside.
  let departure=0
  while(departure<path.length-1&&distance(path[0],path[departure])<radii[2])departure++
  let cut,exit
  for(let j=0;j+1<path.length;j++)for(const guard of digits){
    const {radius,tie,centers}=guard
    if(tie && j<departure)continue
    // Exempt only the part inside the tied middle knuckle. A long first
    // edge can still enter the same palm after leaving that sphere.
    const trim=guard.departure&&j<departure
    if(trim){
      if(j+1<departure||distance(path[0],path[j+1])<radii[2])continue
      if(!exit){
        const v=sub(path[j],path[0]),d=sub(path[j+1],path[j]),h=dot(v,d)
        cut=(Math.sqrt(h*h+dot(d,d)*Math.max(0,radii[2]**2-dot(v,v)))-h)/dot(d,d)
        exit=lerp(path[j],path[j+1],cut)
      }
    }
    const hit=guardHit(guard,trim?exit:path[j],path[j+1],pad-1e-7)
    if(!hit || centers.some(c=>distance(c,path[j])<radius||distance(c,path[j+1])<radius))continue
    if(trim)hit.t=cut+(1-cut)*hit.t
    hits.push({...hit,j,depth:radius-hit.gap,wide:guard.wide})
  }
  return hits.sort((a,b)=>b.depth-a.depth)
}

// Reserve the ball's entry guides and the existing gap outside the tapered
// arm capsules. Each endpoint may move by at most the whole edge's margin.
function limits(path,pins,from,to,x,walls,reach,throat,wrapped){
  const cap=reach*clamp(Math.min(x,1-x)*16)
  const balls=(from.balls??[]).map((p,i)=>lerp(p,to.balls[i],x))
  // Keep the bearing and throat fixed. Outside the throat the subsequent
  // cup projection still has to accommodate the finger clearance.
  const free=path.map(p=>Math.max(0,Math.min(cap,...balls.map(b=>distance(p,b)-throat))))
  for(const i of pins)free[i]=0
  if(from.body&&to.body)for(const j of [5,6,7,8]){
    // Active tapered guards handle the forearms on a wrist wrap. Freezing
    // a chord already inside the arm would prevent its outward correction.
    if(wrapped&&j>=7)continue
    const a=lerp(from.body[j],to.body[j],x),b=lerp(from.body[j+2],to.body[j+2],x)
    const [r,s]=rig.armGuardRadii[j<=6?0:1]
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
  for(let i=0;i<30;i++){
    const t=(lo+hi)/2
    step=from.map((p,j)=>p===to[j]?p:lerp(p,to[j],t))
    const diff=length(step)-target
    if(Math.abs(diff)<1e-9)break
    if((diff>0)===growing)hi=t
    else lo=t
  }
  return step
}

export function fingerCapsules(pose,pad=0){
  const obstacles=[]
  for(const hand of [pose?.L,pose?.R]){
    if(hand?.length!==21)continue
    for(let j=1;j<21;j+=4){
      for(let k=j;k<j+3;k++)obstacles.push([hand[k],hand[k+1],radii[(j-1)/4]+pad])
    }
  }
  return obstacles
}

const unit=v=>v.map(x=>x/Math.hypot(...v))
const dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2]

// A pair of hooked bights touches at two short, transverse edges. Follow
// each arm back beyond the other edge. A projected crossing, parallel
// runs and two unrelated bends at different depths do not qualify.
export function pairedFolds(path,other,diameter){
  function tips(route){
    const edges=[]
    for(let i=1;i+2<route.length;i++){
      const a=route[i],b=route[i+1]
      if(!Array.isArray(a)||!Array.isArray(b))continue
      const span=distance(a,b)
      if(span>=diameter && span<=4*diameter)edges.push({a,b,i,axis:unit(sub(b,a))})
    }
    return edges
  }
  function arm(route,i,step,normal,sign){
    let reach=0
    while(i+step>0 && i+step<route.length-1 && Array.isArray(route[i+step])){
      const p=route[i],q=route[i+step],span=distance(p,q)
      const advance=sign*dot(sub(q,p),normal)
      if(span>5*diameter || advance<-.1*diameter)break
      reach+=advance
      i+=step
      if(reach>2*diameter && advance>.75*span)return i
    }
  }
  const folds=[],opposite=tips(other)
  for(const own of tips(path)){
    for(const peer of opposite){
      if(Math.abs(dot(own.axis,peer.axis))>.3)continue
      const hit=approach(own.a,own.b,peer.a,peer.b,1.15*diameter)
      if(!hit || hit.gap<.85*diameter || Math.max(Math.abs(hit.u-.5),Math.abs(hit.t-.5))>.2)continue
      const first=arm(path,own.i,-1,hit.normal,1),last=arm(path,own.i+1,1,hit.normal,1)
      if(first==null || last==null || arm(other,peer.i,-1,hit.normal,-1)==null ||
         arm(other,peer.i+1,1,hit.normal,-1)==null)continue
      folds.push([first,last])
      break
    }
  }
  return folds
}

// The same supporting planes as physics/torso.py. The final bearing
// length correction must not pull a solved bend back through the collar.
const rig=manifest.rig

// Wrist guides are ordinary yoyo/4 points. Only match complete circular
// sections normal to a forearm, never a bend merely close to the wrist.
export function wristContacts(body,points,keys){
  const count=rig.wristSegments
  if(!body || points.length<count+3)return
  const contacts=new Map()
  for(const j of [7,8]){
    if(!body[j]||!body[j+2])continue
    const elbow=body[j],arm=sub(body[j+2],elbow),size=dot(arm,arm)
    if(size<1e-12)continue
    let visit=0
    for(let i=1;i+count<points.length-1;i++){
      if(!Array.isArray(keys[i]))continue
      const along=dot(sub(points[i],elbow),arm)/size
      if(along<-.0001||along>1.0001)continue
      const center=lerp(elbow,body[j+2],along),radius=distance(points[i],center)
      const [a,b]=rig.armGuardRadii[1],gap=radius-(a+(b-a)*along)
      if(gap<0 || gap>.012)continue
      const length=distance(points[i],points[i+1])
      if(length<1e-7)continue
      const axis=unit(arm),start=sub(points[i],center)
      let end=i+1,turn=0
      const turns=[0]
      for(;end<=i+count;end++){
        const p=points[end]
        if(!Array.isArray(keys[end])||Math.abs(dot(sub(p,center),arm))>1e-6*Math.sqrt(size)
          ||Math.abs(distance(p,center)-radius)>1e-6
          ||Math.abs(distance(p,points[end-1])-length)>1e-6)break
        const u=sub(points[end-1],center),v=sub(p,center)
        const step=Math.atan2(dot(axis,cross(u,v)),dot(u,v))
        if(turn*step<0)break
        turn+=step
        turns.push(turn)
      }
      if(end<=i+count)continue
      for(let k=i;k<end;k++){
        const key=keys[k]='wrist:'+j+':'+visit+':'+(k-i)
        contacts.set(key,{j,along,radius,start,turn:turns[k-i]})
      }
      visit++
      i+=count
    }
  }
  return contacts
}

export function wristPoint(from,to,a,b,x){
  const elbow=lerp(from.body[a.j],to.body[a.j],x)
  const wrist=lerp(from.body[a.j+2],to.body[a.j+2],x)
  const center=lerp(elbow,wrist,a.along+x*(b.along-a.along))
  // Rotate the entry once for the whole section. Mixing opposite radii
  // directly would send every point through the wrist at the midpoint.
  const arm=sub(wrist,elbow)
  const axis=unit(Math.hypot(...arm)>1e-9?arm:sub(from.body[a.j+2],from.body[a.j]))
  function project(v){
    const h=dot(axis,v),r=v.map((p,i)=>p-h*axis[i])
    if(Math.hypot(...r)>1e-9)return unit(r)
    return unit(cross(axis,Math.abs(axis[1])<.9?[0,1,0]:[1,0,0]))
  }
  const u=project(a.start),v=project(b.start),side=cross(axis,u)
  const sine=dot(side,v),cosine=dot(u,v)
  const angle=cosine<0&&Math.abs(sine)<1e-6
    ? Math.sign(sub(v,u).find(q=>Math.abs(q)>1e-6))*Math.PI : Math.atan2(sine,cosine)
  const t=a.turn+x*(angle+b.turn-a.turn),radius=a.radius+x*(b.radius-a.radius)
  return center.map((p,i)=>p+radius*(Math.cos(t)*u[i]+Math.sin(t)*side[i]))
}
const chestPlanes=(()=>{
  const normals=[[0,1,0],[0,-1,0]]
  for(let i=1;i<rig.chestProfile.length;i++){
    const [r,y]=rig.chestProfile[i], [r0,y0]=rig.chestProfile[i-1]
    if(y<=y0)continue
    for(let j=0;j<rig.chestPlaneCount;j++){
      const t=j*2*Math.PI/rig.chestPlaneCount
      normals.push(unit([Math.cos(t),(r0-r)/(y-y0),Math.sin(t)/rig.chestScaleZ]))
    }
  }
  return normals.map(n=>{
    const radial=Math.hypot(n[0],n[2]*rig.chestScaleZ)
    return [n,Math.max(...rig.chestProfile.map(([r,y])=>radial*r+n[1]*y))+guardPad]
  })
})()

function torsoMargins(body,curve,obstacles){
  const center=shoulderCenter(body)
  for(const p of [body[5],body[6]])obstacles.push([p,p,rig.shoulderRadius+guardPad])
  if(!body[11]||!body[12])return
  const axes=chestAxes(body)
  if(!axes)return
  const [side,up,front]=axes
  for(const sign of [1,-1]){
    const [x,y,z]=rig.collar
    const collar=center.map((c,k)=>c+sign*x*side[k]+y*up[k]+z*front[k])
    obstacles.push([collar,body[sign===1?5:6],rig.clavicleRadius+guardPad])
  }
  const local=curve.map(p=>{
    const q=sub(p,center)
    return [dot(q,side),dot(q,up),dot(q,front)]
  })
  return (i,limit)=>{
    let margin=0
    for(const [n,h] of chestPlanes){
      margin=Math.max(margin,Math.min(dot(n,local[i-1]),dot(n,local[i]))-h)
      if(margin>=limit)return limit
    }
    return margin
  }
}

// The bearing replaces an axle-centre visit with an arc. Pay for that
// difference from existing slack, leaving the hub, contacts and crossings
// intact. Limit each endpoint by the clearance of BOTH incident edges.
export function fitSurfaceLength(curve,source,pose,center,axis,cap,boundRadius) {
  if(!pose?.body||!pose.L||!pose.R||curve.length<3)return curve
  const target=length(source),error=length(curve)-target
  if(Math.abs(error)<1e-6)return curve
  const limit=error>0?.022:.006
  const free=curve.map(()=>limit)
  // The enclosing sphere would lock even a loose strand on the flat
  // outside of a cup. A chord entirely above that cap can slide in the
  // same half-space, provided both of its neighbours also allow it.
  const height=p=>axis.reduce((s,v,k)=>s+v*(p[k]-center[k]),0)
  const face=curve.map(p=>{
    if(!axis||error<0)return 0
    const z=height(p)
    return Math.abs(z)>=cap-1e-9 ? Math.sign(z) : 0
  })
  const anchors=new Set([0,curve.length-1])
  // A doubled-back span can be the visible end of an interlocked loop.
  // Keep its original fold while paying for the bearings elsewhere. Only
  // the original vertices that survived shell clearance can be anchors.
  const folds=new Set()
  if(pose.balls?.length>1){
    for(let i=1;i+1<source.length;i++){
      const p=source[i],a=source[i-1],b=source[i+1]
      if((a[0]-p[0])*(b[0]-p[0])+(a[1]-p[1])*(b[1]-p[1])>0)folds.add(p)
    }
  }
  const obstacles=[...headAndNeck(pose.body),...fingerCapsules(pose,.00045)]
  const guards=lowerObstacles(pose.body)
  // Bearing compensation can pull any cleared strand back into the palm,
  // including an ordinary lead with no complete wrist circle.
  for(const hand of [pose.L,pose.R]){
    if(hand.length===21)guards.push(...handGuards(hand,false))
  }
  if(pose.pairedCords&&pose.L.length===21&&pose.R.length===21){
    const keys=source.slice()
    const wrists=wristContacts(pose.body,source,keys)
    if(wrists?.size)keys.forEach((key,i)=>{if(wrists.has(key))folds.add(source[i])})
  }
  // Slack used to pay for one bearing must not be taken from the other
  // ball's projected rim or cross-mounted axle.
  for(const ball of pose.balls??[]){
    if(ball!==center)obstacles.push([ball,ball,boundRadius])
  }
  for(let j=5;j<9;j++)obstacles.push([pose.body[j],pose.body[j+2],j<=6?.068:.061])
  const marginAt=torsoMargins(pose.body,curve,obstacles)
  const seen=new Map()
  for(let i=0;i<curve.length;i++){
    const key=curve[i].join(',')
    if(seen.has(key)){
      anchors.add(i)
      anchors.add(seen.get(key))
    }
    else seen.set(key,i)
    if(pose.pinKeys?.has(key) || folds.has(curve[i]) || distance(curve[i],center)<.0051 ||
       pose.L.some(p=>distance(curve[i],p)<1e-7) ||
       pose.R.some(p=>distance(curve[i],p)<1e-7))anchors.add(i)
    if(!i)continue
    let margin=marginAt ? marginAt(i,limit) : limit
    const bound=(a,b,r)=>{
      const h=approach(a,b,curve[i-1],curve[i],r+margin)
      if(h)margin=Math.max(0,h.gap-r)
    }
    if(!face[i]||face[i]!==face[i-1])bound(center,center,boundRadius)
    for(const [a,b,r] of obstacles){
      if(!margin)break
      bound(a,b,r)
    }
    for(const guard of guards){
      if(!margin)break
      const hit=guardHit(guard,curve[i-1],curve[i],margin)
      if(hit)margin=Math.max(0,hit.gap-guard.radius)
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
        if(face[i]){
          const inward=cap-face[i]*height(q)
          if(inward>0)q=q.map((v,k)=>v+axis[k]*face[i]*inward)
        }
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

function sweepCorrections(p,free,active,first){
  // Apply the full set of separating planes before projecting length.
  // A deep, blocked hit at the tie must not starve other fingers.
  const delta=new Map()
  const correction=i=>{
    if(!delta.has(i))delta.set(i,[0,0,0])
    return delta.get(i)
  }
  for(const {j,t,normal,depth,wide} of active){
    const left=free[j]?1-t:0,right=free[j+1]?t:0
    const w=left*left+right*right
    if(w<1e-6)continue
    const a=correction(j),b=correction(j+1)
    if(depth>.001 && first){
      // A swept finger may bisect many short segments. Move this whole
      // neighbourhood to one side before refining its individual edges.
      // Independent closest normals on either side would split the strand.
      const edge=distance(p[j],p[j+1])
      // A moving thigh can cross a whole run of adjacent samples. Push
      // that run out together, scaling the falloff by the penetration.
      const spread=wide ? Math.max(.02,depth*1.8) : .02
      for(const step of [-1,1]){
        const start=step===1?j+1:j
        let d=edge*(step===1?1-t:t)
        for(let i=start;free[i]&&d<1.75*spread;i+=step){
          const q=correction(i)
          if(!q.some(Boolean)){
            const travel=(depth+.0002)*Math.exp(-((d/spread)**2))
            for(let k=0;k<3;k++)q[k]=normal[k]*travel
          }
          if(!p[i+step])break
          d+=distance(p[i],p[i+step])
        }
      }
      if(a.some(Boolean)||b.some(Boolean))continue
    }
    let residual=depth+.00005
    for(let k=0;k<3;k++)residual-=normal[k]*(left*a[k]+right*b[k])
    if(residual<=0)continue
    for(let k=0;k<3;k++){
      a[k]+=normal[k]*left*residual/w
      b[k]+=normal[k]*right*residual/w
    }
  }
  return delta
}

// Search for a clear chord or a short detour across a cluster of contacts.
// Two neighbouring fingers can hide the exit from every single bend. In
// that case connect a point visible from the left to one from the right.
function detour(best,path,free,digits,l,r,mid,{j,t,normal,depth}){
  const clear=(a,b)=>!digits.some(d=>guardHit(d,a,b,-1e-7))
  if(!clear(best[l],best[l])||!clear(best[r],best[r]))return null
  if(clear(best[l],best[r]))return [lerp(best[l],best[r],(mid-l)/(r-l))]
  const nearest=lerp(best[j],best[j+1],t)
  let apex=null,shortest=Infinity
  const left=[],right=[]
  for(const radius of [depth+.00025,.003,.006,.009,.012,.015,.018,.022]){
    for(const n of [normal,...directions]){
      const q=nearest.map((v,k)=>v+n[k]*radius)
      const arc=distance(best[l],q)+distance(q,best[r])
      if(arc>=shortest||distance(path[mid],q)>free[mid])continue
      const L=clear(best[l],q),R=clear(q,best[r])
      if(L&&R){
        shortest=arc
        apex=[q]
      }else if(r-l>=3){
        if(L)left.push([q,arc])
        if(R)right.push([q,arc])
      }
    }
    if(apex)break
  }
  if(apex||!left.length||!right.length)return apex
  // A route through a single candidate is a lower bound on the length
  // of every two-bend route through it. Prune longer pairs in both lists.
  for(const list of [left,right])list.sort((a,b)=>a[1]-b[1])
  for(const [a,la] of left){
    if(la>=shortest)break
    const x=distance(best[l],a)
    for(const [b,lb] of right){
      if(lb>=shortest)break
      const arc=x+distance(a,b)+distance(b,best[r])
      if(arc<shortest&&clear(a,b)){
        shortest=arc
        apex=[a,b]
      }
    }
  }
  return apex
}

function subdivide(path,pins,hits,digits){
  // A straight span can consist of its two anchors alone. Give a sweeping
  // finger one movable point even when the strand has a support at one end.
  if(hits.length){
    const insert=new Map()
    for(const {j,t} of hits){
      const left=pins.includes(j),right=pins.includes(j+1)
      const interior=t>.05&&t<.95&&distance(path[j],path[j+1])>.006
      if(!insert.has(j) && (interior||(left&&right)||(left&&t<.2)||(right&&t>.8)) && t>0 && t<1){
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
  return {path,pins,hits}
}

function lengthConstraint(path,pins,from,to,x,limit,exact,excess,reach,throat,wrapped){
  const walls=path.map(()=>[])
  const free=limits(path,pins,from,to,x,walls,reach,throat,wrapped)
  const p=path.map(v=>v.slice())
  function move(i,d,amount){
    if(!free[i])return
    const q=p[i],a=path[i]
    for(let k=0;k<3;k++)q[k]+=amount*d[k]
    for(const [normal,margin] of walls[i]){
      const h=normal.reduce((s,v,k)=>s+v*(a[k]-q[k]),0)-margin
      if(h>0)for(let k=0;k<3;k++)q[k]+=h*normal[k]
    }
    const gap=distance(q,a)
    if(gap>free[i])for(let k=0;k<3;k++)q[k]=a[k]+(q[k]-a[k])*free[i]/gap
  }
  // Newton projection onto total arc length. Only movable guides can
  // relieve tension, not a hand, repeated junction or protected rim.
  function restore(blocked){
    if(limit<length(p)-1e-8){
      // A catch can have dozens of sub-millimetre guides. Relax coherent
      // runs first; independent gradients can fold those tiny edges back.
      const prior=p.map(v=>v.slice())
      const s=[0]
      for(let i=1;i<p.length;i++)s.push(s[i-1]+distance(p[i],p[i-1]))
      for(let a=0,b=1;b<p.length;b++){
        if(b+1<p.length&&free[b]&&!blocked?.has(b))continue
        for(let i=a+1;i<b;i++){
          const chord=lerp(p[a],p[b],(s[i]-s[a])/Math.max(1e-12,s[b]-s[a]))
          move(i,sub(chord,p[i]),1)
        }
        a=b
      }
      if(length(p)<=limit){
        const fit=matchLength(prior,p,limit,false)
        for(let i=1;i<p.length-1;i++)p[i]=fit[i]
        return excess(p)<1e-7
      }
      if(blocked)return false
    }
    for(let it=0;it<32;it++){
      const residual=limit-length(p)
      if(Math.abs(residual)<1e-8 || (!exact && residual>0))return true
      const dir=p.slice(1).map((v,i)=>{
        const d=Math.max(1e-10,distance(v,p[i]))
        return v.map((a,k)=>(a-p[i][k])/d)
      })
      const grad=dir.slice(1).map((v,i)=>{
        const h=i+1,limited=distance(p[h],path[h])>=free[h]-1e-9
        if(!free[h]||blocked?.has(h))return [0,0,0]
        return v.map((a,k)=>{
          const delta=dir[i][k]-a
          return limited&&delta*residual*(p[h][k]-path[h][k])>0 ? 0 : delta
        })
      })
      let w=0,strongest=0
      for(const v of grad){
        const size=Math.hypot(...v)
        w+=size**2
        strongest=Math.max(strongest,size)
      }
      if(w<1e-10)return false
      const step=residual/Math.max(w,Math.abs(residual)*strongest/.003)
      for(let i=0;i<grad.length;i++)move(i+1,grad[i],step)
    }
    return excess(p)<1e-7
  }
  return {free,p,move,restore}
}

// Resolve a unilateral contact without changing a source frame. All
// constraints are reconstructed for this time, independent of play order.
export function avoidDigits(curve,anchors,from,to,digits,x,limit,exact,throat,handRoot,wrap){
  // Interpolation cuts chords across a rotating wrap. Resolve those hits
  // with the same pins and material budget as a moving finger.
  const hands=handRoot!=null&&from.body&&to.body&&
    ['L','R'].every(s=>from[s]?.length===21&&to[s]?.length===21)
  const wrapped=wrap&&hands
  if(from.body&&to.body){
    const body=from.body.map((p,i)=>lerp(p,to.body[i],x))
    const guards=headAndNeck(body).map(([a,b,radius])=>({a,b,radius,centers:[]}))
    if(hands){
      const [r,s]=rig.armGuardRadii[1]
      for(const [j,side] of [[7,'L'],[8,'R']]){
        const hand=from[side].map((p,i)=>lerp(p,to[side][i],x))
        guards.push(...handGuards(hand,handRoot===side+'10'))
        if(wrapped)guards.push({a:body[j],b:body[j+2],radius:r+guardPad,taper:r-s,centers:[],wide:true})
      }
    }
    digits=digits.concat(guards,lowerObstacles(body))
  }
  const collisions=contacts(curve,digits)
  const excess=p=>exact?Math.abs(length(p)-limit):Math.max(0,length(p)-limit)
  if(!collisions.length && excess(curve)<1e-7)return curve
  const solve=(c,h,reach)=>solveDigits(c,anchors,from,to,digits,x,limit,exact,excess,h,reach,throat,wrapped)
  // Preserve every contact and the length constraint while allowing a
  // free span to move by the distance needed to clear a swinging leg.
  const depth=collisions.find(hit=>hit.wide)?.depth??0
  const reach=Math.max(.022,depth*1.6)
  let best=solve(curve,collisions,reach)
  let hits=contacts(best,digits)
  if(!hits.length)return best
  const consider=(seed,reach)=>{
    const candidate=solve(seed,contacts(seed,digits),reach)
    const active=contacts(candidate,digits)
    if(score(active)>=score(hits)||excess(candidate)>1e-7)return
    best=candidate
    hits=active
  }
  // Neighbouring fingers may pinch the strand. Give a blocked span room
  // to slide around a second digit, keeping all material visits in place.
  consider(curve,Math.max(.035,2*depth))
  if(!hits.length||!collisions.length)return best
  // Opposing normals can trap a run inside a closing gap. Restart on
  // each side of the gap while retaining the best length-feasible fit.
  const {j,t,normal}=collisions[0],center=lerp(curve[j],curve[j+1],t)
  const dot=n=>n[0]*normal[0]+n[1]*normal[1]+n[2]*normal[2]
  for(const n of [...exits].sort((a,b)=>dot(b)-dot(a))){
    const {p,move}=lengthConstraint(curve,anchors,from,to,x,limit,exact,excess,reach,throat,wrapped)
    for(let i=1;i<p.length-1;i++){
      const w=Math.exp(-((distance(p[i],center)/Math.max(.043,2*depth))**2))
      move(i,n,reach*w)
    }
    consider(p,reach)
    if(!hits.length)return best
  }
  return best
}

const score=rows=>rows.reduce((s,h)=>s+h.depth**2,0)

function solveDigits(curve,anchors,from,to,digits,x,limit,exact,excess,collisions,reach,throat,wrapped){
  const {path,pins,hits}=subdivide(curve,anchors,collisions,digits)
  const {free,p,move,restore}=lengthConstraint(path,pins,from,to,x,limit,exact,excess,reach,throat,wrapped)
  let active=hits,best=path,cost=score(active)
  if(excess(path)>1e-7 && restore()){
    best=p.map(v=>v.slice())
    active=contacts(p,digits)
    cost=score(active)
  }
  const blocked=new Set()
  // Use over-relaxation only for persistent interference. If opposing
  // normals make the solve oscillate, restart at the best feasible length.
  for(let it=0;it<48&&active.length;it++){
    if(it===24){
      for(let i=0;i<p.length;i++)p[i]=best[i].slice()
      active=contacts(best,digits)
      blocked.clear()
    }
    const delta=sweepCorrections(p,free,active,it===0)
    if(!delta.size)break
    for(const [j,d] of delta){
      move(j,d,it>=8?1.8:1)
      blocked.add(j)
    }
    if(!restore(blocked)&&!restore())break
    active=contacts(p,digits)
    const error=score(active)
    if(error<cost){
      best=p.map(v=>v.slice())
      cost=error
    }
  }
  // A row of very short wrap samples can get trapped between adjacent
  // fingers. Try a local chord outside both capsules, preserving every pin
  // and accepting the remesh only if it also fits the material constraint.
  if(cost>1e-12){
    for(const span of [1,2,3,4,6,8,10,12,16,22,32]){
      const conflicts=contacts(best,digits)
      if(!conflicts.length)break
      for(const hit of conflicts.slice(0,3)){
        const {j,t}=hit
        let l=j,r=j+1
        while(l>j-span&&free[l])l--
        while(r+1<best.length&&r<=j+span&&free[r])r++
        if(r-l<2)continue
        const mid=Math.max(l+1,Math.min(r-1,Math.round(j+t)))
        const apex=detour(best,path,free,digits,l,r,mid,hit)
        if(!apex)continue
        const fixed=new Set()
        for(const {j} of contacts(best,digits,.001)){
          fixed.add(j)
          fixed.add(j+1)
        }
        for(let i=0;i<p.length;i++)p[i]=best[i].slice()
        const k=Math.min(mid,r-apex.length)
        const n=k+apex.length-1
        for(let i=l;i<=r;i++){
          fixed.add(i)
          const target=i<=k?lerp(best[l],apex[0],(i-l)/(k-l)):lerp(apex.at(-1),best[r],(i-n)/(r-n))
          move(i,sub(target,p[i]),1)
        }
        if(!restore(fixed))continue
        const error=score(contacts(p,digits))
        if(error>=cost)continue
        best=p.map(v=>v.slice())
        cost=error
        break
      }
    }
  }
  return best
}
