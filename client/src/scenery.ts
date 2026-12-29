import {addSectorDetails} from './sectorDetails'
import {builtInMaps,landmark} from './forge'
import * as T from 'three'
import { addHorizon } from './horizon'
import { animatePort } from './tideport'
import { addBastion } from './bastion'
import type { MapData } from './types'

type V=[number,number,number]
const gold=0xffb649, ivory=0xffedc3, red=0xbe2831, ink=0x242036, oak=0x753b31, sea=0x217476
const pi=Math.PI
// 建筑与场地共用地图坐标。每种基础几何和着色方式合批，花瓣、瓦片等不单独提交。
export class Scenery extends T.Group {
  private time={value:0}
  private sky?:T.Texture
  private portUpdate?:(time:number)=>void
  private seed=716
  private random=()=>((this.seed=Math.imul(1664525,this.seed)+1013904223|0)>>>0)/4294967296
  private bins=new Map<string,[T.Matrix4,T.Color][]>()
  constructor(data:MapData){
    super()
    const {id,env}=data
    const hall=landmark(id)
    if(hall){
      hall.traverse(obj=>{
        if(obj instanceof T.Mesh){
          obj.material.side=T.DoubleSide
          if(obj.material.map)obj.material.map.anisotropy=8
          obj.receiveShadow=true
          obj.castShadow=!env.indoor && (obj.name==='Detail'||(id==='tideport' &&
            obj.name.endsWith('_Stone') && !obj.name.startsWith('Sea_')))
        }
      })
      this.add(hall)
    }
    if(!env.indoor) this.sky=addHorizon(this,env,this.time,this.random,id==='greenhouse',builtInMaps.has(id)&&id!=='bastion',id==='tideport')
    if(id==='tideport' && hall){
      this.portUpdate = animatePort(this, hall, this.time, this.sky!)
      return
    }
    const shapes={
      box:new T.BoxGeometry(),round:new T.SphereGeometry(1,16,10),
      disc:new T.CylinderGeometry(1,1,1,24),spire:new T.ConeGeometry(1,1,8),
      gem:new T.OctahedronGeometry(),hoop:new T.TorusGeometry(1,.048,6,48),
      roof:new T.CylinderGeometry(.16,1,1,4).rotateY(pi/4),
    }
    const put=(kind:keyof typeof shapes,p:V,s:V,c:number,rot:V=[0,0,0],lit=false)=>{
      const k=kind+(lit?'!':'')
      if(!this.bins.has(k))this.bins.set(k,[])
      const m=new T.Matrix4().makeRotationFromEuler(new T.Euler(...rot))
      this.bins.get(k)!.push([m.scale(new T.Vector3(...s)).setPosition(...p),new T.Color(c)])
    }
    const box=(p:V,s:V,c:number,lit=false)=>put('box',p,s,c,[0,0,0],lit)
    const disc=(x:number,y:number,z:number,r:number,h:number,c:number,lit=false)=>put('disc',[x,y,z],[r,h,r],c,[0,0,0],lit)
    const ring=(x:number,y:number,z:number,r:number,c:number,flat=true)=>put('hoop',[x,y,z],[r,r,r],c,[flat?pi/2:0,0,0],true)
    const beam=(a:V,b:V,w:number,c:number)=>{
      const v=new T.Vector3(...b).sub(new T.Vector3(...a))
      const q=new T.Quaternion().setFromUnitVectors(new T.Vector3(0,1,0),v.clone().normalize())
      const e=new T.Euler().setFromQuaternion(q)
      put('box',[(a[0]+b[0])/2,(a[1]+b[1])/2,(a[2]+b[2])/2],[w,v.length(),w],c,[e.x,e.y,e.z])
    }
    const lamp=(x:number,y:number,z:number)=>{
      disc(x,y,z,.28,.72,0xffb854,true)
      for(const s of [-1,1]) disc(x,y+s*.36,z,.32,.09,oak)
      put('spire',[x,y+.6,z],[.56,.5,.56],ink)
    }
    const pavilion=(x:number,y:number,z:number,w:number)=>{
      for(const a of [-1,1]) for(const b of [-1,1]){
        disc(x+a*w*.56,y+2.8,z+b*w*.56,.24,5.6,red)
        lamp(x+a*w*.74,y+4.35,z+b*w*.74)
      }
      for(let i=0;i<2;i++){
        const r=w*(1-i*.32), h=y+5.5+i*1.76
        put('roof',[x,h,z],[r*1.52,2.25,r*1.52],ink)
        for(const a of [-1,1]){
          box([x,h-1,z+a*r],[r*2,.17,.18],gold)
          box([x+a*r,h-1,z],[.18,.17,r*2],gold)
          for(const b of [-1,1]){
            beam([x+a*r*.6,h-.95,z+b*r*.6],[x+a*r*1.14,h-.4,z+b*r*1.14],.18,gold)
            beam([x,h+1.16,z],[x+a*r,h-.9,z+b*r],.1,gold)
          }
        }
      }
      put('spire',[x,y+9,z],[.39,2,.39],gold)
    }
    const sides=[-1,1]
    if(id==='bastion'){
      addBastion(this,data,{box,beam,put,ring,disc,random:this.random})
    }else if(builtInMaps.has(id)){
      addSectorDetails(this,id,{box,beam,put,ring,disc,random:this.random})
    }else{
      for(const [l,b,n,r,t,f,,flag] of data.boxes){
        if(flag===0 && b===0 && Math.abs(r-l-.65)<.01){
          for(const h of [.19,t-.17])box([(l+r)/2,h,(n+f)/2],[.78,.17,.78],gold)
          const x=(l+r)/2,z=(n+f)/2
          if(id!=='lab')for(const d of sides)beam([x,t-1.1,z],[x+d*1.18,t,z],.15,oak)
        }
        if(flag!==0||t<2.6||t>4.1||t-b>.42) continue
        const line=id==='lab'?0x65fff1:gold
        for(const z of [n+.09,f-.09]) box([(l+r)/2,t+.007,z],[r-l,.012,.07],line,true)
        for(const x of [l+.09,r-.09]) box([x,t+.007,(n+f)/2],[.07,.012,f-n],line,true)
      }
      // 地面纹章和边缘灯带能在低视角辨别方向。
      for(const r of [4.5,4.76])ring(0,.014,0,r,id==='lab'?0x53ffb2:gold)
      for(let i=0;i<16;i++){
        const a=i*pi/8
        put('gem',[5.08*Math.sin(a),.017,5.08*Math.cos(a)],[.13,.015,i%2?.28:.58],gold,[0,a,0],true)
      }
    }
    if(id==='solstice'){
      for(const d of sides){
        pavilion(19*d,4,0,4)
        pavilion(0,1,30*d,8)
        for(const e of sides){
          for(let i=0;i<7;i++){
            const x=(23+i*6)*e,z=(19+this.random()*14)*d
            const h=5+this.random()*29
            put('gem',[x,h*.28,z],[4+this.random()*4,h*.72,7],0xa06889)
            put('round',[x,h*.34,z],[6,1.25,5],0xffccbc)
          }
          for(let i=0;i<4;i++){
            const x=(6+i*5)*e,z=20*d
            disc(x,1.4,z,.18,2.8,red)
            lamp(x,3,z)
            box([x+e*2.5,1.6,z],[5,.15,.14],red)
          }
        }
        for(let i=0;i<12;i++){
          const x=this.random()*65-32,z=d*(23+this.random()*9)
          disc(x,2,z,.42,7,oak)
          for(let j=0;j<8;j++) put('round',[x+this.random()*5-2.5,5+this.random()*3,z+this.random()*3],[2,1.45,2],j%2?0xf784a5:0xffb5bc)
        }
        for(const e of sides)for(let i=0;i<5;i++){
          const x=d*(4+i*2.35),z=e*1.9
          disc(x,4.4,z,.1,.8,red)
          disc(x,4.84,z,.14,.14,gold)
          if(i<4)box([x+d*1.18,4.65,z],[2.38,.11,.13],red)
        }
      }
      for(const r of [2.45,3.1]) ring(0,9,0,r,gold,false)
      put('round',[0,9,0],[1.34,1.34,1.34],0xff9634,[0,0,0],true)
      for(let i=0;i<16;i++){
        const a=i*pi/8
        put('gem',[Math.sin(a)*2.66,9+Math.cos(a)*2.66,0],[.25,i%2?.46:1.12,.27],gold,[0,0,-a])
      }
    }else if(id==='warehouse'){
      for(const d of sides){
        for(let i=-2;i<=2;i++){
          const z=i*7
          box([d*23.78,6,z],[.22,12,.48],oak)
          for(let j=0;j<3;j++){
            box([d*23.85,1+3.5*j,z+3.5],[.2,.25,6.8],gold)
            for(let k=0;k<12;k++)box([d*23.86,2.44+3.5*j,z+.31+k*.54],[.18,2.53,.48],k%3?0x634346:0x341c2b)
          }
          lamp(d*23.4,4.87,z)
          for(const e of sides)beam([d*23.5,7,z],[d*23.5,11,z+e*3.5],.37,gold)
        }
      }
      for(const d of sides)for(let i=-2;i<=2;i++){
        const x=i*9
        box([x,7.5,d*17.85],[3.75,8,.13],i%2?red:0x3993c9,! (i%2))
        for(const e of sides){
          box([x+e*1.94,7,d*17.66],[.24,9,.42],gold)
          beam([x+e*2,10,d*17.48],[x,12.5,d*17.48],.33,oak)
          beam([x+e*2.9,8.5,d*17.44],[x+e*2.9,12.8,0],.42,oak)
        }
        if(i%2){
          put('gem',[x,7.5,d*17.59],[1.12,2,.18],gold)
          ring(x,7.5,d*17.45,1.22,gold,false)
        }else for(let k=-1;k<=1;k++)box([x+k*1.04,7.6,d*17.65],[.11,8,.14],ink)
      }
      for(const d of sides){
        disc(d*9,10,0,.08,6,ink)
        ring(d*9,8,0,2.6,gold)
        for(let j=0;j<14;j++)lamp(d*9+2.6*Math.cos(j*pi/7),8.2,2.6*Math.sin(j*pi/7))
        for(const e of sides){
          for(const h of [.15,2.26])box([7.5*d,h,4*e],[3.08,.21,3.08],oak)
          for(const a of sides)beam([7.5*d-1.45,.2,4*e+a*1.52],[7.5*d+1.45,2.22,4*e+a*1.52],.18,oak)
          lamp(14*d,5.4,10.2*e)
        }
      }
    }else if(id==='lab'){
      for(const d of sides) for(const e of sides){
        const x=6*d,z=5*e
        disc(x,4,z,1.94,7.95,0x169969)
        for(const h of [.6,7.4,10.4]){
          disc(x,h,z,2.28,1.2,ink)
          ring(x,h,z,2.3,0x4bffbb)
        }
        disc(x,10,z,1.4,6,0x40576b)
        for(let i=0;i<12;i++){
          const a=i*pi/6
          box([x+Math.cos(a)*1.96,4,z+Math.sin(a)*1.96],[.12,5.8,.12],i%3?0x65ff9c:ink,true)
        }
        for(let i=0;i<18;i++){
          const a=i*.42
          put('round',[x+1.97*Math.sin(a),1.45+i*.29,z+1.97*Math.cos(a)],[.093,.1,.093],0xb9ff9d,[0,0,0],true)
        }
        for(let i=0;i<5;i++){
          const z0=(i*3+2)*e
          box([d*25.75,6,z0],[.48,12,.27],ink)
          box([d*25.44,6,z0],[.18,9,.12],0x74ffdf,true)
          box([d*25.7,2,z0],[.5,.19,3],gold,true)
        }
        for(let i=0;i<7;i++)box([d*(2+i*3),12.84,e*11],[2.5,.12,.65],0xbdfffb,true)
      }
    }else if(id==='dock'){
      for(const d of sides){
        for(let i=-2;i<=2;i++){
          const x=12*i,z=30*d
          box([x,3,z],[11,8,8],oak)
          put('roof',[x,8,z],[9,3,7],ink)
          for(let j=-2;j<=2;j++)box([x+2*j,4,z-d*4.1],[1.35,2,.12],0xffb667,true)
        }
        for(let j=0;j<2;j++){
          const h=9+j*3.4
          box([0,h+1.4,7*d],[10-j*3,.2,.21],oak)
          for(let k=-5;k<=5;k++)box([k*(.86-j*.24),h,d*(7+.84-.03*k*k)],[.88-j*.24,2.65,.14],k===0?red:ivory)
        }
        for(const e of sides){
          beam([0,14,d*7],[e*4,3,d*12],.06,oak)
          lamp(e*4,4,d*12)
          lamp(e*19,4,d*7)
        }
      }
      for(const d of sides){
        for(let j=-6;j<=6;j++){
          const z=j*2.28
          box([d*4.88,2.68,z],[.25,.62,2.27],oak)
          disc(d*4.75,3.23,z,.095,.59,oak)
          box([d*4.75,3.51,z],[.12,.11,2.29],gold)
          if(j%3===0)lamp(d*4.75,3.96,z)
        }
        for(let j=-4;j<=4;j++){
          const z=j*6
          box([d*35,2,z],[7,5+this.random()*3,5.95],oak)
          put('roof',[d*35,6,z],[6,2.5,5],ink)
          for(let k=-1;k<=1;k++)box([d*31.43,3,z+1.63*k],[.18,1.9,1.24],0xffbf78,true)
        }
      }
    }else if(id==='greenhouse'){
      for(let i=0;i<145;i++){
        const a=i*.289,r=25+this.random()*6
        const x=r*Math.sin(a),z=r*Math.cos(a)
        if(Math.abs(x)<24&&Math.abs(z)<20)continue
        const h=this.random()*7
        put('round',[x,h*.5,z],[2,h+1,1.4],i%2?0x2a9769:0x678d36,[.2,a,.44])
        put('round',[x,h*1.3,z],[1.7,.26,2.5],0x99dc64,[.38,a,.2])
      }
      for(let i=0;i<16;i++)put('hoop',[0,0,0],[32,22,2],sea,[0,i*pi/16,0])
      for(const d of sides) for(let i=-3;i<=3;i++){
        const x=i===0?4*d:i*7,z=i===0?6*d:22*d,y=i===0?4.6:3+this.random()*4
        disc(x,y/2,z,i===0?1.51:.5,y,sea)
        disc(x,y,z,1.66,.4,gold)
        for(let k=0;k<20;k++){
          const a=k*pi/10,r=k%2?2.24:1.32
          put('round',[x+r*Math.sin(a),y+1.2,z+r*Math.cos(a)],[.75,.37,2.2],k%2?0xf562aa:0xffcccc,[k%2?-.54:-.99,a,0])
        }
        put('gem',[x,y+2,z],[1,1.8,1],gold,[0,0,0],true)
      }
    }
    for(const [k,items] of this.bins){
      const glow=k.endsWith('!')
      const mat=glow?new T.MeshBasicMaterial():new T.MeshStandardMaterial({roughness:.55,metalness:.12})
      const mesh=new T.InstancedMesh(shapes[k.replace('!','') as keyof typeof shapes],mat,items.length)
      items.forEach(([m,c],i)=>{mesh.setMatrixAt(i,m);mesh.setColorAt(i,c)})
      mesh.receiveShadow=!glow
      this.add(mesh)
    }
    this.bins.clear()
  }
  update(now:number){this.time.value=now; this.portUpdate?.(now)}
  dispose(){
    this.sky?.dispose()
    this.traverse(n=>{
      if(n instanceof T.InstancedMesh)n.dispose()
      if(n instanceof T.Mesh){
        if(n.name==='sector-signs')n.material.map.dispose()
        n.geometry.dispose(); n.material.dispose()
      }
    })
  }
}
