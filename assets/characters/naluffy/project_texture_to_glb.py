"""Bake multi-vista (5 camaras con Z-buffer) + xatlas UV + PBR sobre la malla Hunyuan3D -> .glb.

Usa 5 vistas ortograficas alineadas (front, back, right, left, top):
  - Desempaquetado UV real sin solapamientos con xatlas (2048x2048).
  - Suavizado Taubin localizado en las mejillas para limpiar bultos de bigotes sin encoger volumen.
  - Z-buffer por camara + mezcla ponderada por normal (cos^4) para eliminar estiramientos laterales.
  - Reglas geometricas en espacio inclinado del sombrero (22.7 deg) para ala 100% paja (arriba y abajo)
    y cinta roja nitida 360 deg sin ningun sangrado rojo sobre el ala.
  - Mapa PBR metallicRoughness (placa metalica brillante, botones dorados, ojos con reflejo, paja/ropa mate).
  - Dilatacion de costuras UV (14px) para cero lineas en mipmaps.

Uso:
    python assets/experimental/naluffy-3d/project_texture_to_glb.py
"""

from __future__ import annotations

import argparse
import io
import json
import struct
import time
import zipfile
from collections import deque
from pathlib import Path

import numpy as np
import xatlas
from PIL import Image


def load_obj(path: Path) -> tuple[np.ndarray, np.ndarray]:
    verts = []
    faces = []
    for line in path.read_text(errors="ignore").splitlines():
        if line.startswith("v "):
            p = line.split()
            verts.append([float(p[1]), float(p[2]), float(p[3])])
        elif line.startswith("f "):
            toks = line.split()[1:]
            idx = [int(t.split("/")[0]) - 1 for t in toks]
            for i in range(1, len(idx) - 1):
                faces.append([idx[0], idx[i], idx[i + 1]])
    return np.array(verts, dtype=np.float32), np.array(faces, dtype=np.int32)


def compute_smooth_normals(V: np.ndarray, F: np.ndarray) -> np.ndarray:
    v0, v1, v2 = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    vn = np.zeros_like(V)
    np.add.at(vn, F[:, 0], fn)
    np.add.at(vn, F[:, 1], fn)
    np.add.at(vn, F[:, 2], fn)
    vn /= np.linalg.norm(vn, axis=1, keepdims=True) + 1e-8
    return vn


def taubin_smooth_cheeks(V: np.ndarray, F: np.ndarray, iters: int = 10) -> np.ndarray:
    """Elimina 100% las puas/bultos 3D de los bigotes en las mejillas proyectandolas sobre
    su superficie curva limpia (ajuste IRLS robusto en coordenadas esfericas) + relajacion
    tangencial en superficie. Mantiene intactos ojos, nariz, labios, menton y orejas."""
    V_out = V.copy()
    center = np.array([0.0, 1.375, 0.045], dtype=np.float32)
    rel = V - center[None, :]
    r = np.linalg.norm(rel, axis=1)
    dirs = rel / (r[:, None] + 1e-8)

    ax = np.abs(V[:, 0])
    # Region de ajuste ligeramente mas amplia para anclar la curvatura natural de la mejilla
    fit_region = (ax >= 0.11) & (ax <= 0.28) & (V[:, 1] >= 1.27) & (V[:, 1] <= 1.445) & (V[:, 2] >= 0.10)
    # Mascara suave solo sobre la zona exacta de bigotes (Y=1.285..1.432 en malla de altura 1.964)
    wx = np.clip((ax - 0.130) / 0.025, 0.0, 1.0) * np.clip((0.285 - ax) / 0.025, 0.0, 1.0)
    wy = np.clip((V[:, 1] - 1.285) / 0.022, 0.0, 1.0) * np.clip((1.432 - V[:, 1]) / 0.018, 0.0, 1.0)
    wz = np.clip((V[:, 2] - 0.105) / 0.025, 0.0, 1.0)
    weight = (wx * wy * wz).astype(np.float32)

    active = np.where(weight > 0.005)[0]
    if len(active) == 0:
        return V_out

    def design(uu: np.ndarray, vv: np.ndarray) -> np.ndarray:
        return np.column_stack([
            np.ones_like(uu), uu, vv,
            uu ** 2, uu * vv, vv ** 2,
            uu ** 3, (uu ** 2) * vv, uu * (vv ** 2), vv ** 3,
        ])

    coefs: dict[float, np.ndarray] = {}
    for side in (-1.0, 1.0):
        ms_fit = fit_region & (V[:, 0] * side > 0)
        u = np.arctan2(rel[:, 0] * side, rel[:, 2])
        v = np.arcsin(np.clip(dirs[:, 1], -1.0, 1.0))

        A = design(u[ms_fit], v[ms_fit])
        y_r = r[ms_fit]
        # IRLS asimetrico: penaliza rapido outliers hacia afuera (puas de bigotes)
        w_irls = np.ones_like(y_r)
        coef = np.zeros(A.shape[1], dtype=np.float64)
        for _ in range(12):
            Aw = A * w_irls[:, None]
            coef, *_ = np.linalg.lstsq(Aw, y_r * w_irls, rcond=None)
            res = y_r - A @ coef
            scale = np.where(res > 0, 0.0025, 0.006)
            w_irls = 1.0 / (1.0 + (res / scale) ** 2)
        coefs[side] = coef

        ms_apply = (weight > 0.005) & (V[:, 0] * side > 0)
        r_target = design(u[ms_apply], v[ms_apply]) @ coef
        r_new = r[ms_apply] * (1.0 - weight[ms_apply]) + r_target * weight[ms_apply]
        V_out[ms_apply] = center[None, :] + dirs[ms_apply] * r_new[:, None]

    # Relajacion tangencial sobre la superficie limpia (desapila triangulos del tallo sin hundirlos)
    nbrs: dict[int, set[int]] = {int(i): set() for i in active}
    active_set = set(int(i) for i in active)
    for a, b, c in F:
        ia, ib, ic = int(a), int(b), int(c)
        if ia in active_set:
            nbrs[ia].add(ib); nbrs[ia].add(ic)
        if ib in active_set:
            nbrs[ib].add(ia); nbrs[ib].add(ic)
        if ic in active_set:
            nbrs[ic].add(ia); nbrs[ic].add(ib)

    for _ in range(iters):
        V_prev = V_out.copy()
        for i in active:
            ns = list(nbrs[int(i)])
            if ns:
                V_out[i] = V_prev[i] + (0.35 * weight[i]) * (V_prev[ns].mean(axis=0) - V_prev[i])
        # Re-proyectar tangencialmente sobre la superficie suave IRLS para cero hoyuelos
        rel_cur = V_out - center[None, :]
        r_cur = np.linalg.norm(rel_cur, axis=1)
        dirs_cur = rel_cur / (r_cur[:, None] + 1e-8)
        for side in (-1.0, 1.0):
            ms_apply = (weight > 0.005) & (V[:, 0] * side > 0)
            u_c = np.arctan2(rel_cur[ms_apply, 0] * side, rel_cur[ms_apply, 2])
            v_c = np.arcsin(np.clip(dirs_cur[ms_apply, 1], -1.0, 1.0))
            r_t = design(u_c, v_c) @ coefs[side]
            r_mix = r_cur[ms_apply] * (1.0 - weight[ms_apply]) + r_t * weight[ms_apply]
            V_out[ms_apply] = center[None, :] + dirs_cur[ms_apply] * r_mix[:, None]

    return V_out


