import * as T from 'three'
import { finishes } from './paint'
import { bindLivery } from './livery'

// 装饰层和手部共用实体坐标。X 从扳机向枪口延伸，Y 在膛线上方，Z 向右，单位毫米。
// 机匣、瞄具与各款皮肤的浮雕一起合批。陈列和远近视角共用同款网格。
type V = [number, number, number]
type XY = [number, number]
const Ink=0, Carbon=1, Steel=2, Edge=3, Paint=4, Trim=5, Gold=6, Glass=7, Glow=8, Hot=9, White=10
const pi=Math.PI
const sides=[-1,1]
const palettes:Record<string,V>={
  rifle:[0xf2eadd,0xfa5e16,0x70faff], smg:[0x4dd6ac,0xf3ffff,0xe3ff56],
  shotgun:[0xe7661c,0xffb34a,0xff832f], sniper:[0xdcefff,0x6775d0,0x69f9ff],
  mg:[0xd39231,0xfdd076,0xff9127], carbine:[0xe6f2ff,0x129aaf,0x40fbf1],
  pulse:[0x7346b3,0xd4b6ff,0xe46aff], dmr:[0x2e8465,0xe4b04f,0x69ff9d],
  pistol:[0xf8f5ed,0x3560b9,0x59e7ff], heavy:[0x801c26,0xe7aa45,0xff4b22],
  auto:[0xffb31f,0xffde6a,0xff8524],
}
const geometry=new Map<string,T.BufferGeometry>()
const cube=new T.BoxGeometry()
const cylinders=new Map<number,T.CylinderGeometry>()
const up=new T.Vector3(0,1,0)
const matrix=new T.Matrix4(), shift=new T.Vector3(), scale=new T.Vector3(), rotation=new T.Quaternion()

// 逐顶点记录涂层编号。金属、烤漆、镜片和通电嵌线合并为一次绘制。
function finish(id:string,skin:string) {
  const [paint,trim,glow]=finishes[skin]??finishes[id]??palettes[id]
  const pattern=finishes[skin]?skin:finishes[id]&&id!=='yanlong'?id:''
  const colors=[0x080f1c,0x263246,0x617187,0xccdaea,paint,trim,0xeeb456,0x101d35,glow,trim,0xf2ffff].map(c=>new T.Color(c))
  if(pattern){
    colors[Carbon].lerp(colors[Trim],.1)
    colors[Steel].lerp(colors[Paint],.24)
    if(skin)colors[Gold].lerp(colors[Trim],.69)
  }
  const material=new T.MeshStandardMaterial()
  material.customProgramCacheKey=()=>pattern?'etchedMetal':'plainMetal'
  material.onBeforeCompile=shader=>{
    if(pattern)bindLivery(shader,pattern)
    shader.uniforms.alloys={value:colors}
    shader.vertexShader=`
      uniform vec3 alloys[11];
      attribute float coat;
      varying vec3 pigment;
      varying vec2 engraving;
      varying vec3 gauge;
      varying vec3 locationMM;
    `+shader.vertexShader.replace('#include <begin_vertex>',`
      #include <begin_vertex>
      pigment=alloys[int(coat)];
      engraving=vec2(coat==4.?1.:coat==5.?.57:coat==1.?.29:0.,coat==5.?1.:0.);
      locationMM=position*1000.;
      gauge=vec3(.43,.16,.07);
      if(coat==0.) gauge=vec3(.7,.18,.025);
      if(coat==1.) gauge=vec3(.49,.31,.05);
      if(coat==2. || coat==3. || coat==6.) gauge=vec3(.26,.57,.13);
      if(coat==4. || coat==5.) gauge=vec3(.32,.2,.19);
      if(coat==7.) gauge=vec3(.095,.26,.08);
      if(coat>=8.) gauge=vec3(.22,.05,1.75);
    `)
    shader.fragmentShader=`
      varying vec3 pigment;
      varying vec2 engraving;
      varying vec3 gauge;
      varying vec3 locationMM;
    `+shader.fragmentShader.replace('#include <color_fragment>',`
      #include <color_fragment>
      float grain=fract(52.982*fract(dot(locationMM,vec3(.06711,.00584,.02143))));
      vec3 surface=normalize(vNormal);
      vec3 ray=normalize(vViewPosition);
      vec3 refl=reflect(-ray,surface);
      float rim=pow(1.-clamp(dot(ray,surface),0.,1.),3.);
      float sheen=.5+.5*sin(dot(refl,vec3(5.,7.,1.))+.038*locationMM.y-.011*locationMM.z);
      float lit=gauge.z>1.?1.:0.;
      float grainLight=(.94+.08*grain)*(.87+.13*sin(.041*locationMM.y+.027*locationMM.z));
      vec3 colour=pigment;
      ${pattern?`
        colour=inlay(pigment,mix(enamel[1],enamel[0],engraving.y),engraving.x);
      `:''}
      diffuseColor.rgb *= colour*grainLight;
      // Painted bevels, brushed metal and the curved reflection in a lens.
      float band=pow(sheen,5.);
      vec3 glint=(.045+.96*gauge.y)*(.045+.56*band+.95*rim)*vec3(.75,.88,1.);
      if(gauge.x<.1)glint+=vec3(.13,.49,.64)*pow(sheen,2.)+rim*.32;
      totalEmissiveRadiance += colour*gauge.z*(1.-lit*.32)+glint*(1.-lit);

    `).replace('#include <roughnessmap_fragment>','float roughnessFactor=gauge.x+.044*grain;')
      .replace('#include <metalnessmap_fragment>','float metalnessFactor=gauge.y;')
  }
  return material
}

