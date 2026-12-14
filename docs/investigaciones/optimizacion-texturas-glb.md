# Optimización de peso en GLB: PNG vs WebP vs JPEG

> Principio: en los `.glb` del proyecto, entre el **63 % y el 71 % del peso total** proviene del atlas *albedo* en PNG (`2.8–3.9 MB`), mientras que geometría, rig y 7–12 animaciones ocupan ~`1.3 MB` y el mapa técnico `pbr-mr` ~`0.24–0.31 MB`.
>
> Comprimiendo **solo el albedo** se reduce el archivo a la mitad **sin tocar vértices, UVs, rig ni animaciones**.

---

## 1. Cuándo usar cada formato

| Formato | Cuándo usarlo | Ventajas | Limitaciones / Riesgos |
|---|---|---|---|
| **PNG** *(maestro)* | Archivo fuente de trabajo, re-horneados y **siempre en mapas lineales (`pbr-mr`, normales, AO)** | Sin pérdida (*lossless*), datos exactos de rugosidad/metalicidad | Pesado (`2.8–3.9 MB` por atlas `2048×2048`) |
| **WebP** (`EXT_texture_webp`) | **Presentación web, [viewer-3d.html](../../viewer-3d.html), Three.js / Babylon** | Máximo ahorro (**-49 % a -57 %** del `.glb`), soporta alfa, visualmente indistinguible a `q=92` | Requiere la extensión glTF `EXT_texture_webp`; visores o importadores antiguos sin soporte de la extensión no cargan la textura |
| **JPEG** (`q=92, 4:4:4`) | **Distribución universal** (Blender, Godot, Unity, validadores estrictos glTF 2.0) | 100 % glTF 2.0 base sin extensiones; ahorro fuerte (**-34 % a -45 %** del `.glb`) | No soporta canal alfa (transparencia); algo más pesado que WebP |

### Regla práctica para ClayForge 3D

1. **Nunca comprimir con pérdida el mapa `pbr-mr`:** los artefactos de compresión introducen ruido en rugosidad/metalicidad y crean reflejos falsos. Mantenerlo en PNG (~`240–315 KB`).
2. **Para la web / visor interactivo:** usar las variantes `*-webp.glb` (ya configuradas en [viewer-3d.html](../../viewer-3d.html)).
3. **Para abrir en herramientas externas sin soporte `EXT_texture_webp`:** usar las variantes `*-jpg.glb` (o el maestro PNG si se va a seguir editando).
4. **Si el albedo tiene transparencia (alfa):** WebP la conserva; JPEG no (el optimizador conserva PNG automáticamente en ese caso).

---

## 2. Mediciones reales en los personajes del repo

Generado con [`scripts/optimize_glb_textures.py`](../../scripts/optimize_glb_textures.py) (`--quality 92`, *subsampling* `4:4:4` en JPEG y `method=6` en WebP):

| Personaje | Original PNG | JPEG (`-jpg.glb`) | WebP (`-webp.glb`) | Albedo PNG → WebP |
|---|---:|---:|---:|---:|
| **Naluffy** (`naluffy-animated`) | `5,469.0 KB` | `3,033.0 KB` (**-44.5 %**) | `2,361.6 KB` (**-56.8 %**) | `3,880.2` → `772.6 KB` |
| **Sakumi** (`sakumi-animated`) | `4,447.2 KB` | `2,938.1 KB` (**-33.9 %**) | `2,244.3 KB` (**-49.5 %**) | `2,800.6` → `597.6 KB` |
| **Zorosuke (sin espadas)** (`zorosuke-animated`) | `5,363.5 KB` | `2,936.6 KB` (**-45.2 %**) | `2,355.6 KB` (**-56.1 %**) | `3,657.9` → `649.9 KB` |
| **Zorosuke + 3 espadas** (`zorosuke-swords`) | `5,793.1 KB` | `3,366.2 KB` (**-41.9 %**) | `2,785.2 KB` (**-51.9 %**) | `3,657.9` → `649.9 KB` |

*(Los pesos de `pbr-mr`, geometría, rig y clips de animación quedan idénticos al original en todas las variantes.)*

---

## 3. Cómo regenerar las variantes

Para regenerar los tres personajes a la vez:

```powershell
python scripts/optimize_glb_textures.py --all-characters
```

Para un `.glb` individual:

```powershell
python scripts/optimize_glb_textures.py ruta/al/modelo.glb --formats webp jpeg --quality 92
```
