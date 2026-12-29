import * as T from 'three'
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js'
import type { MapData } from './types'

// Limestone setts with a glazed four-point inlay at the joint.
export function portSurface(): T.Texture {
  const tile=document.createElement('canvas')
  tile.width=tile.height=1024
  const g=tile.getContext('2d')!
  let seed=19
  const random=()=>((seed=Math.imul(1664525,seed)+1013904223|0)>>>0)/4294967296
  g.fillStyle='#958675'
  g.fillRect(0,0,1024,1024)
  for(let j=0;j<4;j++) for(let i=0;i<4;i++){
    const x=i*256,y=j*256,k=206+Math.floor(random()*17)
    const tint=g.createLinearGradient(x,y,x+232,y+250)
    tint.addColorStop(0,'#faf8f3')
    tint.addColorStop(.6,`rgb(${k+16},${k+14},${k+9})`)
    tint.addColorStop(1,`rgb(${k+4},${k+1},${k-1})`)
    g.fillStyle=tint
    g.beginPath()
    g.roundRect(x+1.6,y+1.6,252.8,252.8,6)
    g.fill()
    g.strokeStyle='#fffbe6'
    g.lineWidth=1.6
    g.stroke()
    if(i%2===j%2){
      g.strokeStyle='#8b6c4436'
      g.strokeRect(x+9,y+9,238,238)
    }
  }
  for(let y=0;y<=4;y+=2) for(let x=0;x<=4;x+=2){
    g.save()
    g.translate(x*256,y*256)
    g.rotate(Math.PI/4)
    g.fillStyle='#587782'
    g.fillRect(-21,-21,42,42)
    g.fillStyle='#e9d195'
    g.fillRect(-12,-12,24,24)
    g.restore()
  }
  const data=g.getImageData(0,0,1024,1024)
  for(let i=0;i<data.data.length;i+=4){
    const noise=22*(random()-.5)+8*Math.sin(i*.00022)
    for(let j=0;j<3;j++) data.data[i+j]+=noise
  }
  g.putImageData(data,0,0)
  const tex=new T.CanvasTexture(tile)
  tex.anisotropy=8
  tex.colorSpace=T.SRGBColorSpace
  tex.wrapS=tex.wrapT=T.RepeatWrapping
  return tex
}

/** Grounding shadows remain visible under bridges and in low-contrast shaded areas. */
export function portOcclusion(data:MapData):T.Texture {
  const width=960,height=760
  const bytes=new Uint8Array(width*height*4).fill(255)
  for(const [layer,level] of [0,4,7.25].entries()){
    for(const [x0,y0,z0,x1,y1,z1,,flag] of data.boxes){
      if(flag || y1<=level+.25 || y0>level+4.5)continue
      const above=y0>level+.25
      const r=above?18:8
      const a=(x0+48)*10,b=(x1+48)*10,c=(z0+38)*10,d=(z1+38)*10
      for(let y=Math.max(0,Math.floor(c-r));y<Math.min(height,d+r);y++){
        const dy=Math.max(c-y,0,y-d)
        for(let x=Math.max(0,Math.floor(a-r));x<Math.min(width,b+r);x++){
          const dx=Math.max(a-x,0,x-b)
          const k=Math.max(0,1-(dx*dx+dy*dy)/(r*r))
          const index=(layer*height+y)*width+x
          bytes[index]=Math.min(bytes[index],255-(above?66:118)*k*k)
        }
      }
    }
  }
  const map=new T.DataTexture(bytes,width,height*4,T.RedFormat)
  map.channel=1
  map.magFilter=map.minFilter=T.LinearFilter
  map.needsUpdate=true
  return map
}

function signposts(root:T.Group) {
  const canvas=document.createElement('canvas')
  canvas.width=2048
  canvas.height=1024
  const g=canvas.getContext('2d')!
  const labels=[
    ['A','西岸灯塔','LIGHTHOUSE','#f77b56'],
    ['B','东港天线台','RECEIVER','#6dfaff'],
    ['C','星仪大殿','PLANETARIUM','#ffce5e'],
    ['01','北岸集市','NORTH MARKET','#85e7a7'],
    ['02','南岸花廊','SOUTH GARDEN','#ff93af'],
    ['↓','检修水道','SERVICE DUCT','#8cfdf2'],
    ['▲','观测台','OBSERVATION','#ffe083'],
    ['⚓','潮汐天文港','TIDAL OBSERVATORY','#ffcb76'],
  ]
  for(const [i,[code,main,sub,color]] of labels.entries()){
    g.save()
    g.translate((i%2)*1024,Math.floor(i/2)*256)
    g.fillStyle='#0d2e41'
    g.fillRect(0,0,1024,256)
    g.fillStyle=color
    g.strokeStyle=color
    g.lineWidth=5
    g.strokeRect(10,10,1004,236)
    g.fillRect(242,35,4,186)
    g.textAlign='center'
    g.font='bold 150px "Segoe UI Symbol", sans-serif'
    g.fillText(code,130,176,186)
    g.font='bold 43px Arial'
    g.fillText(sub.split('').join(' '),624,207,682)
    g.fillStyle='#fff9dd'
    g.font='bold 99px "Microsoft YaHei", sans-serif'
    g.fillText(main.split('').join(' '),624,133,702)
    g.restore()
  }
  const parts:T.BufferGeometry[]=[]
  function label(id:number,x:number,y:number,z:number,width:number,orientation:number){
    const geo=new T.PlaneGeometry(width,width*.25).rotateY(orientation*Math.PI/2).translate(x,y,z)
    const uv=geo.attributes.uv
    for(let j=0;j<uv.count;j++){
      uv.setXY(j,(id%2+.003+.994*uv.getX(j))*.5,1-(Math.floor(id/2)+.008+.984*(1-uv.getY(j)))*.25)
    }
    parts.push(geo)
  }
  for(const s of [-1,1]){
    for(const d of [-1,1]){
      label(s<0?0:1,30*s,9.03,2.97*d,4.15,d<0?2:0)
      label(s<0?0:1,30*s,2,3.14*d,3.72,d<0?2:0)
      label(d<0?3:4,(30.5+1.5*d)*s,7.86,d*23.64,4.6,d>0?2:0)
      label(6,10*s,3.21,27.74*d,2.4,d<0?2:0)
    }
    label(2,0,10.24,9.67*s,4.8,s<0?2:0)
    label(7,0,11.98,10.66*s,5,s<0?2:0)
    label(5,13.89*s,2.39,-6*s,3.23,s)
    label(5,10.12*s,2.39,-6*s,3.23,-s)
  }
  const map=new T.CanvasTexture(canvas)
  map.colorSpace=T.SRGBColorSpace
  map.anisotropy=8
  const mesh=new T.Mesh(mergeGeometries(parts)!,new T.MeshBasicMaterial({map,toneMapped:false}))
  mesh.name='sector-signs'
  root.add(mesh)
}