class Kit {
  constructor(readonly skin:string){}
  private positions:number[]=[]
  private normals:number[]=[]
  private materials:number[]=[]
  private indices:number[]=[]
  private add(c:number,shape:T.BufferGeometry,m?:T.Matrix4){
    const point=new T.Vector3(),norm=m?new T.Matrix3().getNormalMatrix(m):null
    const {position,normal}=shape.attributes,base=this.materials.length
    for(let i=0;i<position.count;i++){
      point.fromBufferAttribute(position,i)
      if(m)point.applyMatrix4(m)
      this.positions.push(point.x,point.y,point.z)
      point.fromBufferAttribute(normal,i)
      if(norm)point.applyNormalMatrix(norm)
      this.normals.push(point.x,point.y,point.z)
      this.materials.push(c)
    }
    const ix=shape.index
    for(let i=0;i<(ix?.count??position.count);i++)this.indices.push(base+(ix?ix.getX(i):i))
  }
  bake(bore:number){
    const geo=new T.BufferGeometry()
    geo.setAttribute('position',new T.Float32BufferAttribute(this.positions,3))
    geo.setAttribute('normal',new T.Float32BufferAttribute(this.normals,3))
    geo.setAttribute('coat',new T.Uint8BufferAttribute(this.materials,1))
    geo.setIndex(this.indices)
    return geo.rotateY(pi/2).scale(.001,.001,.001).translate(0,bore,0)
  }
  box(c:number,at:V,size:V,angle=0){
    rotation.setFromAxisAngle(new T.Vector3(0,0,1),angle)
    this.add(c,cube,matrix.compose(shift.fromArray(at),rotation,scale.fromArray(size)))
  }
  plate(c:number,z:number,thickness:number,path:XY[],bevel=1){
    const face=new T.Shape(path.map(([x,y])=>new T.Vector2(x,y)))
    this.add(c,new T.ExtrudeGeometry(face,{depth:thickness,bevelEnabled:bevel>0,
      bevelThickness:bevel,bevelSize:bevel,bevelSegments:1}).translate(0,0,z-thickness/2))
  }
  rod(c:number,a:V,b:V,r:number,segments=10){
    let cylinder=cylinders.get(segments)
    if(!cylinder)cylinders.set(segments,cylinder=new T.CylinderGeometry(1,1,1,segments))
    const direction=new T.Vector3().fromArray(b).sub(shift.fromArray(a))
    shift.addScaledVector(direction,.5)
    scale.set(r,direction.length(),r)
    rotation.setFromUnitVectors(up,direction.normalize())
    this.add(c,cylinder,matrix.compose(shift,rotation,scale))
  }
  tube(c:number,path:V[],r:number){
    const curve=new T.CatmullRomCurve3(path.map(p=>new T.Vector3(...p)))
    this.add(c,new T.TubeGeometry(curve,path.length*3,r,6))
  }
  disc(c:number,x:number,y:number,z:number,r:number,d:number,side=false,n=16){
    if(side)this.rod(c,[x,y,z-d/2],[x,y,z+d/2],r,n)
    else this.rod(c,[x-d/2,y,z],[x+d/2,y,z],r,n)
  }
  bell(c:number,x:number,y:number,length:number,back:number,front:number){
    this.add(c,new T.CylinderGeometry(front,back,length,32).rotateZ(-pi/2).translate(x+length/2,y,0))
  }
  rim(c:number,x:number,y:number,z:number,r:number,d:number,side=false,n=20){
    this.add(c,new T.TorusGeometry(r,d,6,n).rotateY(side?0:pi/2).translate(x,y,z))
  }
  jewel(c:number,p:V,size:V,angle=0){
    this.add(c,new T.OctahedronGeometry().scale(...size).rotateZ(angle).translate(...p))
  }
  dome(c:number,p:V,size:V){
    this.add(c,new T.SphereGeometry(1,18,12).scale(...size).translate(...p))
  }
  // 立体梭形翼片，棱脊朝外。通过根部和尖端的空间位置控制收束方向。
  wing(c:number,a:V,b:V,w:number,rise:number){
    const start=new T.Vector3(...a),end=new T.Vector3(...b)
    const delta=end.clone().sub(start),q=new T.Vector3(-delta.y,delta.x,0).normalize()
    const ridge=start.clone().addScaledVector(delta,.36)
    const points=[start,ridge.clone().addScaledVector(q,w),end,ridge.clone().addScaledVector(q,-w)]
    const facets:number[]=[]
    for(const s of sides){
      const tip=ridge.clone().add(new T.Vector3(0,0,s*rise))
      for(let i=0;i<4;i++){
        const p=points[i],next=points[(i+1)%4]
        facets.push(...tip.toArray(),...(s<0?p:next).toArray(),...(s<0?next:p).toArray())
      }
    }
    const g=new T.BufferGeometry().setAttribute('position',new T.Float32BufferAttribute(facets,3))
    g.computeVertexNormals()
    this.add(c,g)
  }
  bolt(x:number,y:number,z:number,r=5){
    this.disc(Ink,x,y,z,r+1,3,true,8)
    this.disc(Edge,x,y,z,r,4,true,6)
    this.disc(Carbon,x,y,z,r*.54,4.4,true,6)
  }
  // 镶有通电环、切面晶核和紧固件的圆形舱盖。
  hub(x:number,y:number,w:number,r:number,color:number,motif:'turbine'|'arrow'|'gem'|'seal'|'storm'|'sonar'|'honeycomb'){
    for(const s of sides){
      this.disc(Ink,x,y,s*w,r,12,true)
      this.disc(color,x,y,s*(w+5),r*.95,9,true)
      this.disc(Carbon,x,y,s*(w+10),r*.77,4,true)
      this.rim(Glow,x,y,s*(w+12),r*.64,r*.04,true)
      this.disc(Glass,x,y,s*(w+12),r*.55,4,true)
      const z=s*(w+15)
      if(motif==='honeycomb'){
        for(let i=0;i<7;i++){
          const a=i*pi/3, d=i===6?0:r*.35
          const u=x+d*Math.cos(a),v=y+d*Math.sin(a)
          this.disc(Gold,u,v,z,r*.19,6,true,6)
          this.disc(i===6?Glow:Ink,u,v,z+s*3,r*.14,3,true,6)
        }
      }else if(motif==='sonar'){
        this.dome(Glow,[x,y,z],[r*.13,r*.13,4])
        for(const radius of [.28,.46])this.rim(Trim,x,y,z,r*radius,1.6,true)
        this.rod(Glow,[x,y,z+s*3],[x+r*.34,y+r*.4,z+s*3],2)
      }else if(motif==='arrow'){
        for(const v of sides)this.rod(Glow,[x-r*.26,y+v*r*.42,z],[x+r*.22,y,z],r*.094)
      }else if(motif==='turbine'){
        this.dome(Glow,[x,y,z],[r*.28,r*.28,7])
        for(let i=0;i<10;i++){
          const a=i*pi/5
          this.box(i%2?Gold:Steel,[x+r*.47*Math.cos(a),y+r*.47*Math.sin(a),z],[r*.28,r*.15,6],a+.53)
        }
      }else if(motif==='storm'){
        this.plate(Glow,z,3,[[x-10,y+21],[x+4,y+21],[x-1,y+5],[x+10,y+4],[x-9,y-21],[x-4,y-4],[x-15,y-4]],0)
      }else if(motif==='seal'){
        this.dome(Paint,[x,y,z],[r*.46,r*.46,6])
        this.rim(Gold,x,y,z+s*4,r*.36,1.3,true)
        for(let i=0;i<4;i++){
          const a=i*pi/2
          this.jewel(Glow,[x+.25*r*Math.cos(a),y+.25*r*Math.sin(a),z+s*7],[r*.25,r*.12,3],a)
        }
      }else{
        this.jewel(Trim,[x,y,z],[r*.35,r*.58,r*.19])
        this.jewel(Glow,[x,y,z+s*4],[r*.19,r*.43,r*.23])
      }
      for(let i=0;i<6;i++){
        const u=i*pi/3
        this.disc(Ink,x+r*.84*Math.cos(u),y+r*.84*Math.sin(u),s*(w+10),r*.065,2,true,6)
      }
    }
  }
  // 通透的后照门，留出准星和后坐移动的空间。
  sight(x:number,y:number,r:number,trim:number,round=false){
    if(round){
      this.rim(Ink,x,y,0,r,5,false,12)
      this.rim(trim,x-4,y,0,r,2.5,false,12)
      this.rim(Glow,x-5,y,0,r-3,1,false,12)
    }
    for(const s of sides){
      this.plate(Ink,s*r,9,[[x-9,y-35],[x-8,y+1],[x+3,y+8],[x+15,y-30]],1.5)
      this.box(trim,[x-10,y-11,s*r],[5,22,8])
      this.disc(Glow,x-13,y-1,s*r,3,4)
      this.rod(Steel,[x-4,y-22,s*r],[x-4,y-22,s*(r+9)],6)
    }
  }
  muzzle(f:number,r:number,band:number,count=6){
    this.disc(Ink,f-21,0,0,r,43,false,12)
    this.disc(band,f-36,0,0,r+2,8,false,12)
    this.disc(Glow,f-29,0,0,r+1,3)
    this.disc(Carbon,f-9,0,0,r+2,14,false,12)
    this.rim(Steel,f,0,0,r*.8,r*.09,false,12)
    this.disc(Ink,f+.5,0,0,r*.69,2)
    this.rim(Glow,f+1,0,0,r*.51,1.3)
    for(let i=0;i<count;i++){
      const a=2*pi*i/count, y=r*Math.cos(a),z=r*Math.sin(a)
      this.rod(Steel,[f-25,y,z],[f-12,y,z],2.1)
    }
  }
}

