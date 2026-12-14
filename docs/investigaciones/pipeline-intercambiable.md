# Pipeline como piezas intercambiables

> Principio: cada etapa es **entrada → proceso → salida**. La herramienta es un adaptador reemplazable; lo que no se puede tocar alegremente es el **contrato**. Objetivo: poder cambiar de escultor, de atlas, de rigger o de visor sin rehacer el flujo, y sacar la mejor versión con datos.
>
> Caso de estudio aplicado: Sculta. Ver [`sculta/cuando-usar-y-cuando-no.md`](./sculta/cuando-usar-y-cuando-no.md).

## 1. La idea

```
referencia 2D
   │
   ├─ S1 escultura ─────► malla.glb
   ├─ S2 limpieza/LOD ──► malla.glb + informe
   ├─ S3 placas clay ───► 5 vistas + cámara
   ├─ S4 pintado ───────► 5 vistas pintadas
   ├─ S5 UV + bake ─────► GLB con albedo, MR y tangentes
   ├─ S6 rig ───────────► GLB riggeado
   ├─ S7 animación ─────► GLB con clips
   ├─ S8 QA ────────────► qa.json + renders + pass/fail
   └─ S9 publicar ──────► visor / página
```

Si el contrato está claro, cambiar Hunyuan por Tripo, xatlas por Blender o Three.js por Babylon es **sustituir un adaptador**. Si no hay contrato, “cambiar de herramienta” es apostar y volver a medir todo a mano.

## 2. Qué hace reemplazable a una etapa

No es la herramienta: es el contrato. Cada etapa debe declarar:

1. **Formato canónico**: GLB, Y-up, metros, origen en los pies, sin materiales exóticos. Nada de formatos propietarios entre etapas.
2. **Invariantes**: watertight, sin autointersecciones, máximo de triángulos, UV y texturas requeridas (o explícitamente no requeridas).
3. **Métricas**: silueta (IoU), preservación de vértices/UV tras el rig, clips y FPS, peso, tiempo de carga, errores de consola.
4. **Test de aceptación**: un umbral objetivo que la salida debe pasar para que la etapa se considere válida.

## 3. Etapas y contratos

| Etapa | Entrada | Salida | Candidatos |
|---|---|---|---|
| S1 Escultura | PNG A-pose limpio | `mesh.glb` Y-up, metros, origen en pies, 15–40k tris | Hunyuan3D, Tripo, Meshy |
| S2 Limpieza/LOD | `mesh.glb` | `mesh.glb` + informe (watertight, shells, tris) | Sculta `decimate`, Blender, MeshLab |
| S3 Placas clay | malla | 5 PNG 1024 + `camera.json` (orto, escala, bbox) | Sculta, Blender, trimesh |
| S4 Pintado | 5 placas | 5 placas pintadas, mismo tamaño y alfa | Nano Banana, Flux, edición manual |
| S5 UV + bake | malla + placas | GLB con UV 2048, albedo, MR, tangentes | xatlas + Python, Blender, Substance |
| S6 Rig | GLB PBR | GLB riggeado (22 huesos, A-pose, vértices/UV intactos) | Make-It-Animatable, AccuRig, Mixamo |
| S7 Animación | GLB riggeado | clips 30 fps con nombres estables | Motor IK propio, Mixamo |
| S8 QA | GLB | `qa.json` + renders + pass/fail | Sculta, WebGL headless |
| S9 Publicar | GLB | visor/página | Three.js, Babylon |

La **salida** de S5–S9 también es contrato: unidades, Y-up, nombres de huesos, nombres de clips, 30 fps. El visor no es “el final”: es otra pieza con su contrato.

## 4. Restricciones de orden (no todo es intercambiable en cualquier momento)

```
escultura → limpieza/LOD → UV + bake → rig → animación
```

- **Limpieza y LOD antes del UV/bake**: `remesh` y `decimate` destruyen UV y texturas. Si se aplican después, hay que rehornear.
- **Rig después del bake**: el rig debe preservar vértices, UV y mapas. Un rig que mueve la malla invalida la textura.
- **Animación después del rig**: los clips referencian huesos que deben existir.
- **QA en cualquier punto, pero read-only**: nunca como paso que modifica el asset.

## 5. Manifiesto y caché

Cada personaje guarda un `manifest.json` con la trazabilidad de lo que se hizo:

