import manifest from '../models/manifest.json' with {type:'json'}
import {avoidDigits,bones,pairedFolds,supportPins,supportStacks,wristContacts,wristPoint} from './contact.js'

// String contacts change at keyframes. Between them, move the free strand
// up to (or away from) the contact without replacing the whole polyline.
export function position(frame, key) {
  if (typeof key !== 'string') return key.point??key
  if (key === 'CW') return frame.weight
  return (key[0] === 'Y' ? frame.balls : frame[key[0]])[Number(key.slice(1))]
}

// Label all contacts in cord order. Only the tied end colors a knuckle.
export function fingerContacts(strings, mirrored=false, english=false) {
  const digits=english?['thumb','index','middle','ring','little']:['拇指','食指','中指','无名指','小指']
  const pins=new Set()
  const lines=strings.map(path=>{
    const labels=[]
    const stacked=new Set(supportStacks(path).flat())
    path.forEach((entry,node)=>{
      const key=entry.joint??entry
      if(typeof key!=='string'||!(/^[LR]([1-9]|1[0-9]|20)$/).test(key))return
      // Pins stay in source space. Only the display name follows the model.
      const left=(key[0]==='L')!==mirrored
      const name=(english?(left?'L ':'R '):(left?'左':'右'))+digits[Math.floor((Number(key.slice(1))-1)/4)]
      const layer=stacked.has(entry) ? (english?' (layer '+(entry.layer+1)+')':'（第 '+(entry.layer+1)+' 层）') : ''
      labels.push(name+(english?(node===0?' tie':' support'):(node===0?'系绳':'托绳'))+layer)
      if(node===0&&(entry==='R10'||entry==='L10'))pins.add(entry)
    })
    return labels.join(' · ')
  })
  return {pins,text:lines.filter(Boolean).join(' / ')}
}

function arc(points,projected=false) {
  const s = [0]
  for (let i=1;i<points.length;i++) {
    const a=points[i-1], b=points[i], dx=b[0]-a[0],dy=b[1]-a[1]
    s.push(s[i-1]+(projected ? Math.hypot(dx,dy) : Math.hypot(dx,dy,b[2]-a[2])))
  }
  return s
}

function distances(points,projected=false) {
  const s=arc(points,projected)
  if(projected && !s.at(-1))return distances(points)
  return s.map(v=>s.at(-1) ? v/s.at(-1) : 0)
}

function mix(a,b,x) {
  return a.map((v,i)=>v+(b[i]-v)*x)
}

function at(points,s,t) {
  const i=s.findIndex(v=>v>=t)
  if (i<0) return points.at(-1)
  // Preserve the original vertex when merging knots at a measured turn.
  if (!i || s[i]===t) return points[i]
  return mix(points[i-1],points[i],(t-s[i-1])/(s[i]-s[i-1]))
}

// A measured junction has two visits at the exact same 3D position.
// Interior crossings in the image alone do not create a junction.
function contactKeys(path) {
  const visits=new Map(),keys=path.slice()
  path.forEach((p,i)=>{
    // Both material ends are already fixed, even if their coordinates
    // coincide. They cannot also act as a mobile interior junction.
    if(!Array.isArray(p)||i===0||i===path.length-1)return
    const key=p.join(',')
    if(!visits.has(key))visits.set(key,[])
    visits.get(key).push(i)
  })
  let id=0
  for(const indices of visits.values()){
    if(indices.length!==2 || indices[1]-indices[0]<2)continue
    for(const i of indices)keys[i]='#'+id
    id++
  }
  return keys
}

const diameter=manifest.cordDiameterMm/1000