// 飞隼：双层陶瓷外壳、开环式照门、涡轮后盖和两道外露导轨。
function falcon(p:Kit,f:number){
  p.muzzle(f,37,Trim)
  p.plate(Carbon,0,72,[[-132,-39],[-130,37],[-111,53],[-48,50],[-52,32],[-92,-49]],3)
  p.disc(Ink,-127,1,0,39,21,false,10)
  p.rim(Steel,-137,1,0,34,4,false,10)
  p.disc(Carbon,-138,1,0,28,4)
  p.rim(Trim,-141,1,0,27,2.5)
  for(let i=0;i<8;i++){
    const a=i*pi/4
    p.rod(Edge,[-141,1+14*Math.cos(a),14*Math.sin(a)],[-141,1+23*Math.cos(a+.36),23*Math.sin(a+.36)],1.7)
  }
  p.disc(Glow,-142,1,0,9,3,false,8)
  p.box(Carbon,[38,104,0],[97,12,59])
  p.box(Steel,[34,110,0],[78,4,42])
  p.box(Glow,[-12,105,0],[4,3,24])
  p.sight(14,132,25,Trim,true)
  p.box(Ink,[167,86,0],[169,16,48],-.14)
  for(let i=0;i<8;i++)p.box(Steel,[101+i*18,105-i*2.6,0],[10,6,43],-.14)
  for(const s of sides){
    p.plate(Paint,s*39,10,[[-124,-24],[-120,33],[-111,43],[-49,41],[-77,-3]],2)
    for(let i=0;i<3;i++)p.box(Carbon,[-108+i*14,21,s*46],[7,25,3],-.34)
    p.plate(Carbon,s*49,8,[[-43,14],[-11,69],[23,87],[128,77],[181,44],[143,13],[96,28],[21,-12]],2)
    p.plate(Paint,s*55,6,[[-29,19],[3,68],[30,75],[99,64],[117,50],[62,53],[36,30],[6,11]],1.4)
    p.plate(Trim,s*55,6,[[50,17],[94,43],[172,41],[143,19],[114,30],[94,30]],1)
    p.bolt(4,50,s*60,5)
    p.bolt(137,35,s*60,4)
    p.rod(Glow,[-27,3,s*54],[11,-15,s*54],2.7)
    p.plate(Ink,s*48,9,[[201,42],[227,76],[409,76],[449,52],[427,36],[244,31]],2)
    p.plate(Trim,s*54,4,[[230,68],[250,74],[420,70],[400,59],[248,59]],1)
    p.rod(Glow,[246,48,s*55],[392,48,s*55],3)
    for(let i=0;i<6;i++){
      const x=254+i*26
      if(p.skin==='rifle_2'){
        p.rod(Glow,[x,43,s*58],[x+12,68,s*58],1.8)
        p.disc(Edge,x+12,68,s*58,5,4,true,8)
      }else p.box(p.skin==='rifle_1'?Gold:Steel,[x,56,s*57],[10,43,4],-.37)
    }
    p.plate(Carbon,s*46,6,[[384,30],[454,47],[470,30],[467,-18],[412,-15]],2)
    for(let i=0;i<3;i++)p.box(i===1?Glow:Trim,[424+i*14,10,s*52],[7,28,5],-.48)
  }
  p.hub(58,22,56,29,Trim,p.skin==='rifle_1'?'gem':p.skin==='rifle_2'?'storm':'arrow')
}

// 霓虹竞速：顶部电池、分叉枪托、计速鳍和散热槽。
function racer(p:Kit,f:number){
  p.muzzle(f,27,Paint,4)
  p.sight(42,119,22,Paint)
  p.plate(Carbon,0,47,[[-154,-56],[-153,37],[-132,44],[-120,29],[-126,-61]],3)
  p.box(Ink,[-151,-10,0],[11,88,41])
  for(let i=0;i<6;i++)p.box(i%2?Paint:Steel,[-156,26-i*14,0],[8,8,32])
  p.box(Ink,[198,61,0],[176,21,54])
  for(let i=0;i<6;i++)p.box(i===0?Trim:Paint,[130+i*26,73,0],[21,7,48])
  for(const s of sides){
    p.rod(Trim,[-126,35,s*24],[-28,35,s*24],6)
    p.rod(Glow,[-112,30,s*29],[-30,30,s*29],2)
    p.plate(Carbon,s*34,9,[[-11,-8],[3,49],[42,67],[133,46],[101,16],[55,4]],2)
    p.plate(Paint,s*42,4,[[-4,2],[16,47],[98,44],[69,22],[18,28]],1)
    if(p.skin==='smg_1'){
      for(const [x,y,r] of [[24,23,9],[43,33,6],[61,32,4]]){
        p.dome(Trim,[x,y,s*45],[r,r,r*.5])
        p.disc(Glow,x+2,y+2,s*(45+r*.45),r*.34,2,true)
      }
    }else if(p.skin==='smg_2'){
      for(let i=0;i<7;i++)p.box(i%2?Glow:Trim,[22+i*8,31,s*46],[5,[8,16,30,12,21,12,7][i],4])
    }else for(let i=0;i<4;i++)p.box(Glow,[28+i*14,33,s*46],[7,14,3],-.35)
    p.plate(Ink,s*37,6,[[147,22],[212,62],[305,61],[267,28],[240,16]],1.5)
    for(let i=0;i<4;i++)p.box(i===3?Glow:Trim,[196+i*24,40,s*42],[15,27,6],-.72)
    p.wing(Paint,[59,66,s*24],[-43,100,s*43],13,8)
    p.wing(Glow,[56,65,s*29],[-39,98,s*46],3,5)
    p.bolt(0,24,s*40);p.bolt(279,50,s*41,4)
  }
}