def extract_fg_mask(img_rgb: np.ndarray, white_thr: int = 242) -> np.ndarray:
    """BFS desde bordes para separar fondo blanco puro sin comerse ojos/puños blancos."""
    h, w, _ = img_rgb.shape
    is_white = (
        (img_rgb[:, :, 0] >= white_thr)
        & (img_rgb[:, :, 1] >= white_thr)
        & (img_rgb[:, :, 2] >= white_thr)
    )
    bg = np.zeros((h, w), dtype=bool)
    q: deque[tuple[int, int]] = deque()
    for x in range(w):
        if is_white[0, x]:
            bg[0, x] = True; q.append((0, x))
        if is_white[h - 1, x]:
            bg[h - 1, x] = True; q.append((h - 1, x))
    for y in range(h):
        if is_white[y, 0] and not bg[y, 0]:
            bg[y, 0] = True; q.append((y, 0))
        if is_white[y, w - 1] and not bg[y, w - 1]:
            bg[y, w - 1] = True; q.append((y, w - 1))
    while q:
        y, x = q.popleft()
        for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
            if 0 <= ny < h and 0 <= nx < w and not bg[ny, nx] and is_white[ny, nx]:
                bg[ny, nx] = True
                q.append((ny, nx))
    return ~bg


def dilate_image_rgb(rgb: np.ndarray, valid_mask: np.ndarray, iters: int) -> np.ndarray:
    """Dilata colores validos hacia pixeles vacios (sangrado anti-costuras y anti-halo blanco)."""
    h, w, c = rgb.shape
    filled = rgb.copy()
    valid = valid_mask.copy()
    for _ in range(iters):
        if valid.all():
            break
        acc = np.zeros((h, w, c), dtype=np.int32)
        cnt = np.zeros((h, w), dtype=np.int32)
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            sy0, sy1 = max(0, -dy), h - max(0, dy)
            sx0, sx1 = max(0, -dx), w - max(0, dx)
            ty0, ty1 = max(0, dy), h - max(0, -dy)
            tx0, tx1 = max(0, dx), w - max(0, -dx)
            v = valid[sy0:sy1, sx0:sx1]
            acc[ty0:ty1, tx0:tx1] += filled[sy0:sy1, sx0:sx1] * v[:, :, None]
            cnt[ty0:ty1, tx0:tx1] += v
        grow = (~valid) & (cnt > 0)
        if not grow.any():
            break
        filled[grow] = (acc[grow] // cnt[grow, None]).astype(np.uint8)
        valid[grow] = True
    return filled


def erode_mask(mask: np.ndarray, iters: int) -> np.ndarray:
    m = mask.copy()
    for _ in range(iters):
        n = m.copy()
        n[1:, :] &= m[:-1, :]
        n[:-1, :] &= m[1:, :]
        n[:, 1:] &= m[:, :-1]
        n[:, :-1] &= m[:, 1:]
        m = n
    return m


def refine_bbox_by_silhouette(
    fg: np.ndarray,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    zbuf: np.ndarray,
) -> tuple[float, float, float, float, float]:
    """Ajuste fino de (x0, y0, x1, y1) maximizando IoU contra la silueta exacta del Z-buffer 3D."""
    # Downsample zbuf mask a 256x256 para busqueda instantanea (<40ms por camara)
    s = 256
    m_z = (zbuf > -1e8).astype(np.uint8)
    m_z = np.array(Image.fromarray(m_z * 255).resize((s, s), Image.Resampling.NEAREST)) > 128
    h_img, w_img = fg.shape
    u_grid = np.linspace(0.0, 1.0, s, dtype=np.float32)[None, :]
    v_grid = np.linspace(0.0, 1.0, s, dtype=np.float32)[:, None]

    def eval_iou(bx0: float, by0: float, bx1: float, by1: float) -> float:
        if bx1 <= bx0 + 16 or by1 <= by0 + 16:
            return 0.0
        ix = np.clip(np.round(bx0 + u_grid * (bx1 - bx0)).astype(np.int32), 0, w_img - 1)
        iy = np.clip(np.round(by0 + v_grid * (by1 - by0)).astype(np.int32), 0, h_img - 1)
        m_p = fg[iy, ix]
        inter = int((m_p & m_z).sum())
        union = int((m_p | m_z).sum())
        return inter / max(union, 1)

    best = [float(x0), float(y0), float(x1), float(y1)]
    best_iou = eval_iou(*best)
    for step in (6.0, 3.0, 1.5, 0.75):
        improved = True
        while improved:
            improved = False
            # Probar traslaciones y ajustes de borde individuales
            candidates = [
                (best[0] + step, best[1], best[2] + step, best[3]),
                (best[0] - step, best[1], best[2] - step, best[3]),
                (best[0], best[1] + step, best[2], best[3] + step),
                (best[0], best[1] - step, best[2], best[3] - step),
                (best[0] + step, best[1], best[2], best[3]),
                (best[0] - step, best[1], best[2], best[3]),
                (best[0], best[1], best[2] + step, best[3]),
                (best[0], best[1], best[2] - step, best[3]),
                (best[0], best[1] + step, best[2], best[3]),
                (best[0], best[1] - step, best[2], best[3]),
                (best[0], best[1], best[2], best[3] + step),
                (best[0], best[1], best[2], best[3] - step),
            ]
            for cand in candidates:
                iou = eval_iou(*cand)
                if iou > best_iou + 1e-5:
                    best_iou = iou
                    best = list(cand)
                    improved = True
    return best[0], best[1], best[2], best[3], best_iou


def rasterize_zbuffer(
    V: np.ndarray,
    F: np.ndarray,
    u_axis: np.ndarray,
    v_axis: np.ndarray,
    d_axis: np.ndarray,
    z_size: int = 768,
) -> tuple[np.ndarray, float, float, float, float]:
    """Rasteriza el Z-buffer exacto (profundidad maxima por pixel) para una camara ortografica."""
    U = V @ u_axis
    W = V @ v_axis
    D = V @ d_axis
    u_min, u_max = float(U.min()), float(U.max())
    v_min, v_max = float(W.min()), float(W.max())
    du = max(u_max - u_min, 1e-6)
    dv = max(v_max - v_min, 1e-6)

    px = (U - u_min) / du * (z_size - 1)
    py = (v_max - W) / dv * (z_size - 1)

    zbuf = np.full((z_size, z_size), -1e9, dtype=np.float32)

    p0x, p0y, d0 = px[F[:, 0]], py[F[:, 0]], D[F[:, 0]]
    p1x, p1y, d1 = px[F[:, 1]], py[F[:, 1]], D[F[:, 1]]
    p2x, p2y, d2 = px[F[:, 2]], py[F[:, 2]], D[F[:, 2]]

    x0s = np.maximum(0, np.floor(np.minimum(np.minimum(p0x, p1x), p2x)).astype(np.int32))
    x1s = np.minimum(z_size - 1, np.ceil(np.maximum(np.maximum(p0x, p1x), p2x)).astype(np.int32))
    y0s = np.maximum(0, np.floor(np.minimum(np.minimum(p0y, p1y), p2y)).astype(np.int32))
    y1s = np.minimum(z_size - 1, np.ceil(np.maximum(np.maximum(p0y, p1y), p2y)).astype(np.int32))

    denom = (p1y - p2y) * (p0x - p2x) + (p2x - p1x) * (p0y - p2y)
    valid_tri = np.abs(denom) > 1e-6

    gx_full = np.arange(z_size, dtype=np.float32)
    gy_full = np.arange(z_size, dtype=np.float32)

    for i in np.where(valid_tri)[0]:
        xa, xb = int(x0s[i]), int(x1s[i])
        ya, yb = int(y0s[i]), int(y1s[i])
        if xb < xa or yb < ya:
            continue
        xs = gx_full[xa : xb + 1][None, :]
        ys = gy_full[ya : yb + 1][:, None]
        inv_d = 1.0 / denom[i]
        w0 = ((p1y[i] - p2y[i]) * (xs - p2x[i]) + (p2x[i] - p1x[i]) * (ys - p2y[i])) * inv_d
        w1 = ((p2y[i] - p0y[i]) * (xs - p2x[i]) + (p0x[i] - p2x[i]) * (ys - p2y[i])) * inv_d
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -1e-3) & (w1 >= -1e-3) & (w2 >= -1e-3)
        if not inside.any():
            continue
        depth = w0 * d0[i] + w1 * d1[i] + w2 * d2[i]
        sub = zbuf[ya : yb + 1, xa : xb + 1]
        upd = inside & (depth > sub)
        sub[upd] = depth[upd]

    return zbuf, u_min, u_max, v_min, v_max


