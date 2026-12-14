"""Reproducible PBR bake + 3D occluded-surface polish pass for Sakumi 3D.

Reuses all geometry/xatlas/Z-buffer/GLB primitives from multiview-xatlas-pbr-baker,
adding a surgical 3D (P, N, acc_w) polish pass BEFORE UV dilation so that occluded
surfaces invisible to the 5 orthographic cameras (inner bob hair cavity, hair tips
undersides, under-arms, under-armpit torso sides, skirt underside / crotch) receive
clean shaded colors & accurate PBR materials without touching any well-projected
exterior detail (face, eyes, Konoha plate, Log Pose, clasps, back swirl).
"""

from __future__ import annotations

import io
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image
import xatlas

BAKER_DIR = Path(r"C:\dev\agent-skills\skills\multiview-xatlas-pbr-baker\scripts")
sys.path.insert(0, str(BAKER_DIR))
import bake_multiview_pbr_glb as bk  # noqa: E402


def smoothstep(edge0: float, edge1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - edge0) / max(edge1 - edge0, 1e-6), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def main() -> int:
    t_start = time.time()
    base = Path(__file__).resolve().parent
    cfg = json.loads((base / "sakumi-bake-config.json").read_text(encoding="utf-8"))

    obj_path = (base / cfg["obj"]).resolve()
    out_glb = (base / cfg["out_glb"]).resolve()
    atlas_out = (base / cfg["out_albedo"]).resolve()
    mr_out = (base / cfg["out_mr"]).resolve()

    V, F = bk.load_obj(obj_path)
    V[:, 0] -= float(V[:, 0].min() + V[:, 0].max()) * 0.5
    V[:, 2] -= float(V[:, 2].min() + V[:, 2].max()) * 0.5
    V[:, 1] -= float(V[:, 1].min())
    vn = bk.compute_smooth_normals(V, F)
    print(f"Mesh: {obj_path.name} | verts={len(V)} tris={len(F)} | Y_max={V[:,1].max():.4f}")

    # 1. xatlas UV unwrap
    t0 = time.time()
    vmapping, F_uv, uvs = xatlas.parametrize(V, F.astype(np.uint32))
    pos_uv = V[vmapping].astype(np.float32)
    nrm_uv = vn[vmapping].astype(np.float32)
    uvs = uvs.astype(np.float32)
    F_uv = F_uv.astype(np.uint32)
    print(f"xatlas: {time.time() - t0:.2f}s | verts={len(pos_uv)} tris={len(F_uv)}")

    # 2. UV G-buffer
    atlas_size = int(cfg.get("atlas_size", 2048))
    pos_map, nrm_map, uv_valid = bk.rasterize_uv_gbuffer(pos_uv, nrm_uv, uvs, F_uv, atlas_size=atlas_size)
    vy, vx = np.where(uv_valid)
    P, N = pos_map[vy, vx], nrm_map[vy, vx]
    n_tex = len(P)

    # 3. 5-camera Z-buffers & dilated views
    z_size = int(cfg.get("z_size", 768))
    white_thr = int(cfg.get("white_thr", 242))
    fg_erode = int(cfg.get("fg_erode", 2))
    view_dilate = int(cfg.get("view_dilate", 28))
    cams = {}
    for name in ("front", "back", "right", "left", "top"):
        arr = np.array(Image.open((base / cfg["views"][name]).resolve()).convert("RGB"), dtype=np.uint8)
        fg = bk.extract_fg_mask(arr, white_thr=white_thr)
        ys, xs = np.where(fg)
        x0, x1, y0, y1 = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
        fg_er = bk.erode_mask(fg, iters=fg_erode)
        rgb_dil = bk.dilate_image_rgb(arr, fg_er, iters=view_dilate)
        ua, va, da = (np.array(a, dtype=np.float32) for a in bk.CAM_AXES[name])
        zbuf, u_min, u_max, v_min, v_max = bk.rasterize_zbuffer(V, F, ua, va, da, z_size=z_size)
        rx0, ry0, rx1, ry1, fit_iou = bk.refine_bbox_by_silhouette(fg, x0, y0, x1, y1, zbuf)
        print(f"  cam {name:5s}: IoU={fit_iou:.4f}")
        z_pad = np.pad(zbuf, 1, mode="edge")
        z_max3 = np.maximum.reduce([
            z_pad[0:-2, 0:-2], z_pad[0:-2, 1:-1], z_pad[0:-2, 2:],
            z_pad[1:-1, 0:-2], z_pad[1:-1, 1:-1], z_pad[1:-1, 2:],
            z_pad[2:,   0:-2], z_pad[2:,   1:-1], z_pad[2:,   2:],
        ])
        cams[name] = {
            "rgb": rgb_dil, "fg": fg_er, "bbox": (rx0, ry0, rx1, ry1),
            "u_ax": ua, "v_ax": va, "d_ax": da,
            "u_min": u_min, "u_max": u_max, "v_min": v_min, "v_max": v_max,
            "zbuf": z_max3,
        }

    # 4. Multi-view projection with Z-buffer anti-bleed
    face_cfg = cfg["face_priority_box"]
    is_face = (
        (P[:, 2] > face_cfg["z_min"])
        & (P[:, 1] >= face_cfg["y"][0]) & (P[:, 1] <= face_cfg["y"][1])
        & (np.abs(P[:, 0]) < face_cfg["abs_x_max"])
    )
    sole_cfg = cfg["sole_bottom"]
    is_sole_bottom = (P[:, 1] < sole_cfg["y_max"]) & (N[:, 1] < sole_cfg["ny_max"])

    acc_rgb = np.zeros((n_tex, 3), dtype=np.float32)
    acc_w = np.zeros((n_tex,), dtype=np.float32)
    fb_rgb = np.zeros((n_tex, 3), dtype=np.float32)
    fb_w = np.zeros((n_tex,), dtype=np.float32)
    cam_samples = {}
    vis_any = np.zeros((n_tex,), dtype=bool)
    vis_side = np.zeros((n_tex,), dtype=bool)

    for name in ("front", "back", "right", "left", "top"):
        c = cams[name]
        U, W, D = P @ c["u_ax"], P @ c["v_ax"], P @ c["d_ax"]
        nu = (U - c["u_min"]) / max(c["u_max"] - c["u_min"], 1e-6)
        nv = (c["v_max"] - W) / max(c["v_max"] - c["v_min"], 1e-6)
        x0, y0, x1, y1 = c["bbox"]
        fx, fy = x0 + nu * (x1 - x0), y0 + nv * (y1 - y0)
        rgb_s = bk.bilinear_sample(c["rgb"], fx, fy)
        cam_samples[name] = rgb_s

        zx = np.clip((nu * (z_size - 1)).astype(np.int32), 0, z_size - 1)
        zy = np.clip((nv * (z_size - 1)).astype(np.int32), 0, z_size - 1)
        z_tol = 0.018 if name in ("left", "right") else 0.025
        vis_z = D >= (c["zbuf"][zy, zx] - z_tol)
        vis_any |= vis_z
        if name in ("left", "right"):
            vis_side |= vis_z

        ix = np.clip(np.round(fx).astype(np.int32), 0, c["fg"].shape[1] - 1)
        iy = np.clip(np.round(fy).astype(np.int32), 0, c["fg"].shape[0] - 1)
        in_fg = c["fg"][iy, ix]

        nd = np.maximum(0.0, N @ c["d_ax"])
        w = (nd ** 4).astype(np.float32)
        if name == "front":
            w[is_face] *= float(face_cfg.get("front_mult", 3.0))
        elif name in ("left", "right"):
            w[is_face] *= float(face_cfg.get("side_mult", 0.35))

        w_vis = w * vis_z.astype(np.float32) * np.where(in_fg, 1.0, 0.15).astype(np.float32)
        acc_rgb += rgb_s * w_vis[:, None]
        acc_w += w_vis

        if name in ("left", "right"):
            w_fb = w * vis_z.astype(np.float32) * np.where(in_fg, 1.0, 0.25).astype(np.float32)
        elif name in ("front", "back"):
            w_fb = (np.maximum(nd, 0.12) ** 2).astype(np.float32) * np.where(in_fg, 1.0, 0.25).astype(np.float32)
        else:
            w_fb = w * np.where(in_fg, 1.0, 0.25).astype(np.float32)
        fb_rgb += rgb_s * w_fb[:, None]
        fb_w += w_fb

    final_rgb = np.zeros((n_tex, 3), dtype=np.float32)
    good = acc_w > 1e-4
    final_rgb[good] = acc_rgb[good] / acc_w[good, None]
    need_fb = (~good) & (fb_w > 1e-4)
    final_rgb[need_fb] = fb_rgb[need_fb] / fb_w[need_fb, None]
    still_missing = (~good) & (~need_fb) & (~is_sole_bottom)
    if still_missing.any():
        final_rgb[still_missing] = np.where(
            N[still_missing, 2:3] >= 0,
            cam_samples["front"][still_missing],
            cam_samples["back"][still_missing],
        )

    # =========================================================================
    # 5. SURGICAL 3D POLISH PASS ON OCCLUDED / GRAZING SURFACES
    # =========================================================================
    px_x, px_y, px_z = P[:, 0], P[:, 1], P[:, 2]
    nx, ny, nz = N[:, 0], N[:, 1], N[:, 2]
    r_xz = np.hypot(px_x, px_z)
    # Radial outward dot product in XZ (negative => facing inward toward neck/head center)
    dot_rad = (px_x * nx + px_z * nz) / np.maximum(r_xz, 1e-5)

    r_ch, g_ch, b_ch = final_rgb[:, 0], final_rgb[:, 1], final_rgb[:, 2]
    luma = (r_ch + g_ch + b_ch) / 3.0

    # --- Polish 1: Inner bob hair cavity & undersides of sculpted hair tips ---
    # Strictly exclude: front face oval, under-chin, ears, neck/mandarin collar, and outer headband
    is_front_face_oval = (
        (px_z > 0.080) & (np.abs(px_x) < 0.255) & (px_y >= 1.22) & (px_y <= 1.63) & (nz > 0.10)
    )
    is_under_chin = (
        (px_y >= 1.20) & (px_y <= 1.32) & (px_z > -0.02) & (np.abs(px_x) < 0.175)
    )
    is_ear_zone = (
        (px_y >= 1.32) & (px_y <= 1.52) & (np.abs(px_x) >= 0.21) & (np.abs(px_x) <= 0.34)
        & (px_z >= -0.09) & (px_z <= 0.10) & (np.abs(nx) > 0.35)
    )
    # Protect mandarin collar (Y up to 1.235, r_xz up to 0.21) and neck column (Y up to 1.31, r_xz up to 0.168)
    is_neck_cyl = ((px_y < 1.235) & (r_xz < 0.21)) | ((px_y < 1.31) & (r_xz < 0.168))
    is_headband_zone = (px_y >= 1.54) & (px_y <= 1.80) & (dot_rad > 0.25)

    # Outer hair shell region (Y in [1.16, 1.88]) where bob hair strands live
    in_hair_vol = (
        (px_y >= 1.16) & (px_y <= 1.88)
        & (~is_front_face_oval) & (~is_under_chin) & (~is_ear_zone) & (~is_neck_cyl) & (~is_headband_zone)
    )

    # Detect occluded / inward-facing / downward-facing hair texels OR stray pale/white/skin/red bleed
    # True orange hair has high R-B (> 65) and G in [70..175]; white/skin has high B (> 120) or low R-B;
    # stray crimson collar bleed at tips has low G (< 68) and high R-G (> 85).
    is_true_orange_hair = (r_ch > 140) & ((r_ch - b_ch) > 68) & ((r_ch - g_ch) >= 35) & ((r_ch - g_ch) <= 135) & (b_ch < 118)
    is_red_band_valid = (px_y >= 1.48) & (px_y <= 1.78) & (r_ch > 95) & (g_ch < 85) & (b_ch < 85) & (acc_w > 0.12)

    hair_occluded_or_inner = in_hair_vol & (~is_red_band_valid) & (
        (~good)
        | (acc_w < 0.08)
        | ((dot_rad < -0.10) & (~is_true_orange_hair))
        | ((ny < -0.32) & (~is_true_orange_hair))
        | ((px_y < 1.36) & (r_xz > 0.155) & (~is_true_orange_hair))
    )

    # Smooth natural ambient-occluded warm orange hair shading based on depth & downward normal
    # Outer hair median is ~[230, 132, 74], shaded crevice hair is ~[200, 99, 56]
    # Inner cavity gets a smooth gradient from [194, 96, 52] near tips/edges to [146, 66, 34] deep inside
    depth_t = np.clip(
        0.45 * smoothstep(0.10, -0.65, dot_rad)
        + 0.35 * smoothstep(-0.10, -0.85, ny)
        + 0.20 * smoothstep(0.32, 0.15, r_xz),
        0.0, 1.0,
    )
    hair_light = np.array([198.0, 100.0, 54.0], dtype=np.float32)
    hair_deep  = np.array([144.0,  64.0, 32.0], dtype=np.float32)
    target_hair_rgb = hair_light[None, :] * (1.0 - depth_t[:, None]) + hair_deep[None, :] * depth_t[:, None]

    # Soft blend: 100% replace clearly wrong colors (pale/white/skin/red/dark bleed), partial blend for borderline crevices
    bad_color = (b_ch > 105) | (luma > 185) | ((r_ch - g_ch) > 125) | (luma < 55) | (~good)
    blend_hair = np.where(bad_color, 1.0, 0.72).astype(np.float32)
    final_rgb[hair_occluded_or_inner] = (
        final_rgb[hair_occluded_or_inner] * (1.0 - blend_hair[hair_occluded_or_inner, None])
        + target_hair_rgb[hair_occluded_or_inner] * blend_hair[hair_occluded_or_inner, None]
    )
    print(f"Polish 1 (inner/under hair): {int(hair_occluded_or_inner.sum())} texels cleaned")

    # --- Polish 2: Under-arm grazing dark seam (skin underside of arms) ---
    # Sample true arm skin color from well-lit upper/front arm texels
    arm_skin_ref_mask = (
        (np.abs(px_x) >= 0.24) & (np.abs(px_x) <= 0.44)
        & (px_y >= 0.78) & (px_y <= 1.06) & (good) & (ny > 0.10)
        & (r_ch > 185) & (g_ch > 145) & (b_ch > 120)
    )
    arm_skin_med = np.median(final_rgb[arm_skin_ref_mask], axis=0) if arm_skin_ref_mask.any() else np.array([232.0, 198.0, 178.0], dtype=np.float32)
    print(f"  Ref arm skin RGB: {arm_skin_med.round(1)}")

    # Under-arm band between shoulder and glove cuff (excludes gloves at |X|>0.405 & Log Pose)
    in_bare_arm = (
        (np.abs(px_x) >= 0.225) & (np.abs(px_x) <= 0.405)
        & (px_y >= 0.77) & (px_y <= 1.08)
        & (px_y > (1.26 - np.abs(px_x) * 1.20))
        & (np.abs(px_z) < 0.13)
    )
    # Any downward-facing texel along the bare arm underside gets smooth shaded peach skin
    under_arm_seam = in_bare_arm & (ny < -0.26) & (
        (~good) | (acc_w < 0.45) | (luma < 200) | ((r_ch - b_ch) > 62)
    )
    ao_arm = 0.88 + 0.09 * smoothstep(-0.98, -0.26, ny[under_arm_seam])
    target_arm_rgb = arm_skin_med[None, :] * ao_arm[:, None]
    w_arm = smoothstep(-0.22, -0.52, ny[under_arm_seam])
    w_arm = np.where((~good[under_arm_seam]) | (luma[under_arm_seam] < 182), np.maximum(w_arm, 0.94), w_arm * 0.85)
    final_rgb[under_arm_seam] = (
        final_rgb[under_arm_seam] * (1.0 - w_arm[:, None]) + target_arm_rgb * w_arm[:, None]
    )
    print(f"Polish 2 (under-arm seam): {int(under_arm_seam.sum())} texels smoothed")

    # --- Polish 3: Under-armpit torso sides occluded by arms ---
    tunic_red_ref = (
        (np.abs(px_x) < 0.14) & (px_y >= 0.84) & (px_y <= 1.06) & (px_z > 0.10) & (good)
        & (r_ch > 120) & (g_ch < 70) & (b_ch < 75)
    )
    tunic_red_med = np.median(final_rgb[tunic_red_ref], axis=0) if tunic_red_ref.any() else np.array([168.0, 42.0, 48.0], dtype=np.float32)
    print(f"  Ref tunic crimson RGB: {tunic_red_med.round(1)}")

    # Sides of torso below armholes (strictly |X| <= 0.218 so it NEVER touches the bare arm!)
    torso_side = (
        (px_y >= 0.81) & (px_y <= 1.01)
        & (np.abs(px_x) >= 0.15) & (np.abs(px_x) <= 0.218)
        & (np.abs(px_z) <= 0.135)
        & (np.abs(nx) > 0.45)
        & (ny > -0.35)
    )
    not_crimson = (g_ch > 72) | (b_ch > 78) | ((r_ch - g_ch) < 65)
    armpit_torso_fix = torso_side & not_crimson & ((~vis_side) | (acc_w < 0.25) | (b_ch > 85))
    final_rgb[armpit_torso_fix] = tunic_red_med[None, :] * 0.86
    print(f"Polish 3a (under-armpit torso sides): {int(armpit_torso_fix.sum())} texels cleaned")

    # --- Polish 3b: Side slit of tunic (shorts peeking through, occluded by hands in side views) ---
    shorts_ref = (
        (np.abs(px_x) >= 0.06) & (np.abs(px_x) <= 0.18) & (px_y >= 0.30) & (px_y <= 0.44) & (px_z > 0.08) & (good)
        & (b_ch > r_ch) & (luma < 90)
    )
    shorts_med = np.median(final_rgb[shorts_ref], axis=0) if shorts_ref.any() else np.array([44.0, 52.0, 76.0], dtype=np.float32)
    print(f"  Ref shorts navy RGB: {shorts_med.round(1)}")

    # Inside the narrow side-slit opening below waist where hands occluded left/right camera
    # Keep the brown leather pouch on +X rear (px_x > 0.12, px_z < 0.02, px_y > 0.60) completely untouched!
    is_pouch = (px_x > 0.12) & (px_z < 0.02) & (px_y >= 0.60) & (px_y <= 0.82)
    side_slit_occluded = (
        (px_y >= 0.49) & (px_y <= 0.70)
        & (np.abs(px_x) >= 0.175) & (np.abs(px_x) <= 0.255)
        & (np.abs(px_z) <= 0.085)
        & (np.abs(nx) > 0.48)
        & (~is_pouch)
        & ((~vis_side) | (acc_w < 0.22))
        & ((luma > 90) | (r_ch > b_ch + 15))
    )
    final_rgb[side_slit_occluded] = shorts_med[None, :] * 0.92
    print(f"Polish 3b (side-slit hand bleed): {int(side_slit_occluded.sum())} texels cleaned")

    # --- Polish 4: Crotch & tunic bottom-hem underside ---
    # Crotch area belonging to navy shorts (center between legs, Y in [0.40, 0.525], ny < -0.25)
    crotch_shorts = (
        (px_y >= 0.40) & (px_y <= 0.525)
        & (np.abs(px_x) <= 0.135) & (np.abs(px_z) <= 0.13)
        & (ny < -0.25)
        & ((r_ch > b_ch + 12) | (luma > 95))
    )
    final_rgb[crotch_shorts] = shorts_med[None, :] * 0.80
    print(f"Polish 4a (crotch shorts underside): {int(crotch_shorts.sum())} texels cleaned")

    # Narrow bottom rim thickness of tunic hem (Y in [0.48, 0.53], facing straight down, outside legs)
    hem_underside = (
        (px_y >= 0.48) & (px_y <= 0.535)
        & (r_xz > 0.145)
        & (ny < -0.58)
        & ((luma > 165) | (~good))
    )
    final_rgb[hem_underside] = tunic_red_med[None, :] * 0.72
    print(f"Polish 4b (tunic hem underside): {int(hem_underside.sum())} texels cleaned")

    # Sole bottom override (as in original baker)
    final_rgb[is_sole_bottom] = np.array(sole_cfg["rgb"], dtype=np.float32)

    final_rgb_u8 = np.clip(final_rgb, 0, 255).astype(np.uint8)

    # 6. Declarative PBR metallicRoughness map
    pbr_def = cfg.get("pbr_defaults", {})
    rough = np.full((n_tex,), float(pbr_def.get("roughness", 0.84)), dtype=np.float32)
    metal = np.full((n_tex,), float(pbr_def.get("metallic", 0.0)), dtype=np.float32)
    tags = {"face": is_face}
    stats_str = []
    for reg in cfg.get("pbr_regions", []):
        rname = reg["name"]
        mask = bk.eval_pbr_region(reg, P, final_rgb_u8, tags)
        tags[rname] = mask
        rough[mask] = float(reg["roughness"])
        metal[mask] = float(reg["metallic"])
        stats_str.append(f"{rname}={int(mask.sum())}")

    # Ensure polished inner hair gets hair PBR (never skin/default) and polished under-arms get skin PBR
    rough[hair_occluded_or_inner] = 0.54
    metal[hair_occluded_or_inner] = 0.02
    rough[under_arm_seam] = 0.58
    metal[under_arm_seam] = 0.0
    rough[armpit_torso_fix] = 0.84
    metal[armpit_torso_fix] = 0.0
    rough[side_slit_occluded | crotch_shorts] = 0.86
    metal[side_slit_occluded | crotch_shorts] = 0.0
    print("PBR regions (px): " + " | ".join(stats_str))

    # 7. Dilate UV islands & emit PNGs + GLB
    albedo = np.zeros((atlas_size, atlas_size, 3), dtype=np.uint8)
    albedo[vy, vx] = final_rgb_u8
    uv_dilate = int(cfg.get("uv_dilate", 16))
    albedo = bk.dilate_image_rgb(albedo, uv_valid, iters=uv_dilate)

    mr = np.zeros((atlas_size, atlas_size, 3), dtype=np.uint8)
    mr[vy, vx, 1] = np.clip(np.round(rough * 255.0), 0, 255).astype(np.uint8)
    mr[vy, vx, 2] = np.clip(np.round(metal * 255.0), 0, 255).astype(np.uint8)
    mr = bk.dilate_image_rgb(mr, uv_valid, iters=uv_dilate)

    buf_a = io.BytesIO()
    Image.fromarray(albedo, "RGB").save(buf_a, format="PNG", optimize=True)
    albedo_png = buf_a.getvalue()
    atlas_out.write_bytes(albedo_png)

    buf_m = io.BytesIO()
    Image.fromarray(mr, "RGB").save(buf_m, format="PNG", optimize=True)
    mr_png = buf_m.getvalue()
    mr_out.write_bytes(mr_png)

    bk.build_glb_pbr(cfg["name"], pos_uv, nrm_uv, uvs, F_uv.reshape(-1), albedo_png, mr_png, out_glb)
    print(
        f"OK polished Sakumi GLB in {time.time() - t_start:.2f}s: "
        f"{out_glb} ({out_glb.stat().st_size / 1024:.1f} KB)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