// 熔炉：并列四孔、黄铜弯管和可以从枪托上看到的压力表。
function furnace(p:Kit,f:number){
  for(const s of sides)for(const v of sides){
    const y=s*33-12,z=v*37
    p.disc(Carbon,f-16,y,z,34,38)
    p.disc(Ink,f+4,y,z,30,5)
    p.rim(Steel,f+6,y,z,30,3)
    p.rim(Glow,f+6,y,z,20,1.7)
  }
  p.disc(Carbon,-104,-2,0,51,24,false,12)
  p.rim(Gold,-117,-2,0,45,5)
  p.disc(Glass,-118,-2,0,39,4)
  for(let i=0;i<=12;i++){
    const a=i*pi/9-.54
    p.rod(i<4?Glow:Edge,[-122,-2+Math.sin(a)*28,Math.cos(a)*28],[-122,-2+Math.sin(a)*35,Math.cos(a)*35],1.6,5)
  }
  p.rod(Glow,[-123,-2,0],[-123,13,22],2.4)
  p.disc(Gold,-124,-2,0,6,4)
  for(const s of sides){
    p.tube(Gold,[[-101,-26,s*36],[-58,42,s*54],[58,57,s*44],[111,36,s*58],[128,5,s*73]],7)
    p.plate(Carbon,s*65,8,[[-93,-15],[-72,31],[14,41],[64,13],[32,-17]],3)
    p.plate(Paint,s*71,4,[[-82,-10],[-62,27],[6,34],[34,14],[27,-9]],1)
    p.bolt(-52,11,s*76,8);p.bolt(6,14,s*76,7)
    p.rod(Ink,[176,115,s*29],[276,115,s*29],11)
    for(let i=0;i<6;i++)p.disc(i===0||i===5?Gold:Steel,186+i*16,115,s*29,13,6)
    p.plate(Carbon,s*87,6,[[218,38],[261,76],[413,75],[446,21],[293,-11]],2)
    if(p.skin==='shotgun_2'){
      for(let i=0;i<5;i++){
        const x=286+i*25
        p.box(Trim,[x,37,s*94],[17,53,6],-.53)
        p.box(Glow,[x,37,s*98],[6,38,4],-.53)
      }
    }else if(p.skin==='shotgun_1'){
      for(let i=0;i<3;i++){
        const x=286+i*52
        p.disc(Trim,x,38,s*94,21,8,true,12)
        p.bolt(x,38,s*100,11)
      }
      p.rod(Gold,[286,38,s*104],[390,38,s*104],4)
    }else for(let i=0;i<5;i++)p.box(i===4?Glow:Paint,[286+i*25,37,s*94],[13,53,6],-.53)
    p.tube(Gold,[[211,-19,s*70],[243,15,s*95],[322,5,s*94],[423,-9,s*91],[451,10,s*70]],6)
  }
  for(const s of sides){
    for(let j=0;j<3;j++){
      const x=153+j*21
      p.rod(Ink,[x,-20,s*74],[x+17,17,s*74],8)
      p.rod(Glow,[x,-16,s*80],[x+15,15,s*80],3.6)
    }
    p.disc(Carbon,323,4,s*94,10,14)
    p.disc(Edge,316,4,s*94,10.4,4)
    p.disc(Carbon,420,-9,s*91,10,14)
  }
}

// 重机枪：六根分离式炮管、带齿涡轮仓和弹链。
function foundry(p:Kit,f:number){
  p.disc(Carbon,f-37,0,0,61,27)
  for(let i=0;i<6;i++){
    const a=i*pi/3,y=38*Math.cos(a),z=38*Math.sin(a)
    p.disc(Steel,f-16,y,z,17,41)
    p.disc(Ink,f+5,y,z,14,3)
    p.rim(Glow,f+7,y,z,10,1)
  }
  p.disc(Trim,f-55,0,0,67,14,false,12)
  p.disc(Paint,f-6,0,0,17,23,false,8)
  p.hub(112,0,79,66,Trim,p.skin==='mg_1'?'honeycomb':p.skin==='mg_2'?'storm':'turbine')
  for(const s of sides){
    p.plate(Ink,s*36,9,[[-146,55],[-138,77],[-20,74],[14,32],[-63,24]],2)
    p.rod(Trim,[-129,57,s*43],[-20,57,s*43],7)
    for(let i=0;i<8;i++){
      const a=i*pi/4
      p.box(Paint,[112+64*Math.cos(a),64*Math.sin(a),s*87],[17,19,12],a+.3)
    }
    p.rod(Steel,[316,51,s*49],[515,41,s*49],9)
    p.rod(Glow,[326,59,s*48],[508,48,s*48],3)
    for(let i=0;i<5;i++){
      const x=205+i*17
      p.rod(Gold,[x,-33,s*87],[x+16,33,s*87],7.5)
      p.rod(Carbon,[x+4,-14,s*87],[x+7,1,s*87],9)
    }
  }
  p.plate(Carbon,0,46,[[-161,-57],[-161,48],[-151,64],[-132,53],[-132,-57]],3)
  for(let i=0;i<5;i++)p.box(i===0?Glow:Steel,[-165,42-i*18,0],[9,9,42])
}

// 瞄具后端包含内凹的物镜、金属卡口和独立视标。
function lens(p:Kit,x:number,y:number,r:number,metal:number,crystal=false){
  p.disc(Carbon,x+26,y,0,r,65)
  p.disc(metal,x+14,y,0,r+3,13)
  p.rim(Edge,x-5,y,0,r-1,3)
  p.disc(Glass,x-7,y,0,r-5,4,false,24)
  p.rim(Glow,x-10,y,0,r-8,1.5)
  p.dome(Glass,[x-8,y,0],[r*.21,r-7,r-7])
  if(crystal){
    p.jewel(Glow,[x-18,y,0],[4,r*.34,r*.21])
    p.jewel(Ink,[x-22,y,0],[1,r*.23,r*.06])
  }else{
    p.rim(Glow,x-17,y,0,r*.27,1.6)
    p.disc(White,x-18,y,0,2.5,4)
  }
  for(let j=0;j<3;j++)p.rim(j===1?metal:Steel,x+25+j*10,y,0,r,2.3)
  p.rim(Carbon,x+45,y,0,r,3)
  for(let i=0;i<12;i++){
    const a=i*pi/6
    p.disc(i%3===0?Glow:Steel,x-9,y+(r-3)*Math.cos(a),(r-3)*Math.sin(a),2,6,false,6)
  }
}