// A free loop from an axle back to itself can collapse to a single ray
// in the monocular solver. Compare both legs at equal material distances,
// even when the number and spacing of their guide points differ.
function openBight(points) {
  const [x,y,z]=points[0]
  if(points.some(p=>p[2]!==z))return null
  const length=arc(points).at(-1),half=length/2
  if(half<10*diameter)return null
  const s=distances(points)
  const limit=Math.min(8*diameter,.05*half)
  for(let i=1;i<points.length-1;i++){
    const q=at(points,s,1-s[i])
    if(Math.hypot(q[0]-points[i][0],q[1]-points[i][1])>limit)return null
  }
  const tip=at(points,s,.5)
  if(Math.hypot(tip[0]-x,tip[1]-y)<.94*half)return null

  // Follow the mean of the two measured legs. Use a consistent winding
  // rather than the sign of sub-millimetre tracking noise. Fixed sampling
  // keeps both legs and the rounded end paired across source frames.
  const radius=Math.min(5*diameter,.06*half)
  const count=6,cap=12
  const spine=[points[0]]
  for(let i=1;i<=count;i++){
    const u=(half-radius)*i/(length*count)
    spine.push(mix(at(points,s,u),at(points,s,1-u),.5))
  }
  const out=[],back=[]
  for(let i=1;i<=count;i++){
    const a=spine[i-1],b=spine[Math.min(count,i+1)]
    const dx=b[0]-a[0],dy=b[1]-a[1],d=Math.hypot(dx,dy)
    if(d<1e-9)return null
    const [cx,cy]=spine[i]
    const w=radius*Math.sin(Math.PI*Math.min(.5,i/count))
    out.push([cx+w*dy/d,cy-w*dx/d,z])
    back.push([cx-w*dy/d,cy+w*dx/d,z])
    if(i===count)for(let j=1;j<cap;j++){
      const theta=Math.PI*j/cap
      const u=radius*Math.cos(theta)/d,v=radius*Math.sin(theta)/d
      out.push([cx+u*dy+v*dx,cy-u*dx+v*dy,z])
    }
  }
  // Pay for the rounded end locally, without moving either axle visit
  // or borrowing length from a span that bears on a finger.
  const loop=out.concat(back.reverse())
  const scale=length/arc([points[0],...loop,points[0]]).at(-1)
  return loop.map(p=>[x+(p[0]-x)*scale,y+(p[1]-y)*scale,z])
}

// Prepare each immutable source route once, including when playback lands
// exactly on the keyframe. The protocol data and its contact list stay intact.
const prepared=new WeakMap()
function sourceCord(frame,index,paired) {
  const route=frame.strings[index]
  const cached=prepared.get(route)
  if(cached?.frame===frame && cached.paired===paired)return cached
  const keys=contactKeys(route),points=route.map(k=>position(frame,k))
  // Pair these dense turns by material order, independently of remeshing
  // along either lead. Their individual depths must survive interpolation.
  let foldPoints
  if(paired){
    const folds=pairedFolds(keys,frame.strings[1-index],diameter)
    if(folds.length)foldPoints=new Set()
    folds.forEach(([start,end],id)=>{
      for(let i=start;i<=end;i++){
        keys[i]='@'+id+':'+(i-start)
        foldPoints.add(points[i])
      }
    })
  }
  let next=-1
  for(let i=keys.length-1;i>=0;i--){
    if(Array.isArray(keys[i]))continue
    // Any intervening reference, including a repeated guide (#), breaks
    // the free span. A finger-supported return must keep its exact shape.
    if(next>i+1 && keys[i]==='Y'+index && keys[next]===keys[i]){
      const loop=openBight(points.slice(i,next+1))
      if(loop){
        points.splice(i+1,next-i-1,...loop)
        keys.splice(i+1,next-i-1,...loop)
      }
    }
    next=i
  }
  const wrists=paired?wristContacts(frame.body,points,keys):undefined
  const source={frame,paired,keys,points,foldPoints,wrists,stacks:supportStacks(route),length:arc(points).at(-1)}
  prepared.set(route,source)
  return source
}

function contactId(node){
  if(node.joint)return node.joint[0]+'@'+Math.floor((Number(node.joint.slice(1))-1)/4)+':'+node.layer
  return typeof node==='string'?node:null
}

