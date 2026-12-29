import {fetchArt} from './forge'
import * as THREE from 'three'
import { equipment, animateEquipment } from './equipment'
import { addHands, addWeaponLights, poseSleeves, poseWeapon } from './grip'
import { animateBlade, heroBlade } from './heroBlades'
import { Assets } from './assets'
import { ModelFactory, disposeCharacter, updateCarry, type CharacterModel } from './actors'
import { HUMAN, ZOMBIE, type LobbyInfo } from './types'

let models:Promise<Assets>|undefined
async function loadModels():Promise<Assets>{
  const assets=new Assets()
  await assets.load([],1,()=>{})
  return assets
}
/** 军械库、商城和管理预览使用同一套对局模型。隐藏页面完全停止预览动画。 */
export class Showcase {
  private renderer:THREE.WebGLRenderer
  private scene=new THREE.Scene()
  private root=new THREE.Group()
  private camera=new THREE.PerspectiveCamera(30,1,.01,50)
  private size=new THREE.Vector3()
  private model?:THREE.Group
  private actor?:CharacterModel
  private seq=0
  private frame=0
  private last=0
  private started=0
  private key=''
  private firstPerson=false
  private previewHuman=false
  private carried?:THREE.Group
  private handPosition=new THREE.Vector3()
  private lobby?:LobbyInfo
  constructor(private canvas:HTMLCanvasElement) {
    this.renderer=new THREE.WebGLRenderer({canvas,alpha:true,antialias:true})
    this.renderer.toneMapping=THREE.ACESFilmicToneMapping
    this.renderer.setPixelRatio(Math.min(devicePixelRatio,1.6))
    this.scene.add(this.root)
    addWeaponLights(this.scene)
    canvas.onpointerdown=e=>canvas.setPointerCapture(e.pointerId)
    canvas.onpointermove=e=>{
      if(!canvas.hasPointerCapture(e.pointerId)) return
      if(this.firstPerson) return
      this.root.rotation.y+=e.movementX*.012
      this.root.rotation.x=THREE.MathUtils.clamp(this.root.rotation.x+e.movementY*.012,-1.4,1.4)
      this.draw()
    }
    canvas.ondblclick=()=>{this.orient();this.draw()}
    new ResizeObserver(()=>this.resize()).observe(canvas)
  }
  private orient():void {
    if(this.firstPerson) return
    if(this.actor) this.root.rotation.set(.025,Math.PI+(this.previewHuman?(this.carried?.userData.weaponId==='knife' ? -.10:-.38):.54),0)
    else if(this.model?.userData.gold) this.root.rotation.set(.045,Math.PI/2+.055,-.025)
    else this.root.rotation.set(.14,Math.PI/2+.28,-.085)
  }
  private draw():void{ this.renderer.render(this.scene,this.camera) }
  // 初始侧视构图靠近原画，游到转弯处时给龙角和长须留出空间。
  private frameGold(t:number):void{
    const margin=THREE.MathUtils.smootherstep(t,0,1.45)
    this.camera.position.z=Math.max(1.135+margin*.295,(1.98+margin*.47)/this.camera.aspect)*Math.max(1,this.size.z/1.02)
  }
  private pose(dt:number):void{
    const body=this.actor!
    for(const joint of body.pose) joint.bone.quaternion.copy(joint.original)
    body.mixer.update(dt)
    for(const joint of body.pose){
      joint.original.copy(joint.bone.quaternion)
      if(joint.additive) joint.bone.quaternion.premultiply(joint.rotation)
      else joint.bone.quaternion.copy(joint.rotation)
    }
    if(this.carried&&body.hand){
      if(this.carried.userData.heroId)animateBlade(performance.now()*.001)
      if(updateCarry(body,this.carried,this.carried,this.carried.userData.heroId ? 0 : -.20))return
      this.root.worldToLocal(body.hand.getWorldPosition(this.handPosition))
      this.carried.position.copy(this.handPosition).add(this.grip)
    }
  }
  private grip=new THREE.Vector3(.032,.059,0)
  private tick = (time:number)=>{
    this.frame=0
    if(!this.model || !this.canvas.clientWidth || !this.canvas.clientHeight) return
    const dt=time-this.last
    if(dt>1000/40){
      if(this.actor) this.pose(Math.min(dt*.001,.06))
      else {
        const t=Math.max(0,(time-this.started)*.001)
        // 双龙从展示首帧开始匀速游动，试装与对局保持相同圈速。
        const phase=this.model.userData.gold?t:time*.001
        if(this.model.userData.heroId)animateBlade(phase)
        if(this.model.userData.gold && !this.firstPerson) this.frameGold(phase)
        animateEquipment(this.model,phase)
      }
      this.draw()
      this.last=time
    }
    this.frame=requestAnimationFrame(this.tick)
  }
  show(id:string,skin='',style='fine',lobby?:LobbyInfo,firstPerson=false):void {
    const key=[id,skin,style,lobby?.version,firstPerson].join('|')
    if(this.key===key) {this.resize();return}
    this.firstPerson=firstPerson
    this.key=key
    const seq=++this.seq
    if(this.actor) disposeCharacter(this.actor)
    this.actor=undefined
    this.carried=undefined
    this.model=undefined
    this.root.clear()
    this.root.rotation.set(0,0,0)
    cancelAnimationFrame(this.frame)
    this.frame=0
    this.draw()
    if(lobby) this.lobby=lobby
    this.canvas.dataset.ready='loading'
    this.load(id,skin,style,seq).catch(()=>{
      if(seq!==this.seq)return
      this.key=''
      this.canvas.dataset.ready='error'
      this.canvas.title='模型加载失败，请检查网络或刷新'
    })
  }
  private async load(id:string,skin:string,style:string,seq:number):Promise<void>{
    if(!this.lobby) this.lobby=await fetch(import.meta.env.BASE_URL+'api/info').then(r=>r.json() as Promise<LobbyInfo>)
    const info=this.lobby!
    const hero=info.economy.items[id]?.kind==='hero'
    await fetchArt([id,...(info.weapons.weapons[id]||hero?[]:['rifle'])])
    if(seq!==this.seq) return
    if(Object.hasOwn(info.weapons.weapons,id)||hero&&this.firstPerson){
      const safe=skin && info.economy.items[skin]?.weapon===id ? skin:''
      const model=hero?heroBlade(id):equipment(id,safe)
      this.started=performance.now()
      animateEquipment(model,0)
      const bounds=new THREE.Box3().setFromObject(model)
      if(this.firstPerson) {
        addHands(model,hero?'knife':id)
        poseWeapon(model,model)
        poseSleeves(model,model)
      }else model.position.sub(bounds.getCenter(new THREE.Vector3()))
      bounds.getSize(this.size)
      if(model.userData.orbit!==undefined) this.size.y=Math.max(this.size.y,.41)
      this.model=model
    }else{
      const assets=await (models??=loadModels().catch(e=>{models=undefined;throw e}))
      if(seq!==this.seq) return
      const x=info.economy.items[id]
      if(!x) throw new Error('无法识别的角色')
      const infected=x.kind==='zombie'
      const factory=new ModelFactory(assets,info.weapons)
      this.actor=factory.dressed({team:infected?ZOMBIE:HUMAN,hero,zc:infected?id:'',id:0,human:id,
        heroId:hero?id:'',mother:false,style,side:''},info.zombies)
      this.model=this.actor.root
      this.actor.actions.idle?.play()
      this.previewHuman=!infected
      if(this.previewHuman){
        this.carried=factory.gun(hero?'knife':'rifle','',hero?id:'')
        this.carried.rotation.set(-.23,.2,.04)
        this.root.add(this.carried)
      }
      this.model.position.y=style==='cute'?-1.02:-.96
      this.size.set(1.15,hero?2.4:style==='cute'?2.25:2.1,1.15)
    }
    this.root.add(this.model)
    this.orient()
    if(this.actor) this.pose(.2)
    this.resize()
    this.canvas.dataset.ready=id
  }
  private resize():void{
    const {clientWidth:w,clientHeight:h}=this.canvas
    if(!w || !h || !this.model) return
    this.renderer.setSize(w,h,false)
    this.camera.aspect=w/h
    this.camera.position.z=this.actor?Math.max(this.size.y*2.04,2.35/this.camera.aspect)
      :Math.max(this.size.z / this.camera.aspect, this.size.y * 1.16) * 2.4 + this.size.z * .14
    this.camera.fov=this.firstPerson?56:30
    if(this.model.userData.gold) this.frameGold(0)
    if(this.firstPerson) this.camera.position.z=0
    this.camera.updateProjectionMatrix()
    this.draw()
    if(!this.frame && (this.actor||this.model.userData.heroId||this.model.userData.fantasy||this.model.userData.orbit!==undefined)) this.frame=requestAnimationFrame(this.tick)
  }
}