// 霜晶：双列冰刃横向展开，后镜筒和枪托上的薄冰棱相呼应。
function winter(p:Kit,f:number){
  p.muzzle(f,25,Trim)
  lens(p,-15,63,39,Trim,true)
  p.disc(Trim,182,61,0,35,134)
  for(let i=0;i<5;i++)p.rim(i===3?Glow:Steel,152+i*21,61,0,35,2)
  for(const s of sides){
    for(let i=0;i<4;i++){
      const a=316+i*53
      p.wing(i%2?Trim:Paint,[a,-5,s*34],[a+118,-71+i*6,s*76],21,10)
      p.wing(Glow,[a,-5,s*44],[a+109,-64+i*6,s*78],4,4)
    }
    p.wing(Paint,[175,62,s*39],[24,107,s*54],21,9)
    p.wing(Glow,[162,63,s*48],[35,104,s*57],4,3)
    p.wing(Trim,[-52,12,s*23],[-229,57,s*37],17,9)
    p.wing(Glow,[-52,11,s*30],[-207,46,s*40],3,2)
  }
  for(const s of sides){
    p.disc(Carbon,103,63,s*41,22,13,true)
    p.disc(Trim,103,63,s*48,19,9,true)
    if(p.skin==='sniper_2'){
      p.dome(Glow,[103,63,s*53],[9,9,6])
      p.box(Edge,[103,63,s*59],[34,2,3],.42)
      p.disc(Glow,93,73,s*54,2,3,true)
    }else if(p.skin==='sniper_1'){
      for(let i=0;i<3;i++)p.wing(Glow,[103,78-i*8,s*54],[103,65-i*8,s*54],7+i*2,3)
    }else for(let i=0;i<3;i++)p.box(Glow,[103,63,s*53],[32,3,3],i*pi/3)
  }
}

// 青瓷卡宾：孔雀羽屏和金边青玉。逐片塑出羽脉，顶部不封闭。
function plumage(p:Kit,f:number){
  p.muzzle(f,32,Gold)
  lens(p,-49,63,37,Gold)
  for(const s of sides){
    for(let i=0;i<5;i++){
      const x=65+i*27, y=94-i*9
      p.wing(i%2?Trim:Paint,[x+24,29,s*46],[x-92,y+18,s*(69-i*3)],14,9)
      p.rod(Gold,[x+10,38,s*50],[x-85,y+12,s*(71-i*3)],2.5)
      p.jewel(Glow,[x-56,y-3,s*(72-i*3)],[11,6,4],-.49)
    }
    p.tube(Gold,[[-257,-10,s*40],[-197,32,s*46],[-114,29,s*48],[-58,9,s*44]],4)
    p.wing(Trim,[-34,12,s*43],[-215,45,s*53],17,9)
    p.wing(Paint,[300,0,s*48],[449,41,s*61],12,9)
  }
  p.hub(81,-4,51,31,Gold,p.skin==='carbine_2'?'arrow':p.skin==='carbine_1'?'gem':'seal')
}

// 雷鸣：悬浮晶簇与四道电场环，尾端是同色的切面能源石。
function thunder(p:Kit,f:number){
  for(let i=0;i<4;i++){
    const x=139+i*32
    p.rim(i%2?Glow:Trim,x,-6,0,62-i*2,i%2?2.3:5)
  }
  for(const s of sides){
    p.wing(Trim,[279,17,s*25],[f,40,s*46],15,9)
    p.wing(Glow,[283,20,s*32],[f-8,39,s*47],4,3)
    for(let j=0;j<3;j++){
      const x=-12+81*j
      p.jewel(j===1?Trim:Paint,[x,87,s*45],[62,17,15],.24)
      p.jewel(Glow,[x,88,s*57],[43,4,6],.24)
    }
    p.tube(Glow,[[-114,34,s*22],[-71,44,s*29],[-36,26,s*40],[18,8,s*59]],3)
  }
  p.hub(48,-2,55,44,Trim,p.skin==='pulse_1'?'sonar':'storm')
  if(p.skin==='pulse_2')for(const s of sides)
    p.tube(Glow,[[94,24,s*45],[147,29,s*58],[164,5,s*66],[196,25,s*58],[224,2,s*62],[265,19,s*45]],2.6)
  p.disc(Ink,-152,5,0,32,21,false,6)
  p.rim(Trim,-164,5,0,26,3,false,6)
  p.jewel(Glow,[-164,5,0],[9,22,14])
}

// 林冠精确步枪：错层枝杈、针叶、祖母绿晶石和缠绕枪管的金藤。
function verdant(p:Kit,f:number){
  p.muzzle(f,17,Gold)
  for(const s of sides){
    const b:V=[71,35,s*41]
    p.tube(Gold,[b,[24,97,s*58],[-29,113,s*69],[-96,122,s*82],[-154,147,s*85]],5)
    for(let i=0;i<4;i++){
      const x=8-38*i,y=105+8*i,z=s*(65+6*i)
      p.rod(Gold,[x,y,z],[x-27,y+27,z+s*10],3.6)
      p.wing(i%2?Paint:Trim,[x,y,z],[x-38,y-21,z+s*19],10,5)
      p.jewel(Glow,[x-24,y-12,z+s*17],[9,5,4],.47)
    }
    p.tube(Gold,[[375,7,s*17],[421,23,s*21],[498,5,s*12],[564,14,s*10],[642,3,s*11]],3)
    p.wing(Paint,[-134,12,s*30],[-229,58,s*46],17,9)
    p.wing(Glow,[-131,13,s*37],[-220,56,s*48],3,3)
  }
  for(const s of sides){
    p.jewel(Gold,[85,1,s*61],[36,43,12])
    p.jewel(Paint,[85,1,s*68],[29,36,13])
    if(p.skin==='dmr_1'){
      for(let i=0;i<3;i++)p.box(Glow,[85,1,s*80],[43,3,4],i*pi/3)
    }else if(p.skin==='dmr_2'){
      for(let i=-1;i<=1;i++)p.jewel(i===0?Glow:Trim,[85+13*i,1,s*79],[6,26-10*Math.abs(i),8])
    }else p.jewel(Glow,[85,1,s*73],[16,28,12])
  }
}

// 炎龙的龙角、背鳞和龙瞳。
function wyrm(p:Kit,f:number){
  p.muzzle(f,28,Gold)
  lens(p,-83,58,39,Gold,true)
  for(const s of sides){
    p.disc(Gold,36,0,s*48,41,13,true)
    p.dome(Paint,[36,0,s*53],[37,37,14])
    p.rim(Glow,36,0,s*62,27,2.1,true)
    p.jewel(Glow,[36,0,s*66],[13,25,6])
    p.jewel(Ink,[36,0,s*71],[4,15,2])
    for(let j=0;j<7;j++){
      const a=j*2*pi/7
      p.wing(Gold,[36+33*Math.cos(a),33*Math.sin(a),s*58],
        [36+53*Math.cos(a+.38),53*Math.sin(a+.38),s*61],6,4)
    }
  }
  for(const s of sides){
    p.tube(Gold,[[-32,46,s*32],[-62,69,s*46],[-91,96,s*55],[-136,105,s*64]],5)
    p.wing(Glow,[-89,94,s*56],[-162,110,s*67],5,4)
    for(let j=0;j<7;j++){
      const x=22+j*39,y=(p.skin==='yanlong_2'?83:72)-j*3
      const z=63-j*2
      p.wing(j%2?Paint:Trim,[x,16,s*36],[x-91,y,s*z],19,10)
      p.wing(Gold,[x,15,s*43],[x-91,y,s*(z+2)],5,6)
      if(p.skin==='yanlong_1')p.wing(Glow,[x,12,s*49],[x-74,42,s*58],2,3)
      if(p.skin==='yanlong_2')p.wing(Paint,[x,18,s*45],[x-115,y-16,s*(z+12)],9,6)
      p.jewel(Glow,[x-42,42-j,s*(z*.53+29)],[13,6,6],-.56)
    }
    for(let j=0;j<4;j++){
      const x=-94-j*38
      p.wing(j%2?Gold:Paint,[x,-16,s*27],[x-71,42,s*53],15,11)
    }
    p.wing(Gold,[f-17,0,s*21],[f-144,42,s*39],12,6)
    p.wing(Glow,[f-11,0,s*24],[f-130,37,s*41],3,3)
  }
}

