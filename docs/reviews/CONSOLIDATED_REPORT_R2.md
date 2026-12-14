# Reporte Consolidado Ronda 2 — `pipeline-3d-guide.html`

> **Archivo auditado:** `assets/experimental/naluffy-3d/pipeline-3d-guide.html` (3309 líneas)  
> **Revisores independientes (Ronda 2):**  
> - **DeepSeek** (`report-r2-deepseek.md`): **8,7 / 10** (R1: 7,5 → **+1,2**)  
> - **GLM-5.3-Flash** (`report-r2-glm-flash.md`): **9,3 / 10** (R1: 8,2 → **+1,1**)  
> - **Junie** (`report-r2-junie.md`): **8,0 / 10** (R1: 7,0 → **+1,0**)  
> **Promedio Ronda 2:** **8,7 / 10** (Ronda 1: **7,6 / 10** — mejora **+1,1 puntos**)

---

## 1. Qué quedó validado y cerrado

- **Carga inicial ~102 KB (vs ~674 KB antes):** `dirtySlides` + `ensureSlideRendered` + `<link rel="preload" fetchpriority="high">` funcionan sin errores; 49/49 WebP y 39/39 términos verificados.
- **Desktop `1280×720` y Pixel 6 (`412×915`):** `1280×720` entra sin recortar portada ni cierre, y en `412×915` hay **0 desborde horizontal** (`scrollWidth === clientWidth`).
- **Seguridad y accesibilidad base:** `Escape` cierra modales incluso con el foco en `#drawerSearch`; `escHtml()` + debounce 130 ms en glosario; `aria-pressed` sincronizado; `@media (prefers-reduced-motion: reduce)`; `backdrop-filter` removido de `.card` y móvil `≤560px`; `progressRail` ya no se destruye al navegar; cifras IoU unificadas en `≥97%`.

---

## 2. Dos bugs reales detectados para Google Sites (prioridad alta)

1. **`window.open` con `noopener` siempre devuelve `null` → navega también el iframe** *(detectado por DeepSeek N1 y Junie #1 — L2614–2622)*  
   Por especificación HTML, `window.open(href, '_blank', 'noopener,noreferrer')` retorna `null` incluso cuando sí abre la nueva pestaña. El fallback `if (!win) window.location.href = href` se ejecuta siempre, atrapando el visor dentro del iframe.  
   **Fix:** abrir con `const win = window.open(href, '_blank'); if (win) { try { win.opener = null; } catch (_) {} return; }` (o confiar en `<a target="_blank" rel="noopener noreferrer">` sin fallback automático) y en iframe evitar auto-redirección por `setInterval` (DeepSeek N3).

2. **`overflow-x: hidden` anula `position: sticky` de `.in-iframe .bottom-nav`** *(detectado por DeepSeek N2 — L47, L81, L1397)*  
   `overflow-x: hidden` en `html, body` y `.app-shell` crea un contenedor de scroll que impide que `.bottom-nav` se quede fija al hacer scroll dentro de un iframe en móvil.  
   **Fix:** sustituir `overflow-x: hidden` por `overflow-x: clip` en `html, body` y `.app-shell`.

---

## 3. Remates recomendados (Media/Baja)

| Prioridad | Qué | Dónde | Solución |
|---|---|---|---|
| **Media** | Confinar foco en modales (`inert` / Tab trap) + preservar foco al cambiar personaje en tarjetas | `openLightbox`, `openDrawer`, `renderFinalCards`, `heroTrio` | Poner `inert = true` en `.app-shell` al abrir lightbox/drawer (restaurar al cerrar) y devolver foco a `[data-launch]` / `[data-pick]`. |
| **Baja** | Cierres de modales <36 px y microtextos 10–10.5 px | `#btnCloseToast/Lightbox/Drawer`, `.hero-mini-step span`, `.tools-box .lbl`, etc. | Subir cierres a `min-height: 40px` en táctil (`pointer: coarse`) y textos a `11px`. |
| **Baja** | Coherencia de `#s1BeforeImg` (`1400×788` vs `1440×960`) y foco en miniaturas de portada | `updateSlide1`, `.hero-mini-step img` | Actualizar `width`/`height`/`alt` de `#s1BeforeImg` según `c.sheet`; añadir `tabindex="0" role="button"` y Enter/Space en `.hero-mini-step img`. |
| **Baja** | Orden DOM de `.curtain-range` y exclusión de flechas en `.progress-rail` | L827, L1860, L3256 | Mover `<input class="curtain-range">` antes de `.curtain-divider` para fallback sin `:has()`, añadir `.progress-rail` al guard de flechas y `justify-content: safe center` en `.final-hero`. |
| **Opcional** | Cargar imágenes solo del modo visible en Slides 3/5/6 y `srcset` en thumbs | `updateSlide3/5/6`, `heroTrio`, `finalCharCards` | Evitar asignar `src` a modos ocultos hasta hacer clic en la pestaña. |
