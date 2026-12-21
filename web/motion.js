// Expand once at the file boundary. Solver and renderer indices include the wrist.
export function expandMotion(file) {
  if(file.version!=='yoyo/3') throw Error('需要 yoyo/3 动作文件')
  let axes, wound
  let phase=file.frames.some(f=>f.phase!=null) ? file.frames[0].strings.map(()=>'normal') : undefined
  const frames=file.frames.map((f,i)=>{
    axes=f.axes??axes
    if(!axes)throw Error('首帧缺少球轴 axes')
    phase=f.phase??phase
    wound=f.wound??wound
    const t=f.t??Math.floor(i/file.fps*1e6+.5)/1e6
    return {...f,t,L:[f.body[9],...f.L],R:[f.body[10],...f.R],axes,phase,wound}
  })
  return {...file,frames}
}