// Reserve permanent ends. A held free tip can become an interior support
// when the next layer is picked up, so include it in the ordered matching.
function spans(a,b,stacks) {
  const m=a.length-1,n=b.length-1
  const tip=Number(Boolean(a[m].joint || b[n].joint))
  const size=Math.max(m,n),stacked=new Set(stacks.flat())
  // A strand may slide along the same finger, including over a knuckle.
  const left=a.map(contactId),right=b.map(contactId)
  const station=node=>Number(node.joint.slice(1))+node.along
  const score=Array.from({length:m+tip+1},()=>new Float64Array(n+tip+1))
  for(let i=m+tip-1;i>0;i--)for(let j=n+tip-1;j>0;j--){
    const match=left[i]!==null && left[i]===right[j]
    // Maximise ordered matches, then retained stack visits, then proximity.
    // A moving stack can arrive at a released single strand's old station.
    // The combined proximity cost stays below 1 (three bones, side, index)
    // and at most size visits can earn the stack bonus.
    let cost=Math.abs(i/m-j/n)
    let gain=size+1
    if(match && a[i].joint){
      if(stacked.has(a[i]) && stacked.has(b[j]))gain++
      cost+=Math.abs(station(a[i])-station(b[j]))
      if(a[i].side!==b[j].side)cost++
    }
    score[i][j]=Math.max(score[i+1][j],score[i][j+1],
      match ? gain+score[i+1][j+1]-cost/(5*size) : 0)
  }
  const result=[[0,0]]
  for(let i=1,j=1;i<m+tip && j<n+tip;){
    if(score[i][j]===score[i+1][j])i++
    else if(score[i][j]===score[i][j+1])j++
    else result.push([i++,j++])
  }
  if(result.at(-1)[0]!==m || result.at(-1)[1]!==n)result.push([m,n])
  return result
}

// Sliding at supports shares the remaining length change due to the
// motion of the hands and axle. Repeated junctions must move together.
function conserveNetwork(path,pins,target) {
  const len=arc(path)
  if(target-len.at(-1)<1e-7)return path
  const bend=path.map(()=>[0,0,0])
  for(let k=1;k<pins.length;k++){
    const i=pins[k-1],j=pins[k],size=len[j]-len[i]
    for(let h=i+1;h<j;h++){
      const f=size ? (len[h]-len[i])/size : (h-i)/(j-i)
      const chord=mix(path[i],path[j],f)
      bend[h]=[path[h][0]-chord[0],path[h][1]-chord[1],0]
    }
  }
  if(lengthAt(path,bend,1)-len.at(-1)<1e-7){
    // With no observed bend use the small-sag approximation of a hanging
    // string. Subdivide a bare chord so it cannot buckle into a single V.
    for(let k=pins.length-1;k>0;k--){
      const i=pins[k-1],j=pins[k]
      const a=path[i],b=path[j]
      const width=Math.max(Math.hypot(...a.map((v,d)=>v-b[d])),target/(pins.length-1))
      if(j===i+1){
        for(let h=1;h<12;h++){
          path.splice(i+h,0,mix(a,b,h/12))
          bend.splice(i+h,0,[0,0,0])
        }
        for(let h=k;h<pins.length;h++)pins[h]+=11
      }
      const n=j===i+1?12:j-i
      // A nearly vertical chord can fold back on itself. Separate the
      // two legs smoothly where gravity acts parallel to the chord.
      const lateral=1-Math.min(1,Math.abs(a[0]-b[0])/(.3*width))
      for(let h=1;h<n;h++){
        const u=h/n,w=4*u*(1-u)*width
        bend[i+h]=[lateral*(2*u-1)*w,-w,0]
      }
    }
  }
  return projectLength(path,bend,target)
}

