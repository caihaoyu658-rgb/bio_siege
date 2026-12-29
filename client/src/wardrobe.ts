import * as THREE from 'three'
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js'
import type { CharacterModel } from './actors'

// 缓存每种造型的头部和躯干网格。可爱版是动物头盔，精致版按职业重做冠饰、面甲和背部轮廓。
type V = [number,number,number]
type Outfit = [number,number,number,string]
const looks:Record<string,Outfit>={
  swat:[0x264564,0x40defd,0xb0e6ff,'cat'],scout:[0xe66424,0xffbd75,0xaff6bf,'fox'],
  rescue:[0xbf362b,0xffffe1,0xffaebb,'bear'],research:[0xe6eced,0x1bdecf,0xd5bcff,'bunny'],
  ripper:[0x971c4e,0xff527c,0xff99ae,'devil'],hunter:[0x117872,0x55ffec,0xe3ff94,'bunny'],
  butcher:[0x85332b,0xff951f,0xffc983,'boar'],shade:[0x3e256f,0xcd7fff,0xc9adff,'bat'],
  hook:[0x704336,0xffc05d,0x8edff9,'shark'],brute:[0x12614e,0xffcf76,0xffdf9c,'bull'],
  guardian:[0xd89223,0xfff5a5,0xffdfa3,'lion'],dash:[0x3078e1,0x8ffaff,0xaaeaff,'bird'],
  overdrive:[0x342161,0xb784ff,0xffacea,'dragon'],
}
const cache = new Map<string,THREE.BufferGeometry>()
class Batch {
  parts:THREE.BufferGeometry[]=[]
  add(g:THREE.BufferGeometry,c:number,p:V,roll=0,pitch=0){
    const geo=g.index?g.toNonIndexed():g
    geo.rotateZ(roll).rotateX(pitch).translate(...p)
    geo.deleteAttribute('uv')
    const n=geo.getAttribute('position').count, colors=new Float32Array(3*n)
    const tint=new THREE.Color(c)
    for(let i=0;i<n;i++) tint.toArray(colors,3*i)
    geo.setAttribute('color',new THREE.BufferAttribute(colors,3))
    this.parts.push(geo)
  }
  orb(c:number,p:V,size:V,roll=0){
    this.add(new THREE.SphereGeometry(1,12,8).scale(...size),c,p,roll)
  }
  plate(c:number,p:V,size:V,roll=0,pitch=0){
    this.add(new THREE.BoxGeometry(...size),c,p,roll,pitch)
  }
  shard(c:number,p:V,size:V,roll=0,pitch=0){
    this.add(new THREE.OctahedronGeometry(1).scale(...size),c,p,roll,pitch)
  }
  ring(c:number,p:V,r:number,thickness:number,tilt=0){
    this.add(new THREE.TorusGeometry(r,thickness,5,24),c,p,0,tilt)
  }
  horn(c:number,p:V,size:V,roll=0,pitch=0){
    this.add(new THREE.ConeGeometry(1,2,7).scale(...size),c,p,roll,pitch)
  }
}
const ink=0x10182a,snow=0xfff5dc,rose=0xff6296
function costume(id:string,cute:boolean,head:boolean,team:string):THREE.BufferGeometry{
  const key=[id,cute,head,team].join('.')
  let shape=cache.get(key)
  if(shape) return shape
  const [base,light,pastel,animal]=looks[id]
  const main=cute?pastel:base,accent=cute?base:light
  const tape=team==='red'?0xff273d:team==='blue'?0x2995ff:accent
  const hero=['guardian','overdrive','dash'].includes(id)
  const zed=['ripper','hunter','butcher','shade','brute','hook'].includes(id)
  const b=new Batch()
  if(head && cute){
    // 软壳面罩、腮红和两点高光。头部正面朝 -Z。
    b.orb(main,[0,.108,-.02],[.224,.216,.224])
    b.orb(ink,[0,.09,-.11],[.205,.168,.173])
    b.orb(snow,[0,.028,-.252],[.067,.048,.034])
    b.orb(ink,[0,.044,-.289],[.019,.013,.009])
    for(const s of [-1,1]){
      b.orb(light,[s*.079,.106,-.265],[.022,.035,.012],s*.12)
      b.orb(0xffffff,[s*.079-.005,.12,-.275],[.008,.011,.004])
      b.orb(rose,[s*.12,.05,-.245],[.023,.012,.012])
      b.orb(tape,[s*.211,.1,0],[.033,.068,.073])
      if(animal==='bunny'){
        b.orb(main,[s*.104,.333,.024],[.061,.172,.049],-s*.21)
        b.orb(rose,[s*.112,.365,-.014],[.031,.113,.02],-s*.21)
      } else if(['bear','boar','lion'].includes(animal)){
        b.orb(main,[s*.159,.277,0],[.083,.084,.062])
        b.orb(rose,[s*.159,.279,-.045],[.05,.049,.025])
      } else if(['devil','bull','dragon'].includes(animal)){
        b.horn(snow,[s*.173,.286,-.018],[.056,.094,.065],-s*.55)
        b.ring(accent,[s*.161,.25,-.02],.053,.012,1.57)
      } else if(['bird','bat'].includes(animal)){
        for(let j=0;j<3;j++) b.shard(j===1?accent:main,[s*(.19+j*.022),.245-j*.035,0],[.04,.105,.045],-s*(.4+j*.33))
      } else if(animal!=='shark'){
        b.horn(main,[s*.149,.273,-.017],[.091,.114,.078],-s*(animal==='fox'?.53:.22))
        b.horn(rose,[s*.156,.29,-.066],[.041,.065,.029],-s*.37)
      }
      if(animal==='boar'||animal==='shark') b.horn(snow,[s*.055,.014,-.283],[.012,.023,.014],s*.18)
    }
    if(animal==='shark') b.shard(accent,[0,.315,0],[.03,.123,.092],0,.33)
    if(animal==='bird') b.horn(0xffab32,[0,.04,-.295],[.031,.046,.022],0,-1.57)
    if(animal==='dragon'||animal==='lion'||animal==='devil') for(let j=-1;j<=1;j++) b.shard(accent,[j*.052,.279,-.155],[.036,.068-Math.abs(j)*.02,.032],-.22*j)
    if(id==='rescue'){
      b.plate(snow,[0,.257,-.197],[.08,.026,.012])
      b.plate(snow,[0,.257,-.197],[.026,.08,.014])
    }
    if(hero) b.ring(light,[0,.398,0],.16,.013,1.59)
  } else if(head && hero){
    const knight=id==='guardian', ice=id==='dash'
    const skin=knight?0xffc194:0xffdbc8, hair=knight?0x6a241a:ice?0xd9eeff:0x251931
    const strand=knight?0xb54721:ice?0x99bce5:0x61407d
    b.orb(hair,[0,.147,-.012],[.185,.18,.19])
    b.orb(skin,[0,.103,-.129],[.151,.157,.123])
    b.orb(skin,[0,.054,-.15],[.123,.126,.089])
    b.shard(skin,[0,.075,-.248],[.013,.034,.018])
    b.orb(0x8b413b,[0,.021,-.234],[.034,.006,.005])
    for(const s of [-1,1]){
      b.orb(skin,[.15*s,.088,-.075],[.029,.043,.024])
      b.orb(ink,[.061*s,.112,-.239],[.047,.022,.01],s*.17)
      b.orb(snow,[.061*s,.108,-.241],[.041,.017,.011],s*.17)
      b.orb(knight?0x833621:ice?0x164687:0x6730af,[.053*s,.109,-.251],[.016,.017,.008])
      b.orb(snow,[.053*s-.005,.116,-.258],[.005,.005,.003])
      b.orb(knight?hair:ink,[.064*s,.146,-.232],[.045,knight?.011:.006,.01],s*.23)
      for(let i=0;i<4;i++){
        b.shard(i%2?strand:hair,[s*(.048+i*.032),.257-i*.014,-.168+i*.016],
          [.052,.097+i*.011,.056],-s*(.39+i*.089),.32)
      }
      b.shard(hair,[s*.134,.134,-.144],[.041,ice?.17:.128,.06],s*.17,.25)
      if(knight){
        for(let j=0;j<5;j++)b.shard(j%2?strand:hair,[s*(.016+j*.024),-.011+.015*j,-.21+.009*j],
          [.038,.078,.032],-s*.39,-.41)
      }else{
        b.shard(hair,[s*.119,.198,-.189],[.048,ice?.124:.192,.054],s*.25,.26)
        b.shard(0xffc558,[s*.158,.029,-.103],[.012,.045,.014])
        for(let i=0;i<4;i++)b.shard(i%2?strand:hair,[s*(.09+.024*i),ice?.203:-.132,.159+.016*i],
          [.065,ice?.193:.478,.082],s*.14,ice?-.67:-.38)
      }
    }
    if(ice){
      b.orb(hair,[0,.245,.158],[.155,.123,.119])
      b.shard(hair,[-.016,.219,-.233],[.049,.103,.039],.64,.34)
      b.shard(hair,[.051,.217,-.206],[.04,.104,.048],.54,.34)
    }
  } else if(head){
    b.orb(main,[0,.136,-.014],[.17,.152,.177])
    b.orb(ink,[0,.11,-.093],[.164,.118,.132])
    if(id==='research') b.ring(accent,[0,.115,-.11],.178,.012)
    if(id==='rescue'||id==='swat'||id==='scout') {
      b.plate(main,[0,.178,-.174],[.3,.039,.108],0,.11)
      b.plate(accent,[0,.17,-.226],[.14,.012,.011])
      b.plate(ink,[0,.025,-.178],[.104,.066,.049])
      for(let j=-2;j<=2;j++) b.plate(accent,[.016*j,.028,-.204],[.007,.029,.007])
    }
    if(id==='scout') b.plate(accent,[-.159,.252,.025],[.009,.176,.01],.22)
    if(id==='hook') b.ring(light,[0,.022,-.208],.046,.011)
    if(id==='brute'||id==='butcher') b.plate(main,[0,.04,-.196],[.249,.091,.064])
    for(const s of [-1,1]){
      b.plate(accent,[s*.066,.115,-.214],[.119,.018,.017],s*(zed?.31:.14))
      b.shard(main,[s*.117,.061,-.169],[.053,.105,.042],-s*.3)
      b.shard(accent,[s*.132,.066,-.185],[.013,.074,.025],-s*.3)
      b.orb(ink,[s*.153,.108,-.005],[.027,.068,.066])
      if(id==='brute'||id==='butcher'||id==='ripper'){
        b.horn(light,[s*.166,.222,.005],[.053,id==='brute'?.17:.104,.056],-s*.55,.35)
        for(let j=1;j<=3;j++) b.horn(snow,[s*j*.03,.028,-.231],[.012,.039,.01],s*.05)
      } else if(zed||hero){
        for(let j=0;j<3;j++) b.shard(j===1?accent:main,[s*(.108+.025*j),.234-.036*j,.032],[.041,.152,.046],-s*(.25+j*.31),id==='hunter'?.89:.39)
      }
      if(id==='research'||id==='hook') b.ring(accent,[s*.069,.111,-.208],.054,.01)
    }
    if(hero){
      b.shard(light,[0,.219,-.174],[.045,.081,.028])
      if(id==='guardian') b.ring(light,[0,.174,.12],.221,.014)
    }
  } else {
    // 颈部基点，前胸、肩部、背包合并为一次绘制。
    b.plate(main,[0,-.18,.14],[.287,.342,.17])
    b.plate(ink,[0,-.18,.219],[.227,.296,.045])
    b.plate(tape,[0,-.12,.242],[.195,.039,.014])
    b.plate(main,[0,-.145,-.125],[.257,.236,.072],0,.02)
    for(const s of [-1,1]){
      b.plate(tape,[s*.103,-.114,-.166],[.049,.238,.03],s*-.19)
      if(cute) b.orb(main,[s*.196,-.09,.009],[.108,.088,.132])
      else {
        b.shard(main,[s*.187,-.078,.01],[.154,.109,.174],-s*.24)
        b.plate(tape,[s*.197,-.05,-.094],[.114,.026,.039],-s*.27)
      }
      if(hero || id==='hunter'||id==='shade'){
        const count=id==='guardian'?3:id==='dash'?5:4
        for(let j=0;j<count;j++){
          const h=(id==='dash'?.26:id==='shade'?.21:.16)-j*.01
          const x=.214+(cute?.028:.045)*j
          b.shard(j%2?main:accent,[s*x,-.079-j*.025,.23],[.061,h,.052],-s*(.45+j*.23),.34)
        }
      } else if(id==='brute'||id==='butcher') {
        b.orb(base,[s*.236,-.098,0],[.14,.138,.144])
        for (let j=0;j<3;j++) b.horn(accent,[s*(.23+j*.034),.027-j*.025,0],[.031,.09,.041],-s*(.19+j*.37))
      } else if(id==='research'||id==='rescue'){
        b.orb(accent,[s*.121,-.186,.204],[.062,.2,.068])
        b.plate(ink,[s*.12,-.166,.237],[.084,.032,.06])
      }
    }
    if(id==='hook') {
      for(let j=0;j<8;j++) b.ring(j%2?light:base,[.195+.026*Math.sin(j),-.09-.063*j,.154],.038,.009,j%2?.87:.03)
      b.ring(accent,[.22,-.596,.154],.077,.018)
    }
    if(id==='rescue') {
      b.plate(snow,[0,-.125,-.17],[.09,.027,.025])
      b.plate(snow,[0,-.125,-.17],[.027,.09,.025])
    } else if(hero) {
      b.ring(light,[0,-.118,-.187],.066,.008)
      b.shard(accent,[0,-.118,-.197],[.035,.062,.033])
      if(id==='overdrive') b.ring(light,[0,.005,.276],.305,.018)
    } else if(cute) {
      b.orb(rose,[-.044,-.095,-.177],[.056,.037,.03],-.23)
      b.orb(rose,[.044,-.095,-.177],[.056,.037,.03],.23)
      b.orb(light,[0,-.095,-.202],[.024,.024,.02])
    }
  }
  const gilded=0xffbe54
  if(!head){
    for(const s of [-1,1]){
      if(id==='swat'){
        for(let j=0;j<3;j++) b.plate(main,[s*.145,-.42-j*.12,.157+j*.05],[.17,.18,.045],s*.12,.16)
        b.plate(tape,[s*.153,-.37,-.115],[.07,.12,.055])
      }else if(id==='scout'){
        b.orb(main,[0,-.025,0],[.226,.077,.192])
        b.shard(accent,[.19*s,-.21,.32],[.089,.31,.032],s*.48,-.41)
      }else if(id==='research'){
        for(let j=0;j<3;j++) b.orb(0x68be49,[s*(.112+j*.046),.045+j*.057,.19],[.047,.115,.022],-s*.75)
      }else if(id==='rescue'){
        b.plate(main,[s*.183,-.21,.155],[.136,.305,.24])
        b.plate(snow,[s*.185,-.175,.279],[.098,.031,.012])
        b.plate(snow,[s*.185,-.175,.279],[.032,.103,.012])
      }else if(id==='butcher'){
        b.orb(0x462e34,[0,-.337,-.077],[.34,.32,.25])
        b.plate(0xff7f24,[s*.088,-.36,-.306],[.158,.126,.032])
        for(let i=0;i<3;i++)b.plate(ink,[s*(.02+.058*i),-.36,-.334],[.019,.15,.026])
        b.plate(ink,[s*.2,.02,.21],[.12,.38,.13],-s*.28)
        b.orb(accent,[s*.25,.2,.21],[.066,.05,.076])
      }else if(id==='brute'||id==='ripper'||id==='hunter'){
        for(let j=0;j<4;j++){
          const x=s*(.25+j*.042)
          b.shard(j%2?main:ink,[x,-.13-j*.025,.087],[.135,.304,.09],s*.55,.34)
          b.shard(accent,[x,-.17-j*.025,.002],[.022,.21,.015],s*.55,.34)
        }
      }
      if(hero||id==='shade'||id==='hook'){
        const cloak=id==='guardian'?0xb72329:main
        for(let j=0;j<5;j++){
          const x=s*(.05+.076*j)
          b.shard(cloak,[x,-.48,.234+j*.028],[.133,.61-j*.045,.06],s*.14,-.23)
          b.shard(j%2?accent:gilded,[x,-.732,.355+j*.028],[.019,.204,.019],s*.14,-.23)
        }
      }
      if(hero){
        const shell=id==='guardian'?snow:id==='dash'?0xbee4ff:0x493870
        for(let j=0;j<4;j++){
          b.shard(shell,[s*.106,-.17-.089*j,-.131],[.153,.161,.09],-s*.44)
          b.shard(accent,[s*.071,-.21-.089*j,-.218],[.017,.113,.019],-s*.72)
        }
        if(id==='guardian'){
          b.orb(snow,[s*.28,-.071,0],[.203,.182,.205])
          for(let j=0;j<5;j++)b.horn(gilded,[s*(.235+.04*j),.058-j*.009,0],[.046,.19,.052],-s*(.15+j*.24))
        }else if(id==='dash'){
          for(let j=0;j<7;j++)b.shard(j%2?0xd6feff:0x3abced,[s*(.34+j*.06),.13-j*.051,.29],[.067,.45-j*.018,.045],-s*(.31+j*.18),.22)
        }
      }
    }
    if(hero){
      if(id==='dash'){
        b.orb(0x079ca7,[0,-.033,-.045],[.204,.069,.185])
        b.shard(0x0d929c,[-.266,-.283,.244],[.147,.598,.045],-.45,-.42)
      }
      if(id!=='dash')for(const s of [-1,1]){
        const color=id==='guardian'?0xaa2026:0x291450
        for(let i=0;i<3;i++){
          b.shard(color,[s*(.134+i*.044),-.718,.016+i*.047],[.155,.47,.114],s*.22)
          b.shard(gilded,[s*(.134+i*.044),-.83,-.044+i*.047],[.012,.283,.022],s*.23)
        }
      }
      b.orb(accent,[0,-.19,-.226],[.053,.067,.024])
      b.ring(gilded,[0,-.19,-.226],.074,.012)
    }
  }else if(!cute){
    if(id==='overdrive'||id==='guardian'){
      b.ring(gilded,[0,.184,.235],.326,.014)
      for(let i=0;i<12;i++){
        const a=i*Math.PI/6
        b.shard(accent,[.329*Math.sin(a),.184+.329*Math.cos(a),.235],[.025,.079,.021],-a)
      }
    }
    if(id==='shade')b.horn(main,[0,.195,.072],[.267,.215,.264],0,.41)
    if(id==='research')b.orb(0x86d999,[0,.254,.014],[.176,.065,.19])
    for(const s of [-1,1]){
      if(id==='scout')b.ring(0xffbd56,[s*.083,.223,-.172],.067,.016)
      if(id==='brute')for(let j=0;j<4;j++)b.horn(gilded,[s*(.2+j*.059),.31+j*.038,.05],[.034,.13,.043],-s*(j===3?.14:.86))
      if(id==='dash')b.shard(0x38f3f9,[s*.164,.215,.078],[.029,.118,.04],-s*.29,.84)
    }
  }
  shape=mergeGeometries(b.parts)!
  cache.set(key,shape)
  return shape
}