def rasterize_uv_gbuffer(
    pos_uv: np.ndarray,
    nrm_uv: np.ndarray,
    uvs: np.ndarray,
    F_uv: np.ndarray,
    atlas_size: int = 2048,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Rasteriza posiciones 3D y normales 3D en el atlas UV (glTF: v=0 arriba, v=1 abajo)."""
    pos_map = np.zeros((atlas_size, atlas_size, 3), dtype=np.float32)
    nrm_map = np.zeros((atlas_size, atlas_size, 3), dtype=np.float32)
    valid = np.zeros((atlas_size, atlas_size), dtype=bool)

    px = uvs[:, 0] * (atlas_size - 1)
    py = uvs[:, 1] * (atlas_size - 1)

    i0, i1, i2 = F_uv[:, 0], F_uv[:, 1], F_uv[:, 2]
    p0x, p0y = px[i0], py[i0]
    p1x, p1y = px[i1], py[i1]
    p2x, p2y = px[i2], py[i2]

    x0s = np.maximum(0, np.floor(np.minimum(np.minimum(p0x, p1x), p2x)).astype(np.int32))
    x1s = np.minimum(atlas_size - 1, np.ceil(np.maximum(np.maximum(p0x, p1x), p2x)).astype(np.int32))
    y0s = np.maximum(0, np.floor(np.minimum(np.minimum(p0y, p1y), p2y)).astype(np.int32))
    y1s = np.minimum(atlas_size - 1, np.ceil(np.maximum(np.maximum(p0y, p1y), p2y)).astype(np.int32))

    denom = (p1y - p2y) * (p0x - p2x) + (p2x - p1x) * (p0y - p2y)
    valid_tri = np.abs(denom) > 1e-6

    gx_full = np.arange(atlas_size, dtype=np.float32)
    gy_full = np.arange(atlas_size, dtype=np.float32)

    for t in np.where(valid_tri)[0]:
        xa, xb = int(x0s[t]), int(x1s[t])
        ya, yb = int(y0s[t]), int(y1s[t])
        if xb < xa or yb < ya:
            continue
        xs = gx_full[xa : xb + 1][None, :]
        ys = gy_full[ya : yb + 1][:, None]
        inv_d = 1.0 / denom[t]
        w0 = ((p1y[t] - p2y[t]) * (xs - p2x[t]) + (p2x[t] - p1x[t]) * (ys - p2y[t])) * inv_d
        w1 = ((p2y[t] - p0y[t]) * (xs - p2x[t]) + (p0x[t] - p2x[t]) * (ys - p2y[t])) * inv_d
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -0.02) & (w1 >= -0.02) & (w2 >= -0.02)
        if not inside.any():
            continue
        iy, ix = np.where(inside)
        b0 = np.clip(w0[iy, ix], 0.0, 1.0)
        b1 = np.clip(w1[iy, ix], 0.0, 1.0)
        b2 = np.clip(w2[iy, ix], 0.0, 1.0)
        bsum = b0 + b1 + b2 + 1e-8
        b0 /= bsum; b1 /= bsum; b2 /= bsum

        P_interp = b0[:, None] * pos_uv[i0[t]] + b1[:, None] * pos_uv[i1[t]] + b2[:, None] * pos_uv[i2[t]]
        N_interp = b0[:, None] * nrm_uv[i0[t]] + b1[:, None] * nrm_uv[i1[t]] + b2[:, None] * nrm_uv[i2[t]]
        N_interp /= np.linalg.norm(N_interp, axis=1, keepdims=True) + 1e-8

        gy = ya + iy
        gx = xa + ix
        pos_map[gy, gx] = P_interp
        nrm_map[gy, gx] = N_interp
        valid[gy, gx] = True

    return pos_map, nrm_map, valid


def bilinear_sample(img: np.ndarray, fx: np.ndarray, fy: np.ndarray) -> np.ndarray:
    """Muestreo bilineal vectorizado sobre imagen (H, W, 3) float32/uint8."""
    h, w, _ = img.shape
    fx = np.clip(fx, 0.0, w - 1.001)
    fy = np.clip(fy, 0.0, h - 1.001)
    x0 = fx.astype(np.int32)
    y0 = fy.astype(np.int32)
    x1 = np.minimum(x0 + 1, w - 1)
    y1 = np.minimum(y0 + 1, h - 1)
    dx = (fx - x0)[:, None]
    dy = (fy - y0)[:, None]
    c00 = img[y0, x0].astype(np.float32)
    c10 = img[y0, x1].astype(np.float32)
    c01 = img[y1, x0].astype(np.float32)
    c11 = img[y1, x1].astype(np.float32)
    return (c00 * (1.0 - dx) + c10 * dx) * (1.0 - dy) + (c01 * (1.0 - dx) + c11 * dx) * dy


def fit_hat_frame(V: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Ajusta el plano inclinado exacto del ala del sombrero (~22.7 deg) mediante SVD."""
    r_xz = np.hypot(V[:, 0], V[:, 2])
    rim_pts = V[(V[:, 1] > 1.40) & (r_xz > 0.42)]
    c_rim = rim_pts.mean(axis=0).astype(np.float32)
    _, _, vh = np.linalg.svd(rim_pts - c_rim)
    e_y = vh[-1].astype(np.float32)
    if e_y[1] < 0:
        e_y = -e_y
    e_x = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    e_x -= np.dot(e_x, e_y) * e_y
    e_x /= np.linalg.norm(e_x)
    e_z = np.cross(e_x, e_y)
    e_z /= np.linalg.norm(e_z)
    if e_z[2] < 0:
        e_z = -e_z
    return c_rim, e_x, e_y, e_z


def build_glb_pbr(
    positions: np.ndarray,
    normals: np.ndarray,
    uvs: np.ndarray,
    indices: np.ndarray,
    albedo_png: bytes,
    mr_png: bytes,
    out_glb: Path,
) -> None:
    """Empaqueta geometria + albedo PNG + metallicRoughness PNG en glTF 2.0 Binary (.glb)."""
    pos_bytes = positions.astype(np.float32).tobytes()
    nrm_bytes = normals.astype(np.float32).tobytes()
    uv_bytes = uvs.astype(np.float32).tobytes()
    idx_bytes = indices.astype(np.uint32).tobytes()

    def pad4(b: bytes) -> bytes:
        rem = len(b) % 4
        return b if rem == 0 else b + b"\x00" * (4 - rem)

    chunks = [pos_bytes, nrm_bytes, uv_bytes, idx_bytes, albedo_png, mr_png]
    offsets = []
    lengths = []
    buf = bytearray()
    for ch in chunks:
        offsets.append(len(buf))
        lengths.append(len(ch))
        buf.extend(pad4(ch))

    pmin = positions.min(axis=0).astype(float).tolist()
    pmax = positions.max(axis=0).astype(float).tolist()

    gltf = {
        "asset": {"version": "2.0", "generator": "naluffy-multiview-xatlas-pbr-glb"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": "Naluffy_Hunyuan3D_PBR"}],
        "meshes": [
            {
                "name": "NaluffyMesh",
                "primitives": [
                    {
                        "attributes": {
                            "POSITION": 0,
                            "NORMAL": 1,
                            "TEXCOORD_0": 2,
                        },
                        "indices": 3,
                        "material": 0,
                    }
                ],
            }
        ],
        "materials": [
            {
                "name": "NaluffyPBR",
                "pbrMetallicRoughness": {
                    "baseColorTexture": {"index": 0},
                    "metallicRoughnessTexture": {"index": 1},
                    "metallicFactor": 1.0,
                    "roughnessFactor": 1.0,
                },
            }
        ],
        "textures": [
            {"sampler": 0, "source": 0},
            {"sampler": 0, "source": 1},
        ],
        "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071}],
        "images": [
            {"bufferView": 4, "mimeType": "image/png"},
            {"bufferView": 5, "mimeType": "image/png"},
        ],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": int(len(positions)),
                "type": "VEC3",
                "min": pmin,
                "max": pmax,
            },
            {
                "bufferView": 1,
                "componentType": 5126,
                "count": int(len(normals)),
                "type": "VEC3",
            },
            {
                "bufferView": 2,
                "componentType": 5126,
                "count": int(len(uvs)),
                "type": "VEC2",
            },
            {
                "bufferView": 3,
                "componentType": 5125,
                "count": int(len(indices)),
                "type": "SCALAR",
            },
        ],
        "bufferViews": [
            {"buffer": 0, "byteOffset": offsets[0], "byteLength": lengths[0], "target": 34962},
            {"buffer": 0, "byteOffset": offsets[1], "byteLength": lengths[1], "target": 34962},
            {"buffer": 0, "byteOffset": offsets[2], "byteLength": lengths[2], "target": 34962},
            {"buffer": 0, "byteOffset": offsets[3], "byteLength": lengths[3], "target": 34963},
            {"buffer": 0, "byteOffset": offsets[4], "byteLength": lengths[4]},
            {"buffer": 0, "byteOffset": offsets[5], "byteLength": lengths[5]},
        ],
        "buffers": [{"byteLength": len(buf)}],
    }

    json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    while len(json_bytes) % 4 != 0:
        json_bytes += b" "

    total_len = 12 + 8 + len(json_bytes) + 8 + len(buf)
    header = struct.pack("<4sII", b"glTF", 2, total_len)
    chunk0 = struct.pack("<II", len(json_bytes), 0x4E4F534A) + json_bytes
    chunk1 = struct.pack("<II", len(buf), 0x004E4942) + bytes(buf)

    out_glb.parent.mkdir(parents=True, exist_ok=True)
    out_glb.write_bytes(header + chunk0 + chunk1)


