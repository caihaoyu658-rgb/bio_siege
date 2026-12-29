import * as T from 'three'

export const bladeNames:Record<string,string> = {
  guardian: '曜阳刃', dash: '霜羽刀', overdrive: '蚀星刃', falcon: '赤翎',
}

// 刀柄中心为原点。造型坐标用毫米，依次为沿刀尖的距离、刃高、厚度方向偏移。
// 负色号代表发光镶嵌，刃面和镶嵌各一次绘制。
type P = [number, number, number]
type Station = [number, number, number, number]
const pi = Math.PI
const white=0xfff6dc, gold=0xf8b047, bronze=0x844522, amber=-0xff9e2c
const ice=0xb8efff, steel=0x627db7, cyan=-0x46f6ff
const violet=0x8144c8, indigo=0x322056, rose=-0xff69dc
const dark=0x191531
const time={value:0}
const polish = new T.MeshStandardMaterial({
  vertexColors:true, roughness:.28, metalness:.43, side:T.DoubleSide,
})
const luminous = new T.MeshBasicMaterial({vertexColors:true, toneMapped:false, side:T.DoubleSide})

// 使用局部刃长计算流光，视角改变时金属切面上有独立的掠射高光。
polish.onBeforeCompile = shader => {
  shader.uniforms.bladeTime=time
  shader.vertexShader='varying vec3 bladeP;\n'+shader.vertexShader.replace('#include <begin_vertex>', `
    #include <begin_vertex>
    bladeP = position;
  `)
  shader.fragmentShader='uniform float bladeTime; varying vec3 bladeP;\n'+shader.fragmentShader.replace('#include <opaque_fragment>', `
    vec3 eyeDir = normalize(vViewPosition);
    vec3 refl = reflect(-eyeDir,normal);
    float glint = pow(max(0.,1.-abs(dot(refl,normalize(vec3(.43,.78,.33)))-.4)),10.);
    float grain = .5+.5*sin(bladeP.y*1700.+sin(bladeP.z*170.)*1.8);
    float gliss = fract(-bladeP.z*1.4 + bladeP.y*.6 - bladeTime*.43);
    float streak = pow(max(0.,1.-abs(gliss-.5)*2.),30.);
    vec3 pigment = diffuseColor.rgb;
    outgoingLight += pigment*(.33+.055*grain+.55*glint+.55*streak);
    outgoingLight += vec3(.85,.91,1.)*(glint*.085+streak*.06);
    #include <opaque_fragment>
  `)
}

export function animateBlade(seconds:number) { time.value=seconds }

