# Caso práctico: Sculta para props de Zorosuke y vinculación al GLB

> Documentación del flujo probado para fabricar props *hard-surface* con **Sculta MCP** (3 katanas y vainas desde referencia 2D), integrarlos directamente dentro del `.glb` animado de Zorosuke y optimizar el peso final para web e intercambio.
>
> Contexto previo: [`cuando-usar-y-cuando-no.md`](./cuando-usar-y-cuando-no.md) · Optimización de peso: [`../optimizacion-texturas-glb.md`](../optimizacion-texturas-glb.md)

---

## 1. Conexión de Sculta (MCP + Skill local)

1. **Binarios nativos Rust (`sculta 0.4.6`):** compilados desde el repositorio local de Sculta (`target/release/sculta.exe` y `sculta-mcp.exe`).
2. **Servidor MCP en Antigravity:** registrado en `mcp_config.json` apuntando a `sculta-mcp.exe` (4 herramientas: `eval`, `inspect`, `tx`, `export`, `< 800` tokens).
3. **Skill local en el proyecto:** [`.agents/skills/sculta/SKILL.md`](../../../.agents/skills/sculta/SKILL.md) con las reglas de `Sculta-Pipe` (Z-up, macros, selectores semánticos y batching).

---

## 2. Diseño de las katanas desde referencia 2D

Sculta **no lee imágenes**: el agente interpreta la referencia 2D (proporciones chibi/estilizadas, curvatura, guarda/*tsuba* con anillo en relieve, rombos de empuñadura, cordón/anillos/emblemas de cada vaina y materiales PBR) y la traduce a `Sculta-Pipe` en milisegundos (`1.5–8.8 ms` por pieza, `WT=ok NM=0 B=0`).

### Decisión clave sobre el personaje: manos abiertas vs. envainadas

Al inspeccionar [`zorosuke-apose-ref.jpg`](../../../assets/characters/zorosuke/zorosuke-apose-ref.jpg) y [`preview-animated-poses.png`](../../../assets/characters/zorosuke/preview-animated-poses.png), las manos de Zorosuke tienen las **palmas abiertas** (sin dedos cerrados para empuñar). Por eso:

* Se conservaron los props sueltos (`katana-*.glb`, `saya-*.glb`) como referencia modular.
* Para integrarlos al personaje animado se modelaron **3 katanas envainadas** (`sheathed-wado.glb`, `sheathed-kitetsu.glb`, `sheathed-shusui.glb`) centradas en la **tsuba (`z = 0`)**:
  * `z < 0` (`-0.195 .. 0`): pomo (*kashira*) + empuñadura (*tsuka*) + rombos.
  * `z = 0`: guarda (*tsuba* = disco + `torus` exterior).
  * `z > 0` (`0.004 .. 0.63`): vaina (*saya*) + boca + detalles (cordón en X, doble anillo o emblemas con anillo dorado) + puntera.

---

## 3. Cómo vincular los props al personaje (lección aprendida)

| Enfoque | Qué hace | Resultado |
|---|---|---|
| ❌ **Parche en `viewer-3d.html`** (`bone.add(prop)` en JS) | Adjunta el `.glb` suelto en Three.js al cargar | Solo existe en el visor HTML; si exportas o abres el `.glb` en Blender/Godot/Unity, las espadas **no están** |
| ✅ **Fusión dentro del `.glb` en Python** ([`attach_swords_to_glb.py`](../../../assets/characters/zorosuke/attach_swords_to_glb.py)) | Añade las primitivas y materiales al mesh principal con `JOINTS_0 = [0,0,0,0]` (`mixamorig:Hips`) y `WEIGHTS_0 = [1,0,0,0]` | Archivo `.glb` **100 % autocontenido**; las 3 katanas siguen la cadera en todas las animaciones y funcionan en cualquier visor o motor |

### Detalles de orientación y espacio en `zorosuke-animated.glb`

* En el `.glb` de Zorosuke, `mixamorig:Hips` es el **joint `0`** y todos los huesos tienen rotación identidad en *bind pose*.
* Las 3 katanas envainadas se colocaron en la **cadera derecha (`X < 0`, `x ≈ -0.24 .. -0.27`, `y ≈ 0.735 .. 0.845`, `z ≈ 0.13 .. 0.19`)**, apoyadas sobre la faja morada, con los mangos hacia adelante (`+Z`) y las vainas hacia atrás (`-Z`) separadas entre sí (`scale = 0.80`) para evitar solapamientos con el brazo o el abrigo.
* Se conservaron **ambas versiones**:
  * Sin espadas: [`zorosuke-animated.glb`](../../../assets/characters/zorosuke/zorosuke-animated.glb)
  * Con 3 espadas: [`zorosuke-swords-animated.glb`](../../../assets/characters/zorosuke/zorosuke-swords-animated.glb)

---

## 4. Optimización de peso (WebP vs JPEG vs PNG)

Tras fusionar las espadas (`5,793.1 KB`), se aplicó [`scripts/optimize_glb_textures.py`](../../../scripts/optimize_glb_textures.py) comprimiendo únicamente el atlas *albedo* y conservando intacto `pbr-mr` en PNG:

* **WebP (`EXT_texture_webp`, `q=92`)** — usado por defecto en [`viewer-3d.html`](../../../viewer-3d.html):
  * `zorosuke-swords-webp.glb`: **`2,785.2 KB`** (**-51.9 %**)
  * `zorosuke-animated-webp.glb`: **`2,355.6 KB`** (**-56.1 %**)
* **JPEG (`glTF 2.0` base, `q=92`, `4:4:4`)** — compatibilidad universal sin extensiones:
  * `zorosuke-swords-jpg.glb`: **`3,366.2 KB`** (**-41.9 %**)
  * `zorosuke-animated-jpg.glb`: **`2,936.6 KB`** (**-45.2 %**)

Ver detalle completo y mediciones de Naluffy y Sakumi en [`../optimizacion-texturas-glb.md`](../optimizacion-texturas-glb.md).

---

## 5. Referencias

* [`scripts/optimize_glb_textures.py`](../../../scripts/optimize_glb_textures.py)
* [`assets/characters/zorosuke/attach_swords_to_glb.py`](../../../assets/characters/zorosuke/attach_swords_to_glb.py)
* [`.agents/skills/sculta/SKILL.md`](../../../.agents/skills/sculta/SKILL.md)
* [`.agents/skills/clayforge-props-optimization/SKILL.md`](../../../.agents/skills/clayforge-props-optimization/SKILL.md)
