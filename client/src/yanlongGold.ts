import * as THREE from 'three'
import { goldArmor, unit } from './goldArmor'
import { goldSerpent, orbitTexture } from './goldSerpent'

const vertexShader=`
  attribute float finish;
  varying vec2 atlas;
  varying float materialId;
  varying vec3 N, local;
  uniform float clock;
  #ifdef SERPENT
    #ifndef EMBER
      attribute vec3 joinUV;
      varying vec3 joinArt;
    #endif
    attribute float travel;
    uniform sampler2D track;
    uniform float lap;
    vec3 path(float s){
      float t=fract(s/lap)*1024.;
      int i=int(t);
      vec3 a=texelFetch(track,ivec2(i,0),0).xyz;
      vec3 b=texelFetch(track,ivec2((i+1)%1024,0),0).xyz;
      vec3 p=mix(a,b,fract(t));
      float wave=s/lap*31.41592654+clock*2.;
      p.y+=9.*sin(wave);
      p.z+=14.*cos(wave);
      return p;
    }
  #endif
  void main(){
    atlas=uv;
    materialId=finish;
    local=position;
    vec3 pos=position, n=normal;
    #ifdef SERPENT
      #ifndef EMBER
        joinArt=joinUV;
      #endif
      float s=travel-lap*clock/12.5;
      // 用弦方向带动整个头部，避免过急弯时面部和角被扭曲。
      bool head=travel==0.;
      float bend=head?43.:0.;
      s+=bend;
      float span=head?76.:16.;
      vec3 along=normalize(path(s+span)-path(s-span));
      vec3 down=normalize(vec3(-along.y,along.x,0.));
      float roll=3.14159265*smoothstep(-.84,.84,-along.x);
      down=down*cos(roll)+cross(along,down)*sin(roll);
      vec3 across=cross(along,down);
      mat3 frame=mat3(along,down,across);
      vec3 offset=position-vec3(bend,0.,0.);
      if(finish==2.) offset.y+=6.*sin(clock*3.+position.x*.03);
      #ifdef EMBER
        float phase=clock*2.7+travel*.029;
        offset.y+=sin(phase)*8.;
        if(finish==3.) offset.y-=38.*sin(phase*.5);
        if(finish==4.) offset.y+=12.*sin(phase+uv.x*4.)*uv.x;
      #endif
      vec3 q=path(s)+frame*offset;
      pos=vec3(-q.z,310.-q.y,q.x-750.)*${unit};
      vec3 norm=frame*normal;
      n=vec3(-norm.z,-norm.y,norm.x);
      local.x=travel;
    #endif
    N=normalMatrix*n;
    gl_Position=projectionMatrix*modelViewMatrix*vec4(pos,1.);
    #ifdef EMBER
      float size=finish==3.?3.5:56.;
      if(finish==1.){
        gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
        size=68.;
      }
      if(finish!=4.) gl_Position.xy+=uv*size*${unit}*length(modelViewMatrix[0].xyz)*vec2(projectionMatrix[0][0],projectionMatrix[1][1]);
    #endif
  }
`
const fragmentShader=`
  #ifdef SERPENT
    varying vec3 joinArt;
  #endif
  uniform sampler2D art;
  uniform float clock;
  varying vec2 atlas;
  varying float materialId;
  varying vec3 N,local;
  void main(){
    vec3 n=normalize(N);
    if(n.z<0.) n=-n;
    float rim=pow(1.-abs(n.z),3.);
    float sun=max(0.,dot(n,normalize(vec3(-.35,.85,.45))));
    float spec=pow(max(0.,dot(n,normalize(vec3(-.32,.41,.85)))),26.);
    float pulse=.5+.5*sin(clock*4.-atlas.x*26.);
    vec3 heat=vec3(1.,.105,.004);
    vec3 c=texture2D(art,atlas).rgb;
    // 去掉轮廓附近的白底采样，保留金色和火纹高光。
    float paper=smoothstep(.69,.96,min(c.r,min(c.g,c.b)));
    #ifdef SERPENT
      if(joinArt.z>0.) c=mix(c,texture2D(art,joinArt.xy,-1.5).rgb,joinArt.z);
      c=mix(c,vec3(.47,.025,.004),paper);
      if(materialId>4.5){
        float edge=smoothstep(.33,1.,abs((atlas.y*647.-49.)/9.));
        float flame=.5+.5*sin(local.x*.061-clock*5.+local.y*.043);
        c=mix(c*.62,heat*(1.+.4*flame),edge*.65);
        c+=vec3(.88,.39,.029)*edge*edge*flame;
      }else if(materialId>1.5) c=vec3(.94,.32,.036);
      c*=.84+.34*sun;
      c+=vec3(1.,.39,.11)*(.13*spec+.21*rim);
    #else
      c=mix(c,vec3(.04,.025,.02),paper);
      if(materialId>3.5) c=vec3(.009,.006,.007);
      else if(materialId>2.5) c=heat+vec3(.4,.23,.01)*pulse;
      else if(materialId>1.5) c=vec3(.41,.143,.025);
      else if(materialId>.5) c=vec3(.047,.045,.055);
      if(materialId>.5){
        float w=abs(local.x)/.028;
        vec2 plate=vec2(323.+abs(mod(local.z*1250.,216.)-108.),259.+w*30.);
        vec3 scales=texture2D(art,plate/vec2(1128.,647.)).rgb;
        float edge=smoothstep(.68,.81,w)-smoothstep(.81,.93,w);
        c*=.38+sun*.66;
        if(materialId<2.5){
          c=mix(c,scales,.55);
          c+=vec3(.39,.14,.03)*edge+vec3(.37,.4,.5)*spec;
        }
      }
      c+=vec3(.045,.035,.025)*rim;
    #endif
    float fire=smoothstep(.35,.96,c.r)*smoothstep(.19,.66,c.r-c.b);
    c+=heat*fire*(.07+.31*pulse);
    gl_FragColor=vec4(c,1.);
    #include <colorspace_fragment>
  }
`
// 光晕、游离火星和贴着背鳍的火丝共享轨迹采样及一次绘制。
function embers(uniforms:Record<string,THREE.IUniform>,tail:number){
  const points:number[]=[], uv:number[]=[], travel:number[]=[], finish:number[]=[], indices:number[]=[]
  function strip(kind:number,s:number,y:number,z:number,length=0){
    const steps=length?16:1
    for(let i=0;i<=steps;i++){
      const t=i/steps, a=travel.length
      for(const d of [-1,1]){
        if(kind===1) points.push(-z*unit,6*unit,-21*unit)
        else points.push(0,y+(length?d*3.3:0),z)
        uv.push(length?t:t*2-1,d)
        finish.push(kind)
        travel.push(s+length*t)
      }
      if(i) indices.push(a-2,a-1,a,a-1,a+1,a)
    }
  }
  for(const d of [-1,1]) strip(1,-1,0,d*53)
  for(let i=0;i<53;i++){
    const s=74+i*(tail+75)/53
    const back=-44+15*Math.sin(i*1.9)
    strip(0,s,back,33*Math.sin(i))
    for(let j=0;j<3;j++) strip(3,s+j*14,back-22,72*Math.cos(i*8+j*3))
    if(i%2===0) strip(4,s,back,32*Math.cos(i*7),96+37*Math.sin(i*2))
  }
  const geometry=new THREE.BufferGeometry()
  for(const [name,data,size] of [['position',points,3],['uv',uv,2],['finish',finish,1],['travel',travel,1]] as const)
    geometry.setAttribute(name,new THREE.Float32BufferAttribute(data,size))
  geometry.setIndex(indices)
  geometry.boundingBox=new THREE.Box3(new THREE.Vector3(),new THREE.Vector3())
  const mesh=new THREE.Mesh(geometry,new THREE.ShaderMaterial({
    defines:{SERPENT:1,EMBER:1},uniforms,vertexShader,side:THREE.DoubleSide,forceSinglePass:true,
    depthWrite:false,transparent:true,blending:THREE.AdditiveBlending,
    fragmentShader:`
      uniform float clock;
      varying vec2 atlas;
      varying float materialId;
      varying vec3 local;
      void main(){
        float spark=.54+.46*sin(clock*4.2+local.x*.035);
        float a=pow(max(0.,1.-length(atlas)),2.);
        if(materialId==4.) a=sin(3.14159*atlas.x)*pow(1.-abs(atlas.y),2.)*spark;
        else if(materialId==3.) a*=spark*1.8;
        else if(materialId==1.) a*=.34+spark*.22;
        else a*=.14+.31*spark;
        gl_FragColor=vec4(1.,.39,.075,a);
      }
    `
  }))
  mesh.frustumCulled=false
  return mesh
}

export function yanlongGold(){
  const group=new THREE.Group()
  const art=new THREE.TextureLoader().load(import.meta.env.BASE_URL+'assets/textures/yanlong-gold.png')
  art.flipY=false
  art.colorSpace=THREE.SRGBColorSpace
  art.anisotropy=4
  const {map,total,tail}=orbitTexture()
  const uniforms={clock:{value:0},art:{value:art},track:{value:map},lap:{value:total}}
  const options={vertexShader,fragmentShader,uniforms,side:THREE.DoubleSide}
  const armor=new THREE.Mesh(goldArmor(),new THREE.ShaderMaterial(options))
  armor.name='obsidian'
  armor.castShadow=true
  const dragon=new THREE.Mesh(goldSerpent(),new THREE.ShaderMaterial({...options,defines:{SERPENT:1}}))
  dragon.name='orbit'
  dragon.add(embers(uniforms,tail))
  group.userData.front=725*unit
  group.userData.gold=true
  group.userData.orbit=1
  group.add(armor,dragon)
  return group
}
