import * as T from 'three'
import { finishes } from './paint'

// 纹样用枪身局部坐标投影，随武器运动。三个通道分别存镶边、暗刻和发光细线，
// 共用一张带 mipmap 的遮罩，远处不需要逐像素计算图案。
const trim='#f00', ink='#0f0', light='#00f'
const patterns=new Map<string,T.CanvasTexture>()
// 相同的线稿只在 GPU 上保留一份，配色和比例由每款涂装单独传入。
const shared:Record<string,string>={
  leilong:'pulse_2',leilong_1:'yanlong_1',leilong_2:'sniper_2',
  chilong:'yanlong_1',chilong_1:'shotgun_2',chilong_2:'carbine_1',
  longya:'tianlong',longya_1:'yanlong_1',longya_2:'shotgun_2',
  mg_1:'shotgun_1',heavy_2:'shotgun_2',dmr_1:'sniper_1',tianlong_2:'sniper_2',
  carbine_2:'mg_2',yanlong_2:'carbine_1',pistol_2:'pulse_1',heavy_1:'pistol_1',
  auto_2:'auto_1',tianlong_1:'tianlong',
}
function pattern(key:string){
  const cached=patterns.get(key)
  if(cached)return cached
  const tile=document.createElement('canvas')
  tile.width=512
  tile.height=256
  const g=tile.getContext('2d')!
  g.scale(2,2)
  g.fillStyle='black'
  g.fillRect(0,0,256,128)
  g.lineJoin='round'
  g.lineCap='round'
  function path(color:string,d:string,width=0){
    const p=new Path2D(d)
    if(width){g.strokeStyle=color;g.lineWidth=width;g.stroke(p)}
    else{g.fillStyle=color;g.fill(p)}
  }
  function circle(color:string,x:number,y:number,r:number,w=0){
    g.beginPath()
    g.arc(x,y,r,0,2*Math.PI)
    if(w){g.strokeStyle=color;g.lineWidth=w;g.stroke()}
    else{g.fillStyle=color;g.fill()}
  }
  function repeat(dx:number,dy:number,draw:(row:number)=>void,stagger=false){
    for(let j=-1;j<=128/dy;j++)for(let i=-1;i<=256/dx;i++){
      g.save()
      g.translate(dx*i+(stagger&&j%2?dx/2:0),dy*j)
      draw(j)
      g.restore()
    }
  }
  switch(key){
    case 'rifle_1':
      repeat(256,64,()=>{
        path(trim,'M0 42L52 9L111 33L172 25L212 47L256 42V62L198 62L142 44L74 57L45 40L0 62Z')
        path(ink,'M0 34L50 2L120 29L172 19L218 40L256 34',3)
        path(light,'M43 19L82 36L112 37',2)
      },true)
      break
    case 'rifle_2':
      repeat(128,64,()=>{
        path(trim,'M0 11H37L56 30H128M0 30H23L47 54H87L105 36H128',6)
        path(light,'M0 11H37L56 30H128M0 30H23L47 54H87L105 36H128',1.6)
        for(const x of [70,84]){circle(ink,x,12,6);circle(light,x,12,3)}
      },true)
      break
    case 'smg_1':
      repeat(128,64,()=>{
        path(trim,'M0 44Q32 20 64 44T128 44',9)
        for(const [x,y,r] of [[17,14,10],[41,19,4],[78,19,14],[109,56,5]]){
          circle(ink,x,y,r,2)
          circle(light,x-3,y-2,r*.32)
        }
      },true)
      break
    case 'smg_2':
      repeat(128,64,()=>{
        const beat='M0 34H26L40 19L52 52L68 6L80 43L92 34H128'
        path(trim,beat,9);path(light,beat,2)
      },true)
      break
    case 'shotgun_1':
      repeat(64,64,()=>{
        path(ink,'M-8 56L19 8H43L16 56Z')
        path(trim,'M22 56L49 8H59L32 56Z')
        path(light,'M0 2H64',2)
      })
      break
    case 'shotgun_2':
      repeat(128,128,()=>{
        const crack='M0 46L36 29L62 44L53 62L98 85L128 46M36 29L27 0M98 85L82 112L27 128'
        path(ink,crack,13);path(trim,crack,7);path(light,crack,2)
        path(trim,'M68 42L105 65L118 38L93 48Z')
      })
      break
    case 'sniper_1':
      repeat(64,64,()=>{
        path(trim,'M7 63L24 38H14L26 23H20L32 3L45 23H38L51 38H42L60 63Z')
        path(ink,'M32 13V64M32 40L19 51M32 27L41 34',2)
      },true)
      break
    case 'sniper_2':
      repeat(256,128,()=>{
        path(trim,'M0 77L40 42L91 62L110 28L158 91L225 45L256 77',2)
        for(const [x,y] of [[40,42],[91,62],[110,28],[158,91],[225,45]]){
          circle(trim,x,y,8,1.5)
          circle(light,x,y,3.8)
        }
        for(let i=0;i<60;i++)circle(i%3?light:trim,(i*47)%253+2,(i*i*31+i*13)%124+2,1+i%4*.27)
        path(light,'M86 81L89 98L102 101L89 104L86 120L83 104L70 101L83 98Z')
      })
      break
    case 'mg_2':
      repeat(128,64,()=>{
        path(trim,'M0 8L35 32L0 56H32L67 32L32 8ZM75 8H128V17H87Z')
        path(light,'M51 8L86 32L51 56M102 32H119',3)
      },true)
      break
    case 'carbine_1':
      repeat(128,64,()=>{
        path(trim,'M3 55Q28 -4 122 11Q94 58 3 55')
        path(ink,'M3 55Q57 19 106 16M52 33L54 18M76 26L89 35',2)
        path(light,'M9 51Q61 42 106 21',2.5)
      },true)
      break
    case 'pulse_1':
      repeat(128,128,()=>{
        for(const r of [14,30,47])circle(trim,64,64,r,3)
        path(light,'M64 64L110 26M0 64H34M94 64H128',3)
        circle(light,64,64,6)
      },true)
      break
    case 'pulse_2':
      repeat(128,64,()=>{
        path(trim,'M0 37L63 6L54 27L128 37L39 58L52 38Z')
        path(light,'M0 37L65 19L52 38L128 37',3)
      },true)
      break
    case 'dmr_2':
      for(let i=0;i<6;i++)path(i===3?light:trim,`M0 ${30+i*13}q64 -50 128 0t128 0`,i===3?3:7)
      break
    case 'pistol_1':
      repeat(128,64,()=>{
        path(trim,'M0 9H128M0 49H128',3)
        for(let i=0;i<8;i++)path(i%4?trim:light,`M${i*16+3} 11v${i%4?13:28}`,i%4?2:4)
      })
      break
    case 'auto_1':
      repeat(64,32,()=>{
        path(trim,'M-20 0L-10 -16H10L20 0L10 16H-10ZM20 0H44',3)
        circle(light,0,0,5)
      },true)
      break
    case 'yanlong_1':
      repeat(64,32,()=>{
        path(trim,'M0 0Q32 49 64 0',5)
        path(light,'M11 2Q32 30 53 2',1.7)
      },true)
      break
    case 'tianlong':
      repeat(256,64,()=>{
        path(trim,'M0 45H44C5 14 74 1 70 30C89 -13 154 15 123 41C99 59 83 28 109 27M135 45H256',4)
        path(light,'M21 54H171Q191 54 204 36T240 29M62 37H86',2)
      },true)
      break
  }
  const texture=new T.CanvasTexture(tile)
  texture.wrapS=texture.wrapT=T.RepeatWrapping
  texture.anisotropy=4
  patterns.set(key,texture)
  return texture
}

export function bindLivery(shader:T.WebGLProgramParametersWithUniforms,key:string){
  const [base,trim,glow]=finishes[key]
  const size=/^(pistol|heavy|auto|chilong|longya)(_|$)/.test(key)?.105:.19
  shader.uniforms.enamel={value:[base,trim,glow].map(c=>new T.Color(c))}
  shader.uniforms.etching={value:pattern(shared[key]??key)}
  shader.uniforms.tileWidth={value:size}
  shader.vertexShader='varying vec2 vEtch; uniform float tileWidth;\n'+shader.vertexShader
    .replace('#include <begin_vertex>',`#include <begin_vertex>
      vEtch=vec2(-position.z+.31*position.x,2.*(position.y+.27*abs(position.x)))/tileWidth;`)
  shader.fragmentShader=`
    varying vec2 vEtch;
    uniform sampler2D etching;
    uniform vec3 enamel[3];
    vec3 inlay(vec3 surface,vec3 line,float strength){
      vec3 mask=texture2D(etching,vEtch).rgb*strength;
      vec3 colour=mix(surface,line,mask.r*.87);
      return colour*(1.-mask.g*.76)+enamel[2]*mask.b*.85;
    }
  `+shader.fragmentShader
}