class Forge {
  private batches=[{pos:[] as number[], col:[] as number[]}, {pos:[] as number[], col:[] as number[]}]
  private tint=new T.Color()
  private tri(c:number,a:P,b:P,d:P) {
    const {pos,col}=this.batches[+(c<0)]
    const rgb=this.tint.setHex(Math.abs(c))
    for(const [z,y,x] of [a,b,d]){
      pos.push(x*.001,y*.001,-z*.001)
      col.push(rgb.r,rgb.g,rgb.b)
    }
  }
  quad(c:number,a:P,b:P,d:P,e:P) {
    this.tri(c,a,b,d)
    this.tri(c,a,d,e)
  }
  // 每截面都磨出两面棱线。刃口、主斜面、血槽、刀背可以各自变宽和收尖。
  edge(stations:Station[], palette:number[]) {
    const cross=[[0,0],[.045,.25],[.19,.75],[.36,1],[.44,.82],[.53,.82],[.59,1],[.88,.65],[1,0]]
    for(const side of [-1,1]){
      let prev:P[]=[]
      for(const [z,lo,hi,w] of stations){
        const row:P[]=cross.map(([f,h])=>[z,lo+(hi-lo)*f,side*w*h])
        if(prev.length)for(let i=0;i<cross.length-1;i++)this.quad(palette[i],prev[i],row[i],row[i+1],prev[i+1])
        prev=row
      }
    }
  }
  // 折面羽片，根部、折脊、尖端各有独立的高度，双面可见。
  fin(a:P,b:P,r:number,depth:number,base:number,light:number,shade:number,bend=0) {
    const dy=b[1]-a[1], dz=b[0]-a[0], len=Math.hypot(dz,dy)
    const p=(f:number,h:number,x:number):P=>[a[0]+dz*f-h*dy/len,a[1]+dy*f+h*dz/len,x]
    for(const s of [-1,1]){
      const root=p(0,0,s*a[2]), top=p(1,0,s*b[2])
      const left=p(.31,bend+r,s*a[2]), right=p(.29,bend-r,s*a[2])
      const peak=p(.39,bend,s*(a[2]+depth))
      this.tri(base,root,left,peak)
      this.tri(shade,root,peak,right)
      this.tri(light,left,top,peak)
      this.tri(base,right,peak,top)
      if(s>0 && (a[2] || b[2])){
        const rim=[root,left,top,right]
        for(let j=0;j<4;j++){
          const u=rim[j], v=rim[(j+1)%4]
          this.quad(shade,u,v,[v[0],v[1],-v[2]],[u[0],u[1],-u[2]])
        }
      }
    }
  }
  disc(z:number,y:number,r:number,w:number,c:number,n=24) {
    const point=(k:number,x:number):P=>[z+r*Math.cos(2*pi*k/n),y+r*Math.sin(2*pi*k/n),x]
    for(let i=0;i<n;i++){
      this.quad(c,point(i,w),point(i,-w),point(i+1,-w),point(i+1,w))
      for(const x of [-w,w])this.tri(c,[z,y,x],point(i,x),point(i+1,x))
    }
  }
  ring(z:number,y:number,r:number,x:number,t:number,c:number,n=28) {
    for(const s of x===0?[1]:[-1,1]){
      const point=(k:number,j:number):P=>{
        const rad=r+t*Math.cos(pi*j/3)
        return [z+rad*Math.cos(2*pi*k/n),y+rad*Math.sin(2*pi*k/n),s*(x+t*Math.sin(pi*j/3))]
      }
      for(let k=0;k<n;k++)for(let j=0;j<6;j++)this.quad(c,point(k,j),point(k+1,j),point(k+1,j+1),point(k,j+1))
    }
  }
  jewel(z:number,y:number,r:number,x:number,core:number,light:number,shade:number) {
    for(const s of [-1,1]){
      const pt=(i:number):P=>[z+r*Math.cos(i*pi/4),y+r*Math.sin(i*pi/4),x*s]
      for(let i=0;i<8;i++)this.tri(i%2===0?light:shade,pt(i),pt(i+1),[z,y,s*(x+r*.55)])
    }
    this.fin([z-r*.94,y,x+r*.24],[z+r*.94,y,x+r*.24],r*.23,r*.44,core,core,light)
    this.fin([z,y-r*.95,x+r*.25],[z,y+r*.95,x+r*.25],r*.24,r*.44,core,core,light)
  }
  // 沿刀柄车削出握柄、隔环与尾锤。
  lathe(rings:[number,number,number][],n=14) {
    const point=(i:number,j:number):P=>[rings[i][0],rings[i][1]*Math.cos(j*pi*2/n),rings[i][1]*.86*Math.sin(j*pi*2/n)]
    for(let i=1;i<rings.length;i++){
      for(let j=0;j<n;j++)this.quad(rings[i][2],point(i-1,j),point(i,j),point(i,j+1),point(i-1,j+1))
    }
  }
  hilt(body:number,inset:number,light:number) {
    this.lathe([[-108,0,body],[-94,17,inset],[-89,20,light],[-82,21,inset],[-74,19,body],
      [-68,16,inset],[-64,16,light],[-56,15,inset],[0,17,body],[51,14,body],
      [55,18,inset],[58,18,light],[64,21,inset],[71,23,body],[83,21,inset],[90,0,body]])
    for(let j=-4;j<5;j++){
      const z=j*12, r=16.8-Math.abs(j)*.36
      this.lathe([[z-4,r,body],[z-2,r+.4,inset],[z+6,r-.3,body]])
    }
    this.disc(-89,0,12,17,body,8)
    this.ring(-89,0,9,17,1.9,inset,12)
    this.jewel(-89,0,7,18,light,light,inset)
  }
  build(id:string,tip:P) {
    const root=new T.Group()
    this.batches.forEach(({pos,col},i)=>{
      const geo=new T.BufferGeometry()
      geo.setAttribute('position',new T.Float32BufferAttribute(pos,3))
      geo.setAttribute('color',new T.Float32BufferAttribute(col,3))
      geo.computeVertexNormals()
      const mesh=new T.Mesh(geo,i?luminous:polish)
      mesh.castShadow=!i
      root.add(mesh)
    })
    root.name=bladeNames[id]
    root.userData={weaponId:'knife', heroId:id, primary:false, front:tip[0]*.001, sight:0,
      muzzle:[tip[2]*.001,tip[1]*.001,-tip[0]*.001]}
    return root
  }
}

