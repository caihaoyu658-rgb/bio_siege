// node tools/test_controller.mjs，直接测试客户端移动代码，无需启动浏览器或服务端。
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import test from 'node:test'

const client = createRequire(new URL('../client/package.json', import.meta.url))
const ts = client('typescript')
const read = path => readFileSync(new URL(path, import.meta.url), 'utf8')
const { outputText } = ts.transpileModule(read('../client/src/controller.ts'), {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext },
})
const { Controller } = await import('data:text/javascript;base64,' + Buffer.from(outputText).toString('base64'))
const rules = JSON.parse(read('../shared/rules.json'))
const { radius, height, crouchHeight } = rules.player
const body = { x: 0, y: 0, z: 0, crouch: false }
const tolerance = 0.003

function player(leftWall = -Infinity) {
  const world = {
    data: { bounds: { min: [-50, 0, -50] } },
    boxFree: x0 => x0 >= leftWall,
    overlaps(x0, y0, z0, x1, y1, z1, visit) {
      if (x0 < leftWall) visit(leftWall - 1, 0, -50, leftWall, 10, 50)
    },
    groundTop: (x0, z0, x1, z1, low, high) => low <= 0 && high >= 0 ? 0 : null,
  }
  const p = new Controller(world, rules)
  p.teleport(0, 0, 2, 0)
  return p
}

function move(p, frames, input = {}, bodies = [body]) {
  const keys = { forward: 0, right: 0, jump: false, crouch: false, ...input }
  for (let i = 0; i < frames; i++) {
    p.update(1 / 60, keys, i / 60, bodies)
    for (const q of bodies) {
      const top = q.y + (q.crouch ? crouchHeight : height)
      if (p.y >= top - tolerance || p.y + p.height <= q.y + tolerance) continue
      assert.ok(Math.hypot(p.x - q.x, p.z - q.z) >= 2 * radius - tolerance, '人物重叠')
    }
  }
}

test('绯隼瞬移取当前按键的世界方向，斜走归一化，松键后忽略惯性', () => {
  const p = player()
  move(p, 4, { right: 1 })
  assert.ok(p.vx > 0)
  assert.equal(p.wishX, 1)
  p.yaw = Math.PI / 2
  move(p, 1, { forward: -1, right: 1 })
  assert.ok(Math.abs(p.wishX - Math.SQRT1_2) < 1e-6)
  assert.ok(Math.abs(p.wishZ + Math.SQRT1_2) < 1e-6)
  p.update(.001, { forward: 0, right: 0, jump: false, crouch: false }, .1)
  assert.deepEqual([p.wishX, p.wishZ], [0, 0])
  assert.ok(p.horizontalSpeed > 0)
})

test('绯隼的小幅瞬移不平滑，不清空视角、空中速度和蹲姿', () => {
  const p = player()
  Object.assign(p, {vx: -2, vy: 1, vz: 3, pitch: .3, yaw: .9})
  p.correct(.1, -.01, 2, false, true, true)
  assert.deepEqual([p.viewX,p.viewZ], [.1,2])
  assert.deepEqual([p.vx,p.vy,p.vz,p.pitch,p.yaw], [-2,1,3,.3,.9])
  assert.equal(p.onGround, false)
  assert.equal(p.crouching, true)
})

test('迎面停下，斜向可以绕过', () => {
  const p = player()
  move(p, 45, { forward: 1 })
  assert.ok(Math.abs(p.z - 2 * radius) < 0.02)
  move(p, 45, { forward: 1, right: 1 })
  assert.ok(p.x > 2 * radius && p.z < 0)
})

test('贴墙遇人不会被挤进墙', () => {
  const p = player(-radius)
  move(p, 45, { forward: 1 }, [{ ...body, x: radius }])
  assert.ok(p.x >= -tolerance)
})

test('高速击退一帧跨过整个人时仍会被挡住', () => {
  const p = player()
  p.impulse(0, 0, -60, 0)
  p.update(0.05, { forward: 0, right: 0, jump: false, crouch: false }, 0.05, [body])
  assert.ok(Math.abs(p.z - 2 * radius) < 0.02)
})

test('从上方落到站姿或蹲姿角色头上，支撑消失后落回地面', () => {
  for (const crouch of [false, true]) {
    const p = player()
    p.teleport(0, 3, 0, 0)
    move(p, 60, {}, [{ ...body, crouch }])
    assert.ok(p.onGround && Math.abs(p.y - (crouch ? crouchHeight : height)) < tolerance)
    move(p, 60, {}, [])
    assert.ok(p.onGround && Math.abs(p.y) < tolerance)
  }
})

test('起跳受头顶角色阻挡', () => {
  const p = player()
  p.teleport(0, 0, 0, 0)
  const above = [{ ...body, y: height + 0.3 }]
  move(p, 1, { jump: true }, above)
  assert.ok(p.y > 0)
  move(p, 30, {}, above)
  assert.ok(p.onGround)
})

test('头上有人时保持蹲姿，离开后可站起', () => {
  const p = player()
  p.teleport(0, 0, 0, 0)
  move(p, 1, { crouch: true }, [])
  move(p, 5, {}, [{ ...body, y: crouchHeight }])
  assert.ok(p.crouching)
  move(p, 1, {}, [])
  assert.ok(!p.crouching)
})

const idle = { forward: 0, right: 0, jump: false, crouch: false }
const rates = [30,60,120,144]

