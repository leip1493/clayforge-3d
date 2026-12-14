# Reporte Consolidado de Auditoría — `pipeline-3d-guide.html`

> **Archivo auditado:** `assets/experimental/naluffy-3d/pipeline-3d-guide.html` (3042 líneas)  
> **Revisores independientes:**  
> - **DeepSeek** (`opencode-go/deepseek-v4.1-flash`) → `report-deepseek.md` — **7,5 / 10** (24 hallazgos)  
> - **GLM-5.3-Flash** (`OpenCode Go · high`) → `report-glm-flash.md` — **8,2 / 10** (16 hallazgos)  
> - **Junie** (`Junie CLI 26.12.1`) → `report-junie.md` — **7,0 / 10** (6 hallazgos)  
> **Promedio de notas:** **7,6 / 10** (base sólida, 0 enlaces o assets rotos, lista para pulido final).

---

## 1. Lo que los 3 revisores confirman que YA está bien

- **Assets WebP ligeros e íntegros:** 49/49 rutas `./guide-webp/**` existen en disco (~2,08 MB total; mayor `albedo.webp` ~187 KB). La cortina 1:1 usa pares `768×768` reales.
- **Glosario cerrado y consistente:** 39 términos definidos con 0 `data-term` huérfanos, alias explícitos (`skinning`, `swiftshader`) y término `iframe`.
- **Enlaces y destino funcionales:** los 24 enlaces externos tienen `target="_blank" rel="noopener noreferrer"`, todas las herramientas mencionadas están enlazadas y `viewer-3d.html?char=` resuelve los 3 personajes (`sakumi`, `zorosuke`, `naluffy`).
- **Base responsiva correcta:** móvil invierte el orden poniendo la imagen primero (`order: -1`), rail con `scroll-snap`, `input[type=search]` a 16px en ≤720px para evitar zoom automático en iOS, y detección de iframe sin depender de `localStorage`.

---

## 2. Consenso entre revisores (coinciden 2 o 3)

| Prioridad | Área | Coincidencia | Problema | Solución recomendada |
|---|---|---|---|---|
| **P0** | **Rendimiento / Carga** | **3/3** (DeepSeek, GLM, Junie) | `updateCharacterViews()` asigna `src` a todas las imágenes de las 6 etapas, trío y tarjetas finales al arrancar (~674 KB–1 MB antes de leer la portada). Sin `loading="lazy"`, `decoding="async"`, `fetchpriority` ni dimensiones intrínsecas (`width`/`height`). | Añadir `loading="lazy" decoding="async"` en las `<img>` fuera de la slide activa (o asignar `src` bajo demanda en `goToSlide`), `<link rel="preload">` + `fetchpriority="high"` para `apose.webp` de portada, y declarar `width`/`height` o `aspect-ratio`. |
| **P0** | **Layout 720p / Alturas justas** | **2/3** (DeepSeek Alta, GLM Baja) | En modo desktop «cero scroll» (`min-width: 960px`), `.hero-card-wrap` y `.final-hero` tienen `overflow: hidden` (L1160, L1174). En `1280×720` o `960×640`, la portada o el cierre pueden recortar el CTA principal «Abrir Visor 3D» sin permitir scroll de respaldo. | Cambiar a `overflow-y: auto` en `.hero-card-wrap` y `.final-hero` dentro de la media query desktop como válvula de seguridad, y usar `clamp()` en `.char-launch-card img` bajo `max-height: 760px`. |
| **P1** | **Accesibilidad / Modales (Foco)** | **3/3** (DeepSeek, GLM, Junie) | El `#lightboxModal` tiene `aria-modal="true"` pero no mueve el foco al abrirlo ni lo restaura al elemento disparador al cerrarlo (a diferencia del drawer, que sí guarda `drawerOpenerEl`). El drawer carece de `aria-modal="true"`. | Guardar `lightboxOpenerEl = document.activeElement`, enfocar `#btnCloseLightbox` al abrir y restaurar al cerrar; añadir `aria-modal="true"` al drawer. |
| **P1** | **Seguridad / DOM en Glosario** | **3/3** (DeepSeek, GLM, Junie) | En L2789, cuando no hay coincidencias, se interpola `query` directamente en `innerHTML` (vector de auto-XSS si se pega HTML). Además DeepSeek y GLM señalan re-render completo en cada tecla sin `debounce`. | Construir el mensaje vacío con `textContent` (o escapar HTML) y añadir `debounce` de 120–150 ms en el listener de búsqueda. |
| **P1** | **Accesibilidad / `prefers-reduced-motion`** | **3/3** (DeepSeek, GLM, Junie) | No existe regla `@media (prefers-reduced-motion: reduce)` para desactivar `fadeSlide`, transiciones y `scrollTo smooth`. | Añadir regla global `@media (prefers-reduced-motion: reduce)` desactivando animaciones/transiciones y desactivar `behavior: 'smooth'` cuando aplique. |
| **P1** | **Accesibilidad / Cortina 1:1** | **3/3** (DeepSeek, GLM, Junie) | `<input type="range" class="curtain-range">` tiene `opacity: 0`: recibe foco de teclado, pero el usuario no ve ningún anillo de foco visible. | Resaltar `.curtain-divider` o `#s3CurtainWrap` con `:focus-visible` / `:focus-within` cuando el rango tenga foco. |
| **P1** | **Accesibilidad / Estados ARIA** | **2/3** (DeepSeek, Junie) | 9 grupos de pestañas/toggles (`char-switcher`, `tab-btn`, modos de cortina, filtros) solo alternan la clase `.active` sin `aria-pressed` o `aria-selected`. | Sincronizar `aria-pressed="true|false"` en el `forEach` que ya alterna `.active`. |
| **P1** | **Rendimiento GPU / `backdrop-filter`** | **2/3** (DeepSeek, GLM) | Múltiples capas simultáneas con `backdrop-filter: blur(...)` (topbar, bottom-nav, tarjetas `.card`, toast, drawer, lightbox) penalizan GPUs móviles y dentro de iframes. | Quitar `backdrop-filter` de `.card` (usar fondo sólido/semiopaco) y desactivar blur en móvil (`<= 560px`). |
| **P1** | **Rendimiento / Reflow en Rail** | **2/3** (DeepSeek, GLM) | `buildProgressRail()` destruye y recrea los 9 botones en cada `goToSlide()`, provocando reflows y pérdida de foco al hacer clic con teclado. | Crear la rail una sola vez al iniciar y solo actualizar clases `.active`/`.done` y `aria-current="step"`. |
| **P1** | **Contenido / Consistencia IoU** | **2/3** (DeepSeek, GLM) | Se citan tres umbrales distintos de IoU: `≥97%`, `98%+` (analogía etapa 3) y `95%–97%` (glosario), mientras Sakumi muestra `97.8%`. | Unificar el criterio a una cifra coherente en toda la guía (p. ej. `≥97%`). |
| **P1** | **Tamaños táctiles y micro-textos** | **2/3** (DeepSeek, GLM) | En Pixel 6, `.tab-btn` (32px), `.step-pill` (34px) y `.rig-pill`/`.term-chip` están por debajo de 40–44px; etiquetas `.g-stage` (9.5px) y `.ba-pane-tag` (10px) son pequeñas para un niño. | Subir `min-height` táctil a ~40px en móvil/coarse pointer y elevar tipografías auxiliares a `11–12px`. |
| **P2** | **Robustez JS / `findTerm()`** | **2/3** (DeepSeek, GLM) | `findTerm()` cae silenciosamente a `GLOSSARY[0]` («IA») si falta una clave, ocultando errores tipográficos. | Devolver `null` y emitir `console.warn` si no existe la clave. |
| **P2** | **CSS muerto `.in-iframe`** | **2/3** (DeepSeek, GLM) | `document.body.classList.add('in-iframe')` (L3029) no tiene ninguna regla CSS asociada. | Usarla para mejoras reales de embed (ej. `.bottom-nav` sticky o ocultar hint de teclado) o eliminarla. |

