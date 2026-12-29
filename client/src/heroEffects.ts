// 英雄技能共用一套可复用的几何。角色位置使用渲染帧的实际坐标，
// 这样冲刺被墙或其他玩家截停时，拖尾也会停在碰撞点。
import * as T from 'three'

interface Body { x:number; y:number; z:number; yaw:number }
type Role = 'guardian' | 'dash' | 'overdrive' | 'falcon'
const tau = Math.PI * 2
const ease = (x:number) => 1 - (1 - T.MathUtils.clamp(x,0,1)) ** 3
const bright = 0xfff2ad, amber = 0xff9737, ice = 0xbefaff, cyan = 0x21bcff
const pink = 0xff64d4, violet = 0xaa71ff

// 第一视角保留瞄准区域。环边纹样与世界中的护盾、冰晶和星环同时起落。
const viewFragment = `
varying vec2 screen;
uniform float t, aspect, pulse, alpha, kind;
float hash(float n) { return fract(sin(n*41.465)*2454.658); }
float line(float x, float width) { return 1.-smoothstep(.0,width,abs(x)); }
float hex(vec2 p) {
  const vec2 cell=vec2(1.,1.73205);
  vec2 a=mod(p,cell)-cell*.5, b=mod(p-cell*.5,cell)-cell*.5;
  vec2 q=abs(dot(a,a)<dot(b,b)?a:b);
  return .5-max(q.x,dot(q,vec2(.5,.866025)));
}
void main() {
  vec2 p=screen, q=p*vec2(aspect,1.);
  float r=length(p), edge=smoothstep(.55,1.24,r);
  if(edge<=0.) discard;
  float ang=atan(p.y,p.x);
  vec3 tint;
  float intensity;
  if(kind<.5) {
    float grid=hex(q*4.7+vec2(0.,t*.16));
    float scan=line(r-.89-.16*sin(t*2.+p.y*3.),.14);
    float cells=line(grid,.027)+.34*line(grid,.11);
    float sun=line(r-1.05,.008)+.46*line(r-.97,.006);
    float marks=step(.64,cos(ang*96.+t*1.5))*line(r-1.007,.031);
    tint=mix(vec3(1.,.47,.12),vec3(1.,.93,.54),cells*.64);
    intensity=.21+cells*(.39+scan*.7)+.42*(sun+marks)+pulse*(.74+cells);
  } else if(kind<1.5) {
    float lane=ang*27.;
    float seed=hash(floor(lane));
    float phase=fract(t*(1.4+seed*1.7)+seed*8.);
    float ray=line(fract(lane)-.5,.035+seed*.07)*line(r-.5-phase,.38);
    float streak=pow(max(0.,cos(ang*63.+1.8*sin(ang*24.))),8.);
    float wave=line(r-1.24*t-.43,.07);
    tint=mix(vec3(.08,.66,1.),vec3(.8,1.,1.),ray+wave);
    intensity=.5+ray*1.8+wave*.56+streak*r*.56;
  } else if(kind<2.5) {
    float orbit=r+.11*sin(ang*2.-t*2.1);
    float twin=r-.11*sin(ang*2.-t*2.1);
    float arc=line(orbit-1.06,.013)+line(twin-1.08,.006);
    float core=pow(max(0.,cos(ang*3.-t*3.)),12.)*line(orbit-1.06,.075);
    float nova=pow(max(0.,cos(ang*22.-t)),28.)*line(twin-1.08,.03);
    tint=mix(vec3(.54,.19,1.),vec3(1.,.36,.83),.5+.5*sin(ang*3.-t));
    tint+=vec3(.12,.75,.95)*core;
    intensity=.28+arc*.64+core+nova+.2*line(orbit-1.06,.11);
  } else {
    float x=abs(p.x), y=p.y+.24;
    float vane=y-.52*x+.026*sin(t*3.);
    float feathers=line(fract(vane*6.)-.5,.11)*smoothstep(.72,1.,x);
    float streaks=line(fract(ang*33.)-.5,.075)*smoothstep(.58,1.,r);
    float sweep=line(r-.68-(1.-pulse)*.67,.09);
    tint=mix(vec3(1.,.055,.11),vec3(1.,.83,.36),max(feathers,sweep*pulse));
    intensity=.17+feathers*.52+line(x-.93-.14*y,.008)*.6+pulse*(.48+sweep+streaks);
  }
  gl_FragColor=vec4(tint,alpha*edge*min(1.,intensity));
}`

