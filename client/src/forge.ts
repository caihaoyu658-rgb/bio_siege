import * as T from 'three'
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js'
import type {CharacterModel} from './actors'
import {finishes} from './paint'
import {bindLivery} from './livery'

const loader=new GLTFLoader()
const roster='guardian dash overdrive falcon swat scout rescue research ripper hunter butcher shade hook brute'.split(' ')
export const props='yanlong tianlong rifle smg shotgun pistol knife heavy auto mg pulse dmr sniper carbine leilong chilong longya'.split(' ')
// 龙裔武器复用原画底模，龙牙由立体刃面直接构建。
export const chassis=(id:string)=>id==='leilong'?'yanlong':id==='chilong'?'pistol':id
export const relicIds:Record<string,string>={guardian:'sunshield',dash:'glaive',overdrive:'orb'}
export const builtInMaps=new Set(['cordon','terminus','silo','alpine','bastion'])
const pending=new Map<string,Promise<void>>()
const library=new Map<string,T.Group>()
export async function fetchArt(ids:string[]=[...roster,...props]){
  await Promise.all(ids.map(key=>{
    const id=chassis(key)
    if(id==='longya')return
    // 轻量地图使用客户端批量生成的地标，其他地图加载 Blender 场景。
    if(builtInMaps.has(id))return
    if(!pending.has(id))pending.set(id,loader.loadAsync(import.meta.env.BASE_URL+'assets/forge/'+id+'.glb').then(g=>{
      library.set(id,g.scene)
    }).catch(err=>{pending.delete(id);throw err}))
    return pending.get(id)
  }))
}
export function landmark(key:string){return library.get(key)?.clone()}
// 绯隼在 Blender 内烘焙了顶点颜色和接触阴影。三个分量分别记录粗糙度、
// 金属度、发光强度，羽片和光源无需拆成多个绘制批次。
function falconMaterial(mat:T.MeshStandardMaterial) {
  mat.vertexColors=true
  mat.onBeforeCompile=shader=>{
    shader.vertexShader='attribute vec3 _surface; varying vec3 vFinish;\n'+shader.vertexShader
      .replace('#include <begin_vertex>', '#include <begin_vertex>\n vFinish = _surface;')
    shader.fragmentShader='varying vec3 vFinish;\n'+shader.fragmentShader
      .replace('#include <roughnessmap_fragment>', 'float roughnessFactor = vFinish.x;')
      .replace('#include <metalnessmap_fragment>', 'float metalnessFactor = vFinish.y * .75;')
      .replace('#include <opaque_fragment>', `
        vec3 sky = reflect(-normalize(vViewPosition),normal);
        float stripe = pow(max(0.,1.-abs(sky.y-.42)),9.);
        float edge = pow(max(0.,1.-abs(dot(normalize(vViewPosition),normal))),3.);
        outgoingLight += diffuseColor.rgb * (.18 + vFinish.z +
          metalnessFactor * (.52 + .88*stripe + .28*sky.y));
        outgoingLight += vec3(.32,.39,.5) * edge * (.22 + metalnessFactor);
        #include <opaque_fragment>
      `)
  }
  mat.customProgramCacheKey=()=>'falcon'
}
export function asset(id:string,skin=''){
  const base=library.get(id)?.children[0] as T.Mesh<T.BufferGeometry,T.MeshStandardMaterial>|undefined
  if(!base)return
  const mat=base.material.clone()
  mat.roughness=.61
  mat.metalness=.09
  mat.side=T.DoubleSide
  const paint=finishes[skin]
  const coated=paint && id!=='knife'
  if(mat.map){mat.map.anisotropy=4;mat.map.minFilter=T.LinearMipmapLinearFilter}
  mat.onBeforeCompile=shader=>{
    if(coated){
      bindLivery(shader,skin)
      // 旧画中有独立金线的枪款，保留一层异色金属包边。
      const filigree:Record<string,number>={
        carbine_1:0xf8b957,carbine_2:0x9beeff,dmr_1:0xb6ddff,dmr_2:0xffbe4f,
        tianlong_1:0xffba4b,tianlong_2:0xd4e8ff,yanlong_2:0xffecbe,heavy_2:0xffc88e,
      }
      shader.uniforms.gild={value:new T.Color(filigree[skin]??0)}
      shader.uniforms.porcelain={value:skin==='yanlong_2'?1:0}
      shader.fragmentShader='uniform vec3 gild; uniform float porcelain;\n'+shader.fragmentShader
    }
    else if(paint){
      shader.uniforms.finish={value:new T.Color(paint[0])}
      shader.uniforms.accent={value:new T.Color(paint[1])}
      shader.fragmentShader='uniform vec3 finish, accent;\n'+shader.fragmentShader
    }
    shader.fragmentShader=shader.fragmentShader.replace('#include <map_fragment>',`
      #include <map_fragment>
      vec3 c=diffuseColor.rgb;
      if(min(c.r,c.b)>.29 && c.g<.08)c=vec3(.048,.027,.057);
      float lum=dot(c,vec3(.28,.57,.15));
      ${coated?`
        // 亮度保留原画中的刻线、接触阴影和反光，饱和度区分漆面与裸露金属。
        float peak=max(max(c.r,c.g),c.b);
        float sat=(peak-min(min(c.r,c.g),c.b))/(peak+.04);
        float mid=smoothstep(.045,.66,peak);
        float spec=smoothstep(.54,1.,lum);
        vec3 metal=vec3(.53,.65,.82)*lum;
        vec3 lacquer=enamel[0]*(.4*peak+.83*lum+.17*mid);
        vec3 stripe=enamel[1]*(.21*peak+lum*1.42);
        float accent=smoothstep(.35,.86,sat)*smoothstep(.1,.72,peak);
        vec3 panels=mix(lacquer,stripe,accent);
        float gold=smoothstep(.02,.2,c.g-c.b)*smoothstep(.0,.13,c.r-c.b);
        if(gild.r>0.) panels=mix(panels,gild*(lum*1.37+.2*peak),gold);
        panels=mix(panels,enamel[0]*(.8*peak+.6*lum),porcelain*.78*mid);
        panels=inlay(panels,enamel[1]*mid,mid*.4);
        vec3 dyed=mix(metal,panels,clamp(.55+sat*.36+.37*mid,0.,1.));
        // 留一层原画反射色，避免深色漆压掉雕花与明暗转折。
        c=dyed*.88+c*.12+vec3(.15,.17,.2)*spec+enamel[2]*pow(peak,4.)*sat*.18;
      `:paint?'c=mix(c,mix(finish*lum*1.8,accent,smoothstep(.35,.87,lum)),.72);':''}
      diffuseColor.rgb=c*.39;
      totalEmissiveRadiance+=c*.65;
    `)
  }
  mat.customProgramCacheKey=()=>coated?'enamel':paint?'skin':'natural'
  if(id==='falcon')falconMaterial(mat)
  const mesh=new T.Mesh(base.geometry,mat)
  mesh.castShadow=true
  return mesh
}
const bindings=new Map<string,T.BufferGeometry>()
// Attach an independent rig to the Blender geometry. Only immutable rest data is shared.
export function performer(id:string,cute:boolean,side:string):CharacterModel|undefined{
  const base=asset(id)
  if(!base)return
  const root=new T.Group(),rig:T.Bone[]=[]
  function bone(name:string,x:number,y:number,parent?:T.Bone){
    const b=new T.Bone()
    b.name=name;b.position.set(x,y,0)
    ;(parent??root).add(b);rig.push(b)
    return b
  }
  const trunk=bone('Body',0,.94)
  const falcon=id==='falcon'
  const head=bone('Head',0,falcon?.69:.60,trunk)
  for(const s of [1,-1]){
    const end=s>0?'R':'L'
    if(falcon){
      // 与 Blender 的肩、肘、腕三点对齐。反解时沿用 30 厘米的标准骨长。
      const unit=1.85/964
      const arm=bone('Arm'+end,s*106*unit,779*unit)
      const elbow=bone('Elbow'+end,s*134*unit,664*unit)
      arm.rotation.z=s*Math.atan2(28,115)
      elbow.rotation.z=s*Math.atan2(36,119)
      arm.scale.y=Math.hypot(28,115)*unit/.3
      elbow.scale.y=Math.hypot(36,119)*unit/.3
    }else{
      const arm=bone('Arm'+end,s*.204,.47,trunk)
      bone('Elbow'+end,s*.076,-.31,arm)
    }
    const leg=bone('Hip'+end,s*(falcon?.09:.112),falcon?1.05:.91)
    bone('Knee'+end,s*(falcon?.05:.025),falcon?-.4:-.44,leg)
  }
  const hand=new T.Object3D()
  hand.position.set(.034,-.235,-.04)
  rig[3].add(hand)
  let geo=bindings.get(id)
  if(!geo){
    geo=base.geometry.clone()
    const pos=geo.attributes.position
    const inds=new Uint16Array(pos.count*4),weights=new Float32Array(pos.count*4)
    const smooth=T.MathUtils.smoothstep
    const joints=geo.attributes._joint_id
    if(falcon){
      // GLB 中的自然垂手用于静态展示，持刀时使用与刀柄绑定的握拳和防守手。
      const indices=geo.index!
      geo.setIndex(Array.from(indices.array).filter(i=>joints.getX(i)<10))
    }
    for(let i=0;i<pos.count;i++){
      const x=pos.getX(i),y=pos.getY(i),z=pos.getZ(i),a=Math.abs(x),k=i*4,j=x>0?2:6
      if(falcon){
        const b=joints.getX(i)
        // 握刀时给手套腕垫留出空间，保持两段骨骼的握点不变。
        if(b===3||b===7){
          const fit=1-smooth(y,1.045,1.19)
          const sign=b===3?1:-1
          pos.setXYZ(i,x-(x-sign*.296)*fit*.23,y+fit*.026,z*(1-fit*.22))
        }
        inds[k]=b<10?b:0
        weights[k]=b===4||b===8?1-smooth(y,1,1.15):1
        weights[k+1]=1-weights[k]
        continue
      }
      const limb=smooth(a,.135,.26)*(1-smooth(y,1.32,1.52))*smooth(y,.77,.89)
      const neck=smooth(y,1.49,1.63)
      const leg=(1-smooth(y,.76,.98))*(1-limb)
      const bend=smooth(y,leg>limb?.38:1.01,leg>limb?.56:1.20)
      const w=Math.max(leg,limb)*(1-.71*smooth(z,.10,.23)*smooth(y,.16,.36))
      inds[k]=0; inds[k+1]=1;inds[k+2]=j+(leg>limb?2:0);inds[k+3]=inds[k+2]+1
      weights[k]=1-w-neck;weights[k+1]=neck;weights[k+2]=w*bend;weights[k+3]=w*(1-bend)
    }
    geo.setAttribute('skinIndex',new T.Uint16BufferAttribute(inds,4))
    geo.setAttribute('skinWeight',new T.Float32BufferAttribute(weights,4))
    bindings.set(id,geo)
  }
  const mesh=new T.SkinnedMesh(geo,base.material)
  mesh.frustumCulled=false;mesh.castShadow=true
  root.add(mesh);root.updateMatrixWorld(true);mesh.bind(new T.Skeleton(rig))
  if(cute){head.scale.setScalar(1.4);mesh.scale.setScalar(.93)}
  if(side){
    const band=new T.Mesh(new T.TorusGeometry(.235,.013,6,28),new T.MeshBasicMaterial({color:side==='red'?0xff3042:0x229aff}))
    band.rotation.x=Math.PI/2;band.position.y=.48;trunk.add(band)
    band.material.addEventListener('dispose',()=>band.geometry.dispose())
    base.material.addEventListener('dispose',()=>band.material.dispose())
  }
  const mixer=new T.AnimationMixer(root)
  function motion(name:string,speed:number,stride:number,attack=false){
    const tracks:T.KeyframeTrack[]=[]
    const times=[0,.25,.5,.75,1].map(t=>t*speed)
    function track(part:string,values:number[]){tracks.push(new T.NumberKeyframeTrack(part,times,values))}
    track('Body.position[y]',[.94,.951,.94,.951,.94])
    track('Head.rotation[y]',[0,.03,0,-.03,0])
    const armed=['swat','scout','rescue','research'].includes(id)
    for(const s of [1,-1]){
      const end=s>0?'R':'L'
      track('Hip'+end+'.rotation[x]',[stride*s,0,-stride*s,0,stride*s])
      track('Knee'+end+'.rotation[x]',[0,s>0?0:-stride,0,s>0?-stride:0,0])
      if(falcon)continue
      const a=armed?.53:relicIds[id]&&s>0?.17:0
      track('Arm'+end+'.rotation[x]',attack?[a,-.4,1.2,.52,a]:[a-stride*s*.52,a,a+stride*s*.52,a,a-stride*s*.52])
      const elbow=armed?1.05:relicIds[id]&&s>0?.78:.09
      track('Elbow'+end+'.rotation[x]',times.map(()=>elbow))
    }
    return mixer.clipAction(new T.AnimationClip(name,speed,tracks))
  }
  return {rigName:id,root,mixer,hand,actions:{idle:motion('idle',3,0),run:motion('run',.68,.53),
    walk:motion('walk',1,.28),attack:motion('attack',.46,0,true)},materials:[base.material],baseColors:[base.material.color.clone()],pose:[]}
}
