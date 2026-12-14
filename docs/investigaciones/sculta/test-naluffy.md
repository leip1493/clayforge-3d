# Test de Sculta con Naluffy

> Prueba de diagnóstico ejecutada sobre una copia aislada de `naluffy-ai.glb`, sin tocar los assets del proyecto. Objetivo: averiguar qué tramo del pipeline puede ejecutar Sculta y con qué calidad.
>
> Conclusión de uso en [`cuando-usar-y-cuando-no.md`](./cuando-usar-y-cuando-no.md).

## Montaje

- Entrada: `naluffy-ai.glb` (25 000 triángulos, 12 450 vértices, 5,10 MB; albedo PNG 3,97 MB + MR 0,25 MB → 82,8 % del peso).
- Sculta por MCP: `eval` con `strict=false` (con `strict=true` aborta por autointersección de la malla IA).
- Renders: `out=[…png]`, `view=front|back|left|right|top|iso`, `size=640`.
- Comparaciones: IoU sobre máscara de silueta con el **mismo material arcilla** en ambos lados, para que el color no contamine la medición.
- Todo el análisis es reproducible con los scripts descritos al final.

## Flujo ejecutado

1. Cargar el GLB, sacar 6 vistas clay y un informe de lint.
2. LOD directo con `decimate` (sin remesh) + 6 vistas.
3. Variante con `remesh` + `decimate` (prueba de reparación).
4. `unwrap` LSCM sobre el LOD (prueba de sustitución de xatlas).
5. Exportar GLB/OBJ/STL y medir IoU y utilización de atlas.

## Resultados de geometría y peso

| Versión | Caras | GLB | UV | Texturas | Watertight |
|---|---:|---:|---|---|---|
| Original | 25 000 | 5,10 MB | xatlas | albedo + MR | ok |
| Round-trip Sculta | 25 000 | 5,46 MB | sí | solo albedo | ok |
| **`decimate` 10k** | **10 000** | **0,35 MB** | no | no | ok |
| `remesh` + 10k | 9 954 | 0,36 MB | no | no | ok |
| `remesh` + 10k con UV | 9 954 | 0,71 MB | LSCM | no | ok |
| `remesh` + `decimate` 0.4 | 29 498 | 1,70 MB | sí | no | ok |

Datos de operación:

- `decimate(ratio=N)` se aplica sobre **vértices**: `0.40` → 12 450 V a 4 950 V (25 000 a 10 000 caras) en ~97 ms.
- `remesh(0)` automático → **714 caras**. `remesh(0.004)` → 36 872 caras. Voxel de 4 a 12 mm se estanca en ~36 872 caras; a 20 mm baja a 21 136.
- El round-trip descarta el mapa MR y deja `metallicFactor=1`, `roughnessFactor=1`; crece 0,36 MB por tangentes y costuras.
- Sobre el GLB animado, el round-trip pierde skin y las 7 animaciones.

## Silueta (IoU contra el original)

| Vista | `decimate` 10k | `remesh` + 10k |
|---|---:|---:|
| front | **99,22 %** | 97,85 % |
| back | — | 97,89 % |
| left | — | 98,00 % |
| right | — | 98,05 % |
| top | — | 98,65 % |
| iso | **99,14 %** | 98,32 % |

La silueta se mantiene por encima del umbral interno del pipeline (≥97 %). La diferencia no es la silueta: es la **superficie**.

## UV

| Atlas | Utilización | Tiempo |
|---|---:|---:|
| xatlas original (25 000 caras) | 58,9 % | ~2,4 s |
| Sculta LSCM (9 954 caras) | 45,2 % (405 charts) | ~9,3 s |
| Sculta LSCM (29 498 caras) | 42,9 % | ~38,5 s |

## QA visual

- **`decimate` 10k:** silueta y proporciones fieles; se pierde definición en ojos, dedos y bordes (esperable a 10 000 caras). Sin grietas. Único resultado reutilizable.
- **`remesh` + `decimate`:** grietas y pliegues oscuros en chaleco, cintura, cara y ala del sombrero, también en la variante de 29k. El remesh de una malla con autointersecciones es la causa: sin remesh desaparecen.
- **En el visor real:** se cargaron los tres GLB en `viewer-3d.html` con el mismo encuadre, luz y cámara. El LOD de `decimate` se sostiene a tamaño real; el de `remesh` muestra los desgarros. El original PBR sigue siendo la referencia de acabado.
- Los renders de Sculta **ignoran el albedo** (salen en arcilla): válidos para geometría y silueta, no para aprobar PBR, luces ni animación.

## Lectura del test

| Pregunta | Respuesta |
|---|---|
| ¿Puede Sculta producir el personaje completo? | No: no esculpe, no pinta, no riggea, no anima |
| ¿Puede sustituir el QA del pipeline? | Sí en la parte geométrica y de silueta; no en PBR, luces ni clips |
| ¿Puede sustituir a xatlas? | No: peor empaquetado y 4–16× más lento |
| ¿Puede reducir el peso del asset final? | Solo borrando texturas, que son el 82,8 % del peso; no es el mismo producto |
| ¿Puede ayudar antes de pintar? | Sí: lint y LOD limpio con silueta al 99,2 % |

## Reproducir

```powershell
# Servir y cargar los GLB en el visor
python -m http.server 8001 --bind 127.0.0.1 --directory .

# Comparaciones (cuando existan los renders del test en el entorno)
python inspect_glb.py <archivo>.glb
python uv_utilization.py <original>.glb <lod>.glb
python compare_silhouettes.py
```

Los scripts son autónomos (NumPy + Pillow + lectura directa del contenedor GLB). Si se quiere repetir el test, conviene conservar fuera del repo los GLB y renders de prueba: son diagnóstico, no assets del producto.
