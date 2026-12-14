---
name: clayforge-props-optimization
description: Flujo probado de ClayForge 3D para crear props hard-surface con Sculta MCP desde referencias 2D, fusionarlos dentro de un GLB animado con skinning rígido a un hueso (Hips/Hand) y optimizar el peso final de los GLB generando variantes WebP (web/Three.js) y JPEG (glTF 2.0 universal) sin tocar mapas PBR lineales.
---

# ClayForge 3D — Props con Sculta, Vinculación al GLB y Optimización WebP/JPEG

Skill operativa del proyecto para conectar **Sculta MCP** con los personajes `.glb` animados y reducir su peso de distribución sin pérdida visual.

## Cuándo activar esta skill

* Cuando se pida crear **armas, vainas, accesorios, vehículos o props *hard-surface*** para un personaje de ClayForge 3D.
* Cuando se necesite **vincular un prop `.glb` a un personaje riggeado/animado** de forma autocontenida.
* Cuando se pida **optimizar el peso de archivos `.glb`** para web (`viewer-3d.html`), presentaciones o motores externos.

---

## 1. Crear el prop con Sculta (y no en `viewer-3d.html`)

1. Consulta [`../sculta/SKILL.md`](../sculta/SKILL.md) para la sintaxis `Sculta-Pipe`.
2. **Traduce la referencia 2D del usuario a primitivas paramétricas** (`loft`, `extrude2d`, `torus`, `cyl`, `bevel`, `mat`). Recuerda que Sculta no lee imágenes: tú interpretas silueta, proporciones y acabados PBR (`metallic`, `roughness`).
3. **Define el origen (`0, 0, 0`) en el punto de anclaje**:
   * Arma de mano: centro de la empuñadura.
   * Arma envainada en cadera: centro de la guarda (*tsuba*), con empuñadura hacia `-Z` y vaina hacia `+Z` (que en glTF Y-up pasa a ser eje `Y`).
4. **Verifica la geometría antes de exportar:** `strict: true`, `WT=ok`, `NM=0`, `B=0` y render `view: "quad"` de control.
5. **No modifiques `viewer-3d.html` para adjuntar props de un personaje concreto**: el visor debe permanecer genérico. Si un prop forma parte del asset final, fusiónalo dentro del `.glb`.

---

## 2. Vincular el prop al `.glb` animado (Python)

Usa el patrón de [`assets/characters/zorosuke/attach_swords_to_glb.py`](../../../assets/characters/zorosuke/attach_swords_to_glb.py):

1. **Inspecciona primero el personaje** (malla y rig):
   * Comprueba si las manos están cerradas o abiertas. Si están abiertas, evita poner armas empuñadas flotando: intégralas envainadas en la cadera (`Hips`) o en la espalda (`Spine2`).
   * Verifica las coordenadas reales del cuerpo/cintura y el índice del hueso destino en `skins[0].joints`.
2. **Inyecta las primitivas en `meshes[0].primitives`** manteniendo intactos `skins`, `nodes` y `animations`:
   * Aplica a vértices y normales la matriz de cada nodo del prop + la matriz de colocación (`anchor`, `y_dir`, `x_hint`, `scale`).
   * Asigna `JOINTS_0 = [joint_idx, 0, 0, 0]` (`UNSIGNED_BYTE`) y `WEIGHTS_0 = [1.0, 0.0, 0.0, 0.0]` (`FLOAT`) para que siga rígidamente al hueso en todas las animaciones.
   * Deduplica los materiales nuevos en `gltf["materials"]` (conservar materiales PBR sólidos de Sculta aparte del atlas UV del personaje).
3. **Conserva ambas variantes** cuando el prop sea un añadido opcional (ej. `zorosuke-animated.glb` sin espadas y `zorosuke-swords-animated.glb` con espadas).
4. **Verifica visualmente en WebGL headless** (`viewer-3d.html?glb=...&anim=0&t=0.3&capture=1`) desde frente y perfil en pose animada para confirmar cero solapamientos o clipping.

---

## 3. Optimización de peso en GLB (`PNG` vs `WebP` vs `JPEG`)

Usa [`scripts/optimize_glb_textures.py`](../../../scripts/optimize_glb_textures.py):

```powershell
# Todos los personajes configurados (WebP + JPEG)
python scripts/optimize_glb_textures.py --all-characters

# Un GLB concreto
python scripts/optimize_glb_textures.py ruta/modelo.glb --formats webp jpeg --quality 92
```

### Reglas estrictas de formato (qué comprimir y qué NO)

* **Solo comprimir `baseColorTexture` (albedo)** y **nunca** `metallicRoughnessTexture` (`pbr-mr`), normales ni AO: los mapas lineales sufren artefactos con compresión *lossy* y generan reflejos falsos.
* **WebP (`-webp.glb`, extensión `EXT_texture_webp`):**
  * **Usar en:** [`viewer-3d.html`](../../../viewer-3d.html), presentaciones web, Three.js / Babylon.
  * **Ahorro típico:** **-49 % a -57 %** del peso total del `.glb`, conservando canal alfa si existe.
* **JPEG (`-jpg.glb`, glTF 2.0 estándar sin extensiones):**
  * **Usar en:** intercambio universal (Blender antiguo, Unity, Godot, validadores estrictos glTF 2.0 sin `EXT_texture_webp`).
  * **Ahorro típico:** **-34 % a -45 %** (no soporta transparencia; si el albedo tiene alfa, el script conserva PNG automáticamente).
* **PNG (maestro original):**
  * **Usar en:** archivo fuente de trabajo, edición y re-horneado UV/PBR.

---

## Referencias del repositorio

* Investigación de optimización y tabla de pesos: [`docs/investigaciones/optimizacion-texturas-glb.md`](../../../docs/investigaciones/optimizacion-texturas-glb.md)
* Caso práctico Sculta + Zorosuke: [`docs/investigaciones/sculta/props-y-vinculacion.md`](../../../docs/investigaciones/sculta/props-y-vinculacion.md)
* Regla general de cuándo usar Sculta: [`docs/investigaciones/sculta/cuando-usar-y-cuando-no.md`](../../../docs/investigaciones/sculta/cuando-usar-y-cuando-no.md)
* Arquitectura modular del pipeline: [`docs/investigaciones/pipeline-intercambiable.md`](../../../docs/investigaciones/pipeline-intercambiable.md)