// 把腕甲和胫甲绑在原动作的四根骨骼上，所有配件烘到同一个蒙皮网格。
// 角色再多也只为每人增加一次绘制，避免每片鳞甲单独占用一个 draw call。
const outfits=new Map<string,THREE.BufferGeometry>()
function protection(id:string,cute:boolean,arm:boolean,dir:number,span:number):THREE.BufferGeometry {
  const [base,light,pastel]=looks[id], main=cute?pastel:base
  const wide=['butcher','brute'].includes(id)
  const r=(arm?.066:.079)*(wide?1.29:1)*(cute?1.1:1)
  const len=Math.max(.15,Math.min(arm?.256:.328,span*.86))
  const b=new Batch()
  const cuff=(y:number,h:number,color:number,scale:number)=>{
    b.add(new THREE.CylinderGeometry(r*scale*.9,r*scale,h,8),color,[0,y,0])
  }
  cuff(len*.52,len*.84,ink,.93)
  cuff(len*.45,len*.55,main,1.05)
  cuff(len*.16,.022,light,1.13)
  cuff(len*.81,.018,main,1.02)
  if(cute){
    b.orb(main,[0,len*.72,0],[r*.98,len*.28,r*.98])
    b.orb(light,[0,len*.66,-r*.88],[.024,.026,.013])
    for(let i=-1;i<=1;i++) b.orb(light,[i*.022,len*.48,-r*.92],[.009,.012,.009])
  }else{
    b.shard(main,[dir*r*.62,len*.41,-r*.48],[r*.52,len*.62,r*.68],dir*.14)
    b.shard(light,[dir*r*.86,len*.44,-r*.73],[r*.14,len*.36,r*.24],dir*.12)
    if(arm){
      const n=wide?4:id==='hunter'?2:3
      for(let i=0;i<n;i++) b.shard(i===0?light:base,[dir*(r+.015),len*(.08+i*.16),0],
        [.023,wide?.104:.068,.028],dir*.51)
      if(id==='hook'&&dir>0) b.ring(light,[0,len*.51,-r],.049,.012)
    }
  }
  if(arm && id==='ripper')b.shard(light,[dir*.089,len*1.14,-.04],[.053,.29,.062],-dir*.29)
  if(arm && id==='hook' && dir>0)b.ring(0xe69948,[.02,len+.1,-.03],.13,.031)
  return mergeGeometries(b.parts)!
}

