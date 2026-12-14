# Sculta: cuándo usarlo y cuándo no

> Análisis de encaje de **Sculta** (motor CAD/procedural con DSL, expuesto por MCP) dentro del pipeline 3D de ClayForge: 2D → escultura IA → pintado multivista → UV + PBR → QA → rig + clips → visor Three.js.
>
> Base empírica: Naluffy (25 000 triángulos, GLB de 5,10 MB; 82,8 % del peso son texturas). Detalle de la prueba en [`test-naluffy.md`](./test-naluffy.md). Contexto de arquitectura en [`pipeline-intercambiable.md`](../pipeline-intercambiable.md).

## Resumen en una frase

Sculta **no sustituye ninguna etapa generativa** del pipeline, pero **sí aporta** como taller de control geométrico y como fábrica de props/atrezo; usarlo como paso de optimización sobre el GLB final **empeora** el resultado.

## Decisión rápida

| Tarea | ¿Sculta? | Por qué |
|---|---|---|
| Esculpir el personaje desde una foto | **No** | No escultura orgánica; eso es Hunyuan3D/Tripo/Meshy |
| Limpiar y bajar el LOD antes de pintar | **Sí, con cuidado** | `decimate` directo conserva la silueta (99,2 % IoU) y baja a 0,35 MB |
| Comprobar que la malla está sana | **Sí** | `lint` + `features` en milisegundos: watertight, shells, espesor, intersecciones |
| Sacar vistas clay de control | **Sí** | 6 vistas orto en ~2 s cada una, sin GPU ni navegador headless |
| Pintar texturas / bake PBR | **No** | Ignora el albedo al renderizar y descarta el mapa MR al importar |
| Sustituir xatlas | **No** | Su atlas usa 45 % frente a 59 % de xatlas, y tarda 4–16× más |
| Riggear o animar | **No** | No tiene rig, skinning ni animación |
| Hacer props, atrezo, piezas duras | **Sí, es su mejor papel** | Primitivas, booleanos, medidas exactas, export GLB/OBJ/STL/3MF/STEP/SVG |
| QA visual final (luces, PBR, clips) | **No** | Sus renders son arcilla; eso lo hace el visor |
| Round-trip del GLB final | **Nunca** | Pierde mapas, animaciones y skin, y engorda el archivo |

## Dónde aporta de verdad

### 1. QA geométrico read-only

- Informa watertight, caras, shells flotantes, autointersecciones, espesor mínimo (`wall_min=0.011` en Naluffy) e intersecciones entre piezas.
- Es la única herramienta del stack actual que detecta una malla rota **antes** de invertir tiempo en pintado o rig.
- Coste: milisegundos.

### 2. Placas clay ortográficas deterministas

- 6 vistas (`front`, `back`, `left`, `right`, `top`, `iso`) en ~2 s por imagen a 640 px.
- Sin WebGL, sin SwiftShader y sin el riesgo de lienzo en blanco del navegador headless.
- Sirven para comparar silueta (IoU) y detectar defectos de volumen o proporción.

### 3. Props y atrezo

- Barril, farol y caja: 16 partes, GLB + render en ~1,6 s.
- **Caso aplicado en personaje ([`props-y-vinculacion.md`](./props-y-vinculacion.md)):** las 3 katanas envainadas de Zorosuke (`sheathed-wado`, `sheathed-kitetsu`, `sheathed-shusui`) se generaron en `3–5 ms` cada una y se fusionaron directamente al hueso `mixamorig:Hips` dentro del `.glb` animado.
- Ventaja real: medidas exactas, watertight, booleanos y export a formatos de fabricación (STL/3MF/STEP/SVG) para standees, corte láser o impresión.

### 4. LOD sin textura para pruebas

- `decimate(ratio=0.40)` sobre el GLB: 12 450 V → 4 950 V, 25 000 → 10 000 caras en ~97 ms.
- Resultado: 0,35 MB con **99,22 %** de silueta (front) y **99,14 %** (3/4) respecto al original.
- Útil para probar el visor, el encuadre o el peso de una escena **sin** tocar la versión final.

### 5. Plan B de UV

- `unwrap` LSCM + tangentes MikkTSpace en Rust puro: existe y funciona.
- Solo como respaldo si xatlas fallara en Windows/CI. No es una mejora.

## Dónde empeora

### 1. Round-trip del GLB (el peligro grande)

| Efecto | Medición |
|---|---|
| Descarta el mapa metallic-roughness | Conserva el albedo, pierde el MR |
| Rompe el material | `metallicFactor=1`, `roughnessFactor=1` → todo metálico |
| Engorda el archivo | 5,10 → 5,46 MB (+7 %) por tangentes y costuras |
| Sobre el GLB animado | **Pierde skin y las 7 animaciones**, sin aviso |

No hay bandera que lo evite: es el comportamiento del import/export. Regla: **prohibido** usarlo como “optimizador” del GLB final.

### 2. Remesh después del bake

- `remesh(0)` automático deja **714 caras** desde 25 000 (inservible).
- `remesh(0.004)` sube a 36 872 caras; combinado con `decimate(0.40)` acaba en 29 498, **más caras que el original**.
- Y lo peor: el remesh de una malla con autointersecciones **deja grietas visibles** (cara, chaleco, cintura). Se confirmó también cargando el GLB en `viewer-3d.html`.
- Al quitar el remesh, las grietas desaparecen: el culpable es el remesh, no el decimador.

### 3. Atlas UV propio

| Atlas | Utilización | Tiempo |
|---|---:|---:|
| xatlas (25 000 caras) | 58,9 % | ~2,4 s |
| Sculta LSCM (9 954 caras) | 45,2 % | ~9,3 s |
| Sculta LSCM (29 498 caras) | 42,9 % | ~38,5 s |

Además, cualquier atlas nuevo **invalida el bake PBR** y obliga a rehornear. Sin evidencia de mejor distorsión: no compensa.

### 4. CAD frente a orgánico

- Primitivas, booleanos y remesh no reproducen un personaje estilizado.
- Tampoco reproduce el aspecto dibujado a mano del juego 2D.

### 5. Coste de toolchain

- Añade un segundo motor, un DSL y un modo estricto.
- `strict=true` **rechaza la malla IA** por autointersección (rollback automático): hay que trabajar en `strict=false`, perdiendo esa red de seguridad.
- `load()` de OBJ/STL no convierte Y-up a Z-up (el OBJ de Hunyuan entra tumbado); el GLB sí.

## Regla operativa

```
Sculta entra:
  - antes de pintar, para validar la malla de escultura;
  - antes de UV/bake, si hace falta un LOD de pruebas;
  - para props y atrezo;
  - para views de control (QA).

Sculta NO entra:
  - como paso de guardado/exportación del GLB final;
  - después del UV/bake (rompe texturas);
  - para generar, pintar, riggear o animar;
  - como sustituto de xatlas.
```

## Límites de esta evaluación

- Un personaje (Naluffy) y una malla concreta de 25 000 caras generada por Hunyuan3D.
- Probado en un entorno con Sculta por MCP; otras versiones pueden cambiar el comportamiento de `remesh`, `decimate` o el import.
- El IoU se mide sobre renders clay, no sobre la textura: mide silueta, no calidad de pintado.
- El LOD no se probó con rig: aplicar `decimate` **antes** del rig, nunca después.

## Veredicto

Sculta es **cámara de control y taller de piezas duras**, no el horno del personaje. Bien usado, ahorra tiempo y detecta fallos. Mal usado (round-trip o remesh post-bake), destruye trabajo ya hecho.