function lengthAt(path,bend,gain) {
  let length=0
  for(let i=1;i<path.length;i++){
    let d2=0
    for(let d=0;d<3;d++){
      const delta=path[i][d]-path[i-1][d]+gain*(bend[i][d]-bend[i-1][d])
      d2+=delta*delta
    }
    length+=Math.sqrt(d2)
  }
  return length
}

// The endpoints and guide measurements determine depth. Correct
// foreshortening only in XY, along a known bend mode with fixed ends.
function projectLength(path,bend,target) {
  let low=0,high=1
  while(high<1e9&&lengthAt(path,bend,high)<target)high*=2
  for(let i=0;i<27;i++){
    const mid=(low+high)/2
    if(lengthAt(path,bend,mid)<target)low=mid
    else high=mid
  }
  return path.map((p,i)=>p.map((v,d)=>v+high*bend[i][d]))
}

// Remove the projected chord in proportion to each edge's XY travel.
// The resulting baseline is never longer than the original, even when
// the edges change depth and the full chord is foreshortened.
function shape(points) {
  const s=arc(points,true)
  return points.map(([x,y],i)=>{
    if(!i||i===points.length-1)return [0,0]
    const q=mix(points[0],points.at(-1),s[i]/(s.at(-1)||1))
    return [x-q[0],y-q[1]]
  })
}

// Transport a free loop in its rotating frame. Direct XYZ interpolation
// collapses a loop on a fast half-turn, leaving a large deficit that can
// pull material across an unrelated finger or axle in just one subframe.
function transport(a,b,x,adaptive) {
  const path=a.map((p,i)=>mix(p,b[i],x))
  if(path.length===2)return path
  const chord=p=>Math.hypot(...p[0].map((v,i)=>v-p.at(-1)[i]))
  const s=arc(a),t=arc(b)
  const slackA=s.at(-1)-chord(a),slackB=t.at(-1)-chord(b)
  // Choose the strength once for the whole interval. Small losses
  // (<2% of the span) can slide, above 10% preserve the local slack.
  // Using the current time here would switch modes while scrubbing.
  const total=s.at(-1)+t.at(-1)
  if(!total)return path
  const mid=a.map((p,i)=>mix(p,b[i],.5))
  const loss=(slackA+slackB-2*(arc(mid).at(-1)-chord(mid)))/total
  if(loss<=.02)return path
  const local=Math.min(1,(loss-.02)/.08)
  const p=shape(a),q=shape(b)
  let dot=0,cross=0,energy=0
  for(let i=1;i<a.length-1;i++){
    // Weighted planar Procrustes fit. Close knots from a remesh must
    // not count as many independent votes for the direction of a turn.
    const w=s[i+1]-s[i-1]+t[i+1]-t[i-1]
    dot+=w*(p[i][0]*q[i][0]+p[i][1]*q[i][1])
    cross+=w*(p[i][0]*q[i][1]-p[i][1]*q[i][0])
    energy+=w*(Math.hypot(...p[i])**2+Math.hypot(...q[i])**2)
  }
  if(energy<1e-9*total)return path
  const target=(1-x)*slackA+x*slackB+chord(path)
  const current=arc(path).at(-1)
  let rotation=Math.atan2(cross,dot)
  if(dot<0 && Math.abs(cross)<1e-10*energy){
    // An exact half turn has two equally good directions. Prefer the
    // lower arc and make the tie break antisymmetric under time reversal.
    const i=p.findIndex(([u,v],k)=>u!==q[k][0]||v!==q[k][1])
    rotation=Math.sign(q[i][0]-p[i][0]||q[i][1]-p[i][1])*Math.PI
  }
  const angle=rotation*local
  const ca=(1-x)*Math.cos(x*angle),sa=(1-x)*Math.sin(x*angle)
  const cb=x*Math.cos((x-1)*angle),sb=x*Math.sin((x-1)*angle)
  const bend=p.map(([u,v],i)=>{
    const [r,h]=q[i]
    path[i][0]-=u*(1-x)+r*x
    path[i][1]-=v*(1-x)+h*x
    return [ca*u-sa*v+cb*r-sb*h,sa*u+ca*v+sb*r+cb*h,0]
  })
  if(adaptive){
    // Rotate the observed bend without magnifying it to replace missing
    // depth or chord travel. The interpolated material is an upper bound.
    const limit=(1-x)*s.at(-1)+x*t.at(-1)
    if(lengthAt(path,bend,1)>limit)return projectLength(path,bend,limit)
    return path.map(([u,v,z],i)=>[u+bend[i][0],v+bend[i][1],z])
  }
  return projectLength(path,bend,current+Math.max(0,target-current)*local)
}

