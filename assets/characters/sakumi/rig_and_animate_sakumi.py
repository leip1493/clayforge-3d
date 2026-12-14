"""Transfiere el rig IA de Make-It-Animatable sobre sakumi-ai.glb pristino (A-Pose sin deformar)
y genera sakumi-animated.glb (glTF 2.0, 30 FPS) con motor biomecanico 2-Bone IK + Foot Grounding
+ Head Look-At + exportacion opcional de Mixamo ZIP:
  - Conserva 100.0% intactos los vertices, normales, UVs y mapas PBR 2048x2048 de sakumi-ai.glb.
  - Ajusta por Kabsch SVD los pivotes exactos en A-Pose de los 22 huesos Mixamo.
  - Bloquea 100% rigidos la cabeza + melena bob completa (incluidas puntas bajas Y=1.16..1.26
    afuera del cuello) a Head, y ambas manos pasadas las munecas (LeftHand/RightHand).
  - Inyecta 7 animaciones anime Sakura + Nami (Kunoichi + Clima-Tempo) a 30 FPS:
      1. Guardia Kunoichi (Idle)
      2. Sprint Shinobi (Carrera)
      3. Combo Puno-Patada 1-2-3
      4. Shannaro! (Salto + Impacto Suelo)
      5. Patada Tornado 360
      6. Clima-Tempo (Canalizacion + Tormenta)
      7. Victoria Kunoichi (Salto + Log Pose en Alto)

Uso:
    python assets/experimental/sakumi-3d/rig_and_animate_sakumi.py ^
      --pristine-glb sakumi-ai.glb --rigged-glb scratch/autorig/upsampler_rig_0.glb ^
      --out sakumi-animated.glb --mixamo-zip sakumi-ai-mixamo.zip
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import struct
import time
from pathlib import Path

import numpy as np


# ---------------------------------------------------------------------------
# Matematica 3D: matrices, cuaterniones, curvas de animacion y 2-Bone IK
# ---------------------------------------------------------------------------

def norm3(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-9 else np.array([0.0, 1.0, 0.0], dtype=np.float64)


def rot_x(deg: float) -> np.ndarray:
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]], dtype=np.float64)


def rot_y(deg: float) -> np.ndarray:
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=np.float64)


def rot_z(deg: float) -> np.ndarray:
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)


def euler_xyz_deg_to_mat3(rx: float, ry: float, rz: float) -> np.ndarray:
    return rot_z(rz) @ rot_y(ry) @ rot_x(rx)


def rot_axis_angle(axis: np.ndarray, deg: float) -> np.ndarray:
    if abs(deg) < 1e-7:
        return np.eye(3, dtype=np.float64)
    u = norm3(axis)
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    ux, uy, uz = u
    K = np.array([[0.0, -uz, uy], [uz, 0.0, -ux], [-uy, ux, 0.0]], dtype=np.float64)
    return np.eye(3, dtype=np.float64) * c + s * K + (1.0 - c) * np.outer(u, u)


def rot_from_two_vectors(v_from: np.ndarray, v_to: np.ndarray) -> np.ndarray:
    a = norm3(v_from)
    b = norm3(v_to)
    dot = float(np.clip(np.dot(a, b), -1.0, 1.0))
    if dot > 1.0 - 1e-7:
        return np.eye(3, dtype=np.float64)
    if dot < -1.0 + 1e-7:
        ortho = np.array([1.0, 0.0, 0.0]) if abs(a[0]) < 0.8 else np.array([0.0, 1.0, 0.0])
        axis = norm3(np.cross(a, ortho))
        return rot_axis_angle(axis, 180.0)
    axis = np.cross(a, b)
    s = float(np.linalg.norm(axis))
    u = axis / s
    angle = math.degrees(math.atan2(s, dot))
    return rot_axis_angle(u, angle)


def mat3_to_quat(R: np.ndarray) -> np.ndarray:
    m = R
    tr = m[0, 0] + m[1, 1] + m[2, 2]
    if tr > 0.0:
        s = math.sqrt(tr + 1.0) * 2.0
        w = 0.25 * s
        x = (m[2, 1] - m[1, 2]) / s
        y = (m[0, 2] - m[2, 0]) / s
        z = (m[1, 0] - m[0, 1]) / s
    elif (m[0, 0] > m[1, 1]) and (m[0, 0] > m[2, 2]):
        s = math.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2]) * 2.0
        w = (m[2, 1] - m[1, 2]) / s
        x = 0.25 * s
        y = (m[0, 1] + m[1, 0]) / s
        z = (m[0, 2] + m[2, 0]) / s
    elif m[1, 1] > m[2, 2]:
        s = math.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2]) * 2.0
        w = (m[0, 2] - m[2, 0]) / s
        x = (m[0, 1] + m[1, 0]) / s
        y = 0.25 * s
        z = (m[1, 2] + m[2, 1]) / s
    else:
        s = math.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1]) * 2.0
        w = (m[1, 0] - m[0, 1]) / s
        x = (m[0, 2] + m[2, 0]) / s
        y = (m[1, 2] + m[2, 1]) / s
        z = 0.25 * s
    q = np.array([x, y, z, w], dtype=np.float64)
    q /= np.linalg.norm(q) + 1e-12
    return q.astype(np.float32)


def quat_to_mat3(q: np.ndarray) -> np.ndarray:
    x, y, z, w = [float(c) for c in q]
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w),     2 * (x * z + y * w)],
        [2 * (x * y + z * w),     1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w),     2 * (y * z + x * w),     1 - 2 * (x * x + y * y)],
    ], dtype=np.float64)


def mat3_slerp(R0: np.ndarray, R1: np.ndarray, t: float) -> np.ndarray:
    q0 = mat3_to_quat(R0).astype(np.float64)
    q1 = mat3_to_quat(R1).astype(np.float64)
    dot = float(np.dot(q0, q1))
    if dot < 0.0:
        q1 = -q1
        dot = -dot
    if dot > 0.9995:
        q = q0 + t * (q1 - q0)
        q /= np.linalg.norm(q) + 1e-12
        return quat_to_mat3(q)
    theta0 = math.acos(min(1.0, max(-1.0, dot)))
    sin0 = math.sin(theta0)
    s0 = math.sin((1.0 - t) * theta0) / sin0
    s1 = math.sin(t * theta0) / sin0
    q = s0 * q0 + s1 * q1
    q /= np.linalg.norm(q) + 1e-12
    return quat_to_mat3(q)


# Curvas de timing estilo animacion anime / juego de pelea
def ease_val(u: float, mode: str) -> float:
    u = min(1.0, max(0.0, u))
    if mode == "linear":
        return u
    if mode == "smooth":
        return u * u * (3.0 - 2.0 * u)
    if mode == "smoother":
        return u * u * u * (u * (6.0 * u - 15.0) + 10.0)
    if mode == "snap":
        # Explosivo: arranca muy rapido y frena seco (impacto de golpe!)
        return 1.0 - (1.0 - u) ** 4
    if mode == "ease_in":
        return u * u * u
    if mode == "ease_out":
        return 1.0 - (1.0 - u) ** 3
    if mode == "back_out":
        c1 = 1.70158
        c3 = c1 + 1.0
        return 1.0 + c3 * ((u - 1.0) ** 3) + c1 * ((u - 1.0) ** 2)
    if mode == "elastic_out":
        if u <= 0.0:
            return 0.0
        if u >= 1.0:
            return 1.0
        return 1.0 - math.exp(-7.0 * u) * math.cos(u * math.pi * 2.5)
    return u * u * (3.0 - 2.0 * u)


def eval_track(t: float, keyframes: list[tuple], default=None):
    """Evalua una pista de keyframes [(t0, val0), (t1, val1, mode), ...] con easing por tramo."""
    if not keyframes:
        return default
    if t <= keyframes[0][0]:
        return np.array(keyframes[0][1], dtype=np.float64) if isinstance(keyframes[0][1], (list, tuple, np.ndarray)) else float(keyframes[0][1])
    if t >= keyframes[-1][0]:
        v = keyframes[-1][1]
        return np.array(v, dtype=np.float64) if isinstance(v, (list, tuple, np.ndarray)) else float(v)
    for i in range(len(keyframes) - 1):
        t0 = keyframes[i][0]
        t1 = keyframes[i + 1][0]
        if t0 <= t <= t1:
            u = (t - t0) / max(t1 - t0, 1e-9)
            mode = keyframes[i + 1][2] if len(keyframes[i + 1]) > 2 else "smooth"
            e = ease_val(u, mode)
            v0 = keyframes[i][1]
            v1 = keyframes[i + 1][1]
            if isinstance(v0, (list, tuple, np.ndarray)):
                a0 = np.array(v0, dtype=np.float64)
                a1 = np.array(v1, dtype=np.float64)
                return a0 + (a1 - a0) * e
            return float(v0) + (float(v1) - float(v0)) * e
    v = keyframes[-1][1]
    return np.array(v, dtype=np.float64) if isinstance(v, (list, tuple, np.ndarray)) else float(v)


def orthonormal_basis(primary: np.ndarray, hint: np.ndarray) -> np.ndarray:
    b1 = norm3(primary)
    proj = hint - np.dot(hint, b1) * b1
    if float(np.linalg.norm(proj)) < 1e-6:
        fallback = np.array([0.0, 0.0, 1.0]) if abs(b1[2]) < 0.8 else np.array([1.0, 0.0, 0.0])
        proj = fallback - np.dot(fallback, b1) * b1
    b2 = norm3(proj)
    b3 = np.cross(b1, b2)
    return np.column_stack([b1, b2, b3])


def solve_two_bone_ik(
    parent_R: np.ndarray,
    parent_pos: np.ndarray,
    p_parent_bind: np.ndarray,
    p_upper_bind: np.ndarray,
    p_mid_bind: np.ndarray,
    p_end_bind: np.ndarray,
    target_world: np.ndarray,
    pole_world: np.ndarray,
    pole_bind: np.ndarray,
    upper_roll_deg: float = 0.0,
    mid_twist_deg: float = 0.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Solver analitico 2-Bone IK para cadena con bind-pose identidad (A-Pose).
    Retorna: (R_upper_local, R_mid_local, R_mid_world, mid_pos_world, end_pos_world)
    """
    u1_vec = p_mid_bind - p_upper_bind
    u2_vec = p_end_bind - p_mid_bind
    L1 = float(np.linalg.norm(u1_vec))
    L2 = float(np.linalg.norm(u2_vec))
    u1_bind = u1_vec / L1
    u2_bind = u2_vec / L2

    upper_pos = parent_pos + parent_R @ (p_upper_bind - p_parent_bind)
    to_t = target_world - upper_pos
    dist = float(np.linalg.norm(to_t))
    d_min = abs(L1 - L2) + 0.015
    d_max = (L1 + L2) * 0.996
    d = min(d_max, max(d_min, dist))
    e1 = to_t / max(dist, 1e-9)

    p_vec = pole_world - upper_pos
    p_perp = p_vec - np.dot(p_vec, e1) * e1
    if float(np.linalg.norm(p_perp)) < 1e-5:
        p_perp = pole_bind - np.dot(pole_bind, e1) * e1
    e2 = norm3(p_perp)

    cos_a = float(np.clip((L1 * L1 + d * d - L2 * L2) / (2.0 * L1 * d), -1.0, 1.0))
    sin_a = math.sqrt(max(0.0, 1.0 - cos_a * cos_a))

    mid_pos = upper_pos + L1 * (cos_a * e1 + sin_a * e2)
    end_pos = upper_pos + d * e1
    d1_w = norm3(mid_pos - upper_pos)
    d2_w = norm3(end_pos - mid_pos)

    B_bind = orthonormal_basis(u1_bind, pole_bind)
    B_targ = orthonormal_basis(d1_w, e2)
    R_upper_world = B_targ @ B_bind.T
    if abs(upper_roll_deg) > 1e-5:
        R_upper_world = rot_axis_angle(d1_w, upper_roll_deg) @ R_upper_world
    R_upper_local = parent_R.T @ R_upper_world

    # Rotacion de bisagra del codo/rodilla
    d2_local = R_upper_world.T @ d2_w
    R_mid_local = rot_from_two_vectors(u2_bind, d2_local)
    if abs(mid_twist_deg) > 1e-5:
        R_mid_local = rot_axis_angle(d2_local, mid_twist_deg) @ R_mid_local
    R_mid_world = R_upper_world @ R_mid_local
    return R_upper_local, R_mid_local, R_mid_world, mid_pos, end_pos