test('四档帧率起跳、落点和滑行一致，掉帧时最多补 8 步', () => {
  const peaks = [], end = []
  for (const hz of rates) {
    const p = player()
    let peak = 0, landings = 0
    for (let i=0; i<hz; i++) {
      p.update(1/hz, {...idle,jump: i===0 || i===Math.floor(hz/5), forward:1}, i/hz)
      peak = Math.max(p.y,peak)
      if (p.landed) landings++
    }
    assert.equal(landings,1)
    assert.ok(p.onGround)
    peaks.push(peak)
    end.push(p.z)
    p.update(0.5,idle,1.5)
    assert.equal(p.physicsSteps,8)
  }
  assert.ok(Math.max(...peaks)-Math.min(...peaks) < 0.02, peaks.join(','))
  assert.ok(Math.max(...end)-Math.min(...end) < 0.001)
})

test('高刷下短按起跳和落地缓冲，仅在有支撑时起跳', () => {
  const p = player()
  p.update(1/240,{...idle,jump:true},1/240)
  assert.equal(p.physicsSteps,0)
  p.update(1/240,idle,2/240)
  assert.ok(p.y>0 && p.vy>0)
  let requested = false
  for (let i=2; i<=90; i++) {
    const jump = !requested && p.vy < 0 && p.y < 0.25
    p.update(1/120,{...idle,jump},i/120)
    requested ||= jump
    if (jump) assert.ok(p.vy<0)
  }
  assert.ok(requested && p.y > 0 && p.vy > 0)
})

test('小幅纠偏只缓动镜头，重生和大幅纠偏立即对齐', () => {
  const p = player()
  p.correct(0.1,0,2,true,false)
  assert.equal(p.x,0.1)
  assert.ok(Math.abs(p.viewX) < 1e-6)
  move(p,30,{},[])
  assert.ok(Math.abs(p.viewX - 0.1) < 0.0001)
  p.correct(2,1,3,true,false)
  assert.equal(p.viewX,2)
  assert.equal(p.eyeY,1+rules.player.eye)
  p.teleport(0,0,-3,0)
  assert.equal(p.viewZ,-3)
})

// 直接打包并调用 World 的碰撞索引、支撑和墙体查询，无需创建 WebGL 上下文。
const { outputFiles } = client('esbuild').buildSync({
  entryPoints: [client.resolve('./src/world.ts')], bundle: true, write:false,
  format:'esm', platform:'node', target:'es2022',
})
const { World } = await import('data:text/javascript;base64,'+Buffer.from(outputFiles[0].contents).toString('base64'))
function collisionWorld(data) {
  const {min,max} = data.bounds
  const world = Object.assign(Object.create(World.prototype),{
    data, solid:[], blocksBullet:[], grid:new Map(), scratch:[], stamp:new Map(), stampId:0,
    gx0:min[0], gz0:min[2], nx:Math.ceil((max[0]-min[0])/4), nz:Math.ceil((max[2]-min[2])/4),
  })
  world.buildCollision()
  return world
}

for (const id of ['solstice','warehouse','lab','dock','greenhouse']) {
  test(id+' 守点、平台边缘和接缝四档帧率静止 30 秒', () => {
    const data = JSON.parse(read('../shared/maps/'+id+'.json'))
    const world = collisionWorld(data)
    const spots = [...data.holds]
    const safe = (x,y,z) => world.boxFree(x-radius,y+0.002,z-radius,x+radius,y+height,z+radius)
    // 再取悬边 0.5 毫米仍有支撑的四个位置，以及同高实体的拼接线。
    const boxes = data.boxes.filter(b => !b[7] && b[4]>0 && b[4]<8 && b[3]-b[0]>1 && b[5]-b[2]>1)
    const edges = [], seams = []
    for (const [x0,,z0,x1,y,z1] of boxes) {
      const z=(z0+z1)/2, x=(x0+x1)/2
      if (safe(x1+radius-0.0005,y,z)) edges.push([x1+radius-0.0005,y,z])
      if (safe(x,y,z1+radius-0.0005)) edges.push([x,y,z1+radius-0.0005])
      for (const b of boxes) {
        if (b[4]!==y) continue
        if (x1===b[0] && b[2]<z && z<b[5] && safe(x1,y,z)) seams.push([x1,y,z])
        if (z1===b[2] && b[0]<x && x<b[3] && safe(x,y,z1)) seams.push([x,y,z1])
      }
    }
    assert.ok(edges.length)
    spots.push(...edges.slice(0,4),...seams.slice(0,4))
    for (const [x,y,z] of spots) {
      for (const hz of rates) {
        const p = new Controller(world,rules)
        p.teleport(x,y,z,0)
        for (let i=0;i<hz*30;i++) {
          p.update(1/hz,idle,i/hz)
          if (!p.onGround || p.landed || Math.abs(p.y-y)>=0.001) {
            assert.fail([id,hz,i,x,y,z,p.y,p.onGround].join(' '))
          }
        }
      }
    }
  })
}

test('潮汐温室两翼阶梯持续跑动无腾空、两端连桥可通行', () => {
  const world = collisionWorld(JSON.parse(read('../shared/maps/greenhouse.json')))
  for (const hz of rates) for (const side of [-1,1]) {
    const p = new Controller(world,rules)
    // 两翼从 x=±15.8 沿 X 轴上楼，x=±11 接入中央花廊。连续跑过接缝。
    p.teleport(side*17.5,0,0,0)
    for (let i=1;i<=hz*7;i++) {
      const y = p.y
      p.update(1/hz,{...idle,right:-side},i/hz)
      assert.ok(p.onGround && p.y >= y && p.y-y <= rules.player.stepHeight)
      if (p.x*side <= 11) assert.equal(p.y,3)
      if (p.x*side < -10.5) break
    }
    assert.ok(p.x*side < -10.5)
  }
})