// 屏障使用球面经纬映射，侧面有菲涅耳高光，受击时一圈波纹向外扩展。
const barrierFragment = `
varying vec2 vUv;
varying vec3 toEye, normalEye;
uniform float t, pulse, alpha;
void main(){
  vec2 cell=vec2(1.,1.73205), p=vUv*vec2(18.,9.)+vec2(t*.26,0.);
  vec2 a=mod(p,cell)-cell*.5,b=mod(p-cell*.5,cell)-cell*.5;
  vec2 q=abs(dot(a,a)<dot(b,b)?a:b);
  float dist=.5-max(q.x,dot(q,vec2(.5,.866025)));
  float lattice=(1.-smoothstep(.0,.035,dist))*smoothstep(.0,.22,min(vUv.y,1.-vUv.y));
  float rim=pow(1.-abs(dot(normalize(toEye),normalize(normalEye))),2.);
  float scan=1.-smoothstep(.0,.085,abs(fract(vUv.y-t*.34)-.5));
  float wave=1.-smoothstep(.0,.1,abs(abs(vUv.y-.5)-.58*(1.-pulse)));
  float light=.025+.76*rim+lattice*(.29+scan*.42)+scan*.068+pulse*(.16+wave*.6);
  gl_FragColor=vec4(mix(vec3(1.,.46,.05),vec3(1.,.94,.56),rim+wave*pulse),
                    alpha*min(1.,light));
}`

// 星核沿球面自转，暗面衬托外沿的日冕，带状星云随观察角度产生视差。
const coreFragment = `
varying vec3 toEye, normalEye, local;
uniform float t, alpha;
void main(){
  vec3 p=normalize(local);
  float horizon=1.-abs(dot(normalize(toEye),normalize(normalEye)));
  float rim=smoothstep(.26,.98,horizon);
  float arc=atan(p.z,p.x)*3.+t*2.4;
  float latitude=p.y+.16*sin(arc+p.y*4.)+.025*sin(arc*5.+t*6.);
  float belt=exp(-abs(latitude)*6.);
  float eddy=.5+.5*cos(arc*3.-latitude*23.+sin(arc*2.+t));
  float sparks=pow(max(0.,sin(p.y*100.+t*4.)*cos(arc*10.)),10.);
  vec3 nebula=mix(vec3(.42,.04,.94),vec3(1.,.07,.54),eddy);
  vec3 tint=vec3(.046,.019,.12)+nebula*(.6*belt+.42*horizon);
  tint+=vec3(.43,.82,1.)*(rim+sparks+pow(belt,6.)*eddy);
  gl_FragColor=vec4(tint,alpha);
}`

// 用实例批量绘制切面冰片、日芒和星屑。相邻三角面明度不同，旋转时轮廓仍清楚。
const prism = new T.OctahedronGeometry()
const tones:number[] = []
for (let i=0; i<prism.attributes.position.count; i++) {
  const shade=[.46,1,.72,.92][Math.floor(i/3)%4]
  tones.push(shade,shade,shade)
}
prism.setAttribute('color', new T.Float32BufferAttribute(tones,3))
const orbit = new T.TorusGeometry(1,.012,5,80)
const globe = new T.SphereGeometry(1,48,24)
const accent = new T.Color()
const dummy = new T.Object3D()

function batch(geometry:T.BufferGeometry, capacity:number, facets=false) {
  const material = new T.MeshBasicMaterial({
    transparent:true, depthWrite:false, toneMapped:false,
    vertexColors:facets, blending:facets ? T.NormalBlending : T.AdditiveBlending,
  })
  const m = new T.InstancedMesh(geometry,material,capacity)
  m.instanceMatrix.setUsage(T.DynamicDrawUsage)
  m.setColorAt(0,accent)
  m.instanceColor!.setUsage(T.DynamicDrawUsage)
  m.count=0
  m.frustumCulled=false
  return m
}

function stamp(m:T.InstancedMesh, color:number, x:number, y:number, z:number,
               w:number, h:number, d:number, rx=0, ry=0, rz=0) {
  dummy.position.set(x,y,z)
  dummy.scale.set(w,h,d)
  dummy.rotation.set(rx,ry,rz,'YXZ')
  dummy.updateMatrix()
  m.setMatrixAt(m.count,dummy.matrix)
  m.setColorAt(m.count++,accent.setHex(color))
}

