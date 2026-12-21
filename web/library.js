// The list stays mounted during edits so filtering, scroll and playback survive a rename.
export function mountLibrary(root, {divisions, rows, current, open, rename, remove, precise}) {
  const filters = root.querySelector('.division-filters')
  const list = root.querySelector('.clip-list')
  const status = root.querySelector('[role="status"]')
  let editing, saving = false, selected = ''

  function display(row, item) {
    item.innerHTML = `<button class="entry"><b></b><span></span><time></time></button>`
    const button = item.querySelector('.entry')
    button.querySelector('b').textContent = row.division
    const name = button.querySelector('span')
    name.title = name.textContent = row.name
    button.querySelector('time').textContent = precise(row.duration)
    if (row.id === current) button.setAttribute('aria-current', 'true')
    button.onclick = () => {
      if (!saving) open(row).catch(error => { status.textContent = error.message })
    }
    if (row.id !== 'demo') {
      for (const [label, style, action] of [['重命名', 'rename', editName], ['删除', 'delete', confirmDelete]]) {
        const control = document.createElement('button')
        control.className = style
        control.textContent = label
        control.setAttribute('aria-label', label + ' ' + row.name)
        control.onclick = () => {
          if (saving) return
          editing?.()
          action(row, item)
        }
        item.append(control)
      }
    }
  }

  function confirmDelete(row, item) {
    status.textContent = ''
    item.innerHTML = `<div class="delete-confirm" role="group" aria-label="确认删除">
      <strong></strong><p></p>
      <div><button>取消</button><button class="delete">确认删除</button></div>
    </div>`
    const panel = item.firstElementChild
    panel.querySelector('strong').textContent = '删除「' + row.name + '」？'
    panel.querySelector('p').textContent = row.assetId
      ? '删除后无法恢复。若没有其他招式使用此视频，工作台保存的原片和预览也会删除。'
      : '删除后无法恢复。'
    const [cancel, confirm] = panel.querySelectorAll('button')
    editing = () => {
      editing = null
      status.textContent = ''
      display(row, item)
      item.querySelector('.delete').focus({preventScroll:true})
    }
    cancel.onclick = editing
    panel.onkeydown = event => {
      if (event.key === 'Escape') {
        event.preventDefault()
        if (!saving) editing()
      }
    }
    confirm.onclick = async () => {
      if (saving) return
      saving = cancel.disabled = confirm.disabled = true
      try {
        await remove(row)
      } catch (error) {
        status.textContent = error.message
        return
      } finally {
        saving = cancel.disabled = confirm.disabled = false
      }
      if (row.id === current) current = 'demo'
      rows.splice(rows.indexOf(row), 1)
      const scroll = list.scrollTop
      select(selected)
      list.scrollTop = scroll
      filters.querySelector('[aria-pressed=true]').focus({preventScroll:true})
      status.textContent = '已删除。' + status.textContent
    }
    cancel.focus()
  }

  function editName(row, item) {
    status.textContent = ''
    item.innerHTML = `<form class="rename-form">
      <input aria-label="招式名称" required autocomplete="off">
      <button class="link" type="submit">保存</button>
      <button type="button">取消</button>
    </form>`
    const form = item.querySelector('form')
    const [input, save, cancel] = form.elements
    input.value = row.name
    input.select()
    input.focus()
    editing = () => {
      editing = null
      display(row, item)
      item.querySelector('.rename').focus({preventScroll:true})
    }
    cancel.onclick = editing
    form.onkeydown = event => {
      if (event.key === 'Escape' && !event.isComposing) {
        event.preventDefault()
        if (!saving) editing()
      }
    }
    input.oninput = () => input.setCustomValidity('')
    form.onsubmit = async event => {
      event.preventDefault()
      if (saving) return
      const name = input.value.trim()
      if (!name || [...name].length > 120) {
        input.setCustomValidity('请输入 1 至 120 个字符的招式名称')
        input.reportValidity()
        return
      }
      if (name === row.name) return editing()
      saving = input.disabled = save.disabled = cancel.disabled = true
      status.textContent = ''
      try {
        row.name = await rename(row, name)
        editing()
      } catch (error) {
        status.textContent = error.message
      } finally {
        saving = input.disabled = save.disabled = cancel.disabled = false
        if (input.isConnected) input.focus()
      }
    }
  }

  function select(key) {
    if (saving) return
    selected = key
    editing = null
    status.textContent = ''
    for (const button of filters.children) {
      button.setAttribute('aria-pressed', String(button.value === key))
      button.querySelector('span').textContent = button.value
        ? rows.filter(row => row.division === button.value).length : rows.length
    }
    list.replaceChildren()
    for (const row of rows) {
      if (key && row.division !== key) continue
      const item = document.createElement('li')
      display(row, item)
      list.append(item)
    }
    list.scrollTop = 0
    if (!list.children.length) status.textContent = key + ' 暂无招式，可上传视频或导入 JSON。'
  }

  for (const key of ['', ...Object.keys(divisions)]) {
    const button = document.createElement('button')
    button.value = key
    button.title = divisions[key]?.label || '全部组别'
    button.textContent = key || '全部'
    button.append(document.createElement('span'))
    button.onclick = () => select(key)
    filters.append(button)
  }
  select('')
}
