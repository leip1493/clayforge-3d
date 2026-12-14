# Brief Ronda 2: re-auditoría tras optimizaciones en `pipeline-3d-guide.html`

Eres uno de 3 revisores independientes (`glm-flash`, `deepseek`, `junie`). **SOLO LECTURA**: NO edites
`pipeline-3d-guide.html` ni ningún otro archivo del repo; NO hagas git commit. Lo único que escribes es tu reporte de Ronda 2.

## Contexto
Tras tus hallazgos de Ronda 1, se aplicaron optimizaciones a `assets/experimental/naluffy-3d/pipeline-3d-guide.html`:
1. **Portada y carga:** tira visual 2D→Molde→Pintado en portada, `<link rel="preload" fetchpriority="high">` para `apose.webp`, carga diferida por slide (`dirtySlides` + `ensureSlideRendered`), `width`/`height` intrínsecos y `draggable="false"`.
2. **Layout 720p, móvil Pixel 6 (412×915) e iframe:** `overflow-y: auto` de respaldo en `.hero-card-wrap`/`.final-hero`, compactación `max-height: 760px`, `min-width: 0` en `.app-shell`/`.progress-rail`/`.deck`/`.slide`, ajustes `<=420px`, targets táctiles `>=36-40px`, tipografías mínimas `>=11px`, `goToViewer()` con `_blank` en iframe y reglas `.in-iframe`.
3. **Accesibilidad, teclado y robustez:** `Escape` antes del guard `INPUT`, flechas bloqueadas en modales/scroll, foco completo en `#lightboxModal`, `aria-modal="true"` en drawer, `:focus-visible` en cortina 1:1, `aria-pressed` sincronizado, `@media (prefers-reduced-motion: reduce)`, escape HTML + debounce 130 ms en glosario, `findTerm` con `console.warn`+`null`, `progressRail` sin reconstrucción por cambio, sin `backdrop-filter` en `.card`/móvil `<=560px`, IoU unificado (`≥97%`), y CSS muerto eliminado.

## Qué verificar en esta Ronda 2
1. Confirmar qué hallazgos de tu Ronda 1 quedaron **realmente resueltos** en el código actual (con nº de línea actual) y cuáles siguen **pendientes o parciales**.
2. Detectar si los nuevos cambios introdujeron algún **bug, regresión o inconsistencia** (HTML, CSS o JS).
3. Actualizar tu calificación `/10` y listar los pendientes restantes (si quedan).

## Entrega
Escribe tu reporte de Ronda 2 en Markdown, en **español**, en:
`assets/experimental/naluffy-3d/_reviews/report-r2-<tu-nombre>.md`  (tu-nombre = `glm-flash` | `deepseek` | `junie`)

Formato breve:
- Veredicto Ronda 2 (3-5 líneas) y nueva nota `/10` (comparada con Ronda 1).
- Estado de hallazgos de Ronda 1 (Resueltos vs Pendientes).
- Nuevos hallazgos o regresiones (tabla: | # | Severidad | Área | Línea(s) | Problema | Propuesta |), o indicar "Sin regresiones detectadas".
Responde solo: `REPORTE R2 LISTO: <ruta>`.