class Cast {
  readonly group = new T.Group()
  readonly rings = batch(orbit,10)
  readonly shards = batch(prism,112,true)
  readonly shell = new T.Mesh(globe,new T.ShaderMaterial({
    uniforms:{t:{value:0}, alpha:{value:1}, pulse:{value:0}},
    transparent:true, depthWrite:false, blending:T.AdditiveBlending,
    vertexShader:`
      varying vec2 vUv;
      varying vec3 toEye, normalEye;
      void main() {
        vUv=uv;
        vec4 v=modelViewMatrix*vec4(position,1.);
        toEye=-v.xyz;
        normalEye=normalMatrix*normal;
        gl_Position=projectionMatrix*v;
      }`,
    fragmentShader:barrierFragment,
  }))
  readonly core = new T.Mesh(globe,new T.ShaderMaterial({
    uniforms:{t:{value:0},alpha:{value:1}},
    transparent:true, depthWrite:false,
    vertexShader:`
      varying vec3 toEye, normalEye, local;
      void main() {
        local=position;
        vec4 v=modelViewMatrix*vec4(position,1.);
        toEye=-v.xyz;
        normalEye=normalMatrix*normal;
        gl_Position=projectionMatrix*v;
      }`,
    fragmentShader:coreFragment,
  }))
  role!:Role
  body!:Body
  start=0
  duration=0
  hit=-10
  broken=false
  origin=new T.Vector3()
  yaw=0

  constructor(scene:T.Scene) {
    this.shell.position.y=1.02
    this.core.renderOrder=1
    this.shards.renderOrder=2
    this.shell.renderOrder=3
    this.rings.renderOrder=4
    this.group.add(this.shell,this.core,this.rings,this.shards)
    this.group.visible=false
    scene.add(this.group)
  }

  launch(role:Role, body:Body, start:number, duration:number) {
    this.role=role
    this.body=body
    this.start=start
    this.duration=duration
    this.hit=-10
    this.broken=false
    this.origin.set(body.x,body.y,body.z)
    this.yaw=body.yaw
  }

  private solar(t:number, pulse:number, alpha:number, open:number) {
    const scale=open*(1.22+.04*Math.sin(t*4)+.08*pulse)+(this.broken?1-alpha:0)
    this.shell.scale.setScalar(scale)
    const u=this.shell.material.uniforms
    u.t.value=t
    u.pulse.value=pulse
    u.alpha.value=alpha
    // 中心盾与十二片浮动盾徽，受击时整圈外弹。
    for (let i=0;i<12;i++) {
      const a=t*.54+tau*i/12
      const x=scale*Math.sin(a), z=scale*Math.cos(a)
      const y=.88+.15*Math.sin(2*a+t)
      stamp(this.shards,amber,x,y,z,.088,.158,.036,0,a)
      stamp(this.shards,bright,x*1.03,y,z*1.03,.037,.088,.027,0,a)
      stamp(this.shards,bright,x*.91,y+.56,z*.91,.022,.17,.026,.43,a)
    }
    for(const h of [.11,.19,1.87]){
      const r=scale*(h>1?.72:.88)
      stamp(this.rings,h>.15?amber:bright,0,h,0,r,r,r,Math.PI/2)
    }
    const h=2.24+.055*Math.sin(t*3)
    stamp(this.rings,bright,0,h,0,.51,.51,.51,Math.PI/2)
    stamp(this.rings,amber,0,h,0,.57,.57,.57,Math.PI/2)
    for(let i=0;i<24;i++){
      const a=t*.45+i*tau/24
      stamp(this.shards,i%3?amber:bright,.64*Math.sin(a),h,.64*Math.cos(a),
        .036,i%3?.055:.15,.028,Math.PI/2,a)
    }
  }

