"""Inyecta las 3 katanas envainadas (generadas por Sculta) dentro de zorosuke-animated.glb,
asignandoles skinning 100% rigido al hueso mixamorig:Hips (indice 0) para que sigan
las 7 animaciones en cualquier visor o motor glTF 2.0.

Uso:
    python assets/characters/zorosuke/attach_swords_to_glb.py
"""

from __future__ import annotations

import json
import struct
from pathlib import Path

import numpy as np


def load_glb(path: Path) -> tuple[dict, bytes]:
    data = path.read_bytes()
    magic, version, _ = struct.unpack("<III", data[:12])
    if magic != 0x46546C67 or version != 2:
        raise ValueError(f"No es GLB 2.0 valido: {path}")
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


_COMP_DTYPE = {
    5120: np.int8,
    5121: np.uint8,
    5122: np.int16,
    5123: np.uint16,
    5125: np.uint32,
    5126: np.float32,
}
_TYPE_COUNT = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def read_accessor(gltf: dict, bin_chunk: bytes, idx: int) -> np.ndarray:
    acc = gltf["accessors"][idx]
    bv = gltf["bufferViews"][acc["bufferView"]]
    dt = np.dtype(_COMP_DTYPE[acc["componentType"]]).newbyteorder("<")
    ncomp = _TYPE_COUNT[acc["type"]]
    count = acc["count"]
    stride = bv.get("byteStride") or (dt.itemsize * ncomp)
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    if stride == dt.itemsize * ncomp:
        arr = np.frombuffer(bin_chunk, dtype=dt, count=count * ncomp, offset=start)
        return arr.reshape(count, ncomp).copy() if ncomp > 1 else arr.copy()
    out = np.empty((count, ncomp), dtype=dt)
    for i in range(count):
        s = start + i * stride
        out[i] = np.frombuffer(bin_chunk, dtype=dt, count=ncomp, offset=s)
    return out if ncomp > 1 else out.reshape(-1)


