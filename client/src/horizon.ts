// 远景只在室外渲染。海浪和云层共用一张平铺噪声贴图，不需要下载天空盒。
import * as THREE from 'three'
import type { MapData } from './types'

export function addHorizon(parent: THREE.Group, env: MapData['env'], time: { value: number },
                            random: () => number, storm = false, inland = false, port = false): THREE.Texture {
  const bytes = new Uint8Array(128 * 128)
  for (let i = 0; i < bytes.length; i++) bytes[i] = random() * 256
  const noise = new THREE.DataTexture(bytes, 128, 128, THREE.RedFormat)
  noise.wrapS = noise.wrapT = THREE.RepeatWrapping
  noise.generateMipmaps = true
  noise.magFilter = THREE.LinearFilter
  noise.minFilter = THREE.LinearMipmapLinearFilter
  noise.needsUpdate = true

  const night = !!env.stars
  const [sx, , sz] = env.sun.dir
  const dir = new THREE.Vector3(sx, 0, sz).normalize()
  dir.y = night ? 0.32 : 0.185
  const defines = port ? { TIDEPORT: 1 } : {}
  const uniforms = {
    grain: { value: noise }, time, sunDir: { value: dir.normalize() },
    horizon: { value: new THREE.Color(env.sky[1]) },
    zenith: { value: new THREE.Color(env.sky[0]) },
    storm: { value: storm },
    twilight: { value: inland ? new THREE.Color(env.sky[0]).lerp(new THREE.Color(env.sky[1]),.48) : new THREE.Color(storm ? '#41718a' : night ? '#272c64' : '#d07183') },
    flare: { value: new THREE.Color(inland ? env.sun.color : storm ? '#9cc7fb' : night ? '#8bc9ff' : '#ffad45') },
    ocean: { value: new THREE.Color(night ? '#0c1f3c' : '#164460') },
  }
  const sky = new THREE.Mesh(new THREE.SphereGeometry(390, 32, 16), new THREE.ShaderMaterial({
    uniforms, defines, side: THREE.BackSide, depthWrite: false,
    vertexShader: `
      varying vec3 ray;
      void main() {
        ray = position;
        gl_Position = projectionMatrix * vec4(mat3(viewMatrix) * position, 1.0);
      }`,
    fragmentShader: `
      uniform sampler2D grain;
      uniform vec3 sunDir, horizon, zenith, twilight, flare;
      uniform bool storm;
      uniform float time;
      varying vec3 ray;
      void main() {
        vec3 d = normalize(ray);
        float y = max(0.0, d.y);
        float r = distance(d, sunDir);
        vec3 sky = mix(horizon, twilight, smoothstep(0., .29, y));
        sky = mix(sky, zenith, smoothstep(.12, .66, y));
        vec2 uv = d.xz / (y + .045) * .031;
        #ifdef TIDEPORT
          uv *= .59;
          uv += vec2(.00045,.00021)*time;
          sky = mix(vec3(.87,.67,.56), vec3(.285,.55,.86),smoothstep(.0,.33,y));
          sky = mix(sky,vec3(.026,.14,.38),smoothstep(.22,.76,y));
          vec3 moonDir=normalize(vec3(.53,.49,-.84));
          vec3 right=normalize(cross(moonDir,vec3(0.,1.,0.)));
          vec2 q=vec2(dot(d,right),dot(d,cross(right,moonDir)));
          if (dot(d,moonDir)>0.) {
            float rad=length(q);
            float edge=1.-smoothstep(.142,.145,rad);
            vec2 ring=vec2(.96*q.x-.28*q.y,.28*q.x+.96*q.y);
            float band=length(ring*vec2(1.,4.7));
            float belt=smoothstep(.17,.19,band)*(1.-smoothstep(.245,.26,band));
            float light=max(0.,dot(vec3(q,sqrt(max(0.,.144*.144-rad*rad))),vec3(-5.,4.,2.)));
            vec3 sat=mix(vec3(.135,.28,.57),vec3(.75,1.,1.),light);
            sat+=.025*sin(ring.y*146.)+.09*sin(ring.y*45.+.18);
            sky=mix(sky,sat,.81*edge);
            sky+=vec3(.65,.55,.49)*belt*(.5+.24*sin(band*340.))*(1.-edge*step(0.,ring.y));
            sky+=vec3(.13,.25,.34)*exp(-50.*abs(rad-.144));
          }
        #endif
        if (storm) uv += vec2(.002, .001) * time;
        float cloud = texture2D(grain, uv).r * .55 +
                      texture2D(grain, uv * 2.53).r * .27 +
                      texture2D(grain, uv * 5.87).r * .13 +
                      texture2D(grain, uv * 11.2).r * .05;
        float layer = smoothstep(.015, .12, y) * (1.0 - smoothstep(.27, .68, y));
        #ifdef TIDEPORT
        sky=mix(sky,mix(vec3(.97,.88,.78),vec3(.63,.59,.71),smoothstep(.54,.87,cloud)),
                smoothstep(.49,.665,cloud)*layer*.84);
        #else
        sky = mix(sky, mix(horizon, zenith, smoothstep(.55, .79, cloud)),
                  smoothstep(.46, .65, cloud) * layer * .64);
        #endif
        sky += flare * (.39 * exp(-r * 3.) + .82 * exp(-r * 14.));
        if (storm) {
          float pulse = pow(max(0., cos(time * .42)), 84.);
          sky = mix(sky, zenith * (1.2 + cloud), smoothstep(.25, .8, cloud) * smoothstep(.02, .4, y));
          sky += vec3(.18, .28, .38) * pulse * smoothstep(.12, .57, cloud) * exp(-r);
        } else {
          sky = mix(sky, vec3(1.0, .98, .84), 1.0 - smoothstep(.055, .057, r));
        }
        gl_FragColor = vec4(sky, 1.);
        #include <colorspace_fragment>
      }`,
  }))
  // 不在被建筑遮住的像素上计算天空。
  sky.renderOrder = 20
  parent.add(sky)

  if (inland) return noise

  const sea = new THREE.Mesh(new THREE.PlaneGeometry(590, 590), new THREE.ShaderMaterial({
    uniforms, defines,
    vertexShader: `
      varying vec3 world;
      void main() {
        world = (modelMatrix * vec4(position, 1.)).xyz;
        gl_Position = projectionMatrix * viewMatrix * vec4(world, 1.);
      }`,
    fragmentShader: `
      uniform sampler2D grain;
      uniform vec3 sunDir, horizon, ocean, flare;
      uniform float time;
      varying vec3 world;
      void main() {
        vec2 uv = world.xz * vec2(.008, .05);
        float a = texture2D(grain, uv + time * vec2(.002, .007)).r;
        float b = texture2D(grain, uv * 2.3 - time * vec2(.005, .008)).r;
        vec3 d = normalize(world - cameraPosition);
        float glitter = pow(max(0., dot(normalize(d.xz), normalize(sunDir.xz))), 96.);
        float fresnel = pow(max(0., 1. + d.y), 8.);
        vec3 water = mix(ocean * (.6 + a * .6 + b * .2), horizon, fresnel * .58);
        #ifdef TIDEPORT
          water=mix(vec3(.026,.19,.32),vec3(.086,.52,.61),a*.67+b*.33);
          water=mix(water,vec3(.41,.69,.8),pow(max(0.,1.+d.y),16.));
          water+=vec3(.22,.37,.43)*smoothstep(1.38,1.74,a+b);
        #endif
        water += flare * glitter * (.32 + 1.8 * smoothstep(.98, 1.37, a + b)) * fresnel;
        gl_FragColor = vec4(water, 1.);
        #include <colorspace_fragment>
      }`,
  }))
  sea.rotation.x = -Math.PI / 2
  sea.position.y = night ? -1.6 : -5
  parent.add(sea)
  return noise
}