  private frost(t:number, open:number) {
    // 未收到位置快照时使用起步朝向，之后按插值位移绘制拖痕。
    const dx=this.origin.x-this.body.x, dz=this.origin.z-this.body.z
    const delta=Math.hypot(dx,dz)
    const yaw=delta>.08?Math.atan2(dx,dz):this.yaw
    const distance=Math.min(7,delta)
    const sweep=1-open
    for(const side of [-1,1]){
      for(let i=0;i<9;i++){
        const u=i/8, len=1.05-.42*u, angle=side*(.74+u*.96+sweep*.42)
        const x=side*(.23+open*(.54-.16*u)), y=1.53-u*.69
        const z=.12+u*.23
        const px=x*Math.cos(yaw)+z*Math.sin(yaw), pz=z*Math.cos(yaw)-x*Math.sin(yaw)
        stamp(this.shards,i%2?cyan:ice,px,y,pz,.098,len*open,.069,.3,yaw,-angle)
        stamp(this.shards,0x3794ff,px,y-.04,pz,.044,len*open*.86,.079,.3,yaw,-angle)
      }
      for(let i=0;i<6;i++){
        const x=side*(.37+i*.11), y=.46+i*.19, z=.3+distance*.42
        stamp(this.shards,i%2?ice:cyan,x*Math.cos(yaw)+z*Math.sin(yaw),y,z*Math.cos(yaw)-x*Math.sin(yaw),
          .022,.026,.14+distance*(.32+i*.026),-.035,yaw)
      }
    }
    for(let i=0;i<3;i++){
      const z=distance*i*.48
      const r=(.86+open*.44)*(1-i*.13)
      stamp(this.rings,i%2?ice:cyan,Math.sin(yaw)*z,1,Math.cos(yaw)*z,r,r,r,.06,yaw)
    }
    for(let i=0;i<24;i++){
      const u=(i+.5)/24,z=distance*u,x=(i%2?1:-1)*(.36+.62*Math.sin(7*i+t*5))
      stamp(this.shards,i%3?ice:cyan,x*Math.cos(yaw)+z*Math.sin(yaw),.38+.8*(1+Math.cos(i*6.8+t*4)),
        z*Math.cos(yaw)-x*Math.sin(yaw),.025,.125,.028,t*5+i,yaw+i,.5)
    }
  }

  private falcon(t:number, open:number) {
    // 两侧的绯色长羽由背后斜向上展开，贴着肩甲的金色短羽随呼吸收放。
    const yaw=this.body.yaw, sin=Math.sin(yaw), cos=Math.cos(yaw)
    for (const side of [-1,1]) {
      for (let i=0;i<6;i++) {
        const spread=open*(.92+.08*Math.cos(4*t-i*.4))
        const x=side*(.2+spread*(.33-i*.036)), z=.22+.042*i
        const y=1.57-.122*i+.09*spread, length=(.65-.068*i)*spread
        const xw=x*cos+z*sin, zw=z*cos-x*sin
        const tilt=-side*(.86+.245*i)
        stamp(this.shards,0xd41434,xw,y,zw,.072,length,.048,.36,yaw,tilt)
        stamp(this.shards,i%2?amber:bright,xw,y+.019,zw,.019,length*1.04,.058,.36,yaw,tilt)
      }
    }
    for (let i=0;i<18;i++) {
      const rise=(t*.86+i/18)%1, a=rise*2.4+i*2.41
      const radius=.34+rise*.38, size=Math.sin(Math.PI*rise)
      stamp(this.shards,i%3?amber:0xff3749,Math.cos(a)*radius,rise*1.7,Math.sin(a)*radius,
        size*.014,size*.076,size*.012,-.55,a)
    }
  }

  private eclipse(t:number, open:number, alpha:number) {
    const h=2.35+.06*Math.sin(t*3)
    this.core.scale.setScalar(.24*open)
    this.core.position.y=h
    this.core.material.uniforms.t.value=t
    this.core.material.uniforms.alpha.value=alpha
    // 星核上空的三组倾斜轨道，伴星与近身星轨反向旋转。
    for(let i=0;i<3;i++){
      const a=i*tau/3+t*1.2,r=(.4+.082*i)*open
      stamp(this.rings,i===1?ice:pink,0,h,0,r,r,r,.55+i*.34,a)
      stamp(this.shards,i===1?cyan:pink,r*Math.cos(a),h,-r*Math.sin(a),.062,.123,.057,.6,a,.9)
    }
    for(const s of [-1,1]){
      const a=t*.84, tilt=s*.43
      stamp(this.rings,s>0?pink:violet,0,.83,0,1.08,1.08,1.08,Math.PI/2+tilt,a)
      for(let i=0;i<22;i++){
        const u=i/22, phase=t*4.2+s*Math.PI-u*1.74
        const x=1.08*Math.cos(phase), z=1.08*Math.sin(phase)*Math.cos(tilt)
        const y=.83-1.08*Math.sin(phase)*Math.sin(tilt)
        const w=(1-u)**2*.076
        stamp(this.shards,i===0?ice:s>0?pink:violet,x*Math.cos(a)+z*Math.sin(a),y,z*Math.cos(a)-x*Math.sin(a),
          w,w,w*1.45,.42,a-phase)
      }
    }
    for(let i=0;i<10;i++){
      const a=t*-1.46+tau*i/10
      stamp(this.shards,i%2?cyan:violet,.83*Math.sin(a),.72+.5*Math.sin(2*a+t*3),.83*Math.cos(a),
        .043,.149,.05,.55,a,.33)
    }
    stamp(this.rings,violet,0,.11,0,.78,.78,.78,Math.PI/2)
  }