def export_mixamo_zip(
    stem: str,
    positions: np.ndarray,
    normals: np.ndarray,
    uvs: np.ndarray,
    faces: np.ndarray,
    albedo_png: bytes,
    out_zip: Path,
) -> None:
    """Empaqueta .obj (con vt/vn/mtllib) + .mtl + atlas PNG listo para subir a Mixamo."""
    tex_name = f"{stem}-albedo.png"
    mtl_name = f"{stem}.mtl"
    obj_name = f"{stem}.obj"
    mat_name = f"{stem.replace('-', '_')}_Mat"

    mtl_text = (
        f"newmtl {mat_name}\n"
        "Kd 1.0 1.0 1.0\n"
        "Ka 0.0 0.0 0.0\n"
        "Ks 0.0 0.0 0.0\n"
        "d 1.0\n"
        "illum 2\n"
        f"map_Kd {tex_name}\n"
    )

    lines = [f"mtllib {mtl_name}", f"o {stem}", f"usemtl {mat_name}"]
    lines.extend(f"v {p[0]:.6f} {p[1]:.6f} {p[2]:.6f}" for p in positions)
    # OBJ vt usa v=0 abajo (inverso de glTF v=0 arriba)
    lines.extend(f"vt {uv[0]:.6f} {1.0 - uv[1]:.6f}" for uv in uvs)
    lines.extend(f"vn {n[0]:.6f} {n[1]:.6f} {n[2]:.6f}" for n in normals)
    for a, b, c in faces:
        ia, ib, ic = int(a) + 1, int(b) + 1, int(c) + 1
        lines.append(f"f {ia}/{ia}/{ia} {ib}/{ib}/{ib} {ic}/{ic}/{ic}")
    obj_text = "\n".join(lines) + "\n"

    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(obj_name, obj_text)
        zf.writestr(mtl_name, mtl_text)
        zf.writestr(tex_name, albedo_png)
    print(f"OK Mixamo ZIP generado: {out_zip} ({out_zip.stat().st_size / 1024:.1f} KB)")


