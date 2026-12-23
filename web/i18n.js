import lessons from './lessons.json' with {type:'json'}

// Chinese is the source language. Translate UI text before inserting user data.
const english = {
  '退出 YoYo CopyCat':'Quit YoYo CopyCat', '退出':'Quit', '正在退出':'Quitting',
  '退出会停止本地服务，正在解析的任务会先完成。只关闭网页可让服务继续运行。':'Quitting stops the local service after pending analysis finishes. Close just this tab to keep it running.',
  '可以关闭此标签页。下次使用时请重新启动 YoYo CopyCat。':'You can close this tab. Launch YoYo CopyCat again to reopen the workbench.',
  'YoYo CopyCat · 悠悠球招式研习室':'YoYo CopyCat · Yo-yo studio',
  '练习台':'Practice', '我的招式':'My tricks', '使用指南':'Guide', '上传视频':'Upload video',
  '下载并安装更新':'Download and install update', '下载中…':'Downloading…',
  '安装程序已启动，请在安装完成后重新打开应用。':'Installer started. Reopen the app after installation.',
  '更新失败，请在解析结束后重试。':'Update failed. Finish any active analysis and try again.',
  '每根绳的收放或搭绳状态与当前三维绳路长度':'String state and 3D path length',
  '按绳序列出当前帧标记的接触，遮挡处为推断':'Finger contacts in string order. Hidden contacts are inferred.',
  '自由':'Free', '正面':'Front', '侧面':'Side', '背面':'Back', '俯视':'Top', '镜像':'Mirror',
  '模型镜像':'Mirror model', '左右翻转三维模型，原片与步骤保持原方向':'Flip the model only. Video and steps stay in source orientation.',
  '全景预览':'Panorama preview', '动作 JSON':'Motion JSON',
  '拖动旋转 · 滚轮缩放':'Drag to rotate · Scroll to zoom', '聚焦双手':'Focus on hands',
  '放大':'Zoom in', '缩小':'Zoom out', '重置视角':'Reset view', '时间轴':'Timeline',
  '上一帧 (←)':'Previous frame (←)', '播放或暂停 (空格)':'Play or pause (Space)', '下一帧 (→)':'Next frame (→)',
  '原片对照':'Compare with source', '原片':'Video', '播放速度':'Speed', '循环播放':'Loop', '全屏':'Full screen',
  '动作拆解':'Steps', '按原片方向':'Source orientation', '循环当前步骤':'Loop step', '取消步骤循环':'Stop looping step',
  '显示设置':'Display', '关闭后仍显示双手':'Hands remain visible', '人物模型':'Body', '悠悠球绳':'String',
  '运动轨迹':'Trail', '空间网格':'Grid', '关闭':'Close', '单目估算':'Single-camera estimate', 'Agent 导入':'Agent replay',
  '单手线上':'Single string', '双手回旋':'Two-handed looping', '双手线上':'Two-handed string',
  '离绳':'Offstring', '离手':'Freehand', '搭绳':'Mounted', '常态':'Normal', '发球':'Throw', '回收':'Return',
  '橙绳':'Orange', '青绳':'Teal', '本地服务暂时不可用':'Local service unavailable',
  '无法完成操作':'Something went wrong', '重新选择文件':'Choose another file', '上传招式视频':'Upload a trick',
  '点击选择或拖入视频':'Choose or drop a video', '建议正面拍摄，双手和球保持在画面内':'Use a front view with both hands and the yo-yo in frame.',
  '组别':'Division', '绳长模式':'String length mode', '自动':'Auto', '按画面':'Match video', '严格守恒':'Fixed length',
  '整绳长度（米）':'Total length (m)', '标定或自动估计':'Calibrated or estimated', '左手绳长（米）':'Left string (m)',
  '留空与右手相同':'Same as right if blank', '右手绳长（米）':'Right string (m)',
  '按原片方向解析，练习时可开启模型镜像。遮挡、深度和绕绳关系为估算。':'Analysis follows the video. You can mirror the model later. Hidden positions, depth and wraps are estimates.',
  '限 120 秒、256 MB 以内。原片和结果保存在本机。':'Up to 120 seconds and 256 MB. Videos and replays stay on this device.',
  '开始解析':'Analyze video', '导入 Agent JSON':'Import Agent JSON', '下载协议':'Download schema',
  '自动匹配原片和组别的本地标定，未指定模式时按画面还原绳路。':'Use a matching local calibration or follow the visible string path.',
  '按可见绳路还原，未确认的余量不会强行弯成松圈。':'Follow the visible path and leave unexplained slack unassigned.',
  '每帧用足放出的绳长。绳长估计偏大时，直线可能弯曲。':'Use all released string in each frame. Overestimation can bend straight segments.',
  '绳长从系绳中指量到自由端，球离绳时绳长不变。':'Measure from the tied finger to the free end, including during flight. ',
  '请选择 256 MB 以内的视频':'Choose a video up to 256 MB', '绳长须大于 0 米':'Enter a positive length',
  '正在解析':'Analyzing', '准备视频和模型…':'Preparing video and model…',
  '可关闭窗口继续练习，完成后在「我的招式」中查看。':'Keep practicing while this runs. Find your replay in My tricks.',
  '解析完成，已保存到「我的招式」':'Replay saved to My tricks', '等待解析':'Queued',
  '追踪人体、手指和球位':'Tracking body, fingers and yo-yos', '重建绳路并生成回放':'Reconstructing strings and replay',
  '按组别查看':'Filter by division', '招式列表':'Tricks', '导出当前动作 JSON':'Export current JSON', '上传或导入':'Upload or import',
  '重新加载':'Reload', '重命名':'Rename', '删除':'Delete', '确认删除':'Confirm deletion', '取消':'Cancel',
  '删除后无法恢复。若没有其他招式使用此视频，工作台保存的原片和预览也会删除。':'This cannot be undone. The saved video and preview will also be deleted if no other replay uses them.',
  '删除后无法恢复。':'This cannot be undone.', '已删除。':'Deleted. ', '招式名称':'Trick name', '保存':'Save',
  '请输入 1 至 120 个字符的招式名称':'Enter a name of 1 to 120 characters', '暂无招式，可上传视频或导入 JSON。':'No tricks yet. Upload a video or import JSON.',
  '全部组别':'All divisions', '全部':'All', '未找到指定记录':'Replay unavailable', '加载失败':'Could not load',
  '连接你的 Agent':'Connect your agent', 'Agent 已就绪':'Agent ready', '等待配置':'Waiting for setup',
  '将下面的提示复制给本机 Agent。它会检查模型并安装分析技能，完成后这里会自动更新。':'Copy this prompt to your local agent. It will check the model and install the analysis skill. The status updates here automatically.',
  '复制提示':'Copy prompt', '已复制':'Copied', '已选中文本，请手动复制':'Text selected. Copy it manually.',
  '稍后可在使用指南中重新打开。':'Reopen this from the guide anytime.', '开始练习':'Start practicing',
  'Agent 设置':'Agent setup', '下载 JSON Schema':'JSON Schema', '本地 API 文档':'Local API',
  '联系作者':'Send feedback', '可将动作 JSON 和对应视频打包后发至':'Zip the motion JSON and matching video and send them to',
  '请先确认文件中没有需要保密的信息。':'Check for private information first.',
  '文件被占用或无法移动，请稍后重试':'File in use. Try again later.', '记录不存在':'Replay not found',
  '解析失败，请检查视频格式和本地模型':'Analysis failed. Check the video format and local model.',
  '请选择 2 帧以上、120 秒以内的有效视频':'Choose a valid video with at least two frames and up to 120 seconds.',
  '向上提球':'Lift the yo-yo', '向下落球':'Lower the yo-yo', '向右移球':'Move right', '向左移球':'Move left',
  '近手控球':'Control near the hand', '稳定球位':'Hold steady', '疑似搭绳':'Possible mount',
  '放慢播放，观察托绳手食指和球槽的相对位置。':'Slow down and compare the index finger with the gap.',
  '这段球位识别较弱，请对照原片核实。':'Low tracking confidence. Check against the video.'
}

export let en=false
export function t(text){
  if(!en)return text
  if(Object.hasOwn(english,text))return english[text]
  if(Object.hasOwn(lessons,text))return lessons[text]
  return text.replace(/^正面看，球心横移约 (\d+) 厘米，升降约 (\d+) 厘米。$/,
    'Front view displacement is about $1 cm horizontally and $2 cm vertically.')
}
export function translate(root){
  if(!en)return
  for(const el of [root,...root.querySelectorAll('*')]){
    for(const attr of ['title','aria-label','placeholder']){
      if(el.hasAttribute(attr))el.setAttribute(attr,t(el.getAttribute(attr)))
    }
    for(const node of el.childNodes){
      if(node.nodeType===3 && node.textContent.trim())node.textContent=t(node.textContent.trim())
    }
  }
}
export function setLanguage(lang){
  en=lang==='en'
  document.documentElement.lang=en?'en':'zh-CN'
  translate(document.documentElement)
}
