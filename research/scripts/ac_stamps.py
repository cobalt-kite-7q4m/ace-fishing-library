# -*- coding: utf-8 -*-
"""从 APK 图集里切出游戏内的「印章」贴图。

图集贴图来自 build/apk_analysis/textures/（APK 里 Assets/Sprite Atlases/*.png）。
每张精灵在图集里的位置写在 AtlasDataStorage 的 m_uv（归一化，左下原点）。
命名对照：
  popup2_landing_stamp_boss       → 钓到 Boss
  popup2_landing_stamp_hidden     → 隐藏鱼
  popup2_landing_stamp_Wild3      → 野生鱼
  popup2_landing_stamp_worldboss  → 鱼神 / 世界 Boss
  ...
"""
import UnityPy, os, json, io
from PIL import Image

BD = r"D:\GameRip\acefishing\src\phone\patch_asset_2021357_1\patch_asset_2021357_1"
ATLAS_DIR = r"D:\GameRip\acefishing\build\apk_analysis\textures"
OUT = r"C:\Users\LOCAL_USER\Desktop\ai大学习\blender一号基地！\_game_assets\stamps"

# 图集贴图文件（APK 提取时带序号和 guid 后缀）
ATLAS_FILES = {
    "InGameLang01Material": os.path.join(ATLAS_DIR, "003_InGameLang01Material_022db725.png"),
    "InGameMaterial2": os.path.join(ATLAS_DIR, "178_InGameMaterial2_b21e4244.png"),
    "InGameMaterial": os.path.join(ATLAS_DIR, "161_InGameMaterial_a16d82cd.png"),
}

WANT = [
    "popup2_landing_stamp_boss", "popup2_landing_stamp_hidden",
    "popup2_landing_stamp_Wild3", "popup2_landing_stamp_worldboss",
    "popup2_landing_stamp_specialfish", "popup2_landing_stamp_bigfish",
    "popup2_landing_stamp_secret", "popup2_landing_stamp_newfish",
    "popup2_landing_stamp_newrecord", "popup2_landing_stamp_clear",
    "popup2_landing_stamp_worldFish_cn", "popup2_stamp_complete",
    "popup2_base_stamp_complete", "popup2_boss", "popup2_icon_boss",
]


def load_storage():
    env = UnityPy.load(os.path.join(BD, "AtlasDataStorage.unity3d"))
    for o in env.objects:
        if o.type.name != "TextAsset":
            continue
        d = o.read().m_Script
        if isinstance(d, bytes):
            d = d.decode("utf-8", "replace")
        if len(d) > 1000:
            return json.loads(d)


def main():
    os.makedirs(OUT, exist_ok=True)
    J = load_storage()
    made = []
    for a in J["m_lstAtlasData"]:
        mat = a["m_MaterialName"]
        if mat not in ATLAS_FILES:
            continue
        src = ATLAS_FILES[mat]
        if not os.path.exists(src):
            print("  缺图集", mat, src); continue
        im = Image.open(src).convert("RGBA")
        W, H = im.size
        for t in a["m_lstTexData"]:
            nm = t["m_imgName"]
            if nm not in WANT:
                continue
            u = t["m_uv"]
            left = round(u["x"] * W)
            right = round((u["x"] + u["width"]) * W)
            top = round((1 - (u["y"] + u["height"])) * H)
            bot = round((1 - u["y"]) * H)
            box = im.crop((left, top, right, bot))
            fn = os.path.join(OUT, nm + ".png")
            box.save(fn)
            made.append((nm, mat, box.size, fn))
    # 顺带把整张图集留一份，方便人工找别的
    for mat, src in ATLAS_FILES.items():
        if os.path.exists(src):
            import shutil
            shutil.copy(src, os.path.join(OUT, "_atlas_" + mat + ".png"))
    print("切出 %d 张" % len(made))
    for nm, mat, sz, fn in made:
        print("  %-34s %-22s %s" % (nm, mat, sz))
    # 联系表
    if made:
        pad, cols = 10, 5
        cw = max(s[2][0] for s in made) + pad
        ch = max(s[2][1] for s in made) + pad + 16
        rows = (len(made) + cols - 1) // cols
        sheet = Image.new("RGBA", (cols * cw, rows * ch), (24, 28, 34, 255))
        for i, (nm, mat, sz, fn) in enumerate(made):
            r, c = divmod(i, cols)
            sheet.alpha_composite(Image.open(fn), (c * cw + pad // 2, r * ch + 18))
        sp = os.path.join(OUT, "_sheet.png")
        sheet.save(sp)
        print("联系表", sp, sheet.size)


main()