```json
{
  "character": "naluffy",
  "stages": {
    "S1_sculpt": { "tool": "hunyuan3d-2", "version": "turbo", "in": "ref/naluffy-apose.png", "out": "naluffy-hunyuan-shape.obj", "sha256": "…", "metrics": { "tris": 25000 } },
    "S5_bake":  { "tool": "xatlas+python", "version": "0.0.9", "in": "naluffy-hunyuan-shape.obj", "out": "naluffy-ai.glb", "sha256": "…", "metrics": { "uv_util": 0.589, "atlas": 2048 } },
    "S8_qa":    { "tool": "sculta", "in": "naluffy-ai.glb", "result": "pass", "notes": "…" }
  }
}
```

Reglas:

- **Caché por hash**: si la entrada de una etapa no cambió, no se recalcula.
- **A/B por etapa**: cambiar una herramienta y comparar métricas, sin tocar el resto de la cadena.
- **Reproducibilidad**: con el manifiesto se sabe qué produjo qué, cuándo y con qué versión.

## 6. Criterios de aceptación (ejemplo real de este pipeline)

| Criterio | Umbral |
|---|---|
| Silueta del LOD | IoU ≥ 97 % en las 6 vistas |
| Rig | vértices y UV sin mover; 22 huesos; A-pose |
| Animación | 7 clips, 30 fps, nombres estables |
| Peso | sin límite fijo, pero medir el GLB por etapa |
| Carga del visor | sin errores de consola; primer render correcto |
| Texturas | albedo sRGB + MR lineal; sin pérdida de canal |

Sin estos umbrales, cambiar de herramienta es una impresión, no una decisión.

## 7. Estructura propuesta

```
pipeline/
  run.py              # registro de etapas + caché + manifiesto
  contracts/          # esquema JSON por etapa
  adapters/
    sculpt_hunyuan.py
    cleanup_sculta.py
    plates_sculta.py
    paint_nano.py
    uv_bake_xatlas.py
    rig_mia.py
    anim_ik.py
    qa_sculta.py
  assets/<personaje>/manifest.json
```

Cambiar de herramienta = cambiar una línea del manifiesto. El runner ejecuta S1→S9 y reutiliza lo que no cambió.

## 8. Dónde encaja cada herramienta (estado actual)

| Etapa | Hoy | Encaje de Sculta |
|---|---|---|
| S1 escultura | Hunyuan3D-2 | No aplica |
| S2 limpieza/LOD | manual/ninguno | **Sí**: `decimate` directo (99,2 % IoU) |
| S3 placas | scripts propios | **Sí**, parcial: cámaras fijas |
| S4 pintado | Nano Banana | No aplica |
| S5 UV + bake | xatlas + Python | **No**: peor packing y más lento |
| S6 rig | Make-It-Animatable | No aplica |
| S7 animación | motor IK propio | No aplica |
| S8 QA | WebGL headless | **Sí**: lint + 6 vistas sin GPU |
| S9 publicar | Three.js | No aplica (pero sí para props) |

## 9. Riesgos de abstraer de más

- **Contratos demasiado genéricos**: forzar todo a “malla estática” mataría el rig y el skinning.
- **Contrato único para todo**: mejor un contrato por etapa, versionado, con capacidades opcionales.
- **Abstraer donde no se va a cambiar**: si una etapa nunca va a rotar, un adaptador añade ceremonia.
- **Fallo silencioso**: cada contrato debe fallar rápido y con mensaje claro.

## 10. Dónde está el retorno inmediato

En el asset actual, **el 82,8 % del peso son texturas** (3,97 MB de albedo PNG + 0,25 MB de MR) frente a ~0,88 MB de geometría.

- Cambiar PNG por **WebP o KTX2** en S5 puede bajar el archivo a la mitad o menos **sin tocar el personaje**.
- Cambiar el decimador, en cambio, ahorra peso a costa de borrar texturas: no es el mismo producto.

Orden recomendado de trabajo:

1. Medir y versionar con manifiesto lo que ya existe.
2. Comprimir texturas (mayor retorno, riesgo nulo para la malla).
3. Añadir el QA de Sculta al final de S5 (detecta fallos antes del rig).
4. Solo después, evaluar swaps de escultura, atlas o rig con A/B.

## 11. Cómo añadir una herramienta

1. Elegir la etapa y escribir su contrato (formato, invariantes, métricas, test).
2. Crear el adaptador que cumple ese contrato.
3. Correr A/B sobre los mismos insumos y comparar métricas.
4. Si pasa los umbrales, actualizar el manifiesto. Si no, se descarta sin tocar el resto.
5. Documentar el resultado en `docs/` (como este caso con Sculta).

Este repositorio aún no incluye el runner: este documento es el diseño y la disciplina para implementarlo sin casarse con ninguna herramienta.