# ---------------------------------------------------------------------------
# Lectura GLB y transferencia de rig IA a A-Pose pristina
# ---------------------------------------------------------------------------

def load_glb(path: Path) -> tuple[dict, bytes]:
    data = path.read_bytes()
    magic, version, _ = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF" or version != 2:
        raise ValueError(f"{path} no es un glTF 2.0 binario valido")
    json_len, json_type = struct.unpack_from("<II", data, 12)
    assert json_type == 0x4E4F534A
    gltf = json.loads(data[20 : 20 + json_len].decode("utf-8"))
    bin_off = 20 + json_len
    bin_len, bin_type = struct.unpack_from("<II", data, bin_off)
    assert bin_type == 0x004E4942
    blob = data[bin_off + 8 : bin_off + 8 + bin_len]
    return gltf, blob


def read_accessor(gltf: dict, blob: bytes, acc_idx: int) -> np.ndarray:
    acc = gltf["accessors"][acc_idx]
    bv = gltf["bufferViews"][acc["bufferView"]]
    off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    cmap = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
    tn = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[acc["type"]]
    arr = np.frombuffer(blob, dtype=cmap[acc["componentType"]], count=acc["count"] * tn, offset=off).copy()
    return arr.reshape((acc["count"], tn)) if tn > 1 else arr


