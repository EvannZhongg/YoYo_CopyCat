// String contacts change at keyframes. Between them, move the free strand
// up to (or away from) the contact without replacing the whole polyline.
export function position(frame, key) {
  if (typeof key !== 'string') return key
  if (key === 'CW') return frame.weight
  return (key[0] === 'Y' ? frame.balls : frame[key[0]])[Number(key.slice(1))]
}

function arc(points) {
  const s = [0]
  for (let i=1;i<points.length;i++) {
    const a=points[i-1], b=points[i]
    s.push(s[i-1]+Math.hypot(b[0]-a[0],b[1]-a[1],b[2]-a[2]))
  }
  return s
}

function distances(points) {
  const s=arc(points)
  return s.map(v=>s.at(-1) ? v/s.at(-1) : 0)
}

function mix(a,b,x) {
  return a.map((v,i)=>v+(b[i]-v)*x)
}

function at(points,s,t) {
  const i=s.findIndex(v=>v>=t)
  if (i<0) return points.at(-1)
  if (!i) return points[0]
  return mix(points[i-1],points[i],(t-s[i-1])/(s[i]-s[i-1]))
}

// A measured junction has two visits at the exact same 3D position.
// Interior crossings in the image alone do not create a junction.
function contactKeys(path) {
  const visits=new Map(),keys=path.slice()
  path.forEach((p,i)=>{
    if(typeof p==='string')return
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

// Match common contacts in cord order, reserving both ends so that a new
// intermediate Y0 can never steal the permanent axle attachment.
function spans(a,b) {
  const m=a.length-1,n=b.length-1
  const score=Array.from({length:m+1},()=>new Float64Array(n+1))
  for(let i=m-1;i>0;i--)for(let j=n-1;j>0;j--){
    const match=typeof a[i]==='string' && a[i]===b[j]
    score[i][j]=Math.max(score[i+1][j],score[i][j+1],
      match ? 1+score[i+1][j+1]-Math.abs(i/m-j/n)/64 : 0)
  }
  const result=[[0,0]]
  for(let i=1,j=1;i<m && j<n;){
    if(score[i][j]===score[i+1][j])i++
    else if(score[i][j]===score[i][j+1])j++
    else result.push([i++,j++])
  }
  result.push([m,n])
  return result
}

// The endpoints alone determine depth. Correct foreshortening only in XY.
function conserve(path,pins,target,junctions) {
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
  for(const pair of junctions.values()){
    if(pair.length!==2)continue
    const [i,j]=pair
    bend[i]=bend[j]=mix(bend[i],bend[j],.5)
  }
  const lengthAt=gain=>{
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
  if(lengthAt(1)-len.at(-1)<1e-7){
    // Straight spans have no bend to amplify.
    for(let k=pins.length-1;k>0;k--){
      const i=pins[k-1],j=pins[k]
      if(j===i+1){
        path.splice(j,0,mix(path[i],path[j],.5))
        bend.splice(j,0,[0,-1,0])
      }else for(let h=i+1;h<j;h++){
        const w=Math.sin(Math.PI*(h-i)/(j-i))
        bend[h]=[0,-w,0]
      }
    }
  }
  let low=0,high=1
  while(high<1024&&lengthAt(high)<target)high*=2
  for(let i=0;i<22;i++){
    const mid=(low+high)/2
    if(lengthAt(mid)<target)low=mid
    else high=mid
  }
  return path.map((p,i)=>p.map((v,d)=>v+high*bend[i][d]))
}

export function sampleCord(from,to,index,x) {
  const a=from.strings[index], b=to.strings[index]
  const p=a.map(k=>position(from,k)), q=b.map(k=>position(to,k))
  if(x<=0)return p
  if(x>=1)return q
  const path=[mix(p[0],q[0],x)]
  const keys=contactKeys(a)
  const nextKeys=contactKeys(b)
  const contacts=spans(keys,nextKeys)
  const junctions=new Map()
  const pins=[0]
  for(let k=1;k<contacts.length;k++){
    const [i,j]=contacts[k-1], [endA,endB]=contacts[k]
    if(endA-i===endB-j){
      // This also handles a measured guide becoming a named contact.
      for(let h=1;h<=endA-i;h++)path.push(mix(p[i+h],q[j+h],x))
      // A pair of guides closing on a common branch beside the axle
      // must approach from their own sides. Length compensation on the
      // two independent chords can otherwise push them past one another.
      if(endA-i>1 && keys[endA]==='Y0' &&
         (String(nextKeys[endB-1]).startsWith('#') || String(keys[endA-1]).startsWith('#'))){
        pins.push(path.length-2)
      }
    }else{
      const u=p.slice(i,endA+1),v=q.slice(j,endB+1)
      const s=distances(u),t=distances(v)
      // Keep every corner at both ends of the time interval, including
      // small loops. A uniform sampling grid would cut off sharp bends.
      const knots=[...new Set([...s,...t,1])].sort((a,b)=>a-b)
      for(const r of knots)if(r>0)path.push(mix(at(u,s,r),at(v,t,r),x))
    }
    const key=keys[endA]
    if(typeof key==='string' && key.startsWith('#')){
      if(!junctions.has(key))junctions.set(key,[])
      junctions.get(key).push(path.length-1)
    }else pins.push(path.length-1)
  }
  const before=arc(p).at(-1),after=arc(q).at(-1)
  const phase=to.phase?.[index]
  return phase || Math.abs(before-after)<.0001 ? conserve(path,pins,before+(after-before)*x,junctions) : path
}

