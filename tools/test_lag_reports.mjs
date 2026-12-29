// 使用实际 PerformanceLog 和 LagReporter，模拟帧时钟、网络和焦点，无需启动 WebGL。
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import test from 'node:test'
import { runInNewContext } from 'node:vm'
import { setImmediate as settled } from 'node:timers/promises'

const ts = createRequire(new URL('../client/package.json', import.meta.url))('typescript')
function compile(name) {
  const text = readFileSync(new URL('../client/src/'+name+'.ts', import.meta.url), 'utf8')
  return ts.transpileModule(text, {compilerOptions:{
    module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022,
  }}).outputText
}
const code = compile('performance') + '\n' + compile('lagReports')

function fixture() {
  const sent = [], statuses = [], timers = new Map()
  let now = 10, token = 'secret-session', seq = 0, focused = true, response = 200
  const events = { addEventListener(){}, removeEventListener(){} }
  const document = {
    ...events, hidden:false, hasFocus:()=>focused,
    getElementById:()=>({classList:{toggle(){}}, replaceChildren(){}, appendChild(){}}),
    createElement:()=>({style:{}}),
  }
  const exports = {}
  runInNewContext(code, {
    exports, document, AbortController, performance:{now:()=>now},
    window:{...events, setTimeout(fn,ms){timers.set(++seq,{fn,ms});return seq}, clearTimeout:id=>timers.delete(id)},
    fetch:async (url, options)=>{
      sent.push({url, options, data:JSON.parse(options.body)})
      if(!response) throw new Error('offline')
      return {status:response}
    },
  })
  const reporter = new exports.LagReporter('./api/performance',()=>token, text=>statuses.push(text))
  reporter.configure(true)
  const game = new exports.PerformanceLog({
    info:{render:{calls:30,triangles:200},programs:[]}, domElement:{width:1280,height:720},
    getContext:()=>({getExtension:()=>null}),
  }, {
    room:{mode:'tdm',code:'secret-room'},map:{id:'warehouse'},players:[{name:'secret-player'}],
    rules:{tickRate:30,snapshotRate:20},round:{state:'playing'},
  }, reporter, {smooth:true})
  function frame(dt, {active=true, ping=.05, snapshot=true, server=34, pong=true}={}) {
    now += dt
    if (pong && dt && (now-10)%2000===0) game.pong(now-ping*1000)
    if(snapshot) game.snapshot(now/1000)
    game.serverTick({hz:30,workMs:3,gapMs:server,other:'secret-field'})
    game.begin(now,active,false,2,'playing',ping)
    game.beforeDraw()
    game.afterDraw()
  }
  function seconds(count, flags={}, dt=20) {
    for(let i=0;i<count*1000/dt;i++)frame(dt,flags)
  }
  frame(0)
  game.mark('hurt')
  return {sent, statuses, timers, reporter, game, document, frame, seconds,
    setFocus:value=>{focused=value}, setToken:value=>{token=value}, respond:value=>{response=value}}
}

function incident() {
  const f=fixture()
  f.seconds(12)
  assert.equal(f.sent.length,0)
  f.frame(180)
  f.seconds(1)
  return f
}

if (process.argv.includes('--sample')) {
  // 供仅使用临时存档的端到端校验读取。不输出鉴权头。
  process.stdout.write(JSON.stringify(incident().sent[0].data))
} else {
  test('帧停顿触发最近十条指标，身份、事件和操作记录留在客户端',async()=>{
    const f=incident()
    assert.equal(f.sent.length,1)
    const {url,options,data}=f.sent[0]
    assert.equal(url,'./api/performance')
    assert.equal(options.headers.Authorization,'Bearer secret-session')
    assert.equal(data.reason,'stall')
    assert.equal(data.samples.length,10)
    assert.equal(data.samples.at(-1).gapMs,180)
    assert.equal(data.samples.at(-1).gpuMs,null)
    assert.ok(options.body.length<24*1024)
    assert.doesNotMatch(options.body,/secret|token|events|inputEvents|startedAt|hurt|hint/i)
    assert.match(f.game.json(),/hurt/)
    await settled()
    assert.match(f.statuses.at(-1),/已上传/)
    f.seconds(58,{},40)
    assert.equal(f.sent.length,1)
    f.seconds(3,{},40)
    assert.equal(f.sent.length,2)
  })
  test('连续低帧、高延迟、缺少快照、服务端更新延迟分别归类',()=>{
    for(const [reason,options,dt] of [['fps',{},40],['rtt',{ping:.25},20],
      ['snapshot',{snapshot:false},20],['server',{server:190},20]]){
      const f=fixture()
      if(reason==='fps'||reason==='rtt'){
        f.seconds(reason==='rtt'?5:2,options,dt)
        assert.equal(f.sent.length,0)
      }
      f.seconds(1,options,dt)
      assert.equal(f.sent[0]?.data.reason,reason)
    }
  })
  test('仅平滑值偏高或收到暂停前发出的回包不会触发网络报告',()=>{
    const f=fixture()
    f.seconds(5,{ping:.3})
    f.frame(1000,{active:false})
    f.frame(1000)
    f.game.pong(1000)
    f.seconds(10,{ping:.3,pong:false})
    assert.equal(f.sent.length,0)
  })
  test('切后台、失焦、解锁后不拼接慢帧，暂停前后低帧计数独立',()=>{
    const f=fixture()
    f.seconds(2,{},40)
    f.document.hidden=true
    f.frame(3000)
    f.document.hidden=false
    f.frame(2000)
    f.seconds(1,{},40)
    f.setFocus(false)
    f.frame(2000)
    f.setFocus(true)
    f.frame(3000)
    f.seconds(1)
    f.frame(1000,{active:false})
    f.frame(10000)
    f.seconds(3)
    assert.equal(f.sent.length,0)
  })
  test('未登录和关闭上报时只保留本机日志',()=>{
    const f=fixture()
    f.setToken('')
    f.seconds(4,{},40)
    f.setToken('secret-session')
    f.reporter.configure(false)
    f.frame(1100)
    f.seconds(3,{},40)
    assert.equal(f.sent.length,0)
    assert.ok(JSON.parse(f.game.json()).samples.length>=7)
  })
  test('断网仅重试两次，关闭即取消，拒绝请求不会重试',async()=>{
    for(const status of [0,503,401,429]){
      const f=fixture()
      f.respond(status)
      f.frame(1200)
      await settled()
      for(const [id,timer] of f.timers){
        f.timers.delete(id)
        timer.fn()
        await settled()
        assert.ok(f.sent.length<=3)
      }
      assert.equal(f.sent.length,status===0||status===503?3:1)
    }
    const f=fixture()
    f.respond(503)
    f.frame(1200)
    await settled()
    assert.equal(f.timers.size,1)
    f.reporter.configure(false)
    assert.equal(f.timers.size,0)
  })
}
