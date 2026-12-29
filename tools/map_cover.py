"""从本地 Three.js 实景导出地图封面，无需启动游戏服务。"""
from __future__ import annotations

import base64
import functools
import json
import pathlib
import subprocess
import threading
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "client" / "public"
ENTRY = """
import * as THREE from 'three'
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'
import { World } from './src/world'
import { Assets } from './src/assets'

import { fetchArt } from './src/forge'

window.renderCover = async ([data, eye, look]) => {
  await fetchArt([data.id])
  const renderer = new THREE.WebGLRenderer({antialias: true, preserveDrawingBuffer: true})
  renderer.setSize(1280,720)
  renderer.shadowMap.enabled = !!data.env.shadows
  renderer.shadowMap.type = THREE.PCFShadowMap
  renderer.toneMapping = THREE.ACESFilmicToneMapping
  const scene = new THREE.Scene()
  if (data.id === 'tideport') {
    const probe = new THREE.PMREMGenerator(renderer)
    scene.environment = probe.fromScene(new RoomEnvironment(), .04).texture
    scene.environmentIntensity = data.env.envIntensity
    probe.dispose()
  }
  const assets = new Assets()
  await assets.load(data.mats,4,()=>{})
  const world = new World(data,assets,scene,renderer)
  const camera = new THREE.PerspectiveCamera(data.id === 'tideport' ? 58 : 75,16/9,.03,450)
  camera.position.set(...eye)
  camera.lookAt(...look)
  world.update(2.1)
  renderer.render(scene,camera)
  const image = renderer.domElement.toDataURL('image/webp',.96)
  world.dispose(scene)
  renderer.dispose()
  return image
}
"""

BUNDLE = """
const fs = require('fs')
require('esbuild').build({
  stdin: {contents:fs.readFileSync(0,'utf8'),resolveDir:process.cwd(),loader:'ts'},
  bundle:true,format:'iife',write:false
}).then(r=>process.stdout.write(r.outputFiles[0].text))
"""


class StaticHandler(SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):
        if args and str(args[1]) == "404":
            print(fmt % args)


def main():
    compiled = subprocess.run(
        ["node", "-e", BUNDLE], input=ENTRY.encode(), stdout=subprocess.PIPE,
        check=True, cwd=ROOT / "client", timeout=20,
    ).stdout.decode()
    cameras = {
        'greenhouse': ([.1, 3.2, 17.34], [0, 4.15, 0]),
        'tideport': ([-9.4, 12, 44.6], [-3.2, 12.5, 0]),
        'bastion': ([-23.6, 5.45, 4.3], [-11, 3.04, 7.1]),
        'cordon': ([8.7, 5.2, 10.2], [-1, 2.8, -.8]),
        'terminus': ([-2.5, 5.75, 21.7], [0, 3.8, 0]),
        'silo': ([10.9, 9.5, 15.9], [0, 5.35, 0]),
        'alpine': ([9.2, 6.75, 14.1], [0, 4.1, -.25]),
    }
    keys = sys.argv[1:] or ['greenhouse']
    with ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(StaticHandler, directory=PUBLIC)) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", args=["--enable-unsafe-swiftshader"])
            page = browser.new_page()
            page.on("console", lambda msg: print(msg.text) if msg.type == "error" else None)
            page.route('**/favicon.ico', lambda route: route.fulfill(status=204))
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            page.add_script_tag(content=compiled)
            for key in keys:
                eye, look = cameras[key]
                data = json.loads((ROOT / f"shared/maps/{key}.json").read_text(encoding="utf-8"))
                image = page.evaluate("args=>window.renderCover(args)", [data, eye, look])
                name = 'greenhouse' if key == 'greenhouse' else 'scene-' + key
                path = PUBLIC / f"assets/ui/{name}.webp"
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(base64.b64decode(image.split(",")[1]))
                print(path, flush=True)
            browser.close()
        server.shutdown()
if __name__ == "__main__":
    main()