function sun() {
  const f=new Forge(), red=0x991a25, flame=-0xff6720
  f.hilt(0x4c121a,gold,amber)
  f.edge([[74,-27,28,12],[136,-36,32,15],[204,-47,29,12],[271,-55,18,11],
    [332,-51,21,9],[383,-35,36,7],[422,-11,39,5],[478,58,58,0]],
    [white,0xf5ba60,0xcd5320,red,flame,bronze,0x8c1b22,gold])
  f.fin([114,-9,14],[377,-8,8],11,4,gold,white,bronze,-10)
  f.fin([111,23,8],[254,61,1],21,11,gold,white,bronze,-9)
  for(let j=0;j<3;j++){
    const z=167+j*58
    f.fin([z,15,8],[z+88,60-j*7,1],17,9,0xe7561b,gold,red,-8)
    f.fin([z+17,21,14],[z+77,54-j*7,4],4,3,amber,amber,flame,-7)
  }
  for(const s of [-1,1]){
    f.fin([83,s*20,0],[125,s*87,0],18,14,gold,white,bronze,9*s)
    f.fin([74,s*32,11],[58,s*67,0],11,8,red,gold,bronze)
    f.fin([91,s*38,14],[111,s*74,4],5,4,white,amber,gold)
  }
  // 日晷与十二道长短交替的金芒。
  f.disc(110,0,40,18,red)
  f.ring(110,0,39,18,3.2,gold)
  for(let i=0;i<12;i++){
    const a=i*pi/6
    const pt=(r:number,x:number):P=>[110+r*Math.cos(a),r*Math.sin(a),x]
    f.fin(pt(19,20),pt(i%2?44:54,18),7,5,gold,white,bronze)
  }
  f.ring(110,0,25,24,3.4,bronze)
  f.ring(110,0,22,25,2.2,amber)
  f.jewel(110,0,20,25,-white,amber,0xd8420e)
  for(let j=0;j<4;j++)f.fin([190+j*39,-2-j*2,13-j],[209+j*39,-4-j*2,13-j],4,2,gold,amber,white)
  return f.build('guardian',[478,58,0])
}

function frost() {
  const f=new Forge()
  f.hilt(0x283066,ice,cyan)
  f.edge([[66,-21,22,10],[126,-30,24,12],[193,-35,14,10],[260,-41,1,9],
    [333,-38,6,8],[411,-20,23,6],[475,9,39,4],[540,77,77,0]],
    [-0xc3ffff,ice,0x64c9ff,0x446cac,cyan,0x2767ab,0x36538a,0x9dcaff])
  // 从反曲刃背逐渐展开的冰羽，每片羽有单独的反光棱面和亮脊。
  for(let j=0;j<5;j++){
    const z=99+44*j, h=14-j*5
    f.fin([z,h,6],[z+124-j*7,85-j*12,1],18-j,9,0x738bd8,ice,0x294d94,-12)
    f.fin([z+8,h+6,15],[z+114-j*7,76-j*12,3],3.6,2,cyan,-0xe3ffff,0x508bcc,-12)
  }
  f.fin([88,-14,12],[238,-29,10],12,5,0x86bcfe,ice,steel,-4)
  f.fin([120,-26,14],[203,-31,13],3,3,-0xe8ffff,cyan,ice)
  f.fin([87,-12,0],[48,-88,0],15,13,steel,ice,0x44528f,8)
  f.fin([90,17,0],[53,93,0],17,11,0x59e6ff,ice,steel,-9)
  f.fin([90,4,0],[93,110,0],12,9,0x789adc,ice,steel,8)
  f.disc(97,0,32,17,0x273e74,6)
  f.ring(97,0,31,17,2.3,ice,6)
  for(let i=0;i<6;i++){
    const a=pi/6+i*pi/3
    const pt=(r:number,b:number):P=>[97+r*Math.cos(a+b),r*Math.sin(a+b),20]
    f.fin(pt(8,0),pt(49,0),4.5,4,0xc4f8ff,cyan,steel)
    for(const s of [-1,1])f.fin(pt(23,0),pt(37,.27*s),3,3,ice,cyan,steel)
  }
  f.jewel(97,0,17,22,-0xf7ffff,cyan,0x4882ff)
  return f.build('dash',[540,77,0])
}

