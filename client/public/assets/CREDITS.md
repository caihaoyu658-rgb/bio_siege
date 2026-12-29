# 素材来源

角色基础模型和场景贴图来自开源素材站，用 `tools/fetch_assets.py` 下载。新版装备由 Three.js 生成，下面列出的旧版枪械 GLB 保留在资源包中。大厅原画 `siege.png`、地图图集 `sectors.png`、感染体图集 `infected.png` 和击杀徽章 `ui/medals.webp` 由内置 image_gen 生成。

## 战斗音效

游戏的 `combat.mp3` 与离线图鉴中的音效使用以下录音。项目对原始片段进行了截取、变速、均衡、混响、动态处理和重新混音，加入合成冲击声、低频与徽章和声。菜单和技能等音效另使用 Web Audio 合成。

| 来源 | 作者 | 用途 | 许可 |
|---|---|---|---|
| [Gunshot Sounds](https://opengameart.org/content/gunshot-sounds) | © 2009 Vincent Sevedge（Tabasco） | 开火录音 | 按原包 `sounds/creativecommons.txt` 署名，[CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) |
| [Gun reload sounds](https://opengameart.org/content/gun-reload-sounds) | SpringySpringo | 换弹、切换装备和机械声 | [CC0](https://creativecommons.org/publicdomain/zero/1.0/) |
| [Footsteps](https://opengameart.org/content/footsteps-0) | GboxMikeFozzy | 脚步、落地 | [CC0](https://creativecommons.org/publicdomain/zero/1.0/) |
| [16 Monster Growls](https://opengameart.org/content/16-monster-growls) | [StarNinjas](https://opengameart.org/users/starninjas) | 感染体、飞龙 | [CC0](https://creativecommons.org/publicdomain/zero/1.0/) |
| [100 CC0 SFX #2](https://opengameart.org/content/100-cc0-sfx-2) | rubberduck | 金属、玻璃、碎石、湿脚步、撞击和开关声 | [CC0](https://creativecommons.org/publicdomain/zero/1.0/) |

## 模型（[Poly Pizza](https://poly.pizza)）

| 文件 | 原名 | 作者 | 协议 |
|---|---|---|---|
| `models/human_swat.glb` | SWAT | Quaternius | CC0 1.0 |
| `models/civ_man.glb` | Man | Quaternius | CC0 1.0 |
| `models/civ_woman.glb` | Woman | Quaternius | CC0 1.0 |
| `models/civ_adventurer.glb` | Adventurer | Quaternius | CC0 1.0 |
| `models/zombie_base.glb` | Animated Zombie | Quaternius | **CC-BY 3.0**（需要署名） |
| `models/gun_rifle.glb` | Assault Rifle | Quaternius | CC0 1.0 |
| `models/gun_mg.glb` | Assault Rifle | Quaternius | CC0 1.0 |
| `models/gun_smg.glb` | Submachine Gun | Quaternius | CC0 1.0 |
| `models/gun_shotgun.glb` | Shotgun | Quaternius | CC0 1.0 |
| `models/gun_sniper.glb` | Sniper Rifle | Quaternius | CC0 1.0 |

署名：**"Animated Zombie" by Quaternius**（<https://poly.pizza/m/jkrEvQZb8J>），
以 [CC-BY 3.0](https://creativecommons.org/licenses/by/3.0/) 协议授权。游戏里把它染了色、缩放过。
如果要把这个游戏公开发布，记得保留这段署名。

## 贴图（[Poly Haven](https://polyhaven.com)，全部 CC0 1.0）

每种材质三张 1K 的图：`diff`（颜色）、`nor`（法线）、`arm`（环境光遮蔽 / 粗糙度 / 金属度）。

| 游戏里的材质 | Poly Haven 上的名字 |
|---|---|
| `concrete` | concrete_wall_006 |
| `floor` | concrete_floor_worn_001 |
| `brick` | factory_brick |
| `corrugated` | corrugated_iron_02 |
| `container` | container_side |
| `metal` | metal_plate |
| `rust` | rusty_metal_02 |
| `grate` | metal_grate_rusty |
| `wood` | wood_planks |
| `tiles` | floor_tiles_06 |
| `panel` | concrete_panels |
| `asphalt` | asphalt_02 |
| `shutter` | painted_metal_shutter |

## 自定义涂装

`textures/yanlong-gold.png` 是项目用户提供的炎龙白底参考图，作为黑曜金鳞模型的 UV 贴图使用，不属于下列开源素材授权。

## 幻想主题

- `textures/celestials.png`、`textures/fantasy-gear.png`、`ui/realms.png` 使用本项目内置 imagegen 生成的概念图。原图及完整提示词见仓库 `docs/concepts/`。
- 英雄专武、配饰、地图装饰和飞龙动画由项目代码生成。黑曜金鳞沿用用户提供的炎龙参考图和已有模型。

## 协议说明

- **CC0**：作者放弃了全部权利，可以随便用、随便改、可以商用，不需要署名。
- **CC-BY**：可以随便用、改、商用，但必须注明原作者。