// 天龙的瞄准线穿过两端镜片。细镜筒、前物镜罩和调节轮之间留出透空的镜桥。
const scopeAxis=106
function longScope(p:Kit){
  const y=scopeAxis
  p.box(Ink,[81,34,0],[286,11,38])
  for(let j=0;j<18;j++)p.box(Steel,[-51+j*15.5,41,0],[10,5,40])
  p.disc(Carbon,85,y,0,21,235,false,32)
  for(const x of [16,155]){
    p.plate(Ink,0,32,[[x-17,42],[x-10,94],[x+10,94],[x+17,42]],2)
    p.box(Trim,[x,48,0],[45,11,49])
    p.disc(Paint,x,y,0,29,23,false,24)
    p.disc(Gold,x-9,y,0,30,4,false,24)
    for(const s of sides){
      p.box(Carbon,[x,y,s*27],[27,15,12])
      p.bolt(x,y,s*34,5)
      p.bolt(x,48,s*25,4)
    }
  }
  // 带屈光环的目镜和内凹的十字分划。
  p.bell(Paint,-54,y,36,36,21)
  p.disc(Ink,-85,y,0,37,66,false,32)
  p.disc(Trim,-74,y,0,39,32,false,32)
  for(let i=0;i<16;i++){
    const a=i*pi/8
    p.disc(Carbon,-75,y+39*Math.cos(a),39*Math.sin(a),2.2,21,false,6)
  }
  for(const x of [-107,-92,-56])p.disc(Gold,x,y,0,39,4,false,32)
  p.rim(Carbon,-118,y,0,35,5,false,36)
  p.dome(Glass,[-117,y,0],[6,31,31])
  p.rim(Glow,-122,y,0,29,1.2,false,36)
  p.rim(Glow,-123,y,0,8,.8)
  for(const s of sides){
    p.rod(Edge,[-124,y+s*11,0],[-124,y+s*27,0],.85)
    p.rod(Edge,[-124,y,s*11],[-124,y,s*27],.85)
  }
  p.disc(Glow,-124,y,0,1.8,2)
  // 外扩物镜，镶边沿镜罩渐收成云翼。
  p.bell(Trim,178,y,64,21,44)
  p.disc(Paint,271,y,0,44,61,false,32)
  p.disc(Carbon,310,y,0,46,18,false,32)
  p.disc(Glass,320,y,0,39,3,false,32)
  p.rim(Glow,322,y,0,36,1.5,false,32)
  for(const x of [243,296,314])p.disc(Gold,x,y,0,47,4,false,32)
  p.disc(Ink,86,y,0,27,52,false,24)
  p.rod(Trim,[86,y+20,0],[86,y+46,0],22,24)
  p.rod(Carbon,[86,y+28,0],[86,y+42,0],24,24)
  p.rod(Gold,[86,y+42,0],[86,y+45,0],24,24)
  for(const s of sides){
    p.disc(Carbon,86,y,s*29,23,21,true,24)
    p.disc(Gold,86,y,s*40,21,5,true,24)
    p.disc(Trim,86,y,s*43,17,4,true,24)
    if(p.skin==='tianlong_2'){
      for(const a of [0,pi/2])p.jewel(Glow,[86,y,s*46],[14,4,4],a)
      p.rim(Edge,86,y,s*46,11,1,true)
    }else if(p.skin==='tianlong_1'){
      p.rim(Paint,86,y,s*46,10,4,true)
      p.disc(Glow,86,y,s*47,4,3,true)
    }else p.jewel(Glow,[86,y,s*46],[7,13,4])
    for(let i=0;i<9;i++)p.box(i===4?Glow:Edge,[66+5*i,y+35,s*Math.sqrt(24**2-(20-5*i)**2)],[1.7,i%2?6:10,2])
    p.wing(Trim,[293,y+11,s*45],[249,y-12,s*45],12,4)
    p.wing(Gold,[291,y+12,s*49],[249,y-11,s*48],2.4,2)
  }
}

function skyDragon(p:Kit,f:number){
  longScope(p)
  // 长管、箍环和开槽制退器。
  p.disc(Carbon,(f+390)/2,0,0,14,f-390,false,24)
  p.bell(Trim,389,0,58,33,17)
  for(const x of [440,466,f-97,f-79])p.disc(Gold,x,0,0,17,6,false,24)
  p.disc(Ink,f-42,0,0,24,82,false,16)
  p.disc(Trim,f-78,0,0,26,9)
  p.disc(Steel,f-8,0,0,26,14)
  p.rim(Gold,f-1,0,0,19,2)
  p.disc(Ink,f,0,0,15,1)
  // 托腮板与后托，折叠脚架紧靠护木前缘。
  p.plate(Carbon,0,57,[[-360,23],[-350,36],[-217,36],[-157,11],[-202,-1],[-356,4]],3)
  p.plate(Ink,0,59,[[-364,-114],[-363,25],[-349,29],[-339,-116]],3)
  p.plate(Carbon,0,49,[[438,-29],[440,-8],[464,-8],[468,-29]],2)
  for(const s of sides){
    p.rod(Steel,[446,s*9,10*s],[f-84,s*9,10*s],2)
    for(let i=0;i<3;i++){
      const x=f-27-i*17
      p.box(Steel,[x,0,s*22],[12,32,4],-.23)
      p.box(Ink,[x,0,s*24],[8,26,3],-.23)
    }
    p.plate(Paint,s*31,5,[[-347,23],[-223,24],[-182,10],[-254,5],[-347,9]])
    p.rod(Gold,[-341,5,s*34],[-231,5,s*34],1.8)
    // 机匣两侧的龙瞳和贴合式鳞片，保留护木下方的握持空间。
    p.plate(Trim,s*43,10,[[-37,6],[-7,29],[119,26],[168,7],[98,-16],[14,-24]],2)
    for(let i=0;i<3;i++){
      const x=63+32*i
      p.wing(Paint,[x,1,s*49],[x-55,25,s*51],10,4)
      p.wing(Gold,[x,0,s*52],[x-52,23,s*54],2,2)
    }
    p.disc(Gold,15,0,s*50,24,8,true,24)
    p.dome(Glass,[15,0,s*54],[21,21,6])
    p.jewel(Glow,[15,0,s*61],[9,17,4])
    p.jewel(Ink,[15,0,s*65],[3,10,1])
    p.plate(Carbon,s*33,6,[[191,15],[380,15],[412,0],[389,-15],[211,-15]])
    for(let i=0;i<6;i++)p.box(i===5?Glow:Trim,[237+i*26,0,s*37],[16,16,3],-.38)
    p.rod(Gold,[202,18,s*36],[381,18,s*36],2)
    p.disc(Trim,453,-22,s*31,18,13,true)
    p.rod(Carbon,[453,-22,s*33],[576,-55,s*25],9)
    p.rod(Steel,[572,-54,s*25],[619,-65,s*24],6)
    p.disc(Ink,617,-65,s*24,11,17)
    p.bolt(453,-22,s*40,9)
  }
  p.rod(Steel,[-33,10,26],[-62,-19,73],7)
  p.dome(Carbon,[-63,-20,74],[14,13,16])
  p.disc(Gold,-63,-20,84,11,4,true)
}