  frame(now:number, first:boolean, view: T.ShaderMaterial) {
    const t=Math.max(0,now-this.start)
    const end=this.duration+(this.role==='dash'?.44:0)
    if(t>=end) return false
    const open=ease(t*7)
    const alpha=ease((end-t)/(this.broken?.24:.48))
    const pulse=Math.max(0,1-(now-this.hit)*3.3)
    this.group.visible=!first
    if(first){
      const u=view.uniforms
      u.kind.value=this.role==='guardian'?0:this.role==='dash'?1:this.role==='falcon'?3:2
      u.t.value=t
      u.pulse.value=pulse
      u.alpha.value=alpha*(.64+.32*Math.exp(-t*5))
      return true
    }
    this.group.position.set(this.body.x,this.body.y,this.body.z)
    this.shell.visible=this.role==='guardian'
    this.core.visible=this.role==='overdrive'
    this.rings.count=this.shards.count=0
    if(this.role==='guardian') this.solar(t,pulse,alpha,open)
    else if(this.role==='dash') this.frost(t,open)
    else if(this.role==='falcon') this.falcon(t,open)
    else this.eclipse(t,open,alpha)
    if(t<.65){
      const r=.28+ease(t/.68)*1.8
      stamp(this.rings,this.role==='guardian'?amber:this.role==='dash'?cyan:this.role==='falcon'?0xff344c:pink,
        0,.07,0,r,r,r*(1-t/.65),Math.PI/2)
    }
    for(const m of [this.shards,this.rings]){
      m.instanceMatrix.needsUpdate=true
      m.instanceColor!.needsUpdate=true
      m.material.opacity=alpha*open
    }
    return true
  }
}

export class HeroEffects {
  private blinkId=0
  private blinkAt=-1
  private active=new Map<number,Cast>()
  private idle:Cast[]=[]
  private overlay = new T.Mesh(new T.PlaneGeometry(2,2),new T.ShaderMaterial({
    transparent:true,depthTest:false,depthWrite:false,blending:T.AdditiveBlending,
    uniforms:{kind:{value:0}, t:{value:0}, alpha:{value:1}, pulse:{value:0}, aspect:{value:1}},
    vertexShader:`varying vec2 screen;
      void main(){screen=position.xy;gl_Position=vec4(screen,0.,1.);}`,
    fragmentShader:viewFragment,
  }))

  constructor(private scene:T.Scene){
    this.overlay.frustumCulled=false
    this.overlay.visible=false
    this.overlay.renderOrder=100
    this.scene.add(this.overlay)
    this.idle.push(new Cast(scene))
  }

  cast(id:number, role:string, body:Body, now:number, duration:number){
    if(role!=='guardian' && role!=='dash' && role!=='overdrive' && role!=='falcon') return
    const cast=this.active.get(id) ?? this.idle.pop() ?? new Cast(this.scene)
    cast.launch(role,body,now,duration)
    this.active.set(id,cast)
  }

  blink(id:number, now:number) {
    this.blinkId=id
    this.blinkAt=now
  }

  shieldHit(id:number,broken:boolean,now:number){
    const cast=this.active.get(id)
    if(cast?.role!=='guardian') return
    cast.hit=now
    if(broken) {
      cast.broken=true
      cast.duration=now-cast.start+.24
    }
  }

  stop(id:number){
    if (id===this.blinkId) this.blinkAt=-1
    const cast=this.active.get(id)
    if(cast){
      cast.group.visible=false
      this.active.delete(id)
      this.idle.push(cast)
    }
  }

  update(now:number, firstId:number, aspect:number){
    this.overlay.visible=false
    const view=this.overlay.material
    view.uniforms.aspect.value=aspect
    for(const [id,cast] of this.active){
      if(!cast.frame(now,id===firstId,view)) this.stop(id)
      else if(id===firstId) this.overlay.visible=true
    }
    const pulse=1-(now-this.blinkAt)/.19
    if(this.blinkId===firstId && pulse>0){
      const u=view.uniforms
      u.kind.value=3
      u.pulse.value=pulse
      if(!this.overlay.visible) {
        u.t.value=now-this.blinkAt
        u.alpha.value=pulse
      }
      this.overlay.visible=true
    }
  }

  clear(){
    this.blinkAt=-1
    for(const id of this.active.keys()) this.stop(id)
    this.overlay.visible=false
  }
}
