"""Optimiza el peso de archivos GLB 2.0 comprimiendo exclusivamente las texturas
albedo (baseColorTexture) a WebP (EXT_texture_webp) o JPEG (glTF 2.0 estandar),
dejando intactos geometria, UVs, rig, animaciones y mapas lineales (metallicRoughness).

Uso:
    python scripts/optimize_glb_textures.py assets/characters/naluffy/naluffy-animated.glb --formats webp jpeg
    python scripts/optimize_glb_textures.py --all-characters
"""

from __future__ import annotations

import argparse
import io
import json
import struct
from pathlib import Path

from PIL import Image


def load_glb(path: Path) -> tuple[dict, bytes]:
    data = path.read_bytes()
    magic, version, _ = struct.unpack("<III", data[:12])
    if magic != 0x46546C67 or version != 2:
        raise ValueError(f"No es un archivo GLB 2.0 valido: {path}")
    off = 12
    gltf = None
    bin_chunk = b""
    while off < len(data):
        clen, ctype = struct.unpack("<II", data[off : off + 8])
        payload = data[off + 8 : off + 8 + clen]
        off += 8 + clen
        if ctype == 0x4E4F534A:
            gltf = json.loads(payload.decode("utf-8"))
        elif ctype == 0x004E4942:
            bin_chunk = payload
    assert gltf is not None
    return gltf, bin_chunk