def transfer_rig_to_pristine(pristine_glb: Path, rigged_glb: Path) -> dict:
    g0, b0 = load_glb(pristine_glb)
    g1, b1 = load_glb(rigged_glb)

    p0 = g0["meshes"][0]["primitives"][0]
    V0 = read_accessor(g0, b0, p0["attributes"]["POSITION"]).astype(np.float32)
    N0 = read_accessor(g0, b0, p0["attributes"]["NORMAL"]).astype(np.float32)
    UV0 = read_accessor(g0, b0, p0["attributes"]["TEXCOORD_0"]).astype(np.float32)
    F0 = read_accessor(g0, b0, p0["indices"]).reshape(-1, 3).astype(np.uint32)

    p1 = g1["meshes"][0]["primitives"][0]
    V1 = read_accessor(g1, b1, p1["attributes"]["POSITION"]).astype(np.float64)
    UV1 = read_accessor(g1, b1, p1["attributes"]["TEXCOORD_0"]).astype(np.float32)
    J1 = read_accessor(g1, b1, p1["attributes"]["JOINTS_0"]).astype(np.int32)
    W1 = read_accessor(g1, b1, p1["attributes"]["WEIGHTS_0"]).astype(np.float64)
    F1 = read_accessor(g1, b1, p1["indices"]).reshape(-1, 3).astype(np.uint32)
    IBM1 = read_accessor(g1, b1, g1["skins"][0]["inverseBindMatrices"]).reshape(-1, 4, 4).astype(np.float64)

    uv_diff = float(np.abs(UV0[F0] - UV1[F1]).max())
    if uv_diff > 1e-4:
        raise RuntimeError(f"Las UVs de {pristine_glb.name} y {rigged_glb.name} no coinciden (max_diff={uv_diff})")

    nodes1 = g1["nodes"]
    skin1 = g1["skins"][0]
    joint_node_ids1 = skin1["joints"]
    joint_names = [nodes1[ni]["name"] for ni in joint_node_ids1]
    short_names = [n.replace("mixamorig:", "") for n in joint_names]
    n_j = len(joint_names)

    node_to_joint = {ni: ji for ji, ni in enumerate(joint_node_ids1)}
    parent_joint: dict[int, int | None] = {ji: None for ji in range(n_j)}
    for pi, n in enumerate(nodes1):
        if pi in node_to_joint:
            pji = node_to_joint[pi]
            for ci in n.get("children", []):
                if ci in node_to_joint:
                    parent_joint[node_to_joint[ci]] = pji

    V1_on_0 = np.zeros((len(V0), 3), dtype=np.float64)
    W_full = np.zeros((len(V0), n_j), dtype=np.float64)
    cnt0 = np.zeros(len(V0), dtype=np.float64)

    idx0 = F0.ravel()
    idx1 = F1.ravel()
    np.add.at(V1_on_0, idx0, V1[idx1])
    np.add.at(cnt0, idx0, 1.0)
    for k in range(4):
        np.add.at(W_full, (idx0, J1[idx1, k]), W1[idx1, k])
    V1_on_0 /= np.maximum(cnt0[:, None], 1.0)
    W_full /= np.maximum(W_full.sum(axis=1, keepdims=True), 1e-8)

    P_tpose = np.zeros((n_j, 3), dtype=np.float64)
    for b in range(n_j):
        P_tpose[b] = np.linalg.inv(IBM1[b].T)[:3, 3]

    P_apose = np.zeros((n_j, 3), dtype=np.float64)
    for b in range(n_j):
        w = W_full[:, b] ** 2
        mask = w > 0.05
        if mask.sum() < 10:
            P_apose[b] = P_tpose[b]
            continue
        wb = w[mask]
        wb /= wb.sum()
        A = V1_on_0[mask]
        B = V0[mask].astype(np.float64)
        ca = (A * wb[:, None]).sum(axis=0)
        cb = (B * wb[:, None]).sum(axis=0)
        H = ((A - ca) * wb[:, None]).T @ (B - cb)
        U, _, Vt = np.linalg.svd(H)
        R = Vt.T @ U.T
        if np.linalg.det(R) < 0:
            Vt[-1, :] *= -1
            R = Vt.T @ U.T
        P_apose[b] = R @ (P_tpose[b] - ca) + cb

    # Rampas espaciales continuas (cero grietas en costuras UV):
    # 1) Cabeza + diadema Konoha + melena bob completa 100% rigidos a Head
    head_idx = short_names.index("Head")
    t_head = np.clip((V0[:, 1] - 1.23) / 0.045, 0.0, 1.0)
    # Incluir puntas bajas del bob (Y=1.16..1.26, fuera del cilindro del cuello r_xz > 0.165) para cero estiramiento
    r_xz_v = np.hypot(V0[:, 0], V0[:, 2])
    bob_tips_mask = (V0[:, 1] >= 1.155) & (V0[:, 1] <= 1.27) & (r_xz_v > 0.165)
    t_head = np.where(bob_tips_mask, 1.0, t_head)
    m_h = t_head > 0.0
    if np.any(m_h):
        th = t_head[m_h, None]
        W_full[m_h] *= (1.0 - th)
        W_full[m_h, head_idx] += th[:, 0]

    # 2) Manos 100% rigidas a LeftHand / RightHand proyectadas sobre el eje antebrazo->muneca
    for side in ("Left", "Right"):
        hi = short_names.index(f"{side}Hand")
        fi = short_names.index(f"{side}ForeArm")
        p_hand = P_apose[hi]
        d_arm = norm3(p_hand - P_apose[fi])
        proj = (V0.astype(np.float64) - p_hand[None, :]) @ d_arm
        perp = np.linalg.norm((V0.astype(np.float64) - p_hand[None, :]) - proj[:, None] * d_arm[None, :], axis=1)
        side_ok = (V0[:, 0] > 0.36) if side == "Left" else (V0[:, 0] < -0.36)
        radial_ok = np.clip((0.18 - perp) / 0.06, 0.0, 1.0)
        t_hand = np.clip((proj + 0.055) / 0.055, 0.0, 1.0) * radial_ok * side_ok.astype(np.float64)
        mh = t_hand > 0.0
        if np.any(mh):
            th = t_hand[mh, None]
            W_full[mh] *= (1.0 - th)
            W_full[mh, hi] += th[:, 0]

    W_f32 = W_full.astype(np.float32)
    top4 = np.argpartition(-W_f32, kth=3, axis=1)[:, :4]
    top4_w = np.take_along_axis(W_f32, top4, axis=1)
    order = np.argsort(-top4_w, axis=1)
    J0 = np.take_along_axis(top4, order, axis=1).astype(np.uint8)
    W0 = np.take_along_axis(top4_w, order, axis=1).astype(np.float32)
    w_sum = W0.sum(axis=1, keepdims=True)
    W0 = np.where(w_sum > 1e-6, W0 / np.maximum(w_sum, 1e-6), np.array([[1.0, 0.0, 0.0, 0.0]], dtype=np.float32))

    img_bytes = []
    for img in g0["images"]:
        bv = g0["bufferViews"][img["bufferView"]]
        off = bv.get("byteOffset", 0)
        img_bytes.append(b0[off : off + bv["byteLength"]])

    return {
        "V": V0,
        "N": N0,
        "UV": UV0,
        "F": F0,
        "J": J0,
        "W": W0,
        "joint_names": joint_names,
        "short_names": short_names,
        "parent_joint": parent_joint,
        "P_apose": P_apose.astype(np.float64),
        "materials": g0["materials"],
        "textures": g0["textures"],
        "samplers": g0.get("samplers", [{"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071}]),
        "img_bytes": img_bytes,
    }


# ---------------------------------------------------------------------------
# Motor Biomecanico de Poses (FK Torso + Head Look-At + 2-Bone IK + Grounding)
# ---------------------------------------------------------------------------

class BiomechRig:
    def __init__(self, short_names: list[str], parent_joint: dict[int, int | None], P_apose: np.ndarray):
        self.names = short_names
        self.idx = {n: i for i, n in enumerate(short_names)}
        self.parent = parent_joint
        self.P = P_apose.astype(np.float64)
        self.n = len(short_names)
        self.local_bind_t = np.zeros((self.n, 3), dtype=np.float64)
        for i in range(self.n):
            p = parent_joint[i]
            self.local_bind_t[i] = self.P[i] if p is None else (self.P[i] - self.P[p])
        self.lf_bind_y = float(self.P[self.idx["LeftFoot"], 1])
        self.rf_bind_y = float(self.P[self.idx["RightFoot"], 1])

    def solve_frame(self, spec: dict) -> tuple[np.ndarray, np.ndarray]:
        """Resuelve un frame completo a partir de spec biomecanico.
        Retorna:
          R_local: (n, 3, 3) matrices de rotacion local por hueso
          T_local: (n, 3) traslaciones locales por hueso (con Hips + estiramiento Gomu Gomu si aplica)
        """
        R_loc = np.repeat(np.eye(3, dtype=np.float64)[None, :, :], self.n, axis=0)
        T_loc = self.local_bind_t.copy()

        def set_euler(name: str, deg3):
            R_loc[self.idx[name]] = euler_xyz_deg_to_mat3(float(deg3[0]), float(deg3[1]), float(deg3[2]))

        # 1. Caderas y columna vertebral (FK)
        hips_i = self.idx["Hips"]
        hips_off = np.array(spec.get("hips_offset", (0.0, 0.0, 0.0)), dtype=np.float64)
        T_loc[hips_i] = self.local_bind_t[hips_i] + hips_off
        set_euler("Hips", spec.get("hips_rot", (0.0, 0.0, 0.0)))
        set_euler("Spine", spec.get("spine_rot", (0.0, 0.0, 0.0)))
        set_euler("Spine1", spec.get("spine1_rot", (0.0, 0.0, 0.0)))
        set_euler("Spine2", spec.get("spine2_rot", (0.0, 0.0, 0.0)))
        set_euler("LeftShoulder", spec.get("l_shoulder", (0.0, 0.0, 0.0)))
        set_euler("RightShoulder", spec.get("r_shoulder", (0.0, 0.0, 0.0)))

        # Calcular FK del eje central y hombros
        W_R = [np.eye(3, dtype=np.float64)] * self.n
        W_P = [np.zeros(3, dtype=np.float64)] * self.n

        def fk_node(name: str):
            i = self.idx[name]
            p = self.parent[i]
            if p is None:
                W_R[i] = R_loc[i]
                W_P[i] = T_loc[i]
            else:
                W_R[i] = W_R[p] @ R_loc[i]
                W_P[i] = W_P[p] + W_R[p] @ T_loc[i]

        for b in ("Hips", "Spine", "Spine1", "Spine2", "LeftShoulder", "RightShoulder"):
            fk_node(b)

        # 2. Head Look-At (compensacion automatica Neck 35% + Head 65% hacia orientacion mundial deseada)
        neck_i = self.idx["Neck"]
        head_i = self.idx["Head"]
        if "head_look" in spec:
            hl = spec["head_look"]
            R_head_target = euler_xyz_deg_to_mat3(float(hl[0]), float(hl[1]), float(hl[2]))
            R_s2 = W_R[self.idx["Spine2"]]
            R_delta = R_s2.T @ R_head_target
            R_neck = mat3_slerp(np.eye(3), R_delta, 0.35)
            R_head = R_neck.T @ R_delta
            R_loc[neck_i] = R_neck
            R_loc[head_i] = R_head
        else:
            if "neck_rot" in spec:
                set_euler("Neck", spec["neck_rot"])
            if "head_rot" in spec:
                set_euler("Head", spec["head_rot"])
        fk_node("Neck")
        fk_node("Head")

        # Helpers para convertir targets desde espacio "world", "hips" o "torso"
        hips_R, hips_P = W_R[hips_i], W_P[hips_i]
        s2_i = self.idx["Spine2"]
        s2_R, s2_P = W_R[s2_i], W_P[s2_i]
        hips_bind_P = self.P[hips_i]
        s2_bind_P = self.P[s2_i]

        def to_world(pt, space: str) -> np.ndarray:
            v = np.array(pt, dtype=np.float64)
            if space == "hips":
                return hips_P + hips_R @ (v - hips_bind_P)
            if space == "hips_yaw":
                yaw_deg = float(spec.get("hips_rot", (0.0, 0.0, 0.0))[1])
                Ry = rot_y(yaw_deg)
                base = np.array([hips_P[0], 0.0, hips_P[2]], dtype=np.float64)
                return base + Ry @ np.array([v[0], v[1], v[2]], dtype=np.float64)
            if space == "torso":
                return s2_P + s2_R @ (v - s2_bind_P)
            return v

        # 3. 2-Bone Leg IK (pies plantados con precision o trayectorias aereas)
        for side, key in (("Left", "l_leg"), ("Right", "r_leg")):
            leg_spec = spec.get(key)
            if leg_spec is None:
                continue
            up_i = self.idx[f"{side}UpLeg"]
            lo_i = self.idx[f"{side}Leg"]
            ft_i = self.idx[f"{side}Foot"]
            space = leg_spec.get("space", "world")
            target_w = to_world(leg_spec["target"], space)
            pole_w = to_world(leg_spec["pole"], space)

            R_up, R_lo, R_lo_w, _, _ = solve_two_bone_ik(
                parent_R=hips_R,
                parent_pos=hips_P,
                p_parent_bind=self.P[hips_i],
                p_upper_bind=self.P[up_i],
                p_mid_bind=self.P[lo_i],
                p_end_bind=self.P[ft_i],
                target_world=target_w,
                pole_world=pole_w,
                pole_bind=np.array([0.0, 0.0, 1.0], dtype=np.float64),
                upper_roll_deg=float(leg_spec.get("roll", 0.0)),
            )
            R_loc[up_i] = R_up
            R_loc[lo_i] = R_lo

            # Pie paralelo al suelo o inclinado (punta/talon)
            foot_yaw = float(leg_spec.get("foot_yaw", 0.0))
            foot_pitch = float(leg_spec.get("foot_pitch", 0.0))
            foot_roll = float(leg_spec.get("foot_roll", 0.0))
            if space == "hips":
                R_foot_w = hips_R @ (rot_y(foot_yaw) @ rot_x(foot_pitch) @ rot_z(foot_roll))
            elif space == "hips_yaw":
                hy = float(spec.get("hips_rot", (0.0, 0.0, 0.0))[1])
                R_foot_w = rot_y(hy + foot_yaw) @ rot_x(foot_pitch) @ rot_z(foot_roll)
            else:
                R_foot_w = rot_y(foot_yaw) @ rot_x(foot_pitch) @ rot_z(foot_roll)
            R_loc[ft_i] = R_lo_w.T @ R_foot_w

            # ToeBase opcional (flexion al empujar en carrera)
            toe_pitch = float(leg_spec.get("toe_pitch", 0.0))
            if abs(toe_pitch) > 1e-4:
                R_loc[self.idx[f"{side}ToeBase"]] = rot_x(toe_pitch)

        # 4. 2-Bone Arm IK (manos exactas para guardia, golpes, sellos ninja, Rasengan, Naruto Run)
        for side, key in (("Left", "l_arm"), ("Right", "r_arm")):
            arm_spec = spec.get(key)
            if arm_spec is None:
                continue
            sh_i = self.idx[f"{side}Shoulder"]
            ar_i = self.idx[f"{side}Arm"]
            fa_i = self.idx[f"{side}ForeArm"]
            ha_i = self.idx[f"{side}Hand"]
            space = arm_spec.get("space", "world")
            target_w = to_world(arm_spec["target"], space)
            pole_w = to_world(arm_spec["pole"], space)

            R_ar, R_fa, R_fa_w, _, _ = solve_two_bone_ik(
                parent_R=W_R[sh_i],
                parent_pos=W_P[sh_i],
                p_parent_bind=self.P[sh_i],
                p_upper_bind=self.P[ar_i],
                p_mid_bind=self.P[fa_i],
                p_end_bind=self.P[ha_i],
                target_world=target_w,
                pole_world=pole_w,
                pole_bind=np.array([0.0, 0.0, -1.0], dtype=np.float64),
                upper_roll_deg=float(arm_spec.get("roll", 0.0)),
                mid_twist_deg=float(arm_spec.get("twist", 0.0)),
            )
            R_loc[ar_i] = R_ar
            R_loc[fa_i] = R_fa

            if "hand_rot" in arm_spec:
                hr = arm_spec["hand_rot"]
                R_loc[ha_i] = euler_xyz_deg_to_mat3(float(hr[0]), float(hr[1]), float(hr[2]))

            # Estiramiento axial puro Gomu Gomu (sin cizalladura, mano 100% intacta!)
            stretch = float(arm_spec.get("stretch", 0.0))
            if abs(stretch) > 1e-5:
                u_arm = norm3(self.P[fa_i] - self.P[ar_i])
                u_fa = norm3(self.P[ha_i] - self.P[fa_i])
                T_loc[fa_i] = self.local_bind_t[fa_i] + u_arm * (0.26 * stretch)
                T_loc[ha_i] = self.local_bind_t[ha_i] + u_fa * (0.34 * stretch)

        # 5. Verificacion FK opcional de Grounding (evita que un pie se hunda bajo Y=0)
        if spec.get("ground_lock", False):
            for b in ("LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToeBase",
                      "RightUpLeg", "RightLeg", "RightFoot", "RightToeBase"):
                fk_node(b)
            min_pen = 0.0
            for fn in ("LeftFoot", "RightFoot"):
                fi = self.idx[fn]
                # Delta respecto a la altura bind del tobillo (suela en Y=0 cuando tobillo en P[fi,1])
                pen = float(W_P[fi][1] - self.P[fi, 1])
                if pen < min_pen:
                    min_pen = pen
            if min_pen < -0.004:
                T_loc[hips_i, 1] -= min_pen

        return R_loc, T_loc


# ---------------------------------------------------------------------------
# 7 Clips de Combate Anime Naruto + Luffy a 30 FPS
# ---------------------------------------------------------------------------

def build_anime_fighting_clips(rig: BiomechRig) -> list[dict]:
    FPS = 30
    yL = rig.lf_bind_y
    yR = rig.rf_bind_y

    # Postura base compartida (Guardia Shinobi) para transiciones limpias y loops perfectos
    def guard_spec(breath: float = 0.0, bounce: float = 0.0, sway: float = 0.0) -> dict:
        return {
            "hips_offset": (0.015 * sway, -0.072 + 0.016 * bounce, 0.025 + 0.012 * sway),
            "hips_rot":    (7.0 + 1.5 * bounce, -26.0 + 2.5 * sway, -1.5 * sway),
            "spine_rot":   (4.0 + 1.5 * breath, 7.0, 0.0),
            "spine1_rot":  (5.0 + 1.5 * breath, 8.0, 0.0),
            "spine2_rot":  (4.0 + 2.0 * breath, 10.0 - 2.0 * sway, 0.0),
            "head_look":   (4.0 - 2.0 * breath, 3.0, -1.5 * sway),
            "l_shoulder":  (0.0, -6.0, 4.0 + 2.0 * breath),
            "r_shoulder":  (0.0,  6.0, -4.0 - 2.0 * breath),
            "l_leg": {
                "target": (0.17, yL, 0.25),
                "pole":   (0.24, 0.42, 0.65),
                "foot_yaw": 12.0,
                "foot_pitch": 0.0,
            },
            "r_leg": {
                "target": (-0.23, yR, -0.13),
                "pole":   (-0.36, 0.40, 0.22),
                "foot_yaw": -36.0,
                "foot_pitch": 0.0,
            },
            "l_arm": {
                "target": (0.25 + 0.014 * sway, 1.00 + 0.022 * breath, 0.45 + 0.016 * bounce),
                "pole":   (0.50, 0.80, 0.12),
                "twist":  -18.0,
                "hand_rot": (0.0, 14.0, -12.0),
            },
            "r_arm": {
                "target": (-0.26 + 0.010 * sway, 0.90 + 0.020 * breath, 0.34 - 0.012 * bounce),
                "pole":   (-0.48, 0.72, -0.04),
                "twist":  18.0,
                "hand_rot": (0.0, -14.0, 12.0),
            },
            "ground_lock": True,
        }

    def sample_clip(name: str, duration: float, fn) -> dict:
        n_frames = max(2, int(round(duration * FPS)))
        times = np.linspace(0.0, duration, n_frames + 1, dtype=np.float32)
        R_seq = []
        T_seq = []
        for t in times:
            spec = fn(float(t), duration)
            R_loc, T_loc = rig.solve_frame(spec)
            R_seq.append(R_loc)
            T_seq.append(T_loc)
        return {
            "name": name,
            "times": times,
            "R_seq": np.stack(R_seq, axis=0),  # (T, n_j, 3, 3)
            "T_seq": np.stack(T_seq, axis=0),  # (T, n_j, 3)
        }

    # ------------------------------------------------------------------
    # 1. Idle Shinobi (Guardia Viva) — 1.60s loop perfecto a 30fps
    # ------------------------------------------------------------------
    def anim_idle(t: float, dur: float) -> dict:
        w = 2.0 * math.pi * (t / dur)
        # Doble pulso atletico de rodillas/caderas + respiracion desfasada + balanceo sutil
        bounce = math.sin(2.0 * w) * 0.75 + math.sin(w) * 0.25
        breath = math.sin(w - 0.55)
        sway = math.sin(w - 0.20)
        return guard_spec(breath=breath, bounce=bounce, sway=sway)

    # ------------------------------------------------------------------
    # 2. Naruto Run (Sprint Shinobi) — 0.56s loop rapido biomecanico
    # ------------------------------------------------------------------
    def anim_naruto_run(t: float, dur: float) -> dict:
        phi = (t / dur) % 1.0  # ciclo completo = 2 pasos (izq + der)
        w = 2.0 * math.pi * phi

        def foot_cycle(phase: float, side_x: float) -> dict:
            p = phase % 1.0
            if p < 0.42:
                # Fase de apoyo en tierra (barrido adelante -> atras + despegue de talon)
                u = p / 0.42
                z = 0.38 - 0.74 * u
                y = (yL if side_x > 0 else yR) + 0.015 * math.sin(math.pi * u)
                # Talon despega progresivamente al empujar
                pitch = 48.0 * (u ** 2.2) if u > 0.32 else -10.0 * (1.0 - u / 0.32)
                toe = -26.0 * (u ** 2.0) if u > 0.42 else 0.0
            else:
                # Fase aerea (recuperacion alta de rodilla y zancada explosiva hacia adelante!)
                u = (p - 0.42) / 0.58
                z = -0.36 + 0.74 * ease_val(u, "smooth")
                y = (yL if side_x > 0 else yR) + 0.28 * math.sin(math.pi * (u ** 0.85))
                pitch = 42.0 * math.cos(math.pi * u)
                toe = 0.0
            return {
                "target": (side_x, y, z),
                "pole":   (side_x * 1.15, 0.52 + 0.16 * max(0.0, z), 0.75),
                "foot_yaw": 0.0,
                "foot_pitch": pitch,
                "toe_pitch": toe,
            }

        # Doble rebote real de carrera: baja al apoyar (phi=0.14, 0.64), sube en vuelo (phi=0.40, 0.90)
        bob = -math.sin(2.0 * w + 0.35)
        pelvis_yaw = 13.0 * math.cos(w)
        pelvis_roll = 4.5 * math.sin(w)
        wing_flap = math.sin(2.0 * w - 0.65)  # aleteo aerodinamico desfasado de brazos Naruto!

        return {
            "hips_offset": (0.018 * math.sin(w), -0.095 + 0.042 * bob, 0.06),
            "hips_rot":    (22.0 + 3.0 * bob, pelvis_yaw, pelvis_roll),
            "spine_rot":   (12.0, -0.35 * pelvis_yaw, -0.3 * pelvis_roll),
            "spine1_rot":  (11.0, -0.35 * pelvis_yaw, -0.3 * pelvis_roll),
            "spine2_rot":  (9.0,  -0.45 * pelvis_yaw, -0.3 * pelvis_roll),
            # Cabeza firme mirando adelante bajo el sombrero!
            "head_look":   (-3.0 + 2.0 * bob, 0.0, -1.5 * math.sin(w)),
            "l_shoulder":  (6.0,  16.0, -6.0),
            "r_shoulder":  (6.0, -16.0,  6.0),
            "l_leg":       foot_cycle(phi, 0.145),
            "r_leg":       foot_cycle(phi + 0.5, -0.145),
            # Brazos Naruto estirados hacia atras en V aerodinamica!
            "l_arm": {
                "target": (0.34 + 0.025 * wing_flap, 0.88 + 0.045 * wing_flap, -0.32 - 0.03 * math.cos(w)),
                "pole":   (0.32, 1.06, -0.12),
                "twist":  -15.0,
                "hand_rot": (12.0, 0.0, -10.0),
            },
            "r_arm": {
                "target": (-0.34 - 0.025 * wing_flap, 0.88 + 0.045 * wing_flap, -0.32 + 0.03 * math.cos(w)),
                "pole":   (-0.32, 1.06, -0.12),
                "twist":  15.0,
                "hand_rot": (12.0, 0.0, 10.0),
            },
            "ground_lock": False,
        }

    # ------------------------------------------------------------------
    # 3. Combo Ninja 1-2-3 (Jab Izq -> Cross Der -> Uppercut Izq) — 1.50s
    # ------------------------------------------------------------------
    def anim_combo_123(t: float, dur: float) -> dict:
        hips_off = eval_track(t, [
            (0.00, (0.00, -0.072, 0.025)),
            (0.10, (0.01, -0.088, 0.015), "ease_in"),
            (0.22, (0.00, -0.068, 0.075), "snap"),     # Jab izq
            (0.32, (0.00, -0.078, 0.065), "smooth"),
            (0.42, (-0.02, -0.095, 0.055), "ease_in"), # Carga Cross
            (0.56, (0.02, -0.062, 0.115), "snap"),     # Cross der impacto!
            (0.68, (0.02, -0.068, 0.110), "smooth"),
            (0.84, (0.04, -0.145, 0.075), "ease_in"),  # Agachada Uppercut!
            (1.02, (-0.01, +0.015, 0.115), "snap"),    # Uppercut explosivo!
            (1.18, (-0.01, +0.005, 0.105), "smooth"),  # Hit-stop
            (1.50, (0.00, -0.072, 0.025), "smoother"),
        ])
        hips_rot = eval_track(t, [
            (0.00, (7.0, -26.0, 0.0)),
            (0.10, (9.0, -34.0, 0.0), "ease_in"),
            (0.22, (10.0, -8.0, -2.0), "snap"),
            (0.42, (10.0, -34.0, 3.0), "smooth"),
            (0.56, (12.0, 32.0, -4.0), "snap"),        # Giro cadera Cross!
            (0.68, (12.0, 28.0, -3.0), "smooth"),
            (0.84, (22.0, 34.0, 6.0), "ease_in"),      # Carga Uppercut
            (1.02, (-10.0, -34.0, -8.0), "snap"),      # Explosion Uppercut!
            (1.18, (-8.0, -30.0, -6.0), "smooth"),
            (1.50, (7.0, -26.0, 0.0), "smoother"),
        ])
        spine2_rot = eval_track(t, [
            (0.00, (4.0, 10.0, 0.0)),
            (0.10, (6.0, 4.0, 0.0), "ease_in"),
            (0.22, (8.0, -14.0, 0.0), "snap"),
            (0.42, (8.0, -16.0, 2.0), "smooth"),
            (0.56, (10.0, 22.0, -4.0), "snap"),
            (0.68, (10.0, 20.0, -3.0), "smooth"),
            (0.84, (14.0, 18.0, 8.0), "ease_in"),
            (1.02, (-12.0, -24.0, -8.0), "snap"),
            (1.18, (-10.0, -20.0, -6.0), "smooth"),
            (1.50, (4.0, 10.0, 0.0), "smoother"),
        ])
        l_hand = eval_track(t, [
            (0.00, (0.15, 0.99, 0.42)),
            (0.10, (0.20, 0.96, 0.30), "ease_in"),
            (0.22, (0.04, 1.07, 0.68), "snap"),        # Jab izq extendido!
            (0.32, (0.06, 1.05, 0.62), "smooth"),
            (0.56, (0.22, 0.98, 0.24), "ease_out"),    # Recoge guardia durante Cross
            (0.84, (0.24, 0.66, 0.22), "ease_in"),     # Baja para Uppercut!
            (1.02, (0.02, 1.32, 0.56), "snap"),        # Uppercut alto (libre del sombrero!)
            (1.18, (0.03, 1.30, 0.54), "smooth"),
            (1.50, (0.15, 0.99, 0.42), "smoother"),
        ])
        l_pole = eval_track(t, [
            (0.00, (0.46, 0.78, 0.08)),
            (0.22, (0.38, 0.96, 0.28), "snap"),
            (0.56, (0.44, 0.76, -0.02), "smooth"),
            (0.84, (0.48, 0.66, -0.06), "ease_in"),
            (1.02, (0.22, 0.86, 0.36), "snap"),        # Codo abajo-adelante en Uppercut!
            (1.50, (0.46, 0.78, 0.08), "smoother"),
        ])
        r_hand = eval_track(t, [
            (0.00, (-0.20, 0.91, 0.30)),
            (0.22, (-0.16, 0.98, 0.30), "smooth"),     # Protege menton en Jab
            (0.42, (-0.30, 0.90, 0.12), "ease_in"),    # Carga Cross
            (0.56, (-0.08, 1.04, 0.68), "snap"),       # Cross derecho potente (sin pellizcar hombro!)
            (0.68, (-0.08, 1.03, 0.65), "smooth"),
            (0.84, (-0.20, 0.94, 0.28), "smooth"),
            (1.02, (-0.26, 0.88, 0.18), "snap"),       # Guardia cerrada en Uppercut
            (1.50, (-0.20, 0.91, 0.30), "smoother"),
        ])
        r_pole = eval_track(t, [
            (0.00, (-0.42, 0.74, -0.02)),
            (0.42, (-0.48, 0.82, -0.14), "ease_in"),
            (0.56, (-0.36, 0.98, 0.28), "snap"),
            (0.84, (-0.42, 0.78, -0.04), "smooth"),
            (1.50, (-0.42, 0.74, -0.02), "smoother"),
        ])
        # Pie izq da un paso adelante y vuelve; pie der pivotea sobre punta en el Cross!
        lf_pos = eval_track(t, [
            (0.00, (0.17, yL, 0.25)),
            (0.22, (0.18, yL, 0.33), "snap"),
            (1.18, (0.18, yL, 0.33), "smooth"),
            (1.50, (0.17, yL, 0.25), "smoother"),
        ])
        rf_pitch = eval_track(t, [
            (0.00, 0.0),
            (0.42, 0.0),
            (0.56, 26.0, "snap"),     # Talon der se despega al rotar cadera en Cross!
            (0.74, 22.0, "smooth"),
            (1.02, 14.0, "smooth"),
            (1.50, 0.0, "smoother"),
        ])
        rf_yaw = eval_track(t, [
            (0.00, -36.0),
            (0.42, -36.0),
            (0.56, 4.0, "snap"),
            (0.84, -18.0, "smooth"),
            (1.50, -36.0, "smoother"),
        ])
        return {
            "hips_offset": hips_off,
            "hips_rot":    hips_rot,
            "spine_rot":   (hips_rot[0] * 0.3, spine2_rot[1] * 0.35, 0.0),
            "spine1_rot":  (hips_rot[0] * 0.3, spine2_rot[1] * 0.55, 0.0),
            "spine2_rot":  spine2_rot,
            "head_look":   (4.0, 2.0, 0.0),
            "l_shoulder":  (0.0, -8.0 if 0.16 < t < 0.34 else -4.0, 6.0 if 0.95 < t < 1.22 else 2.0),
            "r_shoulder":  (0.0,  8.0 if 0.50 < t < 0.72 else 4.0, -2.0),
            "l_leg": {
                "target": lf_pos,
                "pole":   (0.24, 0.44, 0.74),
                "foot_yaw": 10.0,
                "foot_pitch": 0.0,
            },
            "r_leg": {
                "target": (-0.23, yR + 0.0012 * rf_pitch, -0.13),
                "pole":   (-0.30, 0.42, 0.32),
                "foot_yaw": rf_yaw,
                "foot_pitch": rf_pitch,
            },
            "l_arm": {"target": l_hand, "pole": l_pole, "twist": -15.0},
            "r_arm": {"target": r_hand, "pole": r_pole, "twist": 15.0},
            "ground_lock": True,
        }

    # ------------------------------------------------------------------
    # 4. Shannaro! (Salto + Punetazo Demoledor al Suelo Sakura!) — 1.70s
    # ------------------------------------------------------------------
    def anim_shannaro(t: float, dur: float) -> dict:
        in_air = 0.24 <= t <= 0.78
        if in_air:
            u_air = (t - 0.24) / (0.78 - 0.24)
            jump_y = 0.19 * 4.0 * u_air * (1.0 - u_air)
        else:
            jump_y = 0.0

        # Temblor de impacto al golpear el suelo (0.82..1.05)
        quake = 0.010 * math.sin(68.0 * t) * math.exp(-6.0 * (t - 0.82)) if 0.82 <= t <= 1.08 else 0.0

        hips_y = eval_track(t, [
            (0.00, -0.072),
            (0.20, -0.175, "ease_in"),      # Agachada explosiva para saltar
            (0.24, -0.060, "snap"),         # Despegue
            (0.76, -0.080, "linear"),       # Caida en picada
            (0.84, -0.245, "snap"),         # SHANNARO! Impacto brutal al suelo!
            (1.26, -0.235, "smooth"),       # Hit-stop dramatico con puno en el suelo
            (1.70, -0.072, "smoother"),
        ]) + jump_y

        hips_z = eval_track(t, [
            (0.00, 0.025),
            (0.20, -0.020, "ease_in"),
            (0.50, 0.090, "smooth"),
            (0.84, 0.165, "snap"),
            (1.26, 0.155, "smooth"),
            (1.70, 0.025, "smoother"),
        ])

        hips_rot = eval_track(t, [
            (0.00, (7.0, -26.0, 0.0)),
            (0.20, (20.0, -22.0, 0.0), "ease_in"),
            (0.50, (-14.0, -32.0, 4.0), "snap"),       # Arqueo heroico en el aire cargando puno!
            (0.84, (34.0, 14.0, -4.0), "snap"),        # Impacto inclinado hacia adelante!
            (1.26, (32.0, 12.0, -4.0), "smooth"),
            (1.70, (7.0, -26.0, 0.0), "smoother"),
        ])
        spine2_rot = eval_track(t, [
            (0.00, (4.0, 10.0, 0.0)),
            (0.50, (-12.0, -18.0, 4.0), "snap"),
            (0.84, (20.0, 14.0, -4.0), "snap"),
            (1.26, (18.0, 12.0, -4.0), "smooth"),
            (1.70, (4.0, 10.0, 0.0), "smoother"),
        ])

        # Puno derecho: carga MUY ALTO en el aire (libre del bob!) -> estampa al suelo!
        r_hand = eval_track(t, [
            (0.00, (-0.26, 0.90, 0.34)),
            (0.20, (-0.34, 0.80, 0.14), "ease_in"),
            (0.50, (-0.48, 1.62, 0.08), "snap"),       # Puno derecho al cielo listo para aplastar!
            (0.84, (-0.06, 0.24, 0.44), "snap"),       # PUNO ESTAMPADO EN EL SUELO!
            (1.26, (-0.06, 0.25, 0.44), "smooth"),
            (1.70, (-0.26, 0.90, 0.34), "smoother"),
        ]) + np.array([0.0, jump_y * 0.85, 0.0])
        r_pole = eval_track(t, [
            (0.00, (-0.48, 0.72, -0.04)),
            (0.50, (-0.64, 1.32, -0.14), "snap"),
            (0.84, (-0.42, 0.62, 0.14), "snap"),
            (1.70, (-0.48, 0.72, -0.04), "smoother"),
        ]) + np.array([0.0, jump_y * 0.85, 0.0])

        # Brazo izquierdo (con Log Pose): apunta al blanco en el aire -> contrapeso atras al impactar!
        l_hand = eval_track(t, [
            (0.00, (0.25, 1.00, 0.45)),
            (0.50, (0.36, 0.92, 0.38), "snap"),
            (0.84, (0.48, 0.82, -0.24), "snap"),       # Contrapeso atras limpio y dramatico!
            (1.26, (0.48, 0.80, -0.22), "smooth"),
            (1.70, (0.25, 1.00, 0.45), "smoother"),
        ]) + np.array([0.0, jump_y * 0.85, 0.0])
        l_pole = eval_track(t, [
            (0.00, (0.50, 0.80, 0.12)),
            (0.50, (0.52, 0.88, 0.14), "smooth"),
            (0.84, (0.52, 0.94, -0.28), "snap"),
            (1.70, (0.50, 0.80, 0.12), "smoother"),
        ]) + np.array([0.0, jump_y * 0.85, 0.0])

        air_tuck = 0.20 * (jump_y / 0.19) if in_air else 0.0
        lf_pos = eval_track(t, [
            (0.00, (0.17, yL, 0.25)),
            (0.84, (0.26, yL, 0.34), "snap"),
            (1.26, (0.26, yL, 0.34), "smooth"),
            (1.70, (0.17, yL, 0.25), "smoother"),
        ]) + np.array([0.0, air_tuck, 0.0])
        rf_pos = eval_track(t, [
            (0.00, (-0.23, yR, -0.13)),
            (0.84, (-0.28, yR, -0.18), "snap"),
            (1.26, (-0.28, yR, -0.18), "smooth"),
            (1.70, (-0.23, yR, -0.13), "smoother"),
        ]) + np.array([0.0, air_tuck * 0.85, 0.0])

        return {
            "hips_offset": (quake, hips_y, hips_z),
            "hips_rot":    hips_rot,
            "spine_rot":   (hips_rot[0] * 0.30, spine2_rot[1] * 0.35, 0.0),
            "spine1_rot":  (hips_rot[0] * 0.30, spine2_rot[1] * 0.55, 0.0),
            "spine2_rot":  spine2_rot,
            "head_look":   (10.0 if 0.80 < t < 1.30 else (-6.0 if 0.35 < t < 0.72 else 4.0), 2.0, 0.0),
            "l_shoulder":  (0.0, -6.0, 2.0),
            "r_shoulder":  (0.0,  8.0, -14.0 if 0.36 < t < 0.70 else 6.0),
            "l_leg": {
                "target": lf_pos,
                "pole":   (0.36, 0.44 + air_tuck, 0.78),
                "foot_yaw": 16.0,
                "foot_pitch": 26.0 * (jump_y / 0.19) if in_air else 0.0,
            },
            "r_leg": {
                "target": rf_pos,
                "pole":   (-0.38, 0.42 + air_tuck, 0.26),
                "foot_yaw": -28.0,
                "foot_pitch": 24.0 * (jump_y / 0.19) if in_air else (18.0 if 0.82 < t < 1.28 else 0.0),
            },
            "l_arm": {"target": l_hand, "pole": l_pole, "twist": -14.0},
            "r_arm": {"target": r_hand, "pole": r_pole, "twist": 16.0},
            "ground_lock": not in_air,
        }

    # ------------------------------------------------------------------
    # 5. Patada Tornado 360 (Patada Giratoria Aerea Kunoichi!) — 1.30s
    # ------------------------------------------------------------------
    def anim_tornado_kick(t: float, dur: float) -> dict:
        in_air = 0.24 <= t <= 0.88
        if in_air:
            u_air = (t - 0.24) / (0.88 - 0.24)
            jump_y = 0.17 * 4.0 * u_air * (1.0 - u_air)
        else:
            jump_y = 0.0

        hips_y = eval_track(t, [
            (0.00, -0.072),
            (0.20, -0.165, "ease_in"),
            (0.24, -0.070, "snap"),
            (0.88, -0.075, "linear"),
            (0.98, -0.150, "snap"),
            (1.30, -0.072, "smoother"),
        ]) + jump_y

        hips_yaw = eval_track(t, [
            (0.00, -26.0),
            (0.20, -54.0, "ease_in"),
            (0.56, 150.0, "smooth"),
            (0.88, 334.0, "ease_out"),
            (1.30, 334.0, "linear"),
        ])
        body_tilt = eval_track(t, [
            (0.00, (7.0, 0.0)),
            (0.20, (16.0, -4.0), "ease_in"),
            (0.56, (-10.0, 14.0), "snap"),
            (0.88, (10.0, 2.0), "ease_out"),
            (0.98, (14.0, 0.0), "snap"),
            (1.30, (7.0, 0.0), "smoother"),
        ])
        kick_w = eval_track(t, [
            (0.00, 0.0), (0.22, 0.0, "linear"),
            (0.42, 1.0, "snap"), (0.74, 1.0, "smooth"),
            (0.90, 0.0, "ease_out"), (1.30, 0.0, "linear"),
        ])

        lf_base = np.array([0.17, yL, 0.22])
        lf_tuck = np.array([0.22, yL + 0.26 + jump_y * 0.9, 0.16])
        rf_base = np.array([-0.22, yR, -0.10])
        rf_kick = np.array([-0.46, yR + 0.56 + jump_y * 0.9, 0.36])  # Patada alta limpia!

        la_base = np.array([0.24, 1.00, 0.42])
        la_spin = np.array([0.48, 1.04, 0.16])
        ra_base = np.array([-0.24, 0.92, 0.32])
        ra_spin = np.array([-0.44, 0.96, -0.22])

        return {
            "hips_offset": (0.0, hips_y, 0.03),
            "hips_rot":    (body_tilt[0], hips_yaw, body_tilt[1]),
            "spine_rot":   (body_tilt[0] * 0.25, 6.0, body_tilt[1] * 0.25),
            "spine1_rot":  (body_tilt[0] * 0.25, 8.0, body_tilt[1] * 0.25),
            "spine2_rot":  (body_tilt[0] * 0.20, 10.0, body_tilt[1] * 0.20),
            "neck_rot":    (-body_tilt[0] * 0.35, -8.0, -body_tilt[1] * 0.35),
            "head_rot":    (-body_tilt[0] * 0.45, -10.0, -body_tilt[1] * 0.45),
            "l_shoulder":  (0.0, -6.0, 2.0),
            "r_shoulder":  (0.0,  6.0, -2.0),
            "l_leg": {
                "space": "hips_yaw",
                "target": lf_base + (lf_tuck - lf_base) * kick_w,
                "pole":   (0.28, 0.50 + 0.22 * kick_w, 0.68),
                "foot_yaw": 12.0,
                "foot_pitch": 28.0 * kick_w,
            },
            "r_leg": {
                "space": "hips_yaw",
                "target": rf_base + (rf_kick - rf_base) * kick_w,
                "pole":   (-0.44, 0.66 + 0.26 * kick_w, 0.68),
                "foot_yaw": -18.0,
                "foot_pitch": 42.0 * kick_w,
            },
            "l_arm": {
                "space": "hips_yaw",
                "target": la_base + (la_spin - la_base) * kick_w + np.array([0.0, jump_y, 0.0]),
                "pole":   (0.50, 0.88 + jump_y, -0.14),
                "twist":  -14.0,
            },
            "r_arm": {
                "space": "hips_yaw",
                "target": ra_base + (ra_spin - ra_base) * kick_w + np.array([0.0, jump_y, 0.0]),
                "pole":   (-0.50, 0.86 + jump_y, -0.22),
                "twist":  14.0,
            },
            "ground_lock": not in_air,
        }

    # ------------------------------------------------------------------
    # 6. Clima-Tempo (Canalizacion de Tormenta Nami + Chakra!) — 1.80s
    # ------------------------------------------------------------------
    def anim_clima_tempo(t: float, dur: float) -> dict:
        vib = 0.006 * math.sin(54.0 * t) if 0.34 < t < 0.90 else 0.0
        hips_off = eval_track(t, [
            (0.00, (0.00, -0.072, 0.025)),
            (0.40, (0.00, -0.145, -0.015), "smoother"),   # Baja centro concentrando clima
            (0.88, (0.00, -0.155, -0.020), "smooth"),
            (1.06, (0.00, -0.035, 0.085), "snap"),        # INVOCACION AL CIELO!
            (1.42, (0.00, -0.042, 0.080), "smooth"),
            (1.80, (0.00, -0.072, 0.025), "smoother"),
        ])
        hips_rot = eval_track(t, [
            (0.00, (7.0, -26.0, 0.0)),
            (0.40, (16.0, -6.0, 0.0), "smoother"),
            (0.88, (18.0, -4.0, 0.0), "smooth"),
            (1.06, (-12.0, 4.0, 0.0), "snap"),            # Pecho abierto invocando tormenta!
            (1.42, (-10.0, 4.0, 0.0), "smooth"),
            (1.80, (7.0, -26.0, 0.0), "smoother"),
        ])
        spine2_rot = eval_track(t, [
            (0.00, (4.0, 10.0, 0.0)),
            (0.40, (12.0, 0.0, 0.0), "smoother"),
            (0.88, (14.0, 0.0, 0.0), "smooth"),
            (1.06, (-10.0, 0.0, 0.0), "snap"),
            (1.42, (-8.0, 0.0, 0.0), "smooth"),
            (1.80, (4.0, 10.0, 0.0), "smoother"),
        ])
        # Brazos reunen energia al frente (separados del torso Z=0.46) -> apertura en V alta al cielo!
        l_hand = eval_track(t, [
            (0.00, (0.25, 1.00, 0.45)),
            (0.40, (0.14, 0.88, 0.48), "smoother"),       # Carga frontal frente al Log Pose
            (0.88, (0.14, 0.87, 0.48), "smooth"),
            (1.06, (0.52, 1.48, 0.16), "snap"),           # Brazo izq (Log Pose) al cielo abierto!
            (1.42, (0.50, 1.44, 0.16), "smooth"),
            (1.80, (0.25, 1.00, 0.45), "smoother"),
        ]) + np.array([vib, vib * 0.5, 0.0])
        r_hand = eval_track(t, [
            (0.00, (-0.26, 0.90, 0.34)),
            (0.40, (-0.14, 0.88, 0.48), "smoother"),      # Carga simetrica
            (0.88, (-0.14, 0.87, 0.48), "smooth"),
            (1.06, (-0.52, 1.48, 0.16), "snap"),          # Brazo der al cielo abierto!
            (1.42, (-0.50, 1.44, 0.16), "smooth"),
            (1.80, (-0.26, 0.90, 0.34), "smoother"),
        ]) + np.array([-vib, vib * 0.5, 0.0])
        l_pole = eval_track(t, [
            (0.00, (0.50, 0.80, 0.12)),
            (0.40, (0.44, 0.84, 0.24), "smooth"),
            (1.06, (0.60, 1.12, -0.06), "snap"),
            (1.80, (0.50, 0.80, 0.12), "smoother"),
        ])
        r_pole = eval_track(t, [
            (0.00, (-0.48, 0.72, -0.04)),
            (0.40, (-0.44, 0.84, 0.24), "smooth"),
            (1.06, (-0.60, 1.12, -0.06), "snap"),
            (1.80, (-0.48, 0.72, -0.04), "smoother"),
        ])
        return {
            "hips_offset": hips_off,
            "hips_rot":    hips_rot,
            "spine_rot":   (hips_rot[0] * 0.30, 0.0, 0.0),
            "spine1_rot":  (hips_rot[0] * 0.30, 0.0, 0.0),
            "spine2_rot":  spine2_rot,
            "head_look":   (-12.0 if 1.00 < t < 1.48 else 6.0, 0.0, 0.0),
            "l_shoulder":  (0.0, -6.0, 16.0 if 1.00 < t < 1.48 else 2.0),
            "r_shoulder":  (0.0,  6.0, -16.0 if 1.00 < t < 1.48 else -2.0),
            "l_leg": {
                "target": (0.22, yL, 0.18),
                "pole":   (0.30, 0.44, 0.72),
                "foot_yaw": 14.0,
                "foot_pitch": 0.0,
            },
            "r_leg": {
                "target": (-0.22, yR, -0.06),
                "pole":   (-0.30, 0.44, 0.42),
                "foot_yaw": -18.0,
                "foot_pitch": 0.0,
            },
            "l_arm": {"target": l_hand, "pole": l_pole, "twist": -14.0},
            "r_arm": {"target": r_hand, "pole": r_pole, "twist": 14.0},
            "ground_lock": True,
        }

    # ------------------------------------------------------------------
    # 7. Victoria Kunoichi (Salto Alegre + Mano Cintura + Log Pose Alto!) — 2.00s
    # ------------------------------------------------------------------
    def anim_victory_kunoichi(t: float, dur: float) -> dict:
        in_air = 0.56 <= t <= 1.02
        if in_air:
            u_air = (t - 0.56) / (1.02 - 0.56)
            jump_y = 0.16 * 4.0 * u_air * (1.0 - u_air)
        else:
            jump_y = 0.0

        hips_y = eval_track(t, [
            (0.00, -0.072),
            (0.36, -0.175, "smoother"),   # Agachada preparatoria
            (0.56, -0.055, "snap"),       # Salto alegre!
            (1.02, -0.055, "linear"),
            (1.14, -0.110, "snap"),       # Aterrizaje suave
            (1.36, -0.042, "back_out"),   # Pose erguida triunfal!
            (1.76, -0.046, "smooth"),
            (2.00, -0.072, "smoother"),
        ]) + jump_y

        hips_rot = eval_track(t, [
            (0.00, (7.0, -26.0, 0.0)),
            (0.36, (18.0, -14.0, 3.0), "smoother"),
            (0.80, (-10.0, 12.0, -4.0), "snap"),
            (1.36, (-4.0, -14.0, 4.0), "back_out"),   # Cadera ladeada confiada estilo Nami/Sakura!
            (1.76, (-4.0, -14.0, 4.0), "smooth"),
            (2.00, (7.0, -26.0, 0.0), "smoother"),
        ])
        spine2_rot = eval_track(t, [
            (0.00, (4.0, 10.0, 0.0)),
            (0.80, (-8.0, 8.0, -2.0), "snap"),
            (1.36, (-5.0, 12.0, -4.0), "back_out"),
            (1.76, (-5.0, 12.0, -4.0), "smooth"),
            (2.00, (4.0, 10.0, 0.0), "smoother"),
        ])
        # Brazo izquierdo (CON LOG POSE!): sube triunfal al cielo bien despejado del bob!
        l_hand = eval_track(t, [
            (0.00, (0.25, 1.00, 0.45)),
            (0.36, (0.34, 0.72, 0.16), "smoother"),
            (0.80, (0.54, 1.56, 0.16), "snap"),       # Log Pose al cielo en el salto!
            (1.36, (0.50, 1.48, 0.18), "back_out"),   # Pose victoria luciendo el Log Pose!
            (1.76, (0.50, 1.46, 0.18), "smooth"),
            (2.00, (0.25, 1.00, 0.45), "smoother"),
        ]) + np.array([0.0, jump_y * 0.75, 0.0])
        l_pole = eval_track(t, [
            (0.00, (0.50, 0.80, 0.12)),
            (0.80, (0.62, 1.16, -0.04), "snap"),
            (1.36, (0.60, 1.12, -0.04), "smooth"),
            (2.00, (0.50, 0.80, 0.12), "smoother"),
        ]) + np.array([0.0, jump_y * 0.75, 0.0])

        # Mano derecha: a la cintura orgullosa (despejada en X=-0.28 para 0 clipping con la cuerda/tunica!)
        r_hand = eval_track(t, [
            (0.00, (-0.26, 0.90, 0.34)),
            (0.36, (-0.36, 0.72, 0.12), "smoother"),
            (0.80, (-0.42, 0.94, 0.02), "snap"),
            (1.36, (-0.28, 0.79, 0.12), "back_out"),  # Mano en la cadera!
            (1.76, (-0.28, 0.79, 0.12), "smooth"),
            (2.00, (-0.26, 0.90, 0.34), "smoother"),
        ]) + np.array([0.0, jump_y * 0.75, 0.0])
        r_pole = eval_track(t, [
            (0.00, (-0.48, 0.72, -0.04)),
            (1.36, (-0.54, 0.84, -0.04), "smooth"),
            (2.00, (-0.48, 0.72, -0.04), "smoother"),
        ]) + np.array([0.0, jump_y * 0.75, 0.0])

        air_tuck = 0.18 * (jump_y / 0.16) if in_air else 0.0
        lf_pos = eval_track(t, [
            (0.00, (0.17, yL, 0.25)),
            (1.14, (0.18, yL, 0.16), "smooth"),
            (2.00, (0.17, yL, 0.25), "smoother"),
        ]) + np.array([0.0, air_tuck, 0.0])
        rf_pos = eval_track(t, [
            (0.00, (-0.23, yR, -0.13)),
            (1.14, (-0.20, yR, -0.04), "smooth"),
            (2.00, (-0.23, yR, -0.13), "smoother"),
        ]) + np.array([0.0, air_tuck * 0.85, 0.0])

        return {
            "hips_offset": (0.0, hips_y, 0.02),
            "hips_rot":    hips_rot,
            "spine_rot":   (hips_rot[0] * 0.30, spine2_rot[1] * 0.35, 0.0),
            "spine1_rot":  (hips_rot[0] * 0.30, spine2_rot[1] * 0.55, 0.0),
            "spine2_rot":  spine2_rot,
            "head_look":   (-4.0 if 0.72 < t < 1.82 else 4.0, -4.0 if 1.20 < t < 1.82 else 2.0, 5.0 if 1.20 < t < 1.82 else 0.0),
            "l_shoulder":  (0.0, -6.0, 16.0 if 0.68 < t < 1.82 else 2.0),
            "r_shoulder":  (0.0,  4.0, -2.0),
            "l_leg": {
                "target": lf_pos,
                "pole":   (0.32, 0.42 + air_tuck, 0.72),
                "foot_yaw": 16.0,
                "foot_pitch": 26.0 * (jump_y / 0.16) if in_air else 0.0,
            },
            "r_leg": {
                "target": rf_pos,
                "pole":   (-0.34, 0.42 + air_tuck, 0.36),
                "foot_yaw": -20.0,
                "foot_pitch": 22.0 * (jump_y / 0.16) if in_air else 0.0,
            },
            "l_arm": {"target": l_hand, "pole": l_pole, "twist": -14.0},
            "r_arm": {"target": r_hand, "pole": r_pole, "twist": 14.0},
            "ground_lock": not in_air,
        }

    return [
        sample_clip("Guardia Kunoichi",            1.60, anim_idle),
        sample_clip("Sprint Shinobi",              0.56, anim_naruto_run),
        sample_clip("Combo Puno-Patada 1-2-3",     1.50, anim_combo_123),
        sample_clip("Shannaro! (Impacto Suelo)",   1.70, anim_shannaro),
        sample_clip("Patada Tornado 360",          1.30, anim_tornado_kick),
        sample_clip("Clima-Tempo (Tormenta)",      1.80, anim_clima_tempo),
        sample_clip("Victoria Kunoichi",           2.00, anim_victory_kunoichi),
    ]


# ---------------------------------------------------------------------------
# Empaquetado glTF 2.0 (.glb)
# ---------------------------------------------------------------------------

def build_animated_glb(rig_data: dict, out_glb: Path) -> None:
    t0 = time.time()
    V = rig_data["V"]
    N = rig_data["N"]
    UV = rig_data["UV"]
    F = rig_data["F"]
    J = rig_data["J"]
    W = rig_data["W"]
    joint_names = rig_data["joint_names"]
    short_names = rig_data["short_names"]
    parent_joint = rig_data["parent_joint"]
    P_apose = rig_data["P_apose"].astype(np.float32)
    n_j = len(joint_names)

    children_map: dict[int, list[int]] = {i: [] for i in range(n_j)}
    root_joints = []
    for ji in range(n_j):
        p = parent_joint[ji]
        if p is None:
            root_joints.append(ji)
        else:
            children_map[p].append(ji)

    nodes = []
    for ji in range(n_j):
        p = parent_joint[ji]
        t_local = P_apose[ji] if p is None else (P_apose[ji] - P_apose[p])
        node = {
            "name": joint_names[ji],
            "translation": [float(t_local[0]), float(t_local[1]), float(t_local[2])],
            "rotation": [0.0, 0.0, 0.0, 1.0],
        }
        if children_map[ji]:
            node["children"] = children_map[ji]
        nodes.append(node)

    mesh_node_idx = n_j
    nodes.append({"name": "SakumiMesh", "mesh": 0, "skin": 0})
    armature_node_idx = n_j + 1
    nodes.append({"name": "Armature", "children": [mesh_node_idx] + root_joints})

    IBM = np.zeros((n_j, 4, 4), dtype=np.float32)
    for ji in range(n_j):
        M = np.eye(4, dtype=np.float32)
        M[:3, 3] = -P_apose[ji]
        IBM[ji] = M.T

    buf = bytearray()
    buffer_views: list[dict] = []
    accessors: list[dict] = []

    def add_bv(raw: bytes, target: int | None = None) -> int:
        while len(buf) % 4 != 0:
            buf.append(0)
        off = len(buf)
        buf.extend(raw)
        bv = {"buffer": 0, "byteOffset": off, "byteLength": len(raw)}
        if target is not None:
            bv["target"] = target
        buffer_views.append(bv)
        return len(buffer_views) - 1

    def add_acc(arr: np.ndarray, comp_type: int, acc_type: str, target: int | None = None, with_minmax: bool = False) -> int:
        bv_idx = add_bv(np.ascontiguousarray(arr).tobytes(), target=target)
        acc: dict = {
            "bufferView": bv_idx,
            "componentType": comp_type,
            "count": int(len(arr)),
            "type": acc_type,
        }
        if with_minmax:
            if arr.ndim == 1:
                acc["min"] = [float(arr.min())]
                acc["max"] = [float(arr.max())]
            else:
                acc["min"] = arr.min(axis=0).astype(float).tolist()
                acc["max"] = arr.max(axis=0).astype(float).tolist()
        accessors.append(acc)
        return len(accessors) - 1

    acc_pos = add_acc(V, 5126, "VEC3", target=34962, with_minmax=True)
    acc_nrm = add_acc(N, 5126, "VEC3", target=34962)
    acc_uv = add_acc(UV, 5126, "VEC2", target=34962)
    acc_j = add_acc(J, 5121, "VEC4", target=34962)
    acc_w = add_acc(W, 5126, "VEC4", target=34962)
    acc_idx = add_acc(F.ravel(), 5125, "SCALAR", target=34963)
    acc_ibm = add_acc(IBM.reshape(n_j, 16), 5126, "MAT4")

    new_images = []
    for idx_im, raw_im in enumerate(rig_data["img_bytes"]):
        bv_im = add_bv(raw_im)
        new_images.append({"bufferView": bv_im, "mimeType": "image/png", "name": f"Image_{idx_im}"})

    # Generar los 7 clips biomecanicos a 30 FPS
    rig = BiomechRig(short_names, parent_joint, rig_data["P_apose"])
    clips = build_anime_fighting_clips(rig)
    animations_out = []

    for clip in clips:
        times = clip["times"]
        R_seq = clip["R_seq"]  # (T, n_j, 3, 3)
        T_seq = clip["T_seq"]  # (T, n_j, 3)
        acc_time = add_acc(times, 5126, "SCALAR", with_minmax=True)
        samplers = []
        channels = []

        for ji in range(n_j):
            # Canal de traslacion solo si cambia respecto a bind (Hips, y RightForeArm/RightHand en Gomu Gomu!)
            t_arr = T_seq[:, ji, :].astype(np.float32)
            bind_t = rig.local_bind_t[ji].astype(np.float32)
            if float(np.abs(t_arr - bind_t[None, :]).max()) > 1e-4 or ji == rig.idx["Hips"]:
                acc_t = add_acc(t_arr, 5126, "VEC3")
                samplers.append({"input": acc_time, "interpolation": "LINEAR", "output": acc_t})
                channels.append({"sampler": len(samplers) - 1, "target": {"node": ji, "path": "translation"}})

            # Canal de rotacion solo si rota >0.1 deg respecto a identidad
            quats = []
            max_rot = 0.0
            for ti in range(len(times)):
                q = mat3_to_quat(R_seq[ti, ji])
                if quats and float(np.dot(q, quats[-1])) < 0.0:
                    q = -q
                max_rot = max(max_rot, 1.0 - abs(float(q[3])))
                quats.append(q)
            if max_rot > 1e-6:
                acc_q = add_acc(np.stack(quats, axis=0).astype(np.float32), 5126, "VEC4")
                samplers.append({"input": acc_time, "interpolation": "LINEAR", "output": acc_q})
                channels.append({"sampler": len(samplers) - 1, "target": {"node": ji, "path": "rotation"}})

        animations_out.append({
            "name": clip["name"],
            "channels": channels,
            "samplers": samplers,
        })

    while len(buf) % 4 != 0:
        buf.append(0)

    out_gltf = {
        "asset": {"version": "2.0", "generator": "sakumi-biomech-30fps-animator"},
        "scene": 0,
        "scenes": [{"name": "Scene", "nodes": [armature_node_idx]}],
        "nodes": nodes,
        "materials": rig_data["materials"],
        "textures": rig_data["textures"],
        "samplers": rig_data["samplers"],
        "images": new_images,
        "meshes": [
            {
                "name": "SakumiSkinnedMesh",
                "primitives": [
                    {
                        "attributes": {
                            "POSITION": acc_pos,
                            "NORMAL": acc_nrm,
                            "TEXCOORD_0": acc_uv,
                            "JOINTS_0": acc_j,
                            "WEIGHTS_0": acc_w,
                        },
                        "indices": acc_idx,
                        "material": 0,
                    }
                ],
            }
        ],
        "skins": [
            {
                "name": "MixamoArmature",
                "inverseBindMatrices": acc_ibm,
                "joints": list(range(n_j)),
            }
        ],
        "animations": animations_out,
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(buf)}],
    }

    json_bytes = json.dumps(out_gltf, separators=(",", ":")).encode("utf-8")
    while len(json_bytes) % 4 != 0:
        json_bytes += b" "

    total_len = 12 + 8 + len(json_bytes) + 8 + len(buf)
    header = struct.pack("<4sII", b"glTF", 2, total_len)
    chunk0 = struct.pack("<II", len(json_bytes), 0x4E4F534A) + json_bytes
    chunk1 = struct.pack("<II", len(buf), 0x004E4942) + bytes(buf)

    out_glb.parent.mkdir(parents=True, exist_ok=True)
    out_glb.write_bytes(header + chunk0 + chunk1)
    print(
        f"OK GLB anime 30fps generado en {time.time() - t0:.2f}s: {out_glb} ({out_glb.stat().st_size / 1024:.1f} KB) | "
        f"verts={len(V)} tris={len(F)} bones={n_j} clips={len(animations_out)}"
    )


def autorig_via_space(input_glb: Path, tmp_rigged: Path) -> Path:
    from gradio_client import Client, handle_file

    print("Conectando a Upsampler/Make-It-Animatable (/rig)...", flush=True)
    client = Client("Upsampler/Make-It-Animatable", verbose=False)
    res = client.predict(
        model_file=handle_file(str(input_glb)),
        rest_pose="As it stands",
        fingers=False,
        api_name="/rig",
    )
    glb_src = res[0] if isinstance(res, (list, tuple)) else res
    if isinstance(glb_src, dict):
        glb_src = glb_src.get("path") or glb_src.get("value")
    tmp_rigged.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(glb_src, tmp_rigged)
    print(f"OK Auto-rig recibido: {tmp_rigged} ({tmp_rigged.stat().st_size / 1024:.1f} KB)")
    return tmp_rigged


def main() -> int:
    ap = argparse.ArgumentParser(description="Transfiere rig IA sobre GLB pristino A-Pose + 7 animaciones anime 30fps")
    ap.add_argument("--pristine-glb", type=Path, required=True, help="GLB PBR original intacto (A-Pose)")
    ap.add_argument("--rigged-glb", type=Path, help="GLB riggeado de Make-It-Animatable (si ya se descargo)")
    ap.add_argument("--out", type=Path, required=True, help="GLB animado de salida")
    ap.add_argument("--mixamo-zip", type=Path, help="Opcional: exportar tambien .zip (OBJ+MTL+albedo) para Mixamo")
    args = ap.parse_args()

    pristine = args.pristine_glb.resolve()
    if args.rigged_glb:
        rig_path = args.rigged_glb.resolve()
    else:
        rig_path = args.out.resolve().with_suffix(".raw-rig.glb")
        autorig_via_space(pristine, rig_path)

    rig_data = transfer_rig_to_pristine(pristine, rig_path)
    build_animated_glb(rig_data, args.out.resolve())
    if args.mixamo_zip:
        import zipfile
        out_zip = args.mixamo_zip.resolve()
        stem = pristine.stem
        tex_name = f"{stem}-albedo.png"
        mtl_name = f"{stem}.mtl"
        obj_name = f"{stem}.obj"
        mtl_text = (
            f"newmtl {stem}_Mat\nKd 1.0 1.0 1.0\nKa 0.0 0.0 0.0\nKs 0.0 0.0 0.0\n"
            f"d 1.0\nillum 2\nmap_Kd {tex_name}\n"
        )
        V, N, UV, F = rig_data["V"], rig_data["N"], rig_data["UV"], rig_data["F"]
        lines = [f"mtllib {mtl_name}", f"o {stem}", f"usemtl {stem}_Mat"]
        lines.extend(f"v {p[0]:.6f} {p[1]:.6f} {p[2]:.6f}" for p in V)
        lines.extend(f"vt {uv[0]:.6f} {1.0 - uv[1]:.6f}" for uv in UV)
        lines.extend(f"vn {n[0]:.6f} {n[1]:.6f} {n[2]:.6f}" for n in N)
        for a, b, c in F.reshape(-1, 3):
            ia, ib, ic = int(a) + 1, int(b) + 1, int(c) + 1
            lines.append(f"f {ia}/{ia}/{ia} {ib}/{ib}/{ib} {ic}/{ic}/{ic}")
        with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(obj_name, "\n".join(lines) + "\n")
            zf.writestr(mtl_name, mtl_text)
            zf.writestr(tex_name, rig_data["img_bytes"][0])
        print(f"OK Mixamo ZIP generado: {out_zip} ({out_zip.stat().st_size / 1024:.1f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
