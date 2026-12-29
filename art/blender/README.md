# 生化围城 · Blender 4.3.2

[打开四视角对照图鉴](../../docs/turnarounds/index.html)　[游戏外观与音效](../../docs/concepts/index.html)

## 绯隼

[全身四视图](../../docs/turnarounds/falcon.png) · [Blender 渲染](../../docs/turnarounds/renders/falcon-portrait.png) · [持刀预览](../../docs/concepts/renders/model-falcon-fine.png) · [源工程](Falcon.blend) · [游戏网格](../../client/public/assets/forge/falcon.glb)

`Falcon.blend` 按原画正面和侧面的尺寸单独建模。615 个可编辑网格按面甲、胸甲、背部推进器、围巾、肩羽、手臂、手套、腰带、衣摆和腿甲等分组。工程内打包了原画。按 F12 可用预设灯光和相机渲染全身。调整姿势时选中 00 集合中的 Falcon 骨架，进入姿态模式，再用 Shift + Alt + Z 或右上角按钮打开叠加显示。

游戏 GLB 将自然站姿合并为一个绘制批次，共 47,276 个三角形。顶点颜色包含接触阴影，`_SURFACE` 保存粗糙度、金属度和发光强度，`_JOINT_ID` 保存各部件的骨骼编号。运行时由 `forge.ts` 绑定骨骼，`thirdPerson.ts` 计算肘腕位置，`grip.ts` 接入持刀手型，`heroBlades.ts` 生成专刀「赤翎」。工程中的摄影棚、微表面纹理和离线倒角仅用于 Blender 渲染。

单独重建绯隼时，从根目录运行下列命令。第一条 Blender 命令会重新生成同名工程和游戏网格，手工改模前请另存副本。去掉末尾的 `-- --portrait` 可跳过离线渲染。

```powershell
$blender = "$HOME\.codex\tools\blender-4.3.2-windows-x64\blender.exe"
& $blender -b --factory-startup --python-exit-code 1 -P tools/blender_falcon.py -- --portrait
python -X utf8 tools/measure_views.py falcon
python -X utf8 tools/audit_forge.py falcon
python -X utf8 tools/audit_falcon.py
```

## 潮汐天文港

[源工程](tideport.blend) · [游戏场景](../../client/public/assets/forge/tideport.glb) · [游戏实景](../../client/public/assets/ui/scene-tideport.webp)

地图使用米制坐标。Meridian 为主穹顶与望远镜，Orrery 为转动的星仪，Beacon 和 Array 为灯塔和射电天线，Promenade 和东、西分区包含屋顶遮阳棚、沿街建筑、隔离舱、灯具和步道。后缀为 Structure 的对象只供 Blender 内定位。对局从同一份地图数据生成碰撞结构。水面、动态投影、星球与中文指引牌由客户端绘制。

只重建这一张地图时，在项目根目录按下列顺序运行。脚本会覆盖同名导出文件，手工修改过的工程请先另存。

~~~powershell
$blender = "$HOME\.codex\tools\blender-4.3.2-windows-x64\blender.exe"
python -X utf8 tools/build_maps.py tideport --preview
& $blender -b --factory-startup --python-exit-code 1 -P tools/blender_tideport.py
python -X utf8 tools/map_cover.py tideport
~~~

## 其他工程

- Characters.blend 收录 13 个角色。Equipment.blend 收录 14 件基础装备和 3 件英雄专武。按对象名可找到同名 GLB。打开工程后用 Home 查看全场，选中对象按小键盘句点聚焦，切换到材质预览查看打包的原画贴图。
- 八个以地图 ID 命名的工程各含 Structure 结构层、Detail 建筑细节、Light 发光饰物和 Inlay 纹饰。结构层按地图数据生成，游戏从 shared/maps 读入可碰撞结构，GLB 只包含装饰层。单独编辑装饰不会改变路线和碰撞。
- 原画放在 docs/turnarounds。角色用同名图，常规装备采用带 -v2 后缀的定稿。角色和装备从两幅正交轮廓计算体积，在 Blender 中生成曲面、平滑、减面，再用三个视角分区投射纹理。第四视角用于目视校对。地图按参考图的配色、地标和共享关卡坐标制作。
- 这些工程是静态网格。封锁街区、零号终站、孢子冷却塔和雪岭索道使用共享关卡坐标与客户端程序化装饰，没有单独的地图 Blender 工程。旧英雄专武留作美术存档。对局中每位英雄自动装备独立建模的专属刀。可爱外观和精致外观共用网格，骨骼、动作、28 款装备涂装、环绕龙和技能特效在客户端组合。七个可玩人类和英雄的头脸在导出后重建，原工程不变。衣摆、发际线及领口的部分斜视贴图接缝仍需人工精修。四视角图供对照，未评定综合相似度。

## 重建流程

下列命令从项目根目录运行，会覆盖同名工程、导出文件和预览，手工改模请先另存副本。使用本机 Blender 4.3.2，Python 环境需要 numpy、scipy、opencv-python，渲染检查还需 Playwright、Chrome 和 client 下已安装的依赖。

```powershell
$blender = "$HOME\.codex\tools\blender-4.3.2-windows-x64\blender.exe"
python -X utf8 tools/measure_views.py
& $blender -b --factory-startup --python-exit-code 1 -P tools/blender_forge.py -- Characters guardian dash overdrive swat scout rescue research ripper hunter butcher shade hook brute
python -X utf8 tools/rebuild_faces.py
& $blender -b --factory-startup --python-exit-code 1 -P tools/blender_forge.py -- Equipment yanlong tianlong rifle smg shotgun pistol knife heavy auto mg pulse dmr sniper carbine sunshield glaive orb
& $blender -b --factory-startup --python-exit-code 1 -P tools/blender_realms.py
& $blender -b --factory-startup --python-exit-code 1 -P tools/blender_layout.py
python -X utf8 tools/audit_forge.py
python -X utf8 tools/audit_worlds.py
npm.cmd --prefix client run build
```

重建头脸需要 `measure_views.py` 生成的测量数据和七个角色的 GLB。重建脚本会更新 `client/public/assets/forge` 中这七个文件，可以使用 `--out` 指定其他输出目录预览。

重新导出单个角色时，选中该对象，将其位置重置到原点，仅导出所选对象为 GLB，保持原对象名和纹理。地图如需改动碰撞区域，先修改地图生成脚本并执行 `python -X utf8 tools/build_maps.py`，再重建 Blender 场景。
