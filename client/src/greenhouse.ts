// 潮汐温室。建筑构架沿实体窗台布置，玻璃、树冠和风雨全部在客户端合批。
import * as THREE from 'three'

type Pt = [number, number, number]
type Time = { value: number }
type Box = (x:number, y:number, z:number, w:number, h:number, d:number,
            color:string, type?:'paint'|'neon', yaw?:number) => void
type Beam = (a:Pt, b:Pt, w:number, color:string, type?:'paint'|'neon') => void
type Sign = (x:number, y:number, z:number, w:number, code:string, name:string, color:string, yaw?:number) => void

const TAU = Math.PI * 2
const STEEL = '#365468', ENAMEL = '#bad8cf', MINT = '#69ffdc'

export function addGreenhouse(group: THREE.Group, time: Time, rand: () => number,
                              box: Box, beam: Beam, sign: Sign, rotors: THREE.Object3D[]): void {
  // 沿方形外墙向内收至椭圆天窗。留出破碎的顶部，在玻璃两边共用边线和雨水坐标。
  const panes: number[] = []
  const panel = (a: Pt, b: Pt, c: Pt, d: Pt) => panes.push(...a,...b,...c, ...a,...c,...d)
  const ring = (i: number, j: number): Pt => {
    const r = TAU * i / 32
    const x = Math.cos(r), z = Math.sin(r)
    const m = 1/Math.max(Math.abs(x), Math.abs(z))
    const t = j / 5
    return [x*((1-t)*m*21.8+4*t), 8.1 + 6.7*Math.sin(t*1.4), z*((1-t)*m*17.8+3*t)+3*t]
  }
  for (let i=0; i<32; i++) {
    const a = ring(i,0), b = ring(i+1,0)
    const end: Pt = [a[0], 0.85, a[2]]
    panel(end, a, b, [b[0],0.85,b[2]])
    beam(end, a, i%2 ? 0.11 : 0.24, STEEL)
    for (const y of [0.88, 5.85, 8.1]) beam([a[0],y,a[2]], [b[0],y,b[2]], y===8.1 ? 0.35 : 0.13, STEEL)
    if (!(i%2)) {
      const brace: Pt = [a[0], 5.4, a[2]]
      beam(brace, ring(i,1), 0.15, ENAMEL)
      beam([a[0]*0.992,2.3,a[2]*0.992], [a[0]*0.992,5.4,a[2]*0.992], 0.064, MINT, 'neon')
    }
    for (let j=0; j<5; j++) {
      const p = ring(i,j), q = ring(i,j+1), r = ring(i+1,j+1), s = ring(i+1,j)
      beam(p, q, i%2 ? 0.08 : 0.175, STEEL)
      beam(q, r, j===4 ? 0.25 : 0.075, STEEL)
      if (j===4 && i%3) {
        panes.push(...p, ...s, q[0]+rand(), q[1]-0.68, q[2])
        continue
      }
      if (!(i%4)) beam([p[0],p[1]-0.1,p[2]], [q[0],q[1]-0.1,q[2]], 0.055, MINT, 'neon')
      panel(p, q, r, s)
    }
  }
  addGlass(group, time, panes)

  for (const side of [-1,1]) {
    const cyan = side < 0, color = cyan ? '#34efe8' : '#ffac41'
    const x = side * 14, code = cyan ? 'A' : 'B', name = cyan ? '海水泵站' : '育苗温床'
    for (const z of [-6.6,3.8]) {
      const yaw = z < 0 ? Math.PI : 0
      sign(x, 6.86, z + Math.cos(yaw)*0.09, 5.7, code, name, color, yaw)
      box(x,6.86,z,5.86,1.58,0.15,STEEL)
      for (let i=-2;i<=2;i++) box(x+i*1.04,6.86,z-Math.cos(yaw)*0.09,0.88,0.13,0.056,color,'neon')
      for (const dx of [-2.3,2.3]) box(x+dx,8.88,z,0.062,2.64,0.062,STEEL)
    }
    for (const dx of [-1.46,1.46]) {
      beam([x+dx,2.69,4],[x+dx,0.08,9.5],0.085,color,'neon')
    }
    box(5.5*side,2.55,-0.585,10.9,0.12,0.06,color,'neon')
    box(5.5*side,2.55,-3.815,10.9,0.12,0.06,color,'neon')
    box(15.3*side,2.55,4,8.5,0.22,0.04,STEEL)
    box(15.3*side,2.55,4.04,8.5,0.08,0.03,color,'neon')
    if (cyan) for (const y of [0.25,0.58]) box(0,y,2.9,6.62,0.05,4.62, y>0.5 ? MINT : STEEL, 'neon')
    for (let k=0;k<4;k++) {
      const y = 2.84+k*0.8
      box(side*17.3,y,-0.325,1.48,0.09,4.02,STEEL)
      box(side*17.3,y+0.06,-0.325,1.46,0.04,4.05,color,'neon')
    }
    // 窗外水幕后的设备和育苗灯形成暖冷分区。
    for (let k=-3;k<=3;k++) {
      const z = k * 4.55
      box(side*23,1.9,z,1.15,3.8,3.98,STEEL)
      for (let j=0;j<3;j++) {
        box(side*22.7,1.46+j*1.55,z,1.52,0.17,4.46,ENAMEL)
        box(side*22.7,1.35+j*1.55,z,1.51,0.1,4.14,color,'neon')
      }
    }
    for (const z of [-5,-1.2,2.6]) {
      const rotor = new THREE.Group()
      const grille = new THREE.Mesh(new THREE.TorusGeometry(1.32,0.115,6,24),
        new THREE.MeshBasicMaterial({color: '#53ffe3'}))
      rotor.add(grille)
      const fan = new THREE.InstancedMesh(new THREE.BoxGeometry(1.75,0.29,0.14),
        new THREE.MeshStandardMaterial({color: STEEL}), 4)
      for (let k=0; k<4; k++) fan.setMatrixAt(k,new THREE.Matrix4().makeRotationZ(k*TAU/8))
      fan.scale.setScalar(1.36)
      rotors.push(fan)
      rotor.add(fan)
      rotor.position.set(-21.75,4.15,z+side*8)
      rotor.rotation.y = Math.PI/2
      group.add(rotor)
    }
  }
  sign(0,1.02,12.22,3.15,'C','树岛入口',MINT)
  sign(0,0.99,-9.52,3.15,'C','树岛入口',MINT,Math.PI)
  addGarden(group,time,rand)
}

