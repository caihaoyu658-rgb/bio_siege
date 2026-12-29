import * as T from 'three'
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js'
import type { addSectorDetails } from './sectorDetails'
import type { MapData } from './types'

type V=[number,number,number]
type Kit=Parameters<typeof addSectorDetails>[2]
const pi=Math.PI, sides=[-1,1]
const ivory=0xffedc6, clay=0xcb583c, brass=0xe69c3a, teal=0x207b7b, ink=0x213144, wood=0x794837

/** 同一张图集绘制路牌、场地圆环和墙旗。地上圆线的外缘与服务端安放半径一致。 */
function markings(parent:T.Group,data:MapData){
  if(!data.sites || !data.siteRadius)return
  const sheet=document.createElement('canvas')
  sheet.width=sheet.height=2048
  const g=sheet.getContext('2d')!
  const meshes:T.BufferGeometry[]=[]
  const accent={A:'#ffac43',B:'#49eee0'}
  const dark='#142b39',warm='#fff6d9'
  g.textAlign='center'
  g.textBaseline='middle'
  function print(text:string,size:number,x:number,y:number,color:string){
    g.fillStyle=color
    g.font='900 '+size+'px "Segoe UI", "Microsoft YaHei", sans-serif'
    g.fillText(text,x,y)
  }
  function panel(u:number,v:number,w:number,h:number,at:V,width:number,yaw:number,flat=false){
    const geo=new T.PlaneGeometry(width,width*h/w)
    if(flat)geo.rotateX(-pi/2)
    geo.rotateY(yaw).translate(...at)
    const uv=geo.attributes.uv
    for(let i=0;i<uv.count;i++)uv.setXY(i,(u+2+(w-4)*uv.getX(i))/2048,1-(v+2+(h-4)*(1-uv.getY(i)))/2048)
    meshes.push(geo)
  }
  for(const key of ['A','B'] as const){
    const a=key==='A',color=accent[key],u=a?0:1024
    const [x,y,z]=data.sites[key],s=Math.sign(x)
    g.save()
    g.translate(u+512,512)
    for(const [r,w,c] of [[494,28,dark],[494,18,color],[440,7,dark]] as const){
      g.strokeStyle=c
      g.lineWidth=w
      g.beginPath();g.arc(0,0,r,0,2*pi);g.stroke()
    }
    for(let j=0;j<48;j++){
      g.fillStyle=j%3?dark:color
      g.fillRect(-7,449,14,j%3?15:29)
      g.rotate(pi/24)
    }
    for(const d of sides){
      g.save()
      if(d<0)g.rotate(pi)
      print(key,200,0,-298,dark)
      for(const k of [-1,0,1]){
        g.fillStyle=color
        g.fillRect(300+k*31-10,-23,20,46)
      }
      g.restore()
    }
    g.restore()
    panel(u,0,1024,1024,[x,y+.013,z],data.siteRadius*2,0,true)

    // 每个点的侧墙和入口后方都能辨认，远处主要看大字号。
    g.save()
    g.translate(u,1024)
    g.fillStyle=dark;g.fillRect(0,0,512,512)
    g.strokeStyle=color;g.lineWidth=8;g.strokeRect(13,13,486,486)
    print(key,368,256,203,color)
    print(a?'西 岸 炮 台':'东 岸 船 坞',57,256,433,warm)
    g.fillStyle=dark;g.fillRect(512,0,512,512)
    g.fillStyle=color;g.fillRect(512,0,512,30);g.fillRect(512,482,512,30)
    print(key,340,768,236,color)
    print(a?'BATTERY':'DRY DOCK',44,768,439,warm)
    g.restore()
    panel(u,1024,512,512,[s*11.535,2.75,z],3.35,s*pi*.5)
    panel(u+512,1024,512,512,[x,2.75,15.96],3.25,pi)
    panel(u+512,1024,512,512,[s*11.535,2.75,-7.5],2.9,s*pi*.5)
  }
  for(const d of sides){
    const red=d<0,v=red?1536:1792
    g.save()
    g.translate(0,v)
    g.fillStyle=dark;g.fillRect(0,0,1024,256)
    g.fillStyle=red?'#de493d':'#287ad2';g.fillRect(292,0,440,256)
    print(red?'红 方  进 攻':'蓝 方  防 守',61,512,108,warm)
    print(red?'A T T A C K':'D E F E N D',36,512,183,warm)
    for(const s of sides){
      const key=s*d<0?'A':'B'
      print(key,158,512+324*s,121,accent[key])
      g.save();g.translate(512+404*s,128);g.scale(s,1)
      g.strokeStyle=accent[key];g.lineWidth=22
      g.beginPath();g.moveTo(0,-60);g.lineTo(54,0);g.lineTo(0,60);g.stroke()
      g.restore()
    }
    g.restore()
    panel(0,v,1024,256,[0,2.25,18.28*d],5.45,red?pi:0)
    // 同一张箭头牌在钟楼南北两面按观察方向镜像排版。
    g.save()
    g.translate(1024,v)
    g.fillStyle=dark;g.fillRect(0,0,1024,256)
    print(red?'◀ B':'◀ A',148,245,124,red?accent.B:accent.A)
    print(red?'A ▶':'B ▶',148,779,124,red?accent.A:accent.B)
    g.fillStyle=warm;g.fillRect(509,38,6,180)
    g.restore()
    panel(1024,v,1024,256,[0,1.7,d*1.475],2.63,red?pi:0)
    panel(1024,v,1024,256,[0,2.25,d*15.97],4.95,red?pi:0)
  }
  const map=new T.CanvasTexture(sheet)
  map.anisotropy=8
  map.colorSpace=T.SRGBColorSpace
  const mesh=new T.Mesh(mergeGeometries(meshes)!,new T.MeshBasicMaterial({map,alphaTest:.02,transparent:true,toneMapped:false}))
  mesh.name='sector-signs'
  parent.add(mesh)
}