def export_mixamo_zip_from_glb(glb_path: Path, out_zip: Path) -> None:
    """Extrae malla exacta (pos, nrm, uv, indices) + albedo PNG de un GLB PBR y emite el ZIP para Mixamo."""
    data = glb_path.read_bytes()
    magic, version, _total = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF" or version != 2:
        raise ValueError(f"{glb_path} no es un glTF 2.0 binario valido")
    json_len, json_type = struct.unpack_from("<II", data, 12)
    assert json_type == 0x4E4F534A
    gltf = json.loads(data[20 : 20 + json_len].decode("utf-8"))
    bin_off = 20 + json_len
    bin_len, bin_type = struct.unpack_from("<II", data, bin_off)
    assert bin_type == 0x004E4942
    bin_blob = data[bin_off + 8 : bin_off + 8 + bin_len]

    def read_accessor(acc_idx: int) -> np.ndarray:
        acc = gltf["accessors"][acc_idx]
        bv = gltf["bufferViews"][acc["bufferView"]]
        offset = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        comp_map = {5125: np.uint32, 5123: np.uint16, 5126: np.float32}
        type_n = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[acc["type"]]
        dtype = comp_map[acc["componentType"]]
        arr = np.frombuffer(bin_blob, dtype=dtype, count=acc["count"] * type_n, offset=offset)
        return arr.reshape((acc["count"], type_n)) if type_n > 1 else arr

    prim = gltf["meshes"][0]["primitives"][0]
    positions = read_accessor(prim["attributes"]["POSITION"])
    normals = read_accessor(prim["attributes"]["NORMAL"])
    uvs = read_accessor(prim["attributes"]["TEXCOORD_0"])
    faces = read_accessor(prim["indices"]).reshape(-1, 3)

    img_bv = gltf["bufferViews"][gltf["images"][0]["bufferView"]]
    img_off = img_bv.get("byteOffset", 0)
    albedo_png = bin_blob[img_off : img_off + img_bv["byteLength"]]

    export_mixamo_zip(
        stem=glb_path.stem,
        positions=positions,
        normals=normals,
        uvs=uvs,
        faces=faces,
        albedo_png=albedo_png,
        out_zip=out_zip,
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="Bake multi-vista PBR -> GLB y exportacion Mixamo ZIP")
    ap.add_argument("--mixamo-zip", action="store_true", help="Exportar naluffy-ai-mixamo.zip (directo desde GLB si ya existe)")
    ap.add_argument("--rebake", action="store_true", help="Forzar rebake completo incluso con --mixamo-zip")
    args = ap.parse_args()

    t_start = time.time()
    base = Path(__file__).resolve().parent
    obj_path = base / "naluffy-hunyuan-shape.obj"
    out_glb = base / "naluffy-ai.glb"
    out_mixamo_zip = base / "naluffy-ai-mixamo.zip"
    atlas_out = base / "naluffy-uv-atlas.png"
    mr_out = base / "naluffy-pbr-mr.png"

    if args.mixamo_zip and not args.rebake and out_glb.exists():
        export_mixamo_zip_from_glb(out_glb, out_mixamo_zip)
        return 0

    V, F = load_obj(obj_path)
    V[:, 0] -= float(V[:, 0].min() + V[:, 0].max()) * 0.5
    V[:, 2] -= float(V[:, 2].min() + V[:, 2].max()) * 0.5
    V[:, 1] -= float(V[:, 1].min())
    y_max_mesh = float(V[:, 1].max())

    # 1. Limpieza geometrica localizada en mejillas (elimina 100% puas 3D de bigotes sin perder volumen)
    V = taubin_smooth_cheeks(V, F, iters=10)
    vn = compute_smooth_normals(V, F)

    # 2. Ajustar sistema de coordenadas inclinado del sombrero
    c_rim, e_x, e_y, e_z = fit_hat_frame(V)
    print(f"Hat plane tilt={np.degrees(np.arccos(e_y[1])):.2f} deg, center={c_rim.round(3)}")

    # 3. Unwrap UV real con xatlas
    t0 = time.time()
    vmapping, F_uv, uvs = xatlas.parametrize(V, F.astype(np.uint32))
    pos_uv = V[vmapping].astype(np.float32)
    nrm_uv = vn[vmapping].astype(np.float32)
    uvs = uvs.astype(np.float32)
    F_uv = F_uv.astype(np.uint32)
    print(f"xatlas UV unwrap: {time.time() - t0:.2f}s | verts={len(pos_uv)} tris={len(F_uv)}")

    # 4. Rasterizar G-buffer UV (2048x2048 para maxima nitidez en ojos, placa Konoha, botones y tejido)
    atlas_size = 2048
    t0 = time.time()
    pos_map, nrm_map, uv_valid = rasterize_uv_gbuffer(pos_uv, nrm_uv, uvs, F_uv, atlas_size=atlas_size)
    vy, vx = np.where(uv_valid)
    P = pos_map[vy, vx]
    N = nrm_map[vy, vx]
    print(f"UV G-buffer ({atlas_size}x{atlas_size}): {time.time() - t0:.2f}s | active_texels={len(P)}")

    # 5. Cargar 5 vistas ortograficas 100% alineadas sobre clay de la malla + Z-buffers
    cam_specs = [
        ("front", "naluffy-front-aligned.jpg", (1, 0, 0),  (0, 1, 0),  (0, 0, 1)),
        ("back",  "naluffy-back-aligned.jpg",  (-1, 0, 0), (0, 1, 0),  (0, 0, -1)),
        ("right", "naluffy-side-right.jpg",    (0, 0, -1), (0, 1, 0),  (1, 0, 0)),
        ("left",  "naluffy-side-left.jpg",     (0, 0, 1),  (0, 1, 0),  (-1, 0, 0)),
        ("top",   "naluffy-top.jpg",           (1, 0, 0),  (0, 0, -1), (0, 1, 0)),
    ]

    z_size = 768
    cams = {}
    t0 = time.time()
    for name, fname, ua, va, da in cam_specs:
        img_path = base / fname
        arr = np.array(Image.open(img_path).convert("RGB"), dtype=np.uint8)
        fg = extract_fg_mask(arr, white_thr=242)
        ys, xs = np.where(fg)
        x0, x1 = int(xs.min()), int(xs.max())
        y0, y1 = int(ys.min()), int(ys.max())
        fg_er = erode_mask(fg, iters=2)
        rgb_dil = dilate_image_rgb(arr, fg_er, iters=28)

        u_ax = np.array(ua, dtype=np.float32)
        v_ax = np.array(va, dtype=np.float32)
        d_ax = np.array(da, dtype=np.float32)
        zbuf, u_min, u_max, v_min, v_max = rasterize_zbuffer(V, F, u_ax, v_ax, d_ax, z_size=z_size)
        rx0, ry0, rx1, ry1, fit_iou = refine_bbox_by_silhouette(fg, x0, y0, x1, y1, zbuf)
        print(
            f"  cam {name:5s}: IoU={fit_iou:.4f} | bbox=({x0},{y0})-({x1},{y1}) -> "
            f"({rx0:.1f},{ry0:.1f})-({rx1:.1f},{ry1:.1f})"
        )
        # 3x3 max en zbuf (anti-bleed en discontinuidades de profundidad: brazo sobre chaleco, menton sobre cuello)
        z_pad = np.pad(zbuf, 1, mode="edge")
        z_max3 = np.maximum.reduce([
            z_pad[0:-2, 0:-2], z_pad[0:-2, 1:-1], z_pad[0:-2, 2:],
            z_pad[1:-1, 0:-2], z_pad[1:-1, 1:-1], z_pad[1:-1, 2:],
            z_pad[2:,   0:-2], z_pad[2:,   1:-1], z_pad[2:,   2:],
        ])
        cams[name] = {
            "rgb": rgb_dil,
            "fg": fg_er,
            "bbox": (rx0, ry0, rx1, ry1),
            "u_ax": u_ax, "v_ax": v_ax, "d_ax": d_ax,
            "u_min": u_min, "u_max": u_max, "v_min": v_min, "v_max": v_max,
            "zbuf": z_max3,
        }
    print(f"5-camera Z-buffers & dilated views ready in {time.time() - t0:.2f}s")

    # 6. Regiones geometricas para precision en sombrero, cara y suelas
    P_rel = P - c_rim[None, :]
    hy = P_rel @ e_y
    hr = np.hypot(P_rel @ e_x, P_rel @ e_z)
    n_hat_dot = N @ e_y

    is_hat_brim = (P[:, 1] > 1.38) & (hy >= -0.065) & (hy < 0.042) & (hr > 0.332)
    is_brim_under = is_hat_brim & (n_hat_dot <= -0.22)
    is_brim_top_edge = is_hat_brim & (~is_brim_under)
    is_hat_ribbon = (P[:, 1] > 1.42) & (hy >= 0.042) & (hy <= 0.118) & (hr >= 0.25) & (hr <= 0.345)
    is_hat_dome = (P[:, 1] > 1.50) & (hy > 0.118)
    # Cara completa + banda metalica frontal (calibrada sobre malla real Y_max=1.964)
    is_face = (P[:, 2] > 0.12) & (P[:, 1] >= 1.24) & (P[:, 1] <= 1.735) & (np.abs(P[:, 0]) < 0.28)
    is_sole_bottom = (P[:, 1] < 0.035) & (N[:, 1] < -0.45)

    # 7. Proyeccion y mezcla multi-vista vectorizada
    acc_rgb = np.zeros((len(P), 3), dtype=np.float32)
    acc_w = np.zeros((len(P),), dtype=np.float32)
    fb_rgb = np.zeros((len(P), 3), dtype=np.float32)
    fb_w = np.zeros((len(P),), dtype=np.float32)

    cam_samples = {}
    for name in ("front", "back", "right", "left", "top"):
        c = cams[name]
        U = P @ c["u_ax"]
        W = P @ c["v_ax"]
        D = P @ c["d_ax"]
        du = max(c["u_max"] - c["u_min"], 1e-6)
        dv = max(c["v_max"] - c["v_min"], 1e-6)
        nu = (U - c["u_min"]) / du
        nv = (c["v_max"] - W) / dv

        x0, y0, x1, y1 = c["bbox"]
        fx = x0 + nu * (x1 - x0)
        fy = y0 + nv * (y1 - y0)
        rgb_s = bilinear_sample(c["rgb"], fx, fy)
        cam_samples[name] = rgb_s

        # Check Z-buffer visibility (estricto en discontinuidades para evitar que brazo pinte sobre chaleco)
        zx = np.clip((nu * (z_size - 1)).astype(np.int32), 0, z_size - 1)
        zy = np.clip((nv * (z_size - 1)).astype(np.int32), 0, z_size - 1)
        z_front = c["zbuf"][zy, zx]
        z_tol = 0.018 if name in ("left", "right") else 0.025
        vis_z = D >= (z_front - z_tol)

        # Foreground mask hit (tolerancia suave en bordes ya dilatados)
        ix = np.clip(np.round(fx).astype(np.int32), 0, c["fg"].shape[1] - 1)
        iy = np.clip(np.round(fy).astype(np.int32), 0, c["fg"].shape[0] - 1)
        in_fg = c["fg"][iy, ix]

        nd = np.maximum(0.0, N @ c["d_ax"])
        w = (nd ** 4).astype(np.float32)

        # Reglas regionales precisas (ahora front y back estan alineadas 1:1 con la malla 3D)
        if name == "front":
            w[is_hat_brim] = 0.0
            w[is_face] *= 3.0
        elif name == "back":
            w[is_hat_brim] = 0.0
        elif name in ("left", "right"):
            w[is_face] *= 0.35
            w[is_brim_under] = 0.0
            w[is_hat_ribbon] = np.maximum(w[is_hat_ribbon], (np.maximum(0.0, N[is_hat_ribbon] @ c["d_ax"]) ** 2) * 1.2)
        elif name == "top":
            w[is_brim_under] = 0.0
            # En el ala superior y labio exterior del sombrero, 'top' pinta paja tejida 100% limpia
            w[is_brim_top_edge] = np.maximum(w[is_brim_top_edge] * 2.5, 0.45)
            # Evitar que la vista cenital ensucie la placa metalica o partes bajo el sombrero
            w[(P[:, 1] > 0.95) & (hy < -0.02) & (hr < 0.46)] = 0.0

        # Peso con Z-buffer + FG
        w_vis = w * vis_z.astype(np.float32) * np.where(in_fg, 1.0, 0.15).astype(np.float32)
        acc_rgb += rgb_s * w_vis[:, None]
        acc_w += w_vis

        # Fallback sin Z-buffer para grietas/axilas:
        # En left/right nunca proyectar pixeles ocluidos por los brazos sobre el torso/chaleco/short!
        if name in ("left", "right"):
            w_fb = w * vis_z.astype(np.float32) * np.where(in_fg, 1.0, 0.25).astype(np.float32)
        elif name in ("front", "back"):
            # Permitir que front/back cubran con limpieza el costado del chaleco/short bajo el brazo
            w_fb = (np.maximum(nd, 0.12) ** 2).astype(np.float32) * np.where(in_fg, 1.0, 0.25).astype(np.float32)
            w_fb[is_hat_brim] = 0.0
        else:
            w_fb = w * np.where(in_fg, 1.0, 0.25).astype(np.float32)
        fb_rgb += rgb_s * w_fb[:, None]
        fb_w += w_fb

    # Resolver color final por texel
    final_rgb = np.zeros((len(P), 3), dtype=np.float32)
    good = acc_w > 1e-4
    final_rgb[good] = acc_rgb[good] / acc_w[good, None]

    need_fb = (~good) & (fb_w > 1e-4)
    final_rgb[need_fb] = fb_rgb[need_fb] / fb_w[need_fb, None]

    # Cara inferior del ala del sombrero: paja tejida limpia muestreada de 'top' en (x,z) con sombra calida 0.80x
    if is_brim_under.any():
        straw_under = cam_samples["top"][is_brim_under] * np.array([0.80, 0.77, 0.73], dtype=np.float32)
        final_rgb[is_brim_under] = straw_under

    # Cinta roja en el frente exacto (donde left/right son rasantes y top ve el borde superior):
    # Muestrear tono/grano rojo real de los texeles bien cubiertos de la misma cinta!
    ribbon_good = is_hat_ribbon & (acc_w > 0.08)
    if ribbon_good.any():
        # Color medio rojo de tela de la cinta + ligera modulacion del propio muestreo
        ribbon_med = np.median(final_rgb[ribbon_good], axis=0)
        ribbon_weak = is_hat_ribbon & (acc_w <= 0.08)
        if ribbon_weak.any():
            # Mezclar suavemente con top/left/right o mediana roja limpia
            final_rgb[ribbon_weak] = ribbon_med * 0.85 + cam_samples["top"][ribbon_weak] * 0.15
        # Asegurar que ningun texel frontal de la cinta pierda el rojo por borde de sombrero en top
        ribbon_nonred = is_hat_ribbon & (P[:, 2] > 0.05) & ((final_rgb[:, 0] - final_rgb[:, 1]) < 45.0)
        if ribbon_nonred.any():
            final_rgb[ribbon_nonred] = ribbon_med

    # Suelas de sandalias mirando abajo
    final_rgb[is_sole_bottom] = np.array([94.0, 62.0, 44.0], dtype=np.float32)

    # Cualquier texel residual sin cobertura (muy raro)
    still_missing = (~good) & (~need_fb) & (~is_brim_under) & (~is_hat_ribbon) & (~is_sole_bottom)
    if still_missing.any():
        # Usar vista mas alineada a la normal sin restricciones
        final_rgb[still_missing] = np.where(
            N[still_missing, 2:3] >= 0,
            cam_samples["front"][still_missing],
            cam_samples["back"][still_missing],
        )

    final_rgb_u8 = np.clip(final_rgb, 0, 255).astype(np.uint8)

    # 8. Mapa PBR metallicRoughness (glTF: G=roughness, B=metallic) — calibrado a Y_max=1.964
    rough = np.full((len(P),), 0.85, dtype=np.float32)  # tela/denim mate por defecto
    metal = np.full((len(P),), 0.0, dtype=np.float32)

    r_f = final_rgb_u8[:, 0].astype(np.float32)
    g_f = final_rgb_u8[:, 1].astype(np.float32)
    b_f = final_rgb_u8[:, 2].astype(np.float32)
    chroma = final_rgb_u8.max(axis=1).astype(np.float32) - final_rgb_u8.min(axis=1).astype(np.float32)
    luma = (r_f + g_f + b_f) / 3.0

    # Piel calida (cara, cuello, pecho, brazos, piernas): suavidad satinada natural
    is_skin = (
        (~is_hat_brim) & (~is_hat_dome) & (~is_hat_ribbon)
        & (r_f > 155.0) & (g_f > 100.0) & (b_f > 70.0)
        & (r_f > g_f) & (g_f > b_f)
        & ((r_f - g_f) < 64.0) & ((r_f - b_f) > 22.0)
    )
    rough[is_skin] = 0.60
    metal[is_skin] = 0.0

    # Cabello rubio (brillo sedoso anime)
    is_hair = (
        (~is_hat_brim) & (~is_hat_dome) & (~is_hat_ribbon)
        & (P[:, 1] >= 1.26) & (P[:, 1] <= 1.66)
        & (r_f > 150.0) & (g_f > 110.0) & (b_f < 105.0)
        & ((r_f - b_f) > 65.0) & ((r_f - g_f) < 55.0)
    )
    rough[is_hair] = 0.52
    metal[is_hair] = 0.04

    # Cuero (bolso ninja lateral y correas de sandalias): semi-mate con leve brillo
    is_leather = (
        (((P[:, 0] < -0.02) & (P[:, 1] >= 0.44) & (P[:, 1] <= 0.64)) | ((P[:, 1] >= 0.02) & (P[:, 1] <= 0.14)))
        & (r_f >= 72.0) & (r_f <= 178.0) & (g_f >= 40.0) & (g_f <= 120.0) & (b_f < 82.0)
        & (r_f > g_f + 12.0) & (g_f > b_f + 8.0)
    )
    rough[is_leather] = 0.46
    metal[is_leather] = 0.04

    # Sombrero de paja: fibra mate natural
    rough[is_hat_brim | is_hat_dome] = 0.90
    metal[is_hat_brim | is_hat_dome] = 0.0

    # Placa metalica real de la banda ninja (Y exacto = 1.585..1.725 — nunca toca los ojos!)
    is_plate_box = (
        (np.abs(P[:, 0]) < 0.178)
        & (P[:, 1] >= 1.585)
        & (P[:, 1] <= 1.725)
        & (P[:, 2] > 0.22)
        & (chroma < 48.0)
    )
    is_plate = is_plate_box & (luma > 82.0)
    is_plate_engrave = is_plate_box & (luma <= 82.0)
    metal[is_plate] = 0.86
    rough[is_plate] = 0.25
    metal[is_plate_engrave] = 0.20
    rough[is_plate_engrave] = 0.68

    # Botones dorados del chaleco (Y exacto = 0.84..1.15, lado -X)
    is_buttons = (
        (P[:, 0] >= -0.185)
        & (P[:, 0] <= -0.030)
        & (P[:, 1] >= 0.84)
        & (P[:, 1] <= 1.15)
        & (P[:, 2] > 0.10)
        & (r_f > 138.0)
        & (g_f > 102.0)
        & (b_f < 95.0)
    )
    metal[is_buttons] = 0.86
    rough[is_buttons] = 0.24

    # Ojos (Y exacto = 1.435..1.545): brillo humedo limpio sin nada de metalicidad
    is_eyes = (
        (np.abs(P[:, 0]) >= 0.042)
        & (np.abs(P[:, 0]) <= 0.215)
        & (P[:, 1] >= 1.435)
        & (P[:, 1] <= 1.545)
        & (P[:, 2] > 0.215)
        & (~is_skin)
    )
    rough[is_eyes] = 0.22
    metal[is_eyes] = 0.0

    # 9. Ensamblar texturas 2D + dilatacion de 16px en costuras UV
    albedo_img = np.zeros((atlas_size, atlas_size, 3), dtype=np.uint8)
    albedo_img[vy, vx] = final_rgb_u8
    albedo_img = dilate_image_rgb(albedo_img, uv_valid, iters=16)

    mr_img = np.zeros((atlas_size, atlas_size, 3), dtype=np.uint8)
    mr_img[vy, vx, 0] = 255  # R (AO placeholder / sin uso)
    mr_img[vy, vx, 1] = np.clip(rough * 255.0, 0, 255).astype(np.uint8)
    mr_img[vy, vx, 2] = np.clip(metal * 255.0, 0, 255).astype(np.uint8)
    mr_img = dilate_image_rgb(mr_img, uv_valid, iters=16)

    albedo_pil = Image.fromarray(albedo_img, mode="RGB")
    mr_pil = Image.fromarray(mr_img, mode="RGB")
    albedo_pil.save(atlas_out, optimize=True)
    mr_pil.save(mr_out, optimize=True)

    abuf = io.BytesIO()
    albedo_pil.save(abuf, format="PNG", optimize=True)
    mbuf = io.BytesIO()
    mr_pil.save(mbuf, format="PNG", optimize=True)

    # 10. Empaquetar GLB PBR
    build_glb_pbr(
        positions=pos_uv,
        normals=nrm_uv,
        uvs=uvs,
        indices=F_uv.ravel(),
        albedo_png=abuf.getvalue(),
        mr_png=mbuf.getvalue(),
        out_glb=out_glb,
    )
    if args.mixamo_zip:
        export_mixamo_zip(
            stem=out_glb.stem,
            positions=pos_uv,
            normals=nrm_uv,
            uvs=uvs,
            faces=F_uv,
            albedo_png=abuf.getvalue(),
            out_zip=out_mixamo_zip,
        )
    print(
        f"OK GLB PBR generado en {time.time() - t_start:.2f}s: {out_glb} ({out_glb.stat().st_size / 1024:.1f} KB) | "
        f"verts={len(pos_uv)} tris={len(F_uv)} | plate_px={int(is_plate.sum())} btn_px={int(is_buttons.sum())} eye_px={int(is_eyes.sum())}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
