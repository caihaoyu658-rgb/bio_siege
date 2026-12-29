import * as T from 'three'
import {fitWeapon} from './grip'
import {installGunwork} from './gunwork'
import {asset,chassis,props} from './forge'
import {finishes} from './paint'
import {yanlongGold} from './yanlongGold'
let template:T.Group|undefined
export function fantasyGear(id:string,skin:string){
  const group=new T.Group(),legendary=id==='yanlong'||id==='tianlong'||id==='leilong'
  const hue=id==='tianlong'?0x70ddff:0xff7a24, coat=finishes[skin], clock={value:0}
  if(id==='longya'){
    group.userData={weaponId:id,front:.36,muzzle:[0,0,-.36],sight:0}
  }else{
    const base=chassis(id)
    fitWeapon(group,asset(base,skin||(base!==id?id:''))!,base)
    group.userData.weaponId=id
  }
  installGunwork(group,id,skin)
  if(legendary){
    template??=yanlongGold()
    const orbit=template.children[1].clone() as T.Mesh<T.BufferGeometry,T.ShaderMaterial>
    orbit.traverse(child=>{
      if(!(child instanceof T.Mesh))return
      const old=child.material as T.ShaderMaterial
      const material=old.clone()
      material.uniforms={...old.uniforms,clock}
      const spectral:Record<string,string>={
        leilong:'c.g*.38+c.b*.68,c.g*.67+c.r*.62,c.r*1.48',
        leilong_1:'c.g*.47,c.r*1.27,c.g*.46+c.r*.65',
        leilong_2:'c.r*.97,c.g*.7+c.b*.34,c.r*1.6',
        yanlong_1:'c.r*1.18,c.g*.84+c.r*.28,c.b*.68+c.g*.1',
        yanlong_2:'c.r*1.32,c.r*.75+c.g*.47,c.r*.62+c.b*.91',
        tianlong_1:'c.g*.67,c.r*1.23,c.r*.88+c.b*.4',
        tianlong_2:'c.g*.86+c.r*.33,c.g*.49+c.b*.53,c.r*1.5',
        tianlong:'c.b*.9+c.g*.24,c.g*.83+c.r*.26,c.r*1.35'
      }
      const curve=spectral[skin]??spectral[id]
      if(curve){
        const glow=new T.Color(coat?.[2]??finishes[id]?.[2]??hue).toArray().map(n=>n.toFixed(4)).join(',')
        material.fragmentShader=material.fragmentShader.replace('gl_FragColor=vec4(c,1.);',
          'gl_FragColor=vec4('+curve+',1.);').replace('1.,.39,.075,a',glow+',a')
      }
      child.material=material
    })
    // 以护木为中心收拢龙和尾焰，长枪管不再把龙头放大到准心附近。
    const front=group.userData.front
    orbit.position.set(0,group.userData.muzzle[1]-.03,-front*.07)
    orbit.scale.setScalar(Math.min(1.02,front/.58*.84))
    group.userData.orbit=group.children.length
    group.userData.gold=true
    group.add(orbit)
  }
  return group
}
export function hasProfile(id:string){return props.includes(id)}