---

## 3. Hallazgos individuales destacados (no repetidos, alto impacto)

- **DeepSeek — Salida del iframe de Google Sites (Alta):** `topViewerLink` (L1287), `btnLaunchViewer`, `btnNext` final y la redirección automática navegan **dentro del mismo iframe**, atrapando a `viewer-3d.html` (~4–5 MB con el GLB) en una ventana pequeña. Propone centralizar `goToViewer()` para abrir en pestaña nueva (`window.open(..., '_blank', 'noopener')`) cuando `isEmbeddedIframe === true` y usar `position: sticky` para `.bottom-nav` en iframe.
- **DeepSeek — Teclado en modales y inputs (Media):** En L2986, `if (e.target.tagName === 'INPUT') return;` está **antes** del `Escape`, por lo que `Esc` no cierra el drawer si el cursor está en el buscador; además `ArrowLeft/ArrowRight` siguen cambiando de slide con lightbox o drawer abiertos.
- **GLM — Flechas secuestran scroll interno (Media):** En L2991–2992, `ArrowLeft`/`ArrowRight` deberían ignorarse cuando el foco está dentro de `.glossary-scroll`, `.drawer-body` o una tarjeta desplazable.
- **DeepSeek — Comparación Antes/Después en Etapa 1 para Zorosuke y Naluffy (Media):** El panel «Antes» muestra `turntable.webp` (resultado final ya generado), perdiendo el sentido pedagógico de entrada vs salida para 2 de 3 personajes.
- **DeepSeek — Portada sin visual grande (Baja):** La slide 0 es mayormente texto y miniaturas de 54px; añadir una tira visual `A-Pose → Clay 3D` reforzaría la prioridad visual desde el segundo 1.
- **DeepSeek & GLM — Imágenes responsive (`srcset`) y reset de scroll por slide:** Servir variantes más pequeñas (~720px) para móvil de `turntable` / `albedo` / `poses`, y resetear `card.scrollTop = 0` en `goToSlide()`.

---

## 4. Plan de acción sugerido (si decides aplicarlo)

1. **Bloque Crítico (Google Sites + 720p + Carga — ~30 min):**
   - `overflow-y: auto` de respaldo en `.hero-card-wrap` y `.final-hero` + ajuste en `max-height: 760px`.
   - `goToViewer()` abriendo en nueva pestaña cuando `isEmbeddedIframe` + `.in-iframe .bottom-nav { position: sticky }`.
   - `loading="lazy" decoding="async"` + `preload` en `apose.webp` + diferir `src` de slides ocultas.
2. **Bloque Robustez y Accesibilidad (~25 min):**
   - Arreglar `keydown` (`Escape` antes del guard de `INPUT`, bloquear flechas si modal abierto o dentro de scroll).
   - Escapar / usar `textContent` en búsqueda vacía del glosario + `debounce` 150 ms.
   - Foco completo en `#lightboxModal`, `:focus-visible` en cortina, `aria-pressed` en toggles y `@media (prefers-reduced-motion: reduce)`.
3. **Bloque Pulido Visual y Móvil (~20 min):**
   - Quitar `backdrop-filter` de `.card`, construir `progressRail` una sola vez, unificar cifras IoU (`≥97%`), subir tamaños táctiles y fuentes mínimas en Pixel 6.