export function dress(model:CharacterModel,role:string,style:string,team=''):void{
  if(!looks[role]) return
  const cute=style==='cute'
  const tint=looks[role][cute?2:0]
  for(const m of model.materials) {
    if(m.name==='Swat' && !team) {
      m.color.set(tint)
      if(cute) m.roughness=.64
      if(m.emissiveIntensity>0) m.emissive.set(tint).multiplyScalar(.25)
    }
    if(cute && m.name==='Swat_Black') m.color.set(0x40405f)
  }
  const mat=new THREE.MeshStandardMaterial({vertexColors:true,roughness:cute?.57:.32,metalness:cute?.09:.18})
  model.materials.push(mat)
  model.root.updateMatrixWorld(true)
  const joins = ['Head','Neck']
  const human = ['swat','scout','rescue','research'].includes(role)
  if (!human) joins.push('LowerArmR','LowerArmL','LowerLegR','LowerLegL')
  const aliases:Record<string,string>={LowerArmR:'RightForeArm',LowerArmL:'LeftForeArm',LowerLegR:'RightLeg',LowerLegL:'LeftLeg'}
  const bones=joins.map(n=>model.root.getObjectByName(n) || model.root.getObjectByName(aliases[n]))
  if(bones.some(n=>!n)) return
  const joints=bones as THREE.Bone[]
  const key=[role,cute,team,model.rigName].join('/')
  let shape=outfits.get(key)
  if(!shape){
    const up=new THREE.Vector3(0,1,0)
    const segments=joints.map((joint,i)=>{
      const pos=joint.getWorldPosition(new THREE.Vector3())
      let piece:THREE.BufferGeometry
      if(i<2){
        piece=costume(role,cute,!i,team).clone()
        if(!i && model.rigName==='zombie_base') pos.add(new THREE.Vector3(-.042,-.006,-.092))
      }else{
        const dir=joint.children[0].getWorldPosition(new THREE.Vector3()).sub(pos)
        piece=protection(role,cute,i<4,i%2?-1:1,dir.length())
        piece.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(up,dir.normalize()))
      }
      piece.translate(...pos.toArray())
      const n=piece.getAttribute('position').count
      const indices=new Uint16Array(n*4),weights=new Float32Array(n*4)
      for(let j=0;j<n*4;j+=4){indices[j]=i;weights[j]=1}
      piece.setAttribute('skinIndex',new THREE.BufferAttribute(indices,4))
      piece.setAttribute('skinWeight',new THREE.BufferAttribute(weights,4))
      return piece
    })
    shape=mergeGeometries(segments)!
    outfits.set(key,shape)
  }
  const outfit=new THREE.SkinnedMesh(shape,mat)
  outfit.name='outfit'
  outfit.frustumCulled=false
  outfit.bind(new THREE.Skeleton(joints))
  model.root.add(outfit)
}
