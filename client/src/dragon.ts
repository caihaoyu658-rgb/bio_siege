import * as THREE from 'three'
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js'

// 面朝 +Z 的龙首和逐节鳞甲按弧长采样。每种龙共享一份网格与材质，
// 顶点着色器将龙体弯到轨迹上，不给每名玩家逐帧创建骨骼或更新缓冲区。
const dragons = new Map<string,THREE.Mesh>()
type V = [number,number,number]
function geometry(ice:boolean):THREE.BufferGeometry{
  const [hide,brow,crest,fire,bone]=ice?[0x216bc0,0x1d3477,0x91eaff,0x1ce4ff,0xfcffff]:[0xe13118,0x781737,0xffbc40,0xff6a1d,0xfff6be]
  const parts:THREE.BufferGeometry[]=[]
  let distance=0
  function add(mesh:THREE.BufferGeometry,c:number,glow=0):void{
    const geo=mesh.index?mesh.toNonIndexed():mesh
    geo.deleteAttribute('uv')
    const n=geo.getAttribute('position').count,rgb=new Float32Array(n*3)
    const color=new THREE.Color(c)
    for(let i=0;i<n;i++) color.toArray(rgb,i*3)
    geo.setAttribute('color',new THREE.BufferAttribute(rgb,3))
    geo.setAttribute('travel',new THREE.BufferAttribute(new Float32Array(n).fill(distance),1))
    geo.setAttribute('glimmer',new THREE.BufferAttribute(new Float32Array(n).fill(glow),1))
    parts.push(geo)
  }
  function oval(c:number,p:V,s:V,g=0,tilt=0){
    add(new THREE.SphereGeometry(1,9,6).scale(...s).rotateZ(tilt).translate(...p),c,g)
  }
  function thorn(c:number,a:V,b:V,rad:number,end=0,g=0){
    const delta=new THREE.Vector3(...b).sub(new THREE.Vector3(...a))
    const mid=delta.clone().multiplyScalar(.5).add(new THREE.Vector3(...a))
    const shape=new THREE.CylinderGeometry(end,rad,delta.length(),6)
    shape.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0,1,0),delta.normalize()))
    add(shape.translate(...mid.toArray()),c,g)
  }
  oval(hide,[0,0,0],[.038,.034,.046])
  oval(brow,[0,-.012,.029],[.033,.016,.041])
  oval(bone,[0,-.021,.042],[.025,.009,.035],.18)
  oval(hide,[0,-.002,.045],[.027,.013,.032])
  oval(crest,[0,.006,.067],[.026,.01,.015],.26)
  oval(fire,[0,.032,.012],[.009,.008,.021],1)
  for (const d of [-1,1]) {
    oval(brow,[.011*d,.013,.072],[.005,.003,.005])
    oval(bone,[.026*d,.013,.026],[.012,.009,.015],1,d*.3)
    oval(brow,[.032*d,.014,.034],[.004,.007,.004])
    thorn(crest,[.008*d,.019,.043],[.05*d,.039,-.025],.009,.001,.45)
    // 分叉金角、耳鳍、双侧鬃毛与须
    thorn(bone,[.019*d,.024,-.005],[.045*d,.068,-.051],.009,.004,.34)
    thorn(crest,[.045*d,.068,-.051],[.042*d,.075,-.087],.005,0,.55)
    thorn(bone,[.036*d,.051,-.035],[.033*d,.081,-.03],.005,0,.4)
    thorn(hide,[.026*d,.013,-.013],[.065*d,.035,-.043],.016)
    for(let n=0;n<4;n++) thorn(n%2?crest:fire,[.025*d,.015-n*.012,-.003],[d*(.048+n*.005),.02-n*.018,-.067+n*.005],.011,0,.47)
    thorn(bone,[.018*d,-.014,.061],[.017*d,-.025,.06],.004,0,.3)
    const whisker=new THREE.CatmullRomCurve3([[.021*d,.003,.067],[.05*d,.007,.076],[.084*d,-.022,.043],[.078*d,-.026,-.021],[.072*d,-.011,-.05]].map(v=>new THREE.Vector3(...v)))
    add(new THREE.TubeGeometry(whisker,15,.0015,4,false),crest,1)
  }
  for(let i=1;i<=23;i++){
    distance=i*.023
    const r=.028*(1-Math.pow(i/25,2.4))
    oval(i%2?hide:brow,[0,0,0],[r,r,.022],.09)
    oval(crest,[0,-r*.6,.004],[r*.78,r*.5,.017],.24)
    thorn(crest,[0,r*.8,0],[0,r*1.86,-.031],r*.38,0,.64)
    for(const d of [-1,1]){
      thorn(hide,[r*d*.73,r*.16,0],[r*d*1.19,r*.4,-.032],r*.43,0,.15)
      thorn(fire,[r*d*.95,r*.16,.006],[r*d*1.24,r*.4,-.022],.003,0,.96)
      if(i===5||i===13){
        thorn(hide,[r*d,0,0],[d*.046,-.024,-.018],.009,.007)
        thorn(crest,[d*.046,-.024,-.018],[d*.049,-.032,.006],.008,.005,.25)
        for(let j=-1;j<=1;j++) thorn(bone,[d*.049,-.032,.006],[d*(.05+j*.008),-.042,.018],.004)
      }
    }
  }
  for(let d=-2;d<=2;d++) thorn(d%2?fire:crest,[0,0,.02],[d*.014,.025-Math.abs(d)*.014,-.077+Math.abs(d)*.01],.009,0,.78)
  const merged=mergeGeometries(parts)!
  merged.boundingSphere=new THREE.Sphere(new THREE.Vector3(0,0,-.27),.84)
  return merged
}

export function dragon(id:string):THREE.Mesh{
  let mesh=dragons.get(id)
  if(!mesh){
    const ice=id==='tianlong'
    const material=new THREE.ShaderMaterial({
      uniforms:{clock:{value:0},radius:{value:ice?.42:.32},center:{value:ice?-.31:-.235}},
      vertexColors:true,
      vertexShader:`
        uniform float clock, radius, center;
        attribute float travel, glimmer;
        varying vec3 painted;
        vec3 path(float t){
          return vec3(.142*cos(t), .123*sin(2.*t+.35)+.034*sin(4.*t+clock), center+radius*sin(t));
        }
        void main(){
          float t=clock;
          for(int i=0;i<6;i++){
            t -= travel*.00166667/max(.001,length(path(t+.005)-path(t-.005)));
          }
          vec3 forward=normalize(path(t+.01)-path(t-.01));
          vec3 across=normalize(cross(vec3(0.,1.,0.),forward));
          mat3 basis=mat3(across,cross(forward,across),forward);
          vec3 N=normalize(normalMatrix*basis*normal);
          vec3 p=path(t)+basis*position;
          float diffuse=.5+.78*max(0.,dot(N,normalize(vec3(.35,.85,.5))));
          float rim=pow(1.-abs(N.z),2.);
          painted=color*(mix(diffuse,1.42,glimmer)+.34*rim)+.12*rim;
          gl_Position=projectionMatrix*modelViewMatrix*vec4(p,1.);
        }
      `,
      fragmentShader:`
        varying vec3 painted;
        void main(){
          gl_FragColor=vec4(painted,1.);
          #include <colorspace_fragment>
        }
      `,
    })
    mesh=new THREE.Mesh(geometry(ice),material)
    mesh.frustumCulled=false
    mesh.name='orbit'
    dragons.set(id,mesh)
  }
  return mesh.clone()
}
