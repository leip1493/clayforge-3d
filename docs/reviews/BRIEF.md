# Brief: auditoría de optimización de `pipeline-3d-guide.html`

Eres uno de 3 revisores independientes (muse-ember, deepseek, junie). **SOLO LECTURA**: NO edites
`pipeline-3d-guide.html` ni ningún otro archivo del repo; NO hagas git commit. Lo único que escribes es tu reporte.

## Objetivo
Archivo: `assets/experimental/naluffy-3d/pipeline-3d-guide.html` (presentación interactiva, ~3000 líneas,
HTML+CSS+JS en un solo fichero; imágenes WebP en `assets/experimental/naluffy-3d/guide-webp/`).
Explica a un niño de 10 años (con glosario técnico en hover/tap) cómo se convierte un personaje 2D en un
modelo 3D por etapas; al final redirige a `viewer-3d.html`.

Requisitos que DEBE cumplir (evalúa contra ellos):
- Prioridad visual: comparaciones Antes/Después grandes y legibles.
- Desktop (>=960px, p.ej. 1280x720 y 1440x840): SIN scroll vertical, aprovechando el ancho.
- Móvil (Pixel 6, 412x915) perfecto, y funcionar embebido en iframe de Google Sites.
- Textos simples; glosario con términos técnicos; enlaces a las herramientas mencionadas.
- Peso ligero (WebP).

## Qué buscar (prioriza hallazgos concretos con nº de línea)
1. Rendimiento: carga de imágenes (lazy/decoding/fetchpriority/width-height, preload), CSS/JS muertos o duplicados, reflows.
2. Responsividad/layout: desbordes, alturas, `100dvh` en iframe, breakpoints, tamaños táctiles.
3. Accesibilidad: alt, roles/aria, foco y teclado, contraste, `prefers-reduced-motion`.
4. Robustez JS: errores posibles, listeners, estado, navegación (teclado/swipe), lightbox, slider cortina.
5. Contenido/UX: claridad para un niño, glosario, consistencia, enlaces rotos.
6. Compatibilidad iframe Google Sites (sandbox, `target`, enlaces, localStorage, alturas).

## Entrega
Escribe tu reporte en Markdown, en **español**, en:
`assets/experimental/naluffy-3d/_reviews/report-<tu-nombre>.md`  (tu-nombre = muse-ember | deepseek | junie)

Formato:
- Resumen (3-5 líneas) y nota global /10.
- Tabla de hallazgos: | # | Severidad (Alta/Media/Baja) | Área | Línea(s) | Problema | Optimización propuesta (con snippet si aplica) |
- Top 5 quick wins.
Cuando termines, responde solo: `REPORTE LISTO: <ruta>`.