/** 旗串与船帆只在场外或通道上方。战斗区的掩体、楼梯和廊桥全部来自碰撞数据。 */
function fabric(parent:T.Group,{beam,box}:Kit){
  const pos:number[]=[],rgb:number[]=[]
  function tri(a:V,b:V,c:V,tint:number){
    pos.push(...a,...b,...c)
    const col=new T.Color(tint).toArray()
    rgb.push(...col,...col,...col)
  }
  for(const s of sides){
    for(const z of [-5.8,10.8]){
      const knot=(i:number):V=>[s*(11.5+i*.95),5.32+.15*i-.89*Math.sin(pi*i/16),z+.19*i]
      beam([26.7*s,-5,z+3.04],knot(16),.14,wood)
      for(let i=0;i<16;i++){
        const a=knot(i),b=knot(i+1)
        beam(a,b,.032,ink)
        tri(a,b,[a[0]+.39*s,a[1]-.68,a[2]+.19],[ivory,teal,brass,clay][i%4])
      }
    }
    // 两侧海面的三角帆。
    for(let i=0;i<3;i++){
      const x=s*(36+i*8),z=i*19-20
      box([x,-4.55,z],[2.25,1.45,9],wood)
      box([x,-3.85,z],[2.34,.21,9.14],ivory)
      beam([x,-4,z],[x,8,z],.18,ink)
      beam([x,-2.05,z-4.17],[x,-2.05,z+4.5],.11,wood)
      tri([x,-2,z+.4],[x,7.6,z+.4],[x+.8,-2,z+4.6],ivory)
      tri([x,-1.5,z-.4],[x,5,z-.4],[x+.5,-1.5,z-4.1],i%2?clay:teal)
    }
  }
  // B 区悬挂的双曲条纹帆布，依附在四个木立柱上。
  const corner=(i:number,j:number):V=>[18.9+i*.75,4.65-.57*Math.sin(pi*i/6)-.44*Math.sin(pi*j/16),1.4+j*13.1/16]
  for(let j=0;j<16;j++)for(let i=0;i<6;i++){
    const a=corner(i,j),b=corner(i,j+1),c=corner(i+1,j+1),d=corner(i+1,j),col=j%2?ivory:teal
    tri(a,b,c,col);tri(a,c,d,col)
  }
  const geo=new T.BufferGeometry()
  geo.setAttribute('position',new T.Float32BufferAttribute(pos,3))
  geo.setAttribute('color',new T.Float32BufferAttribute(rgb,3))
  geo.computeVertexNormals()
  const sail=new T.Mesh(geo,new T.MeshStandardMaterial({vertexColors:true,side:T.DoubleSide,roughness:.91}))
  sail.castShadow=true
  parent.add(sail)
}