// A measured guide may become a named contact. Otherwise, when the
// mesh changes, take the union of normalized arc coordinates so neither
// end of the time interval loses even a short corner or loop.
function correspond(a,b,adaptive,departure) {
  // At the instant the end is held, the free tail has zero length.
  if(a.length===1)return [b.map(()=>a[0]),b]
  if(b.length===1)return [a,a.map(()=>b[0])]
  // Adaptive particles have no persistent indices. Match by image arc
  // even for equal counts, or a rotating straight span can kink mid-frame.
  if(a.length===b.length && (!adaptive || a.length===2))return [a,b]
  const s=distances(a,adaptive),t=distances(b,adaptive)
  if(!adaptive){
    const knots=[0]
    // Avoid zero-length edges when the same corner differs by roundoff.
    for(const r of [...s,...t].sort((a,b)=>a-b)){
      if(r-knots.at(-1)>1e-10 && r<1-1e-10)knots.push(r)
    }
    knots.push(1)
    return [knots.map(r=>at(a,s,r)),knots.map(r=>at(b,t,r))]
  }
  // Both first edges leave the tied knuckle. Match their free ends
  // before merging knots so one mesh cannot insert a new return
  // halfway through the other mesh's departure from the finger.
  if(departure)s[1]=t[1]=Math.min(s[1],t[1])
  // Merge the two ordered knot lists. Two knots at the same image
  // distance on one side can be the ends of a real edge along Z.
  const left=[],right=[]
  const between=(p,d,i,r)=>i===p.length || r<=d[i-1] ? p[i-1]
    : mix(p[i-1],p[i],(r-d[i-1])/(d[i]-d[i-1]))
  for(let i=0,j=0;i<s.length || j<t.length;){
    const u=s[i]??Infinity,v=t[j]??Infinity
    left.push(u<=v+1e-10 ? a[i++] : between(a,s,i,v))
    right.push(v<=u+1e-10 ? b[j++] : between(b,t,j,u))
  }
  return [left,right]
}

