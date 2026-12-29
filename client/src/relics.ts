import {asset,relicIds} from './forge'
import * as T from 'three'
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js'

export const relics:Record<string,{name:string,normal:string,special:string,combo:string,delay:number,heavy:number,color:number}>={
  guardian:{name:'曜轮圣盾',normal:'日轮弹',special:'震地盾击',combo:'屏障期间日轮回盾，盾击扩圈',delay:.32,heavy:.68,color:0xffbe37},
  dash:{name:'霜羽双月戟',normal:'双月横扫',special:'穿霜刃',combo:'冲刺后两秒强化冰刃并减速',delay:.29,heavy:.46,color:0x65ecff},
  overdrive:{name:'蚀星仪',normal:'星芒连射',special:'星核坍缩',combo:'过载增伤并扩大坍缩范围',delay:.075,heavy:.55,color:0xb67bff}
}
const models=new Map<string,T.Group>()
export function relic(id:string):T.Group{
  const cached=models.get(id)
  if(cached)return cached.clone()
  const root=new T.Group(), parts:T.BufferGeometry[][]=[[],[]]
  const model=asset(relicIds[id])
  if(model && id!=='overdrive'){
    model.rotation.y=id==='guardian'?-Math.PI/2:Math.PI/2
    model.scale.setScalar(id==='guardian'?.94:1.68)
    model.position.x=(id==='guardian'?-.23:.23)*model.scale.x
    const center=new T.Group()
    center.add(model)
    if(id==='dash')center.rotation.z=Math.PI/2
    root.add(center)
    root.userData.front=.18
    root.name=id
    models.set(id,root)
    return root.clone()
  }
  const light=relics[id].color, gold=0xe8a540, ivory=0xfff2c4, navy=0x1a1b40
  function add(shape:T.BufferGeometry,c:number,x=0,y=0,z=0,lit=false){
    const g=shape.index?shape.toNonIndexed():shape
    g.translate(x,y,z)
    g.deleteAttribute('uv')
    const colors=new Float32Array(g.attributes.position.count*3), color=new T.Color(c)
    for(let i=0;i<colors.length;i+=3)color.toArray(colors,i)
    g.setAttribute('color',new T.BufferAttribute(colors,3))
    parts[+lit].push(g)
  }
  function halo(r:number,z:number,c:number,tilt=0){
    add(new T.TorusGeometry(r,.011,6,48).rotateX(tilt),c,0,0,z,c===light)
  }
  function sun(r:number,z:number,count:number){
    for(let i=0;i<count;i++){
      const a=i*Math.PI*2/count
      add(new T.OctahedronGeometry(1).scale(.037,i%2?.059:.102,.032).rotateZ(-a),
        i%2?light:gold,r*Math.sin(a),r*Math.cos(a),z,i%2===1)
    }
  }
  if(id==='guardian'){
    add(new T.SphereGeometry(1,32,18).scale(.36,.47,.075),ivory)
    for(const side of [-1,1]){
      for(const r of [.15,.26,.322])halo(r,side*.054,r===.26?light:gold)
      sun(.29,side*.058,20)
      add(new T.SphereGeometry(1,24,12).scale(.236,.257,.045),navy,0,0,side*.06)
      halo(.21,side*.093,gold)
      sun(.151,side*.106,12)
      add(new T.IcosahedronGeometry(.091,1),0xff6f14,0,0,side*.103)
      add(new T.IcosahedronGeometry(.059,1),0xffec89,0,0,side*.15,true)
      add(new T.OctahedronGeometry(1).scale(.08,.22,.042),gold,0,-.35,side*.03)
    }
  }else if(id==='dash'){
    add(new T.CylinderGeometry(.024,.024,1.28,10),navy)
    for(const d of [-1,1]){
      for(let i=0;i<6;i++)add(new T.CylinderGeometry(.034,.034,.023,10),i%2?gold:light,0,d*(.46+.036*i),0,true)
      for(let i=0;i<9;i++){
        const a=(i-4)*.28
        add(new T.OctahedronGeometry(1).scale(.057,.152,.035).rotateZ(-a),
          i%2?light:0x2863cb,d*(.24*Math.cos(a)-.16),d*(.68+.24*Math.sin(a)),0,i%2===1)
      }
      add(new T.OctahedronGeometry(.105),light,0,d*.61,0,true)
    }
  }else{
    if(model){
      model.rotation.y=Math.PI/2
      model.scale.setScalar(.69)
      model.position.x=.33
      root.add(model)
    }
    add(new T.SphereGeometry(.131,24,16),0x1d073d)
    for(let i=0;i<4;i++)halo(.153+i*.044,0,i%2?gold:light,i*.72)
    sun(.206,0,12)
    for(const side of [-1,1]){
      add(new T.OctahedronGeometry(.058),light,0,0,side*.12,true)
      add(new T.SphereGeometry(.044,12,8),gold,.295*side,0,0)
      halo(.103,side*.099,light,.3)
    }
  }
  parts.forEach((list,i)=>root.add(new T.Mesh(mergeGeometries(list)!,i?
    new T.MeshBasicMaterial({vertexColors:true}):new T.MeshStandardMaterial({vertexColors:true,metalness:.32,roughness:.29}))))
  root.userData.front=.18
  root.name=id
  models.set(id,root)
  return root.clone()
}