export function addBastion(parent:T.Group,data:MapData,kit:Kit){
  const {box,put,disc,beam,random}=kit
  markings(parent,data)
  fabric(parent,kit)
  // 墙体脚线、拱廊上缘、窗台。按地图盒子尺寸生成附属结构，避免手绘坐标漂移。
  for(const [x0,y0,z0,x1,y1,z1,m,flag] of data.boxes){
    if(flag||y1<=0)continue
    const x=(x0+x1)/2,z=(z0+z1)/2,w=x1-x0,h=y1-y0,d=z1-z0
    if(data.mats[m]==='wood'){
      if(w<1){
        for(const y of [.24,4.45])box([x,y,z],[w+.07,.24,d+.07],ink)
        continue
      }
      for(const y of [.13,h-.13])box([x,y,z],[w+.045,.18,d+.045],wood)
      for(const s of sides){
        for(const a of sides)box([x+s*(w/2-.13),h/2,z+a*(d/2-.11)],[.29,h,.25],wood)
        const edge=z+s*(d/2+.026)
        beam([x-w/2+.21,.21,edge],[x+w/2-.21,h-.21,edge],.11,wood)
        beam([x-w/2+.21,h-.21,edge],[x+w/2-.21,.21,edge],.11,wood)
        const end=x+s*(w/2+.024)
        beam([end,.23,z-d/2+.17],[end,h-.23,z+d/2-.17],.09,wood)
        box([end,h*.44,z],[.08,.3,.45],brass)
      }
      continue
    }
    if(y1<3.5 || w<2.5 || d<2)continue
    box([x,y1-.18,z],[w+.37,.29,d+.37],ivory)
    box([x,y1-.44,z],[w+.23,.14,d+.23],clay)
    if(y0>0)continue
    box([x,.27,z],[w+.045,.56,d+.045],0x947569)
    for(const s of sides){
      for(const a of sides){
        box([x+s*(w/2-.19),y1/2,z+a*(d/2-.19)],[.43,y1,.43],ivory)
      }
      for(let n=.55;n<w;n+=1.4)box([x0+n,y1+.22,z+s*(d/2-.25)],[.74,.56,.5],ivory)
      if(d>5)for(let n=1.5;n<d-1;n+=1.5)box([x+s*(w/2-.25),y1+.22,z0+n],[.52,.56,.8],ivory)
    }
    if(d<5)continue
    for(const s of sides){
      // 中街的深色百叶窗，朝海的外墙留给 A/B 标识。
      const edge=x-Math.sign(x)*(w/2+.05),cz=z+s*2.75
      box([edge,3.2,cz],[.12,2.05,1.53],ink)
      for(let j=0;j<8;j++)box([edge-Math.sign(x)*.08,2.34+.24*j,cz],[.06,.154,1.42],teal)
      box([edge,2.08,cz],[.52,.14,1.88],ivory)
      for(const a of sides){
        const px=x+a*1.43,pz=z+s*(d/2+.06)
        box([px,3.25,pz],[1.2,1.88,.13],ink)
        box([px,3.25,pz+s*.072],[1.05,1.73,.04],teal)
        box([px,2.25,pz],[1.47,.18,.41],ivory)
        for(const k of sides)box([px+.64*k,3.25,pz+s*.039],[.11,1.97,.16],ivory)
        for(let j=0;j<6;j++)box([px,2.52+.28*j,pz+s*.113],[1.06,.07,.05],ink)
      }
    }
  }
  // 中庭四面钟与铜尖顶，能从两条边路看见。
  for(const h of [2.6,5.78,8.5])box([0,h,0],[2.98,.25,2.98],brass)
  for(let j=0;j<4;j++){
    const a=j*pi/2,u=Math.sin(a),v=Math.cos(a)
    for(const [r,c,d] of [[1.04,ink,1.22],[.92,brass,1.28],[.82,ivory,1.34]]){
      put('disc',[u*d,7.1,v*d],[r,.1,r],c,[pi/2,0,-a])
    }
    const hand=(dx:number,dy:number):V=>[1.42*u+dx*v,7.1+dy,1.42*v-dx*u]
    beam(hand(0,0),hand(-.45,.23),.105,ink)
    beam(hand(0,0),hand(.11,.65),.09,ink)
    for(let i=0;i<12;i++){
      const theta=i*pi/6
      box(hand(.71*Math.sin(theta),.71*Math.cos(theta)),[.08,.08,.08],ink)
    }
  }
  put('spire',[0,10.5,0],[1.94,4,1.94],teal,[0,pi/8,0])
  disc(0,12.6,0,.08,2,brass)
  put('gem',[0,13.25,0],[.34,.65,.34],brass)

  // 炮台与大门两侧的瞭望塔。远处城镇、柏树、岩岸全在边界以外。
  function tower(x:number,z:number,h:number){
    disc(x,h*.5-3,z,2.22,h+6,ivory)
    disc(x,1.8,z,2.32,.34,clay)
    disc(x,2.1,z,2.28,.14,brass)
    disc(x,h,z,2.6,.42,clay)
    disc(x,h+1.24,z,1.59,2.12,teal)
    for(let i=0;i<8;i++){
      const a=i*pi/4
      const ox=1.58*Math.sin(a),oz=1.58*Math.cos(a)
      put('box',[x+ox,h+1.3,z+oz],[.9,1.24,.14],0xffcf73,[0,a,0],true)
      put('box',[x+ox*1.36,h-1.6,z+oz*1.36],[.42,1.3,.18],ink,[0,a,0])
    }
    disc(x,h+2.4,z,2.04,.25,brass)
    put('spire',[x,h+3.7,z],[2.12,2.5,2.12],clay)
    disc(x,h+5.1,z,.09,2,ink)
    box([x+.88,h+5.68,z],[1.8,.82,.09],clay)
  }
  tower(-27.4,11.9,8.4)
  tower(27.4,-9.8,9.5)
  for(const z of [1.4,14.5]){
    box([21.15,4.58,z],[4.8,.18,.2],wood)
    box([21.15,4.32,z],[.9,.26,.38],0xffbc65,true)
  }
  for(const d of sides){
    for(const s of sides){
      tower(s*12.3,27.5*d,9.6)
      for(const x of [5.1,6.3]){
        box([s*x,3.46,d*17.12],[.14,.13,2.24],wood)
      }
      box([s*5.7,3.47,d*17.12],[.76,.16,1.32],0xffca72,true)
      for(let j=0;j<8;j++){
        const x=s*(29+j*4.8),z=d*(30+random()*10),h=7+random()*11
        put('gem',[x,-3.5,z],[7,h,7.8],0x8d6b66,[.2,random(),.16])
      }
    }
    for(let j=-5;j<=5;j++){
      const x=j*4.3,z=d*(32+random()*7),h=4+random()*8
      box([x,h*.5-2,z],[4.66,h+4,7.5],j%2?ivory:0xe6a57b)
      box([x,h,z],[4.97,.36,7.94],clay)
      for(let k=0;k<3;k++)box([x-1.25+k*1.25,h-1.7,z-d*3.78],[.67,1.56,.11],teal)
      if(j%3){
        box([x,-.7,d*26.6],[.31,9,.31],wood)
        put('gem',[x,5,d*26.6],[.85,3.4+random()*1.7,.87],0x377452)
      }
    }
  }
}
