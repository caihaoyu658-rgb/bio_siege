"""下载游戏用到的开源素材（模型和贴图）。

素材本身不大，但都来自外网，所以单独写成脚本：换电脑或者素材丢了，重新跑一遍就行。
    python tools/fetch_assets.py            只下载缺的
    python tools/fetch_assets.py --force    全部重新下载

来源和协议见 client/public/assets/CREDITS.md。

用 curl 而不是 urllib 下载：这台机器要走系统代理，curl 会自动读 HTTPS_PROXY，最省事。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "client" / "public" / "assets"

# 模型：poly.pizza 上的 glb，文件名就是模型的 UUID
MODELS = {
    # 人物（都带骨骼动画）
    "human_swat":   "713f6535-f4f3-4367-a4c6-ced126ae0936",  # SWAT, Quaternius, CC0
    "zombie_base":  "972d277d-6fc4-46c7-85d1-e4d68cf46548",  # Animated Zombie, Quaternius, CC-BY 3.0
    "civ_man":      "3746be88-6799-4817-929b-6bc067c47caa",  # Man, Quaternius, CC0
    "civ_woman":    "906a0cbe-b0a4-4312-b898-0f974b6f6771",  # Woman, Quaternius, CC0
    "civ_adventurer": "bbe369ee-a686-42c7-adad-14356f5f2f15",  # Adventurer, Quaternius, CC0
    # 枪
    "gun_rifle":    "9a0e478c-de82-4773-9b70-a0219bb0057c",  # Assault Rifle, Quaternius, CC0
    "gun_mg":       "db2d564c-63b2-4316-a89e-0f7d7a2416c9",  # Assault Rifle (长枪管，当机枪用), Quaternius, CC0
    "gun_smg":      "fb8ae707-d5b9-4eb8-ab8c-1c78d3c1f710",  # Submachine Gun, Quaternius, CC0
    "gun_shotgun":  "f71d6771-f512-4374-bd23-ba00b564db68",  # Shotgun, Quaternius, CC0
    "gun_sniper":   "d9962f20-fdce-42a5-81c8-2847a4487447",  # Sniper Rifle, Quaternius, CC0
}

# 贴图：Poly Haven（全部 CC0）。键是游戏里的材质名，值是 Poly Haven 的素材 id
TEXTURES = {
    "concrete":   "concrete_wall_006",
    "floor":      "concrete_floor_worn_001",
    "brick":      "factory_brick",
    "corrugated": "corrugated_iron_02",
    "container":  "container_side",
    "metal":      "metal_plate",
    "rust":       "rusty_metal_02",
    "grate":      "metal_grate_rusty",
    "wood":       "wood_planks",
    "tiles":      "floor_tiles_06",
    "panel":      "concrete_panels",
    "asphalt":    "asphalt_02",
    "shutter":    "painted_metal_shutter",
}
# 每种材质下载三张：颜色、法线、arm（一张图的三个通道分别是 环境光遮蔽 / 粗糙度 / 金属度）
TEXTURE_MAPS = {"diff": "Diffuse", "nor": "nor_gl", "arm": "arm"}


def curl(url: str, dest: Path | None = None) -> bytes:
    cmd = ["curl", "-sS", "-L", "--fail", "-m", "180", "--retry", "2", url]
    if dest is not None:
        cmd += ["-o", str(dest)]
    result = subprocess.run(cmd, capture_output=True)
    if result.returncode != 0:
        raise RuntimeError(f"下载失败 {url}: {result.stderr.decode('utf-8', 'replace').strip()}")
    return result.stdout


def fetch(url: str, dest: Path, force: bool) -> bool:
    if dest.exists() and dest.stat().st_size > 0 and not force:
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    curl(url, tmp)
    tmp.replace(dest)
    print(f"  已下载 {dest.relative_to(ROOT)}  ({dest.stat().st_size // 1024} KB)")
    return True


def main() -> None:
    force = "--force" in sys.argv
    print("模型：")
    for name, uuid in MODELS.items():
        fetch(f"https://static.poly.pizza/{uuid}.glb", ASSETS / "models" / f"{name}.glb", force)

    print("贴图：")
    for mat, asset_id in TEXTURES.items():
        folder = ASSETS / "textures" / mat
        if not force and all((folder / f"{k}.jpg").exists() for k in TEXTURE_MAPS):
            continue
        files = json.loads(curl(f"https://api.polyhaven.com/files/{asset_id}"))
        for short, key in TEXTURE_MAPS.items():
            url = files[key]["1k"]["jpg"]["url"]
            fetch(url, folder / f"{short}.jpg", force)
    print("完成。")


if __name__ == "__main__":
    main()