def node_local_matrix(nd: dict) -> np.ndarray:
    if "matrix" in nd:
        return np.array(nd["matrix"], dtype=np.float64).reshape(4, 4).T
    M = np.eye(4, dtype=np.float64)
    if "scale" in nd:
        sx, sy, sz = nd["scale"]
        M[:3, :3] = np.diag([sx, sy, sz])
    if "rotation" in nd:
        x, y, z, w = nd["rotation"]
        R = np.array(
            [
                [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
            ],
            dtype=np.float64,
        )
        M[:3, :3] = R @ M[:3, :3]
    if "translation" in nd:
        M[:3, 3] = nd["translation"]
    return M


def compute_node_worlds(gltf: dict) -> list[np.ndarray]:
    nodes = gltf.get("nodes", [])
    parents: dict[int, int] = {}
    for i, nd in enumerate(nodes):
        for c in nd.get("children", []):
            parents[c] = i
    cache: dict[int, np.ndarray] = {}

    def world(i: int) -> np.ndarray:
        if i not in cache:
            L = node_local_matrix(nodes[i])
            cache[i] = (world(parents[i]) @ L) if i in parents else L
        return cache[i]

    return [world(i) for i in range(len(nodes))]


def placement_matrix(
    anchor: tuple[float, float, float],
    y_dir_in: tuple[float, float, float],
    x_hint_in: tuple[float, float, float],
    scale: float,
) -> np.ndarray:
    y_dir = np.array(y_dir_in, dtype=np.float64)
    y_dir /= np.linalg.norm(y_dir)
    x_hint = np.array(x_hint_in, dtype=np.float64)
    z_dir = np.cross(x_hint, y_dir)
    z_dir /= np.linalg.norm(z_dir)
    x_dir = np.cross(y_dir, z_dir)
    x_dir /= np.linalg.norm(x_dir)
    M = np.eye(4, dtype=np.float64)
    M[:3, 0] = x_dir * scale
    M[:3, 1] = y_dir * scale
    M[:3, 2] = z_dir * scale
    M[:3, 3] = np.array(anchor, dtype=np.float64)
    return M


def append_buffer(
    gltf: dict,
    buf: bytearray,
    arr: np.ndarray,
    comp_type: int,
    acc_type: str,
    target: int,
    with_minmax: bool = False,
) -> int:
    if len(buf) % 4:
        buf += b"\x00" * (4 - (len(buf) % 4))
    raw = np.ascontiguousarray(arr).tobytes()
    bv_idx = len(gltf["bufferViews"])
    gltf["bufferViews"].append(
        {
            "buffer": 0,
            "byteOffset": len(buf),
            "byteLength": len(raw),
            "target": target,
        }
    )
    buf += raw
    acc = {
        "bufferView": bv_idx,
        "componentType": comp_type,
        "count": int(arr.shape[0]),
        "type": acc_type,
    }
    if with_minmax:
        acc["min"] = arr.min(axis=0).astype(float).tolist()
        acc["max"] = arr.max(axis=0).astype(float).tolist()
    acc_idx = len(gltf["accessors"])
    gltf["accessors"].append(acc)
    return acc_idx


def main() -> None:
    here = Path(__file__).resolve().parent
    base_glb = here / "zorosuke-animated.glb"
    out_glb = here / "zorosuke-swords-animated.glb"

    gltf, bin_bytes = load_glb(base_glb)
    buf = bytearray(bin_bytes)

    # Confirm Hips is joint 0 so rigid weights [1,0,0,0] on joint [0,0,0,0] track Hips.
    hips_node_idx = gltf["skins"][0]["joints"][0]
    assert "Hips" in gltf["nodes"][hips_node_idx]["name"], gltf["nodes"][hips_node_idx]

    # Material cache keyed by rounded JSON to avoid duplicate materials across the 3 swords.
    mat_cache: dict[str, int] = {}

    def get_or_add_material(mat_dict: dict) -> int:
        key = json.dumps(mat_dict, sort_keys=True)
        if key not in mat_cache:
            mat_cache[key] = len(gltf["materials"])
            gltf["materials"].append(mat_dict)
        return mat_cache[key]

    placements = [
        ("sheathed-wado.glb",    (-0.238, 0.845, 0.19), (-0.08, -0.10, -0.99), (0.0, 1.0, 0.0), 0.80),
        ("sheathed-kitetsu.glb", (-0.255, 0.790, 0.16), (-0.14, -0.25, -0.96), (0.0, 1.0, 0.0), 0.80),
        ("sheathed-shusui.glb",  (-0.270, 0.735, 0.13), (-0.20, -0.40, -0.89), (0.0, 1.0, 0.0), 0.80),
    ]

    added_prims = 0
    for fname, anchor, y_dir, x_hint, scale in placements:
        s_gltf, s_bin = load_glb(here / fname)
        worlds = compute_node_worlds(s_gltf)
        M_place = placement_matrix(anchor, y_dir, x_hint, scale)

        for n_idx, nd in enumerate(s_gltf.get("nodes", [])):
            if "mesh" not in nd:
                continue
            M = M_place @ worlds[n_idx]
            N_mat = np.linalg.inv(M[:3, :3]).T
            mesh = s_gltf["meshes"][nd["mesh"]]
            for prim in mesh["primitives"]:
                pos = read_accessor(s_gltf, s_bin, prim["attributes"]["POSITION"]).astype(np.float64)
                nrm = read_accessor(s_gltf, s_bin, prim["attributes"]["NORMAL"]).astype(np.float64)

                pos_w = (pos @ M[:3, :3].T + M[:3, 3]).astype(np.float32)
                nrm_w = nrm @ N_mat.T
                nrm_len = np.linalg.norm(nrm_w, axis=1, keepdims=True)
                nrm_w = (nrm_w / np.maximum(nrm_len, 1e-8)).astype(np.float32)

                nv = pos_w.shape[0]
                uv_dummy = np.zeros((nv, 2), dtype=np.float32)
                joints = np.zeros((nv, 4), dtype=np.uint8)
                weights = np.zeros((nv, 4), dtype=np.float32)
                weights[:, 0] = 1.0

                if "indices" in prim:
                    idx_arr = read_accessor(s_gltf, s_bin, prim["indices"]).astype(np.uint32)
                else:
                    idx_arr = np.arange(nv, dtype=np.uint32)

                acc_pos = append_buffer(gltf, buf, pos_w, 5126, "VEC3", 34962, with_minmax=True)
                acc_nrm = append_buffer(gltf, buf, nrm_w, 5126, "VEC3", 34962)
                acc_uv = append_buffer(gltf, buf, uv_dummy, 5126, "VEC2", 34962)
                acc_j = append_buffer(gltf, buf, joints, 5121, "VEC4", 34962)
                acc_w = append_buffer(gltf, buf, weights, 5126, "VEC4", 34962)
                acc_i = append_buffer(gltf, buf, idx_arr, 5125, "SCALAR", 34963)

                s_mat = s_gltf["materials"][prim.get("material", 0)]
                mat_idx = get_or_add_material(s_mat)

                gltf["meshes"][0]["primitives"].append(
                    {
                        "attributes": {
                            "POSITION": acc_pos,
                            "NORMAL": acc_nrm,
                            "TEXCOORD_0": acc_uv,
                            "JOINTS_0": acc_j,
                            "WEIGHTS_0": acc_w,
                        },
                        "indices": acc_i,
                        "material": mat_idx,
                    }
                )
                added_prims += 1

    save_glb(out_glb, gltf, bytes(buf))
    print(f"OK: {out_glb.name} ({out_glb.stat().st_size / 1024:.1f} KB, +{added_prims} prims, mats={len(gltf['materials'])})")


if __name__ == "__main__":
    main()
