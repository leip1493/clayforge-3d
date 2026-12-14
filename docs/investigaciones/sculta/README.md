# Investigación: Sculta en el pipeline 3D

> ¿Aporta, mejora o empeora? Evaluación hecha con un caso real (Naluffy) y una regla operativa.

## Veredicto

Sculta **no sustituye ninguna etapa generativa** del pipeline, pero **sí aporta** como taller de control geométrico y como fábrica de props. Usado como paso de optimización sobre el GLB final **empeora** el resultado.

## Documentos

| Documento | Contenido |
|---|---|
| [`cuando-usar-y-cuando-no.md`](./cuando-usar-y-cuando-no.md) | Análisis completo: dónde aporta, dónde empeora, reglas de uso y límites |
| [`test-naluffy.md`](./test-naluffy.md) | La prueba: mediciones de peso, silueta (IoU), atlas UV y QA en el visor |
| [`props-y-vinculacion.md`](./props-y-vinculacion.md) | Caso práctico: las 3 katanas de Zorosuke, fusión al GLB (`Hips`) y flujo WebP/JPEG |
| [`../pipeline-intercambiable.md`](../pipeline-intercambiable.md) | Cómo encaja esto en un pipeline de piezas reemplazables con contratos |
| [`../optimizacion-texturas-glb.md`](../optimizacion-texturas-glb.md) | Compresión de albedo WebP vs JPEG vs PNG en todos los personajes |

## Decisión en 5 líneas

| Tarea | ¿Sculta? |
|---|---|
| Esculpir, pintar, riggear o animar | **No** |
| Validar malla (watertight, shells, espesor) | **Sí** |
| Vistas clay de control (6 ángulos) | **Sí** |
| LOD de pruebas sin textura | **Sí** (`decimate`, 99,2 % de silueta) |
| Sustituir xatlas o reexportar el GLB final | **No** |
| Props y atrezo (GLB/STL/STEP) | **Sí**, su mejor papel |

## Regla corta

```
antes de pintar o de UV  → sí
después del bake         → no
props y QA               → sí
round-trip del GLB       → nunca
```
