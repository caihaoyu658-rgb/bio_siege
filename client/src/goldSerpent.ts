import * as THREE from 'three'

// 轨迹依次经过上方、后侧、下方和前侧。弧长而非样条参数决定每节的间距。
const knots=[
  [235,137,0],[326,105,0],[484,84,-24],[592,102,-60],[776,198,-107],
  [954,155,-130],[1044,187,-138],[1081,279,-149],[1026,385,-143],
  [885,480,-100],[686,521,-12],[527,496,67],[351,443,110],[262,462,111],
  [247,523,131],[321,557,151],[453,569,118],[640,560,92],
  [773,512,145],[790,403,198],[671,350,211],[456,389,183],[247,401,139],
  [114,373,125],[85,281,115],[130,190,52]
]
const steps=32
const curve=new THREE.CatmullRomCurve3(knots.map(p=>new THREE.Vector3(...p)),true)
curve.arcLengthDivisions=steps*knots.length
const lengths=curve.getLengths(curve.arcLengthDivisions)
const arc=(i:number)=>lengths[i*steps]
const total=arc(knots.length)
export function orbitTexture(){
  const count=1024, pixels=new Float32Array(count*4)
  for(let i=0;i<count;i++) curve.getPointAt(i/count).toArray(pixels,4*i)
  const map=new THREE.DataTexture(pixels,count,1,THREE.RGBAFormat,THREE.FloatType)
  map.wrapS=THREE.RepeatWrapping
  map.needsUpdate=true
  return {map,total,tail:arc(16)}
}

