// 只有安装光学瞄具的枪才进镜。武器配置中的 scope 另管狙击枪腰射散布和开火退镜。
const optics: Record<string, [string,string]> = {
  carbine: ['反射镜','#80ffc7'], dmr: ['测距镜','#b6faff'], sniper: ['密位镜','#fbf1d9'],
  yanlong: ['赤焰镜','#ffb346'], tianlong: ['星轨镜','#91e8ff'], leilong: ['雷霆镜','#b4acff'],
}
export const opticName = (id:string) => optics[id]?.[0]

/** 镜框仅在外围着色。刻线留空中心，准点采用深色描边以适应天空和暗处。 */
export function sight(id:string, zoom:number): string {
  if (!optics[id]) return ''
  const color = optics[id][1]
  const precision = id==='sniper' || id==='tianlong' || id==='dmr'
  const four = (path:string) => [0,90,180,270].map(a=>`<g transform="rotate(${a})">${path}</g>`).join('')
  const mirror = (path:string) => path + `<g transform="scale(-1 1)">${path}</g>`
  let frame = '', reticle = ''
  if (precision) {
    frame = four('<path d="M277 -180A330 330 0 0 1 277 180" stroke-width="3"/><path d="M296 -132A324 324 0 0 1 296 132" stroke-dasharray="1 9" stroke-width="6"/>')
    reticle = four('<path d="M12 0H217 M195 -2H264V2H195Z" fill="currentColor"/>' +
      Array.from({length:9},(_,i)=>`<path d="M${(i+1)*19} -${i%2?5:3}v${i%2?10:6}"/>`).join(''))
    if (id==='dmr') reticle = mirror('<path d="M14 0H137m19 0h66 M8 40H16 M9 80H24 M9 120H32 M9 160H40 M5 9L15 19"/>')
    if (id==='tianlong') frame += four(`<path d="M198 -238Q257 -248 294 -182L260 -202L268 -175L222 -231Z" fill="currentColor" fill-opacity=".32"/>
      <path d="M233 -253L238 -241L251 -236L238 -231L233 -217L228 -231L215 -236L228 -241Z" fill="currentColor"/>
      <path d="M282 -108Q315 0 282 108 M286 -20L292 -6L298 0L292 6L286 20" />`)
  } else if (id==='yanlong') {
    frame = mirror(`<path d="M183 -259C277 -213 310 -129 315 -64 M315 64Q306 206 162 270" stroke-width="2.5"/>
      <path d="M180 -268 Q253 -245 267 -209 L270 -236 Q344 -169 337 -83 Q332 -144 303 -151 Q325 -112 313 -46 Q299 -170 218 -218 L251 -210 Q227 -247 180 -268Z" fill="url(#embers)"/>
      <path d="M329 57Q336 155 267 197L290 185Q251 255 149 284Q203 250 217 222L218 238Q293 190 293 126L296 153Q322 108 329 57Z" fill="url(#embers)"/>
      <path d="M309 -16L292 0L309 16 M285 -18L268 0L285 18 M289 39Q286 128 220 190" stroke-width="3"/>
      <path d="M340 -187l-8 -22 -2 13 10 9 M266 245l13 -25 1 13 -14 12 M202 -266l-36 -30 14 22Z" fill="currentColor"/>`)
    reticle = mirror('<path d="M16 -17A23 23 0 0 1 16 17 M36 0h22 M20 36L4 20" stroke-width="2"/>')
  } else if (id==='leilong') {
    frame = four('<path d="M268 -165L308 -96V96L268 165 M297 -66V-26L284 -13H313L295 9V66" stroke-width="3"/>')
    reticle = four('<path d="M12 -8L20 0L12 8 M26 0H49" stroke-width="2"/>')
  } else {
    frame = mirror('<path d="M211 -212H252Q298 -212 298 -166V166Q298 212 252 212H211 M285 -56V56" stroke-width="3"/>')
    reticle = '<circle r="24" stroke-dasharray="30 7.7" stroke-width="2" transform="rotate(9)"/>'
  }
  return `<svg viewBox="-360 -360 720 720" fill="none" stroke="currentColor" color="${color}" aria-hidden="true">
    <defs><linearGradient id="embers" x2="0" y2="1"><stop stop-color="#ffef9e"/><stop offset=".48" stop-color="#ff7724"/><stop offset="1" stop-color="#e53419"/></linearGradient></defs>
    <g opacity=".72" stroke-width="1.5">${frame}</g>
    <g stroke-width="1.2" stroke-linecap="round" ${precision?'color="#eefaff" opacity=".86"':''}>${reticle}</g>
    <circle r="${precision?2.25:3.2}" stroke="#200e08" stroke-width="1" fill="${precision?'#ff4834':color}"/>
    <text y="${precision?300:240}" fill="currentColor" stroke="none" font-family="monospace" font-weight="bold" font-size="15" text-anchor="middle">—  ${Number(zoom)}×  —</text>
  </svg>`
}
