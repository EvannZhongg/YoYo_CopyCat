// One argv-based entry point for development, packaged playback and agent tools.
import {spawnSync} from 'node:child_process'
import {existsSync, mkdirSync, mkdtempSync, readdirSync, statSync, writeFileSync} from 'node:fs'
import {join, relative} from 'node:path'
import manifest from './models/manifest.json' with {type: 'json'}

const root = import.meta.dirname
const windows = process.platform === 'win32'
const python = join(root, '.venv', windows ? 'Scripts/python.exe' : 'bin/python')
const vite = 'node_modules/vite/bin/vite.js'
const [command, ...args] = process.argv.slice(2)
const scripts = new Map([
  ['quality', 'quality.py'], ['review', 'review.py'],
  ['observe', 'skills/yoyo-analysis/scripts/observe.py'],
  ['diagnose', 'skills/yoyo-analysis/scripts/diagnose.py']
])

function run(program, argv, options = {}) {
  const result = spawnSync(program, argv, {stdio: 'inherit', ...options})
  if (result.error) throw result.error
  if (result.status !== 0) process.exit(result.status ?? 1)
}

function newer(target, files) {
  return !existsSync(target) || files.some(f => statSync(f).mtimeMs > statSync(target).mtimeMs)
}

function setupPython(force = false) {
  const stamp = '.venv/.copycat-installed'
  if (!existsSync(python)) run('uv', ['venv', '--python', '3.12', '.venv'])
  if (force || newer(stamp, ['requirements.txt', '.venv/pyvenv.cfg'])) {
    run('uv', ['pip', 'install', '--python', python, '-r', 'requirements.txt'])
    writeFileSync(stamp, '')
  }
}

function setupFrontend() {
  if (!existsSync(vite) || newer('node_modules/.package-lock.json', ['package-lock.json'])) {
    // Windows ships npm as a batch file. Only this fixed command uses a shell.
    run('npm', ['ci'], {shell: windows})
  }
}

function build() {
  setupFrontend()
  run(process.execPath, [vite, 'build', 'web', '--outDir', '../dist', '--emptyOutDir'])
}

function main() {
  if (command === 'scratch') {
    mkdirSync('scratch', {recursive: true})
    console.log(relative(root, mkdtempSync('scratch/run-')).replaceAll('\\', '/'))
    return
  }
  const source = existsSync('web/index.html')
  if (!source && ['build', 'test', 'package'].includes(command)) {
    throw Error('构建、测试和打包请使用完整源码目录')
  }
  if (command === 'build') return build()
  setupPython(command === 'setup')
  const py = (...argv) => run(python, ['-X', 'utf8', ...argv])
  switch (command) {
    case 'session':
      return py('-m', 'scratch.run-8BZgjM.' + args[0], ...args.slice(1))
    case 'setup':
      if (source) setupFrontend()
      break
    case 'start':
      if (source && newer('dist/index.html', [
        'package-lock.json', 'models/manifest.json', ...readdirSync('web', {recursive: true}).map(f => join('web', f))
      ])) build()
      if (!existsSync('dist/index.html')) throw Error('缺少 dist/index.html，请从源码重新构建')
      if ([manifest.pose.file, manifest.pose.archive].some(f => existsSync(join('models', f)))) py('yoyo.py', 'models', '--check')
      else console.warn('未安装推理模型，可播放和导入回放。视频解析需要 models/ 下的权重。')
      py('-m', 'uvicorn', 'server:app', '--host', '127.0.0.1', '--port', '8765', ...args)
      break
    case 'test':
      if (args.length === 2 && args[0] === '-p') {
        py('-m', 'unittest', 'discover', '-s', 'tests', ...args)
        break
      }
      if (args.length) throw Error('指定 Python 测试文件请使用 test -p test_name.py')
      setupFrontend()
      py('-m', 'unittest', 'discover', '-s', 'tests')
      run(process.execPath, ['--test', ...readdirSync('tests').filter(f => f.endsWith('.test.js')).map(f => join('tests', f))])
      break
    case 'package':
      build()
      py('package_release.py', ...args)
      break
    default:
      if (!command || command === '--help') {
        console.log('node yoyo.mjs setup | start | build | test | package | scratch | observe | diagnose | review | quality')
      }
      if (scripts.has(command)) py(scripts.get(command), ...args)
      else py('yoyo.py', command ?? '--help', ...args)
  }
}

process.chdir(root)
try {
  main()
} catch (error) {
  console.error(error.message)
  process.exitCode = 1
}
