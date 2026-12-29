import * as T from 'three'
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js'

type V=[number,number,number]
interface Kit {
  box(p:V,s:V,c:number,lit?:boolean):void
  put(kind:'box'|'round'|'disc'|'spire'|'gem'|'hoop',p:V,s:V,c:number,rot?:V,lit?:boolean):void
  beam(a:V,b:V,w:number,c:number):void
  disc(x:number,y:number,z:number,r:number,h:number,c:number,lit?:boolean):void
  ring(x:number,y:number,z:number,r:number,c:number,flat?:boolean):void
  random():number
}
const pi=Math.PI, steel=0x56677b, black=0x182535, white=0xecf5ff
const sides=[-1,1]

// 同一张图里的导向牌共用一张纹理和一个网格。所有可跳、可挡的结构在共享地图里。
function signage(parent:T.Group) {
  const canvas=document.createElement('canvas')
  canvas.width=1024
  canvas.height=1024
  const ctx=canvas.getContext('2d')!
  const panels:T.BufferGeometry[]=[]
  const rows=new Map<string,number>()
  function sign(p:V,angle:number,w:number,label:string,accent:string){
    const key=label+accent
    if(!rows.has(key)){
      const top=rows.size*128
      rows.set(key,top)
      ctx.fillStyle='#101f2b'
      ctx.fillRect(0,top,1024,128)
      ctx.fillStyle=accent
      ctx.fillRect(0,top,16,128)
      ctx.fillRect(0,top+121,1024,7)
      ctx.font='bold 76px "Microsoft YaHei", sans-serif'
      ctx.textAlign='center'
      ctx.textBaseline='middle'
      ctx.fillText(label,512,top+64,952)
    }
    const g=new T.PlaneGeometry(w,w/8).rotateY(angle).translate(...p)
    const uv=g.attributes.uv
    for(let i=0;i<uv.count;i++)uv.setY(i,1-(rows.get(key)!+126-uv.getY(i)*124)/1024)
    panels.push(g)
  }
  function build(){
    if(!panels.length)return
    const map=new T.CanvasTexture(canvas)
    map.colorSpace=T.SRGBColorSpace
    map.anisotropy=4
    const mesh=new T.Mesh(mergeGeometries(panels)!,new T.MeshBasicMaterial({map,toneMapped:false}))
    mesh.name='sector-signs'
    parent.add(mesh)
  }
  return {sign,build}
}

// 雪岭远景用数圈连续折面，按坡度积雪，避免山峰之间露出空隙。
function ridges(parent:T.Group,random:()=>number){
  const vertices:number[]=[], colors:number[]=[]
  const tint=new T.Color()
  const n=136
  for(let layer=0;layer<2;layer++){
    const ridge=Array.from({length:n},(_,i)=>{
      const a=(i+layer*.5)*2*pi/n, depth=layer*17
      const h=13+layer*9+Math.sin(a*6)*6+Math.cos(a*13)*3+random()*10
      return [0,.28,.55,.78,1].map((t,k)=>{
        const r=40+depth+t*(14+random()*10)
        const theta=a+.068*t*Math.sin(a*7)+random()*.013
        const y=k===0?-3:h*t+random()*4
        return new T.Vector3(Math.sin(theta)*r,y,Math.cos(theta)*r)
      })
    })
    const ab=new T.Vector3(), ac=new T.Vector3()
    function face(a:T.Vector3,b:T.Vector3,c:T.Vector3){
      const up=Math.abs(ab.subVectors(b,a).cross(ac.subVectors(c,a)).normalize().y)
      const height=(a.y+b.y+c.y)/3
      const snow=height>10 && up+height*.016+random()*.19>.81
      tint.set(snow?0xd7edff:0x527698).multiplyScalar(.55+.6*up+random()*.16)
      for(const p of [a,b,c]){
        vertices.push(p.x,p.y,p.z)
        colors.push(tint.r,tint.g,tint.b)
      }
    }
    ridge.forEach((row,i)=>{
      const next=ridge[(i+1)%n]
      for(let j=0;j<row.length-1;j++){
        face(row[j],next[j],row[j+1])
        face(row[j+1],next[j],next[j+1])
      }
    })
  }
  const g=new T.BufferGeometry()
  g.setAttribute('position',new T.Float32BufferAttribute(vertices,3))
  g.setAttribute('color',new T.Float32BufferAttribute(colors,3))
  parent.add(new T.Mesh(g,new T.MeshBasicMaterial({side:T.DoubleSide,vertexColors:true})))
}