function addGlass(parent: THREE.Group, time: Time, panes: number[]): void {
  const glass = new THREE.BufferGeometry()
  glass.setAttribute('position', new THREE.Float32BufferAttribute(panes,3))
  const mat = new THREE.ShaderMaterial({
    side: THREE.DoubleSide, uniforms: {time}, transparent: true, depthWrite: false,
    vertexShader: `
      varying vec3 p;
      void main() {
        p = position;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.);
      }`,
    fragmentShader: `
      varying vec3 p;
      uniform float time;
      void main() {
        vec3 v = normalize(cameraPosition-p);
        vec3 n = normalize(cross(dFdx(p),dFdy(p)));
        float rim = pow(1.-abs(dot(n,v)), 2.);
        vec2 uv = vec2((abs(n.x)>.8?p.z:p.x)*11.,(p.y+p.z*.15)*.46);
        float seed = fract(sin(floor(uv.x)*231.17)*3457.31);
        float trail = fract(uv.y + seed + time * (.63 + seed*.52));
        float rain = (1.-smoothstep(0.,.08,abs(fract(uv.x)-.5))) * (1.-smoothstep(0.,.44,trail));
        float opacity = .095+rim*.28+rain*.58;
        gl_FragColor = vec4(mix(vec3(.04,.29,.38),vec3(.64,.94,1.),rain), opacity);
        #include <colorspace_fragment>
      }`,
  })
  mat.forceSinglePass = true
  parent.add(new THREE.Mesh(glass,mat))
}