export function animatePort(root:T.Group,hall:T.Group,time:{value:number},noise:T.Texture){
  const planets:T.Object3D[]=[]
  hall.traverse(node=>{
    if(!(node instanceof T.Mesh))return
    if(node.name.startsWith('Orrery_'))planets.push(node)
    if(node.name.endsWith('_Glow')){
      node.material=new T.MeshBasicMaterial({vertexColors:true,side:T.DoubleSide,color:0xffffff,toneMapped:false})
    }
  })
  // 中庭的星核用经纬线和边缘光表现球面，外圈保持实心黄铜。
  for(const globe of planets){
    if(!(globe instanceof T.Mesh) || !globe.name.endsWith('_Glow')) continue
    globe.material.dispose()
    globe.material=new T.ShaderMaterial({
      uniforms:{time},
      vertexShader:`
        varying vec3 albedo,p,v;
        attribute vec4 color;
        void main(){
          p=position-vec3(0.,8.35,0.);
          v=cameraPosition-(modelMatrix*vec4(position,1.)).xyz;
          v=v*mat3(modelMatrix);
          albedo=color.rgb;
          gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
        }`,
      fragmentShader:`
        uniform float time;
        varying vec3 albedo,p,v;
        void main(){
          vec3 col=albedo;
          if(length(p)<1.25){
            vec3 n=normalize(p);
            float edge=pow(1.-max(0.,dot(n,normalize(v))),2.);
            float arc=sin(atan(n.x,n.z)*10.);
            float stria=sin(n.y*15.);
            float lattice=1.-smoothstep(.026,.087,min(abs(arc),abs(stria)));
            float pulse=.5+.5*sin(8.*p.y-1.8*time);
            col=mix(vec3(.023,.132,.34),vec3(.071,.75,.88),.66+.27*n.y+.15*pulse);
            col+=lattice*.4+edge*vec3(.8,1.,1.);
          }
          gl_FragColor=vec4(col,1.);
          #include <colorspace_fragment>
        }`,
    })
  }
  // 两束海上航标灯沿相反方向扫过，衰减到远景前，保持战斗区通透。
  const beacon=new T.Group()
  beacon.position.set(-30,26.61,0)
  root.add(beacon)
  const cone=new T.CylinderGeometry(.77,5.2,35,24,1,true).translate(0,-17.5,0)
  const beam=new T.ShaderMaterial({
    transparent:true,depthWrite:false,blending:T.AdditiveBlending,
    vertexShader:`
      varying float glow;
      void main(){
        glow=uv.y;
        gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
      }`,
    fragmentShader:`
      varying float glow;
      void main(){ gl_FragColor=vec4(1.,.83,.46,.32*glow*glow); }`,
  })
  for(const s of [-1,1]){
    const ray=new T.Mesh(cone,beam)
    ray.rotation.z=s*Math.PI/2
    beacon.add(ray)
  }
  signposts(root)
  const surface=new T.ShaderMaterial({
    uniforms:{time,noise:{value:noise}},transparent:true,depthWrite:false,
    vertexShader:`
      varying vec3 p;
      void main(){
        p=(modelMatrix*vec4(position,1.)).xyz;
        gl_Position=projectionMatrix*viewMatrix*vec4(p,1.);
      }`,
    fragmentShader:`
      uniform sampler2D noise;
      uniform float time;
      varying vec3 p;
      void main(){
        vec2 uv=p.xz*vec2(.018,.053);
        float n=texture2D(noise,uv+vec2(.0016,.0044)*time).r;
        float m=texture2D(noise,uv*1.9-vec2(.0031,.0049)*time).r;
        float edge=abs(abs(p.x)-17.);
        float foam=smoothstep(2.56,3.1,edge+n*.15);
        float wave=pow(max(0.,1.-abs(n+m-1.)*5.),3.);
        vec3 c=mix(vec3(.012,.29,.35),vec3(.12,.73,.7),n);
        c+=vec3(.52,.81,.83)*(foam*.8+wave*.45+smoothstep(1.60,1.92,n+m));
        gl_FragColor=vec4(c,.63+.3*foam);
        #include <colorspace_fragment>
      }`,
  })
  for(const s of [-1,1]){
    const water=new T.Mesh(new T.PlaneGeometry(6,72).rotateX(-Math.PI/2),surface)
    water.position.set(s*17,-.06,0)
    root.add(water)
  }
  return (now:number)=>{
    for(const p of planets)p.rotation.y=now*.17
    beacon.rotation.y=now*.36
  }
}
