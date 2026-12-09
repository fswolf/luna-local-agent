"""Swap the pictures of human.vrm's own (default, "white") underwear set: the
bra's and the panties' base and shade textures, which share one image each.
Everything else in the file is copied byte for byte.

    python3 portrait/source/fixes/swap_default_set.py bra.png panties.png [in.vrm] [out.vrm]
"""
import json, os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
bra_png, pan_png = sys.argv[1], sys.argv[2]
SRC = sys.argv[3] if len(sys.argv) > 3 else os.path.join(HERE, "..", "..", "models", "luna", "human.vrm")
OUT = sys.argv[4] if len(sys.argv) > 4 else SRC

f = open(SRC, "rb").read()
L = struct.unpack("<I", f[12:16])[0]; j = json.loads(f[20:20 + L])
BL = struct.unpack("<I", f[20 + L:24 + L])[0]; B = f[28 + L:28 + L + BL]


def image_of(material_name):
    m = [m for m in j["materials"] if m["name"] == material_name][0]
    base = m["pbrMetallicRoughness"]["baseColorTexture"]["index"]
    shade = m["extensions"]["VRMC_materials_mtoon"]["shadeMultiplyTexture"]["index"]
    assert base == shade, "base and shade use different textures"
    img = j["textures"][base]["source"]
    users = [i for i, t in enumerate(j["textures"]) if t["source"] == img]
    assert users == [base], f"image {img} is used by other textures too: {users}"
    return img


new = {}
for mat, png in (("N00_090_00_Underwear_Bra_CLOTH", bra_png), ("N00_090_00_Underwear_Panties_CLOTH", pan_png)):
    data = open(png, "rb").read()
    assert data.startswith(b"\x89PNG\r\n\x1a\n"), f"{png} isn't a PNG"
    img = image_of(mat)
    j["images"][img]["name"] = os.path.basename(png)
    j["images"][img]["mimeType"] = "image/png"
    new[j["images"][img]["bufferView"]] = data

views = j["bufferViews"]
out = bytearray()
for vi in sorted(range(len(views)), key=lambda i: views[i].get("byteOffset", 0)):
    v = views[vi]
    while len(out) % 4:
        out += b"\0"
    data = new.get(vi, B[v.get("byteOffset", 0):v.get("byteOffset", 0) + v["byteLength"]])
    v["byteOffset"] = len(out); v["byteLength"] = len(data); out += data
while len(out) % 4:
    out += b"\0"
j["buffers"][0]["byteLength"] = len(out)
js = json.dumps(j, separators=(",", ":")).encode()
while len(js) % 4:
    js += b" "
glb = (struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(out)) + struct.pack("<II", len(js), 0x4E4F534A)
       + js + struct.pack("<II", len(out), 0x004E4942) + bytes(out))
open(OUT, "wb").write(glb)
print(f"wrote {OUT}: {len(glb)} bytes (was {len(f)})")