// 树冠高于可达层，根系藏于实体花池。枝干共用一组实例，所有叶片一次绘制。
function addGarden(parent: THREE.Group, time: Time, rand: () => number): void {
  const vertices: number[] = [], colors: number[] = [], index: number[] = []
  const branches: THREE.Matrix4[] = []
  const branch = (base: Pt, tip: Pt, radius: number) => {
    const start = new THREE.Vector3(...base), end = new THREE.Vector3(...tip)
    const dir = end.clone().sub(start)
    const size = new THREE.Vector3(radius, dir.length()+radius*0.18, radius)
    const rot = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0,1,0),dir.normalize())
    branches.push(new THREE.Matrix4().compose(start.lerp(end,0.5),rot,size))
  }
  const leaf = (pt: Pt, angle: number, length: number, rise: number, tint: string) => {
    const base = vertices.length / 3
    const dx = Math.sin(angle), dz = Math.cos(angle)
    const c = new THREE.Color(tint).multiplyScalar(0.7+rand()*0.5)
    const blade = (s: number, y: number, w: number, k: number) => {
      vertices.push(pt[0]+(dx*s+dz*w)*length, pt[1]+y*length, pt[2]+(dz*s-dx*w)*length)
      colors.push(c.r*k,c.g*k,c.b*k)
    }
    blade(0,0,0,0.28)
    blade(0.46,0.18+rise*0.53,-0.195,0.7)
    blade(0.58,0.25+rise*0.55,0,1.15)
    blade(0.46,0.19+rise*0.53,0.195,0.85)
    blade(1,rise,0,1)
    index.push(base,base+2,base+1,base,base+3,base+2,base+1,base+2,base+4,base+2,base+3,base+4)
  }
  const greens = ['#45985e','#0b6c5c','#a5d953','#248f68','#68b84a','#2f9b89']
  const tuft = (p: Pt, scale: number, bloom = false) => {
    for (let i=0;i<12;i++) {
      const color = bloom ? (i<6 ? '#ff4d48' : '#ffae46') : greens[Math.floor(rand()*greens.length)]
      leaf(p,TAU*i/12+rand()*0.4,scale*(0.48+rand()*0.59),i*0.096-0.24,color)
    }
  }
  const center = (angle: number, r: number, y: number): Pt =>
    [Math.sin(angle)*r, y, 3.1+Math.cos(angle)*r]
  for (let i=0;i<22;i++) {
    const a = i*TAU/22
    const base = center(a,1.27,0.72)
    const elbow = center(a+0.69,1.28,4.1+rand()*2)
    const mid = center(a+0.32,1.27,2.1+rand())
    const root: Pt = [Math.sin(a)*1.64,0.75,3.1+Math.cos(a)*1.57]
    branch(base, mid,0.32+rand()*0.19)
    branch(root,mid,0.28+rand()*0.14)
    branch(mid,elbow,0.34+rand()*0.1)
    if (i%3===1) {
      for (let j=0;j<19;j++) {
        const yaw = a+j*0.08
        leaf(center(yaw,1.54,1.1+j*0.3),yaw+1.2*Math.cos(j*1.8),0.52+rand()*0.27,0.3,'#569754')
      }
    }
    const knee = center(a+0.27,2+rand()*1.3,6.3+rand()*1.3)
    branch(elbow,knee,0.33)
    if (i%4===0) {
      const fork = center(a+0.45,2.95,11.1)
      branch(knee,fork,0.3)
      branch(fork,center(a+0.37,3.4,15.8),0.21)
      for (let k=0;k<18;k++) tuft(center(a+0.45+rand()*0.66,2+rand()*2.8,10.3+rand()*2.6),1.4+rand())
    }
    for (let j=0;j<3;j++) {
      const yaw = a+rand()*0.68
      const radius = 4+rand()*3.3
      const height = 6.6+rand()*2.8
      const tip = center(yaw,radius,height)
      branch(knee,tip,0.2)
      for (let k=0;k<6;k++) {
        tuft(center(yaw+rand()*0.26,radius+rand()*0.96,height+rand()*0.7),1.4+rand()*0.9,k===4 && i%3===0)
      }
      if (j===0) {
        const y = 5.25+rand()*1.5
        branch(tip,center(yaw,radius,y),0.034)
        for (let k=0;k<9;k++) leaf(center(yaw,radius,y+k*(height-y)/9),k*2.4,0.32,-0.52,'#56a56e')
      }
    }
  }
  for (let i=0;i<92;i++) {
    const a = i*TAU/92
    const p: Pt = [2.48*Math.cos(a),0.73,2.9+Math.sin(a)*1.82]
    tuft(p,0.46+rand()*0.32,i%11===0)
  }
  for (let i=0; i<108; i++) {
    tuft([21.72,1.54+1.55*(i%3),i/3-17.6],0.79,i%13===0)
  }
  const wood = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.63,1,1,8),
    new THREE.MeshStandardMaterial({color: '#694332',roughness:0.94}),branches.length)
  branches.forEach((m,i)=>wood.setMatrixAt(i,m))
  wood.castShadow = wood.receiveShadow = true
  parent.add(wood)
  const geo = new THREE.BufferGeometry()
  geo.setAttribute('position',new THREE.Float32BufferAttribute(vertices,3))
  geo.setAttribute('color',new THREE.Float32BufferAttribute(colors,3))
  geo.setIndex(index)
  geo.computeVertexNormals()
  const mat = new THREE.MeshLambertMaterial({vertexColors:true, side:THREE.DoubleSide})
  mat.onBeforeCompile = shader => {
    shader.uniforms.wind = time
    shader.vertexShader = 'uniform float wind;\n'+shader.vertexShader.replace('#include <begin_vertex>', `
      vec3 transformed = position;
      transformed.x += .115 * sin(wind * 1.62 + position.z * 1.8 + position.x * .6) * smoothstep(4.,9.,position.y);
    `)
  }
  const crown = new THREE.Mesh(geo,mat)
  crown.receiveShadow = crown.castShadow = true
  parent.add(crown)
}