type Section=[number,number,number,number,number,number?]
export function goldSerpent(){
  const position:number[]=[], uv:number[]=[], finish:number[]=[], travel:number[]=[], indices:number[]=[]
  function vertex(x:number,y:number,z:number,u:number,v:number,s:number,m=0){
    position.push(x,y,z)
    uv.push(u/1128,v/647)
    finish.push(m)
    travel.push(s)
  }
  function grid(rows:number,cols:number,point:(i:number,j:number)=>void){
    const start=travel.length
    for(let i=0;i<=rows;i++) for(let j=0;j<=cols;j++){
      point(i,j)
      const a=start+i*(cols+1)+j
      if(i&&j) indices.push(a-cols-2,a-1,a,a-cols-2,a,a-cols-1)
    }
  }
  // 头部各截面的上缘、下缘和厚度。用椭圆截面分别塑造颅骨、吻、下颌、眉弓和鬃毛。
  const tangent=curve.getTangentAt(0), angle=Math.atan2(tangent.y,tangent.x)
  const cos=Math.cos(angle),sin=Math.sin(angle)
  function head(x:number,y:number,z:number,m=0) {
    vertex((x-235)*cos+(y-137)*sin,(y-137)*cos-(x-235)*sin,z,x,y,0,m)
  }
  function loft(sections:Section[],side=1,segments=16){
    grid(sections.length-1,segments,(i,j)=>{
      const [x,y,b,c,w,z=0]=sections[i], a=j*Math.PI*2/segments,t=.5+.5*Math.cos(a)
      head(x+(b-x)*t,y+(c-y)*t,(z+w*Math.sin(a))*side)
    })
  }
  loft([[174,157,174,158,1],[180,135,188,184,20],[193,115,205,190,34],[218,102,232,182,43],
    [242,86,258,178,45],[280,75,299,169,44],[313,65,333,157,43],[353,59,366,145,38],[392,79,397,122,21]])
  loft([[144,171,144,174,3],[149,166,152,183,14],[163,161,166,189,22],[178,158,185,190,23],
    [195,148,195,187,26],[206,146,220,176,32]])
  loft([[151,185,154,190,8],[166,181,168,203,16],[187,180,188,201,20],[222,165,219,184,27]])
  loft([[156,196,189,194,13],[161,209,179,208,11],[167,220,176,224,6],[176,232,177,233,0]])
  for(const d of [-1,1]){
    loft([[180,137,186,145,4,23],[200,115,208,144,10,34],[238,92,235,133,13,39],[280,71,264,117,7,39],[307,57,308,58,0,41]],d)
    loft([[188,156,192,159,2,26],[231,154,228,173,11,38],[264,138,273,163,13,42],
      [300,123,299,151,10,46],[337,121,325,133,5,51],[363,109,364,110,0,53]],d)
    loft([[208,175,213,177,2,26],[259,155,258,182,10,33],[286,164,285,186,9,37],[333,173,310,185,4,43],[347,168,347,169,0,43]],d)
    loft([[234,110,251,128,8,34],[259,87,274,110,12,41],[282,73,297,92,12,47],
      [307,65,314,83,10,50],[349,54,355,74,9,55],[376,39,384,47,6,61],[391,10,394,28,4,67],[396,5,397,6,0,69]],d)
    loft([[276,80,298,88,10,46],[307,47,317,62,8,51],[323,18,328,32,5,58],[331,6,332,7,0,60]],d)
    loft([[198,106,214,111,7,19],[220,76,232,83,7,25],[252,53,252,66,5,29],[264,23,265,27,0,33]],d)
    loft([[263,101,286,137,12,30],[321,65,331,122,19,33],[373,49,382,101,15,34],[429,31,408,73,9,33],[449,17,450,18,0,31]],d)
    loft([[303,128,312,162,12,32],[360,101,370,158,20,31],[412,95,413,135,12,28],[451,90,452,91,0,25]],d)
    // 双侧长须，截面逐渐收束。
    const beard=new THREE.CatmullRomCurve3((d>0?
      [[170,181,20],[235,172,43],[285,216,67],[338,224,76],[439,155,68],[505,189,61],[531,189,58]]:
      [[164,169,15],[149,143,40],[92,159,65],[90,134,82],[123,111,90],[153,103,89],[162,93,87]]
    ).map(p=>new THREE.Vector3(...p)))
    const frames=beard.computeFrenetFrames(48,false)
    grid(48,5,(i,j)=>{
      const a=j*Math.PI*2/5, r=2.2-1.9*i/48
      const p=beard.getPointAt(i/48).addScaledVector(frames.normals[i],r*Math.cos(a)).addScaledVector(frames.binormals[i],r*Math.sin(a))
      head(p.x,p.y,d*p.z,2)
    })
  }

  // 沿躯干连续放样。UV 区间避开原画中被装甲挡住的部位。
  const radii=[36,45,48,47,31,37,39,41,33,22,15,21,35,38,39,30,12,0]
  const radius=(s:number)=>{
    let k=1
    while(k<17&&s>arc(k)) k++
    return THREE.MathUtils.lerp(radii[k-1],radii[k],(s-arc(k-1))/(arc(k)-arc(k-1)))
  }
  const strips=[
    [[340,71,359,147],[408,57,421,138],[482,44,486,132],[552,48,532,134],[619,64,580,145],[683,99,629,168],[709,128,659,191]],
    [[836,166,847,228],[890,145,909,209],[953,132,951,193],[1018,142,988,203],[1075,179,1022,222],[1107,229,1038,253],[1115,266,1043,277]],
    [[966,429,987,440],[908,470,919,484],[823,499,833,517],[732,513,735,534],[637,509,635,532],[565,492,554,516],[484,460,461,490],[413,427,400,470],[346,416,349,464],[276,430,311,472],[238,461,298,489],[226,507,290,504],[256,550,309,530],[321,576,333,550],[406,590,408,566]]
  ]
  // 在相邻纹理区间交界处交叠采样，避免龙身转到正面时出现整圈接缝。
  const transitions=new Map<number,number[]>()
  let previous:number[][]|undefined
  function tube(start:number,end:number,strip:number[][]){
    const rows=Math.ceil((end-start)/6)
    grid(rows,32,(i,j)=>{
      const s=start+(end-start)*i/rows, a=j*Math.PI/16
      const f=i/rows*(strip.length-1)
      const k=Math.min(strip.length-2,Math.floor(f))
      const [x,y,b,c]=strip[k].map((v,n)=>THREE.MathUtils.lerp(v,strip[k+1][n],f-k))
      const t=.5+.49*Math.cos(a), r=radius(s)*(1+.014*Math.sin(.35*s+Math.sin(a*8)))
      if(previous && s-start<49){
        const [u,v,p,q]=previous[previous.length-1]
        transitions.set(travel.length,[(u+(p-u)*t)/1128,(v+(q-v)*t)/647,1-THREE.MathUtils.smoothstep(s-start,0,42)])
      }
      vertex(0,Math.cos(a)*r,Math.sin(a)*r,x+(b-x)*t,y+(c-y)*t,s)
    })
    previous=strip
  }
  tube(39,arc(4)-60,strips[0])
  tube(arc(4)-60,arc(7),strips[1])
  tube(arc(7),arc(9),strips[0].slice(2))
  tube(arc(9),arc(16),strips[2])
  // 背鳍由多层弧形脊片组成，尾部过渡为分叉的火舌。
  function plume(s:number,length:number,height:number,offset:number,side:number,tail=false){
    grid(12,8,(i,j)=>{
      const t=i/12,a=j*Math.PI/4, f=Math.sin(t*Math.PI)
      const w=(tail?16:9)*(1-t)*(.65+f)
      const y=offset-height*(t+.37*Math.sin(1.85*Math.PI*t))+Math.cos(a)*w
        + (tail?15*Math.sin(9*t+side*2):7*Math.sin(6*t))*t
      vertex(0,y,side*(8+17*t)+Math.sin(a)*w*.56,409+t*108,49+Math.cos(a)*9,s+length*t,5)
    })
  }
  for(let i=0,s=arc(1);s<arc(16);i++,s+=31){
    const r=radius(s)
    plume(s,78+19*Math.cos(i*3),r*(.67+.31*Math.sin(i*2)),.82*-r,0)
    if(i%2===0) for(const side of [-1,1]) plume(s,59,r*.49,-r*.62,side)
  }
  for(let i=-3;i<=3;i++) plume(arc(16)-65,246-32*Math.abs(i),i*13,-6,Math.sin(i*4),true)
  const geo=new THREE.BufferGeometry()
  const blend=new Float32Array(travel.length*3)
  transitions.forEach((value,i)=>blend.set(value,i*3))
  geo.setAttribute('joinUV',new THREE.BufferAttribute(blend,3))
  for(const [name,data,size] of [['position',position,3],['uv',uv,2],['finish',finish,1],['travel',travel,1]] as const)
    geo.setAttribute(name,new THREE.Float32BufferAttribute(data,size))
  geo.setIndex(indices)
  // 曲线上的法线在直体空间计算。
  const p=geo.attributes.position
  travel.forEach((s,i)=>p.setX(i,p.getX(i)+s))
  geo.computeVertexNormals()
  geo.setAttribute('position',new THREE.Float32BufferAttribute(position,3))
  geo.boundingBox=new THREE.Box3(new THREE.Vector3(-.21,-.27,-.67),new THREE.Vector3(.21,.27,.35))
  geo.boundingSphere=new THREE.Sphere(new THREE.Vector3(0,0,-.15),.63)
  return geo
}