export function addSectorDetails(parent:T.Group,id:string,kit:Kit){
  const {box,put,beam,disc,ring,random}=kit
  const {sign,build}=signage(parent)
  const cyan='#84f5ff', orange='#ffb057'
  if(id==='cordon'){
    // 近处封锁线、远处公寓与楼顶水塔。路面和车顶的路线始终留空。
    for(const d of sides){
      for(const [x,z] of [[1.3,-2.47],[1.43,2.15]]){
        for(const [radius,hue,offset] of [[.43,0x191e29,0],[.282,steel,.035],[.15,black,.063]]){
          put('disc',[d*(x+offset),.42,z],[radius,.17,radius],hue,[0,0,pi/2])
        }
      }
      box([d*.73,1.98,-1.58],[.56,.04,.3],d<0?0xff4422:0x67bfff,true)
      box([d*1.02,.69,-3.56],[.37,.23,.032],0xffedaf,true)
      // 车窗、车门把手、尾灯、空调风扇与建筑檐口。
      box([d*1.41,1.55,-.48],[.055,1.48,.045],steel)
      box([d*1.317,.93,-1.27],[.078,.09,.3],black)
      box([d*1.28,1.94,3.22],[.16,.43,.06],0xff4422,true)
      box([d*1.413,2.34,.98],[.044,.11,3.82],0xd32d27)
      for(const a of sides){
        const x=d*18.5+a*.72,z=6.5*d
        disc(x,4.92,z,.6,.07,black)
        for(let k=0;k<9;k++){
          const t=(k-4)*.12
          box([x+t,4.96,z],[.035,.035,Math.sqrt(.36-t*t)*2],steel)
        }
      }
      for(let j=-3;j<=3;j++)box([d*9.72,3.01,j*2.34],[.34,.043,1.86],0xffe9b4,true)
      const hospital=d<0
      sign([d*9.74,3.33,hospital?-.5:-4.5],-d*pi/2,5.6,hospital?'A   /   急诊中心   ER':'B   /   生鲜市场   MART',hospital?cyan:orange)
      sign([0,1.33,d*14.56],d<0?0:pi,5.7,'封 锁 区    /    NO  ENTRY','#ffc956')
      for(let k=-3;k<=3;k++){
        const x=k*8.4,z=d*(31+random()*9),h=10+random()*23
        const hue=[0x676276,0x565e70,0x956e6a][(k+3)%3]
        box([x,h/2-1,z],[8.1,h+2,9],hue)
        box([x,h,z],[8.42,.39,9.5],steel)
        for(let j=4;j<h-1;j+=3){
          for(const a of [-2,0,2]) {
            const lit=random()<.28
            box([x+a,j,z-d*4.53],[1.23,1.62,.09],lit?0xffb663:black,lit)
          }
          box([x,j-1,z-d*4.59],[8.1,.14,.27],0x3a4055)
        }
        if(k%2===0){
          disc(x,h+2,z,1.28,3,0x734840)
          put('spire',[x,h+4,z],[1.57,1.1,1.57],black)
          disc(x,h+3.48,z,1.35,.18,steel)
        }
      }
      for(let k=-2;k<=2;k++){
        const z=k*10,x=33*d,h=12+random()*13
        box([x,h/2-1,z],[8,h+2,9.7],0x654f5c)
        for(let j=5;j<h;j+=3)box([x-d*4,j,z],[.14,1.5,8],black)
        // 交通灯及上方架空线均在边界上。
        disc(d*27.8,4,z,.13,8,steel)
        for(const s of sides)box([d*27.35,7.2,z+s*.48],[1.2,.16,.32],0xffde91,true)
        if(k<2)for(const s of sides)beam([d*27.8,7.7,z+s*.2],[d*27.8,7.7,z+10+s*.2],.039,black)
      }
    }
  }else if(id==='terminus'){
    // 轨道上方的灯列与桁架保持净空，双向站牌从两侧出生区均可见。
    for(let z=-24;z<=24;z+=6){
      for(const y of [9.4,11.7])box([0,y,z],[45,.27,.43],black)
      for(let i=-7;i<7;i++)beam([3*i,i%2?9.4:11.7,z],[3*i+3,i%2?11.7:9.4,z],.2,steel)
      for(const d of sides){
        box([d*22.14,6,z],[.34,12,.8],black)
        beam([d*22,7,z],[d*18.7,9.5,z],.42,black)
        if(z<24)for(const x of [2.2,10,17.5]){
          box([d*x,9.14,z+3],[.52,.3,5.54],black)
          box([d*x,8.96,z+3],[.34,.07,5.2],x===2.2?0xffdc90:0xbeefff,true)
        }
      }
    }
    for(const d of sides){
      const x=7*d, color=d<0?0x52efff:0xff7726
      for(const s of sides){
        const z=13*s+2*d
        for(const a of sides){
          box([x+1.4*a,.95,z+.07*s],[.58,.2,.06],0xffefa3,true)
          box([x+1.84*a,3.21,z-s*13],[.081,.07,25.8],color,true)
          disc(x+2.83*a,8.4,s*10,.05,3.5,black)
        }
        box([x,2.88,z+.064*s],[2.58,.13,.04],color,true)
        for(let j=-3;j<=3;j++)box([x+j*.33,.49,z+.074*s],[.06,.24,.04],steel)
        for(let j=-2;j<=2;j++)box([x+j*.36,4.18,d*2+s*7.9],[.18,.028,1.35],black)
        box([x,6.96,s*10],[7.55,1.08,.18],black)
        for(const face of sides)sign([x,6.96,s*10+face*.1],face<0?pi:0,7.43,
          d<0?'01    西线    WEST LINE':'02    东线    EAST LINE',d<0?cyan:orange)
        for(let j=-2;j<=2;j++){
          const ex=d*22.21
          box([ex,4.5,j*10+s*2.4],[.12,6.1,4.5],0x243d54)
          box([ex-d*.08,7.2,j*10+s*2.4],[.11,.17,4.34],color,true)
        }
      }
      sign([0,1.72,d*20.47],d<0?0:pi,8.5,'封闭站台   /   SERVICE SUSPENDED','#ffc345')
      for(let j=-2;j<=2;j++){
        if(d<0)box([0,11.1,j*9],[.23,1.2,.21],black)
        box([x,3.14,d*2+j*5],[.24,.06,4.2],white,true)
      }
    }
  }else if(id==='silo'){
    // 塔身下段贴墙布管。菌簇只在塔顶与围墙外生长，避免遮挡环廊上的目标。
    for(const d of sides){
      for(const z of [-2.68,-2.28,2.28,2.68]){
        disc(d*3.04,5.94,z,.15,11.88,black)
        disc(z,5.94,d*3.04,.15,11.88,black)
      }
      sign([0,1.7,d*3.05],d<0?pi:0,4.34,'BIOHAZARD   /   03','#bdff69')
      sign([0,7.54,d*3.05],d<0?pi:0,4.35,d<0?'N   /   北侧哨台':'S   /   南侧哨台',d<0?cyan:orange)
      for(const s of sides){
        for(const x of [3.18,8.72,14.6,22]){
          const h=6+random()*11
          disc(x*d,h/2-1,30*s,2.54,h+2,0x335460)
          for(const y of [h-1,h*.5,h])disc(x*d,y,30*s,2.62,.35,black)
          ring(x*d,h-.55,30*s,2.57,0x70efaa)
          box([30*d,h*.5,s*x],[9,h,6.3],0x345561)
          box([25.5*d,h*.76,s*x],[.1,.29,6.2],0x7de8b8,true)
        }
        for(const h of [1.4,10]){
          box([3.039*d,h,1.7*s],[.06,1.94,.14],0x92ffac,true)
          box([1.7*s,h,3.039*d],[.14,1.94,.06],0x92ffac,true)
        }
      }
    }
    for(let i=0;i<32;i++){
      const angle=i*pi/16, x=4.08*Math.sin(angle),z=4.08*Math.cos(angle)
      put('box',[x,10.4,z],[.76,2.02,.2],i%4?0x3b5d63:0x93f858,[0,angle,0],i%4===0)
      if(i%2===0)beam([x,9.1,z],[x*.73,8.67,z*.73],.24,steel)
    }
    for(const d of sides){
      for(const s of sides){
        for(let i=0;i<6;i++){
          const x=(3.4+i*1.7)*d
          beam([x,3.5,28*s],[x,9,28*s],.16,black)
          beam([x,3.5,28*s],[x+1.7*d,9,28*s],.14,steel)
        }
        beam([3*d,9,28*s],[22*d,9,28*s],.61,steel)
        for(const y of [4.6,5.5,6.4])beam([3*d,y,28*s],[22*d,y,28*s],.63,0x618786)
        for(let i=0;i<6;i++)put('box',[s*(.44+i*.36),5.87,11*d],[.18,.22,.08],
          i%2?black:0xffb84c,[0,0,-.45*d],i%2===0)
      }
    }
    for(const y of [9.18,11.64,12.4]){
      disc(0,y,0,4.4,.62,black)
      ring(0,y,0,4.38,0x55ffd1)
    }
    for(let i=0;i<44;i++){
      const a=2.4*i,r=3.9*Math.sqrt(i/44),x=Math.sin(a)*r,z=Math.cos(a)*r
      const y=12.36+random()*.7, k=.52+random()*.87
      if(i%3===0){
        const tip:V=[x*1.31,y+2.6+random()*2,z*1.31]
        beam([x,12,z],tip,.26,0x225743)
        put('gem',tip,[.32,.84,.32],0xd3ef51,[a,.6,0],true)
      }
      put('round',[x,y,z],[k,k*1.3,k],i%3?0x398862:0x83ed63)
      put('round',[x,y+k*1.18,z],[k*.42,k*.33,k*.42],0xbfff62,[0,0,0],true)
    }
  }else if(id==='alpine'){
    ridges(parent,random)
    for(const d of sides){
      box([0,-1,26*d],[70,1.8,11],white)
      box([35*d,-1,0],[11,1.8,42],white)
      for(let i=-10;i<=10;i++){
        const h=2.6+random()*5.6
        for(const [x,z] of [[3*i,d*(24+random()*5)],[d*(34+random()*4),i*2.5]]){
          for(let k=0;k<3;k++){
            const w=h*(.32-.054*k)
            put('spire',[x,h*(.38+.21*k),z],[w,h*.62,w],0x1d4750)
            put('spire',[x,h*(.44+.21*k),z],[w*.9,h*.54,w*.9],white)
          }
        }
      }
      // 龙门支架位于界外。吊臂落在车厢南侧边角，给北侧窄桥留出净空。
      for(const s of sides){
        box([31*d,5.4,s*4],[.83,11,.83],steel)
        beam([31*d,6,s*4],[31*d,10,0],.42,black)
        if(d===1)continue
        box([0,10.32,1.58*s],[65,.094,.094],black)
        for(const x of [-7,0,7]){
          beam([x,9.92,1.58*s],[x,8.61,0],.145,steel)
          put('disc',[x,10.08,1.58*s],[.35,.21,.35],black,[pi/2,0,0])
        }
      }
      box([31*d,10,0],[1,.81,10],black)
      sign([17.5*d,5.20,6.05],0,4.55,d<0?'A   /   西站':'B   /   东站',d<0?orange:cyan)
      for(const z of [-5,5])box([17*d,4.99,z],[6.9,.12,.3],0xffde8e,true)
      for(const x of [-7,0,7]){
        box([x+1.21*d,3.85,2.028],[.06,2.44,.08],steel)
        box([x+1.88*d,2.57,2.029],[1.18,.13,.05],black)
        if(d<0)box([x,8.62,0],[2.65,.19,.28],steel)
        beam([x+1.16*d,8.62,0],[x+1.9*d,5.5,1.91],.084,steel)
        box([x+2.27*d,5.54,0],[.07,.035,3.89],white,true)
      }
    }
  }
  build()
}