def save_glb(path: Path, gltf: dict, bin_chunk: bytes) -> None:
    if len(bin_chunk) % 4:
        bin_chunk += b"\x00" * (4 - (len(bin_chunk) % 4))
    gltf["buffers"][0]["byteLength"] = len(bin_chunk)
    jb = json.dumps(gltf, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if len(jb) % 4:
        jb += b" " * (4 - (len(jb) % 4))
    total = 12 + 8 + len(jb) + 8 + len(bin_chunk)
    out = bytearray()
    out += struct.pack("<III", 0x46546C67, 2, total)
    out += struct.pack("<II", len(jb), 0x4E4F534A) + jb
    out += struct.pack("<II", len(bin_chunk), 0x004E4942) + bin_chunk
    path.write_bytes(bytes(out))


def find_albedo_textures(gltf: dict) -> tuple[set[int], set[int]]:
    """Devuelve (albedo_tex_indices, mr_or_data_tex_indices) para evitar comprimir mapas lineales."""
    albedo_tex: set[int] = set()
    data_tex: set[int] = set()
    for mat in gltf.get("materials", []):
        pbr = mat.get("pbrMetallicRoughness", {})
        if "baseColorTexture" in pbr:
            albedo_tex.add(pbr["baseColorTexture"]["index"])
        if "metallicRoughnessTexture" in pbr:
            data_tex.add(pbr["metallicRoughnessTexture"]["index"])
        for k in ("normalTexture", "occlusionTexture"):
            if k in mat:
                data_tex.add(mat[k]["index"])
        if "emissiveTexture" in mat:
            albedo_tex.add(mat["emissiveTexture"]["index"])
    return albedo_tex - data_tex, data_tex


def image_source_of(tex: dict) -> int | None:
    if "source" in tex:
        return tex["source"]
    ext = tex.get("extensions", {}).get("EXT_texture_webp")
    return ext.get("source") if ext else None


def optimize_glb(src: Path, fmt: str, out_path: Path, quality: int = 92) -> dict:
    gltf, bin_in = load_glb(src)
    albedo_tex_ids, _ = find_albedo_textures(gltf)
    if not albedo_tex_ids:
        raise ValueError(f"No se encontraron texturas baseColorTexture en {src}")

    # Identificar bufferViews correspondientes solo a imagenes albedo.
    bv_replacements: dict[int, bytes] = {}
    albedo_img_ids: set[int] = set()
    for tid in albedo_tex_ids:
        tex = gltf["textures"][tid]
        img_id = image_source_of(tex)
        if img_id is not None:
            albedo_img_ids.add(img_id)

    orig_albedo_bytes = 0
    new_albedo_bytes = 0
    for img_id in albedo_img_ids:
        img_def = gltf["images"][img_id]
        bv_idx = img_def["bufferView"]
        bv = gltf["bufferViews"][bv_idx]
        raw = bin_in[bv["byteOffset"] : bv["byteOffset"] + bv["byteLength"]]
        orig_albedo_bytes += len(raw)

        im = Image.open(io.BytesIO(raw))
        has_alpha = im.mode in ("RGBA", "LA") or ("transparency" in im.info)
        enc = io.BytesIO()
        if fmt == "jpeg":
            if has_alpha:
                # JPEG no soporta alfa: conservar PNG si el albedo usa transparencia.
                bv_replacements[bv_idx] = raw
                new_albedo_bytes += len(raw)
                continue
            im.convert("RGB").save(enc, format="JPEG", quality=quality, optimize=True, subsampling=0)
            img_def["mimeType"] = "image/jpeg"
        elif fmt == "webp":
            im.convert("RGBA" if has_alpha else "RGB").save(enc, format="WEBP", quality=quality, method=6)
            img_def["mimeType"] = "image/webp"
        else:
            raise ValueError(f"Formato no soportado: {fmt}")

        comp = enc.getvalue()
        bv_replacements[bv_idx] = comp
        new_albedo_bytes += len(comp)

    if fmt == "webp":
        gltf.setdefault("extensionsUsed", [])
        if "EXT_texture_webp" not in gltf["extensionsUsed"]:
            gltf["extensionsUsed"].append("EXT_texture_webp")
        gltf.setdefault("extensionsRequired", [])
        if "EXT_texture_webp" not in gltf["extensionsRequired"]:
            gltf["extensionsRequired"].append("EXT_texture_webp")
        for tid in albedo_tex_ids:
            tex = gltf["textures"][tid]
            img_id = image_source_of(tex)
            if img_id is not None:
                tex.pop("source", None)
                tex.setdefault("extensions", {})["EXT_texture_webp"] = {"source": img_id}

    # Reempaquetar todo el buffer binario compacto y alineado a 4 bytes.
    new_bin = bytearray()
    for idx, bv in enumerate(gltf["bufferViews"]):
        if len(new_bin) % 4:
            new_bin += b"\x00" * (4 - (len(new_bin) % 4))
        chunk = bv_replacements.get(idx)
        if chunk is None:
            chunk = bin_in[bv["byteOffset"] : bv["byteOffset"] + bv["byteLength"]]
        bv["byteOffset"] = len(new_bin)
        bv["byteLength"] = len(chunk)
        new_bin += chunk

    save_glb(out_path, gltf, bytes(new_bin))
    src_size = src.stat().st_size
    out_size = out_path.stat().st_size
    return {
        "src": str(src),
        "out": str(out_path),
        "fmt": fmt,
        "src_kb": round(src_size / 1024, 1),
        "out_kb": round(out_size / 1024, 1),
        "albedo_src_kb": round(orig_albedo_bytes / 1024, 1),
        "albedo_out_kb": round(new_albedo_bytes / 1024, 1),
        "saving_pct": round((1.0 - out_size / src_size) * 100.0, 1),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Optimiza texturas albedo embebidas en GLB.")
    parser.add_argument("glb", nargs="?", type=Path, help="Ruta al archivo .glb origen")
    parser.add_argument("--formats", nargs="+", default=["webp", "jpeg"], choices=["webp", "jpeg"])
    parser.add_argument("--quality", type=int, default=92)
    parser.add_argument("--all-characters", action="store_true", help="Procesa Naluffy, Sakumi y Zorosuke")
    args = parser.parse_args()

    targets: list[tuple[Path, str]] = []
    if args.all_characters:
        root = Path(__file__).resolve().parent.parent / "assets" / "characters"
        targets = [
            (root / "naluffy" / "naluffy-animated.glb", "naluffy-animated"),
            (root / "sakumi" / "sakumi-animated.glb", "sakumi-animated"),
            (root / "zorosuke" / "zorosuke-animated.glb", "zorosuke-animated"),
            (root / "zorosuke" / "zorosuke-swords-animated.glb", "zorosuke-swords"),
        ]
    elif args.glb:
        stem = args.glb.stem.removesuffix("-animated")
        targets = [(args.glb, args.glb.stem if stem == args.glb.stem else args.glb.stem)]
    else:
        parser.error("Debes pasar un archivo .glb o usar --all-characters")

    for src, base_name in targets:
        for fmt in args.formats:
            suffix = "jpg" if fmt == "jpeg" else "webp"
            out_path = src.parent / f"{base_name}-{suffix}.glb"
            res = optimize_glb(src, fmt, out_path, quality=args.quality)
            print(
                f"{Path(res['out']).name:34s} | albedo {res['albedo_src_kb']:6.1f} -> {res['albedo_out_kb']:6.1f} KB "
                f"| GLB {res['src_kb']:6.1f} -> {res['out_kb']:6.1f} KB (-{res['saving_pct']:.1f}%)"
            )


if __name__ == "__main__":
    main()