// 哨兵：带斜槽的陶瓷滑套、后置灯阵、独立蓝钢内管和侧向锁扣。
function sentinel(p:Kit,f:number){
  p.muzzle(f,24,Trim)
  p.plate(Carbon,0,45,[[-48,-8],[-37,22],[-26,32],[16,32],[35,9],[16,-11]],2)
  p.plate(Paint,0,44,[[29,10],[47,32],[159,32],[182,18],[168,-7],[59,-9]],1.8)
  p.sight(-15,48,16,Trim)
  p.box(Ink,[-46,7,0],[12,27,37])
  p.box(Trim,[-53,7,0],[4,20,32])
  p.box(Ink,[-55,7,0],[2,16,28])
  for(let i=-1;i<=1;i++)p.box(i===0?White:Glow,[-57,7,i*9],[3,9,3])
  for(const s of sides){
    p.plate(Trim,s*24,6,[[-40,-3],[-25,25],[2,31],[19,17],[7,-4]],1)
    for(let i=0;i<4;i++)p.box(i===3?Glow:Ink,[-29+i*10,11,s*28],[5,20,3],-.38)
    p.plate(Ink,s*24,4,[[31,8],[51,26],[132,25],[146,10],[112,6]],1)
    if(p.skin==='pistol_1'){
      for(let j=0;j<10;j++)p.box(j%3?Gold:Glow,[54+6*j,15,s*28],[2,j%3?5:11,2])
    }else if(p.skin==='pistol_2'){
      for(let j=0;j<4;j++)p.disc(Glow,59+14*j,15,s*28,2+j,3,true)
    }else p.rod(Glow,[49,12,s*27],[112,12,s*27],2.2)
    for(let i=0;i<3;i++)p.box(Trim,[111+i*13,16,s*28],[6,23,4],-.39)
    p.bolt(153,9,s*25,4)
  }
  for(const s of sides){
    p.disc(Carbon,33,0,s*24,12,9,true,8)
    p.bolt(33,0,s*29,7)
    p.box(Glow,[80,-15,s*23],[34,4,5])
  }
  p.box(Ink,[70,32,0],[92,5,26])
  for(let i=0;i<6;i++)p.box(Steel,[34+14*i,36,0],[7,4,22])
  p.box(Carbon,[155,36,0],[28,11,13])
  p.box(Glow,[139,37,0],[5,9,5])
}

// 王狮手炮：鬃毛、红宝石、鎏金六室转鼓和扇形击锤。
function monarch(p:Kit){
  p.disc(Carbon,52,1,0,36,65,false,12)
  for(let i=0;i<6;i++){
    const a=i*pi/3,y=1+24*Math.cos(a),z=24*Math.sin(a)
    p.disc(Trim,53,y,z,14,56,false,8)
    p.disc(Glow,23,y,z,7,5,false,8)
  }
  for(const s of sides){
    p.wing(Gold,[23,9,s*15],[-35,53,s*26],12,6)
    p.wing(Paint,[19,13,s*19],[-30,50,s*30],6,5)
    for(let j=0;j<5;j++){
      p.wing(j%2?Gold:Trim,[191,6,s*26],[115-j*5,49-j*17,s*37],8,6)
    }
    p.jewel(Glow,[188,11,s*29],[9,4,4],-.29)
  }
  p.hub(56,1,35,26,Gold,p.skin==='heavy_2'?'gem':p.skin==='heavy_1'?'turbine':'seal')
  p.jewel(Glow,[1,27,0],[17,19,11])
  p.disc(Carbon,87,1,0,38,9,false,12)
  p.disc(Gold,94,1,0,37,6,false,12)
}

// 蜂群：成对的薄翅、外骨骼和蜂巢形能量匣。
function hive(p:Kit){
  for(const s of sides){
    for(let i=0;i<3;i++){
      const a:V=[78,19,s*18],b:V=[-83+i*21,53+i*5,s*(36+i*11)]
      p.wing(i%2?Trim:Paint,a,b,12,6)
      p.rod(Hot,[71,24,s*24],b,1.7)
    }
    p.plate(Carbon,s*30,4,[[1,19],[28,34],[78,21],[68,-7],[31,-12]],2)
    for(let i=0;i<5;i++){
      const x=19+10*i,y=9+(i%2)*14
      p.disc(Trim,x,y,s*35,9.5,6,true,6)
      if(p.skin==='auto_1')p.dome(Glow,[x,y,s*38],[6,6,5])
      else if(p.skin==='auto_2')p.rim(Glow,x,y,s*39,6,1.6,true,6)
      else p.disc(Glow,x,y,s*38,6.4,4,true,6)
    }
    p.jewel(Glow,[141,26,s*23],[16,6,5],.48)
    p.rod(Trim,[135,30,s*13],[129,63,s*37],2.5)
  }
}

// 龙首沿龙牙护锷和赤龙滑套两面延伸，双角、眼窝、上下颚分层。
function dragonHead(p:Kit,x:number,y:number,width:number){
  const ice=p.skin.endsWith('_2')
  for(const s of sides){
    const z=s*width
    const v=(a:number,b:number,d=0):V=>[x+a,y+b,z+s*d]
    const face=(c:number,d:number,xy:XY[])=>p.plate(c,z+d*s,4,xy.map(([a,b])=>[x+a,y+b]),.8)
    face(Gold,0,[[-53,5],[-22,24],[6,21],[25,8],[46,7],[54,-3],[49,-13],[8,-10],[-12,-25],[-47,-14],[-28,-6]])
    face(Paint,3,[[-43,4],[-16,21],[4,16],[26,5],[44,4],[47,-5],[21,-6],[4,-3],[-14,-18],[-31,-13],[-21,-5]])
    face(Trim,1,[[3,-14],[45,-16],[50,-12],[43,-24],[3,-22],[-16,-15]])
    for(let i=0;i<3;i++)p.wing(Edge,v(17+i*11,-7,5),v(15+i*11,i===2?-21:-15,5),3,2)
    p.wing(Ink,v(-19,10,6),v(19,0,6),10,3)
    p.jewel(Glow,v(0,5,10),[12,4,3],-.27)
    p.jewel(Ink,v(1,5,13),[1.6,4,1],-.21)
    p.wing(Gold,v(19,6,8),v(-36,26,11),5,4)
    p.wing(ice?Edge:Trim,v(-10,16,1),v(-69,38,7),7,6)
    p.wing(Gold,v(-28,22,2),v(-45,43,6),4,3)
    p.disc(Ink,x+39,y+1,z+s*6,3,1,true,8)
    for(let j=0;j<3;j++)p.wing(j===1?Trim:Paint,v(-14,7-j*8,3),v(-62-j*5,17-j*21,10),8,5)
    p.tube(Glow,[v(35,-7,6),v(9,-14,9),v(-26,-13,13),v(-46,-25,11)],1.35)
  }
}