function eclipse() {
  const f=new Forge(), lavender=0xeab8ff, blue=-0x79ceff
  f.hilt(0x201135,0xd888c5,rose)
  // 双锋绕开星核，中央的留空可从两侧透视。
  f.edge([[71,0,22,10],[127,7,43,14],[181,38,72,12],[232,44,68,9],
    [289,23,62,9],[363,9,36,7],[437,4,15,4],[504,21,21,0]],
    [rose,0x9d4cce,indigo,0x411875,blue,0x502886,violet,lavender])
  f.edge([[71,-22,0,10],[127,-46,-7,14],[181,-74,-40,12],[232,-69,-45,11],
    [294,-62,-22,9],[363,-43,-4,8],[437,-20,9,5],[504,21,21,0]],
    [-0xffd9fc,lavender,0xb25cde,indigo,rose,0x5b2681,0x4d2580,violet])
  f.fin([335,3,0],[489,17,0],13,8,indigo,violet,0x5b2681,-3)
  for(const s of [-1,1]){
    f.fin([65,0,0],[58,s*98,0],19,15,indigo,0xcb89ed,0x4b2860,-22*s)
    f.fin([89,0,13],[161,s*61,11],13,7,violet,lavender,indigo,-6*s)
    f.fin([92,s*3,19],[143,s*47,17],4,3,0xdeb371,rose,white,-4*s)
    f.fin([268,s*47,8],[329,s*91,0],11,6,violet,lavender,indigo,-13*s)
    f.fin([310,s*28,10],[372,s*57,0],8,5,indigo,rose,violet,-6*s)
  }
  f.disc(91,0,29,17,dark,8)
  f.ring(91,0,25,19,3,0xe49d70,8)
  f.jewel(91,0,20,22,-white,rose,violet)
  f.ring(207,0,49,0,2.6,0xd397da)
  f.ring(207,0,38,0,1.2,rose)
  f.disc(207,0,18,4,dark,8)
  f.ring(207,0,17,6,2,blue)
  for(let i=0;i<8;i++){
    const a=i*pi/4
    const pt=(r:number):P=>[207+r*Math.cos(a),r*Math.sin(a),6]
    f.fin(pt(6),pt(i%2?26:42),4,4,lavender,rose,violet)
  }
  f.jewel(207,0,13,12,-0xffffff,blue,rose)
  return f.build('overdrive',[504,21,0])
}

function falcon() {
  const f = new Forge(), red = 0xc20c33, wine = 0x4b0c23, scarlet = 0xff3845, ember = -0xff5015
  f.hilt(dark,red,amber)
  // 反曲刀尖像隼喙向下收钩，金色脊线包住深红刃芯。
  f.edge([[68,-20,20,11],[123,-36,32,15],[192,-25,43,13],[272,-14,61,12],
    [333,-11,65,11],[385,-18,61,10],[431,-33,47,9],[466,-51,27,7],
    [489,-70,4,5],[511,-101,-35,3],[525,-139,-139,0]],
    [white,0xffd896,0xcb8252,wine,ember,red,0x8f0c30,gold])
  f.fin([109,0,17],[376,40,10],13,5,red,scarlet,wine,5)
  f.fin([295,46,10],[469,8,6],9,4,gold,white,bronze,18)
  // 四枚发光斜刻与普通状态的四次轻击呼应。
  for(let i=0;i<4;i++){
    const z=186+22*i, y=3+i*3.4
    f.fin([z,y,20-i],[z+17,y+23,18-i],4.8,3,amber,-white,ember)
  }
  for(const s of [-1,1]) {
    for(let i=0;i<3;i++){
      const z=92+13*i, h=19+i*3
      f.fin([z,h*s,9],[24+39*i,s*(101-i*12),1],13,10,i===0?gold:red,i===0?white:scarlet,wine,s*6)
      f.fin([z,h*s,20],[39+37*i,s*(89-i*11),5],3,3,gold,amber,bronze,s*4)
    }
    f.fin([61,s*10,15],[126,s*46,7],12,6,white,gold,bronze,8*s)
  }
  // 护手上嵌入面甲、眉翎和金色瞳光，两面均有独立切面。
  f.disc(103,0,34,19,dark,8)
  f.ring(103,0,34,20,2.6,gold,8)
  f.fin([68,10,20],[153,16,16],22,11,white,0xffebc7,bronze,11)
  f.fin([68,-9,19],[133,-23,18],14,7,red,scarlet,wine)
  f.fin([88,8,26],[125,-5,26],6,5,amber,-white,ember)
  f.fin([120,8,25],[163,-20,16],14,9,gold,white,bronze,6)
  return f.build('falcon',[525,-139,0])
}

const builders:Record<string,()=>T.Group>={guardian:sun,dash:frost,overdrive:eclipse,falcon}
const models=new Map<string,T.Group>()
export function heroBlade(id:string):T.Group {
  let model=models.get(id)
  if(!model){
    model=builders[id]()
    models.set(id,model)
  }
  return model.clone()
}
