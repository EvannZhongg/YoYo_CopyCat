import {spawn} from 'node:child_process'
import {readdirSync} from 'node:fs'
import {availableParallelism} from 'node:os'
import {join} from 'node:path'
import {parseArgs} from 'node:util'

const defaultJobs = Math.min(4, availableParallelism())
const defaultTimeout = 600
const recordingFiles = [
  ['test_calibration.py', 'test_motion.py'],
  ['test_offstring_calibration.py']
]

function positiveInteger(value, flag, max = Number.MAX_SAFE_INTEGER) {
  const n = Number(value)
  if (!Number.isSafeInteger(n) || n < 1 || n > max) throw Error(`${flag} 需要 1 到 ${max} 之间的整数`)
  return n
}

export function testOptions(args) {
  const {values} = parseArgs({args, options: {
    pattern: {type: 'string', short: 'p'},
    jobs: {type: 'string', short: 'j'},
    timeout: {type: 'string'},
    durations: {type: 'boolean'},
    help: {type: 'boolean', short: 'h'}
  }})
  if (values.help) {
    console.log(`node yoyo.mjs test [-p Python文件模式] [-j 并发数] [--timeout 秒] [--durations]
默认最多 ${defaultJobs} 个测试进程，每组测试限时 ${defaultTimeout} 秒。`)
    return
  }
  return {
    pattern: values.pattern,
    jobs: positiveInteger(values.jobs ?? defaultJobs, '--jobs'),
    timeout: positiveInteger(values.timeout ?? defaultTimeout, '--timeout', 2_147_478),
    durations: values.durations
  }
}

function execute({name, program, args, env, grace = 0}, timeout) {
  const start = performance.now()
  return new Promise(resolve => {
    const child = spawn(program, args, {env, stdio: ['ignore', 'pipe', 'pipe']})
    let output = ''
    let killed = false
    for (const stream of [child.stdout, child.stderr]) {
      stream.setEncoding('utf8').on('data', chunk => { output += chunk })
    }
    child.on('error', error => { output += `${error.message}\n` })
    const timer = setTimeout(() => {
      killed = child.kill()
      if (killed) {
        child.stdout.destroy()
        child.stderr.destroy()
      }
    }, (timeout + grace) * 1000)
    child.once('close', (code, signal) => {
      clearTimeout(timer)
      const timedOut = killed || (grace && code !== 0 && /^Timeout \(/m.test(output))
      resolve({name, output, seconds: (performance.now() - start) / 1000,
        failure: timedOut ? `超时（${timeout} 秒）` : signal ?? (code === 0 ? null : `退出码 ${code ?? 1}`)})
    })
  })
}

export async function runTests(python, {pattern, jobs, timeout, durations}) {
  const files = readdirSync('tests').sort()
  const start = performance.now()
  const env = {OPENBLAS_NUM_THREADS: '1', OMP_NUM_THREADS: '1', MKL_NUM_THREADS: '1',
    VECLIB_MAXIMUM_THREADS: '1', ...process.env}
  // The Python watchdog exits from inside the venv interpreter. Allow its
  // traceback to arrive before the outer watchdog terminates the launcher.
  const pythonSuite = (name, args) => ({name, program: python, env, grace: 5,
    args: ['-X', 'utf8', '-u', join('tests', 'run_suite.py'), '--timeout', String(timeout),
      ...(durations ? ['--durations'] : []), ...args]})
  const regularFiles = files.filter(f => /^test_.*\.py$/.test(f) && !recordingFiles.flat().includes(f))
  const groups = Array.from({length: 4}, (_, i) => regularFiles.filter((_, j) => j % 4 === i))
  const queue = pattern === undefined ? [
    ...recordingFiles.map(group => group.filter(name => files.includes(name))).filter(group => group.length)
      .map(group => pythonSuite(group.join(', '), group)),
    {name: 'JavaScript', program: process.execPath,
      args: ['--test', '--experimental-test-isolation=none', `--test-reporter=${durations ? 'spec' : 'dot'}`,
        ...files.filter(f => f.endsWith('.test.js')).map(f => join('tests', f))]},
    ...groups.filter(group => group.length).map((group, i) => pythonSuite(`Python ${i + 1}`, group))
  ] : [pythonSuite(pattern, ['-p', pattern])]
  const results = []
  const workers = Math.min(jobs, queue.length)
  console.log(`运行 ${queue.length} 个测试任务，并发 ${workers}，单任务限时 ${timeout} 秒`)
  await Promise.all(Array.from({length: workers}, async () => {
    while (queue.length) {
      const task = queue.shift()
      console.log(`开始 ${task.name}`)
      const result = await execute(task, timeout)
      results.push(result)
      const {name, output, seconds, failure} = result
      const summary = output.match(/^Ran .* tests? .*$/m)?.[0]
      console.log(`${failure ?? '通过'} ${name} (${seconds.toFixed(2)} s)${summary ? ` · ${summary}` : ''}`)
      if (failure || durations || pattern !== undefined || name === 'JavaScript') {
        console.log(output.trimEnd())
      } else {
        for (const line of output.split('\n').filter(line => line.includes(' ... skipped '))) console.log(line.trimEnd())
      }
    }
  }))
  if (durations) {
    console.log('耗时最长的测试任务')
    for (const {name, seconds} of results.sort((a, b) => b.seconds - a.seconds).slice(0, 8)) {
      console.log(`  ${seconds.toFixed(2)} s  ${name}`)
    }
  }
  const failed = results.filter(({failure}) => failure)
  console.log(`完成 ${results.length} 个测试任务，失败 ${failed.length}，总耗时 ${((performance.now() - start) / 1000).toFixed(2)} s`)
  return failed.length ? 1 : 0
}