// 雷龙：双导电轨、晶片散热鳞和带金属护圈的短筒瞄具。
function stormDrake(p:Kit,f:number){
  p.muzzle(f,31,Trim)
  p.plate(Carbon,0,61,[[-92,-17],[-84,39],[-28,85],[151,95],[229,42],[312,34],[296,-22]],2)
  p.disc(Paint,21,72,0,38,154,false,12)
  lens(p,-63,72,36,Trim)
  p.box(Steel,[267,51,0],[123,11,48])
  for(let i=0;i<8;i++)p.box(Carbon,[220+i*14,61,0],[8,9,42])
  const amethyst=p.skin==='leilong_2'
  for(const s of sides){
    p.plate(Paint,s*49,7,[[-83,19],[-47,53],[143,57],[215,23],[164,-9],[66,-26],[-37,-18]],2)
    p.rod(Trim,[135,24,s*54],[436,17,s*43],6)
    p.rod(Glow,[142,11,s*55],[417,4,s*44],2.6)
    for(let i=0;i<6;i++){
      const x=158+43*i
      p.wing(i%2?Paint:Trim,[x,0,s*52],[x-75,64-i*4,s*66],18,8)
      p.wing(Glow,[x-4,0,s*59],[x-66,53-i*4,s*68],3,3)
      if(amethyst)p.jewel(Glow,[x-29,20,s*67],[14,5,5],-.72)
    }
    p.wing(Trim,[-62,-11,s*30],[-238,51,s*45],17,8)
    p.wing(Glow,[-70,-8,s*39],[-223,45,s*48],3,3)
    p.tube(Trim,[[-67,49,s*30],[-113,79,s*45],[-132,92,s*45],[-169,93,s*46]],4)
    p.jewel(Glow,[-171,94,s*46],[22,4,5],-.2)
    p.wing(Paint,[f-22,0,s*26],[f-134,43,s*36],15,8)
    p.wing(Glow,[f-32,0,s*33],[f-125,41,s*38],3,3)
  }
  p.hub(27,14,57,39,Trim,p.skin==='leilong_1'?'seal':amethyst?'gem':'storm')
}

function crimson(p:Kit,f:number){
  p.muzzle(f,23,Trim,4)
  p.plate(Carbon,0,46,[[-53,-9],[-51,21],[-25,32],[f-13,23],[f-10,-13],[39,-18]],2)
  p.box(Paint,[54,28,0],[155,13,39])
  for(const s of sides){
    p.plate(Paint,s*24,4,[[-51,-3],[-39,26],[37,29],[57,10],[27,-8]])
    for(let i=0;i<5;i++)p.box(i===0?Glow:Trim,[-31+i*10,12,s*28],[5,21,4],-.4)
    p.wing(Gold,[81,13,s*21],[-42,46,s*30],10,5)
    p.disc(Trim,-46,21,s*19,7,14,true,8)
    p.disc(Glow,-54,22,s*17,3,4)
    if(p.skin==='chilong_1')p.rod(Glow,[-37,-3,s*27],[38,-3,s*27],2)
  }
  p.jewel(Glow,[-52,5,0],[5,10,7])
  dragonHead(p,f-73,7,26)
}

// 龙牙：独立握柄、双面斜刃、向上收尖的刀背。握柄中心与刀类手套共用原点。
function fang(p:Kit){
  const jade=p.skin==='longya_1', blood=p.skin==='longya_2'
  p.disc(Ink,-3,0,0,17,161)
  for(let i=-5;i<=4;i++)p.disc(i%3?Carbon:Trim,12*i,0,0,18.5,6,false,12)
  p.disc(Gold,-79,0,0,21,17,false,10)
  p.jewel(Glow,[-94,0,0],[18,14,14])
  p.disc(Trim,70,0,0,27,25,false,10)
  p.plate(Edge,0,5,[[81,-18],[140,-36],[216,-46],[268,-39],[316,-12],[360,44],[301,19],[220,13],[121,24],[87,18]],1)
  p.plate(Paint,0,8,[[82,8],[122,-24],[214,-36],[268,-30],[308,-8],[358,42],[300,20],[212,19],[120,30]],1)
  for(const s of sides){
    p.plate(Trim,s*6,2,[[124,-3],[175,-24],[249,-28],[294,-12],[324,13],[253,-19],[190,-17],[151,5]],.6)
    p.tube(Glow,[[120,-3,s*9],[179,-19,s*9],[261,-18,s*9],[312,7,s*7],[343,31,s*4]],1.6)
    p.wing(Gold,[86,3,s*16],[29,-64,s*25],14,6)
    p.wing(Glow,[82,4,s*22],[36,-58,s*27],3,3)
    for(let i=0;i<5;i++){
      const x=155+28*i
      p.wing(i%2?Paint:Trim,[x,2,s*6],[x-38,42-i*5,s*9],10,4)
      if(jade)p.jewel(Glow,[x-12,11,s*11],[8,4,4],-.72)
      if(blood)p.wing(Glow,[x,12,s*9],[x+21,33-i*3,s*11],4,3)
    }
  }
  dragonHead(p,104,3,19)
}

type Design = (kit:Kit, front:number) => void
const designs:Record<string,Design>={
  rifle:falcon, smg:racer, shotgun:furnace, sniper:winter, mg:foundry, carbine:plumage,
  pulse:thunder, dmr:verdant, yanlong:wyrm, tianlong:skyDragon,
  pistol:sentinel, heavy:monarch, auto:hive,
  leilong:stormDrake, chilong:crimson, longya:fang,
}

export function installGunwork(group:T.Group,id:string,skin:string){
  const draw=designs[id]
  if(!draw)return
  const data=group.userData,bore=data.muzzle[1]
  const key=id+'|'+skin
  let geo=geometry.get(key)
  if(!geo){
    const kit=new Kit(skin)
    draw(kit,data.front*1000)
    geo=kit.bake(bore)
    geo.computeBoundingBox()
    geometry.set(key,geo)
  }
  const mesh=new T.Mesh(geo,finish(id,skin))
  mesh.castShadow=true
  group.add(mesh)
  const height:Record<string,number>={rifle:132,smg:119,pistol:48,tianlong:scopeAxis,leilong:72}
  const aim=height[id]
  data.sight=aim?bore+aim*.001:Math.max(data.sight,geo.boundingBox!.max.y+.009)
}