export function sampleCord(profile,from,to,index,x,{pairedCords=false,pinKeys}={}) {
  // The viewer converts these points to and from vectors before drawing.
  // Share exact keys with the surface fit, without editing source arrays.
  pinKeys?.clear()
  if(x<=0 || x>=1){
    const {points,keys,foldPoints}=sourceCord(x<=0?from:to,index,pairedCords)
    if(pinKeys)keys.forEach((key,i)=>{
      if(key.joint||foldPoints?.has(points[i]))pinKeys.add(points[i].join(','))
    })
    return points.slice()
  }
  const {points:p,keys,length:before,foldPoints:fromFold,wrists:beforeWrist,stacks:left}=sourceCord(from,index,pairedCords)
  const {points:q,keys:nextKeys,length:after,foldPoints:toFold,wrists:afterWrist,stacks:right}=sourceCord(to,index,pairedCords)
  const path=[mix(p[0],q[0],x)]
  const contacts=spans(keys,nextKeys,[...left,...right])
  const digits=bones(from,to,index,x)
  const pairs=new Map()
  for(let k=1;k<contacts.length;k++){
    const [i,j]=contacts[k]
    if(i===contacts[k-1][0] || j===contacts[k-1][1])continue
    const a=keys[i],b=nextKeys[j]
    if(a.joint && b.joint && contactId(a)===contactId(b))pairs.set(a,b)
  }
  const supports=supportPins(from,to,pairs,left,right,x,digits)
  const pins=[0]
  const adaptive=from.unresolved?.[index]!=null && to.unresolved?.[index]!=null
  const constrained=adaptive || to.phase?.[index] || Math.abs(before-after)<.0001
  const branch=k=>typeof k==='string'&&k.startsWith('#')
  const network=keys.some(branch)||nextKeys.some(branch)
  for(let k=1;k<contacts.length;k++){
    const [i,j]=contacts[k-1], [endA,endB]=contacts[k]
    // The two guides closing on a shared branch beside the axle must
    // approach from their own sides, without independent corrections.
    const closing=endA-i===endB-j && endA-i>1 && keys[endA]==='Y'+index &&
      (branch(nextKeys[endB-1]) || branch(keys[endA-1]))
    const departure=i===0 && /^[LR]10$/.test(keys[0]) &&
      Array.isArray(keys[1]) && Array.isArray(nextKeys[1])
    const [a,b]=correspond(p.slice(i,endA+1),q.slice(j,endB+1),adaptive&&!closing,departure)
    // Matched junctions are already endpoints. A junction forming or
    // releasing inside the span still needs both visits to move together.
    const independent=!network || (adaptive && !keys.slice(i+1,endA).some(branch)
      && !nextKeys.slice(j+1,endB).some(branch))
    const span=constrained&&independent ? transport(a,b,x,adaptive) : a.map((p,h)=>mix(p,b[h],x))
    // At pickup or release only one frame contains the fold. Its knots
    // survive correspond() inside a larger span. Protect their interpolated
    // positions without forcing the two independent cords into contact.
    if(fromFold || toFold)for(let h=1;h<span.length;h++){
      if(!fromFold?.has(a[h]) && !toFold?.has(b[h]))continue
      pinKeys?.add(span[h].join(','))
      if(h<span.length-1)pins.push(path.length-1+h)
    }
    path.push(...span.slice(1))
    if(closing)pins.push(path.length-2)
    const key=keys[endA]
    if(beforeWrist?.has(key)&&afterWrist?.has(key)){
      path[path.length-1]=wristPoint(from,to,beforeWrist.get(key),afterWrist.get(key),x)
    }
    if(supports.has(key) && pairs.get(key)===nextKeys[endB]){
      const point=supports.get(key)
      path[path.length-1]=point
      pinKeys?.add(point.join(','))
    }
    // Repeated material visits are tracked junctions. Pin both visits
    // before compensating for slack so bends do not pull the crossing.
    pins.push(path.length-1)
  }
  // Linear support motion can shorten even a rotating taut chord. In
  // adaptive mode that deficit remains unresolved, including at zero
  // recorded reserve. Only a real contact can consume the spare length.
  const deployed=before+(after-before)*x
  const curve=adaptive||!constrained ? path : conserveNetwork(path,pins,deployed)
  // During pickup or release a coordinate tip is free to sweep around
  // fingers. Keep both measured endpoints exact at their source times.
  // A sustained support or a permanent bearing stays pinned throughout.
  const a=keys.at(-1),b=nextKeys.at(-1)
  if(Array.isArray(a)||Array.isArray(b)||((a.joint||b.joint)&&pairs.get(a)!==b))pins.pop()
  const limit=adaptive ? deployed+(1-x)*from.unresolved[index]+x*to.unresolved[index]
    : constrained ? deployed : Infinity
  const throat=profile.diameter*manifest.geometry.throatRatio/2000+manifest.geometry.grooveMarginMm/1000
  const wrapped=!!(beforeWrist?.size||afterWrist?.size)
  return avoidDigits(curve,pins,from,to,digits,x,limit,constrained&&!adaptive,throat,
    adaptive||wrapped ? keys[0] : undefined,wrapped)
}

