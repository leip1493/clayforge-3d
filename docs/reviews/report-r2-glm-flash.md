# Reporte Ronda 2 — `pipeline-3d-guide.html` (revisor: glm-flash)

## Veredicto Ronda 2

Re-auditoría completa contra el código actual: **los 16 hallazgos de mi Ronda 1 están resueltos o sustancialmente mitigados**, y las tres familias de optimización (carga diferida, layout 720p/móvil/iframe, accesibilidad/robustez) están implementadas tal como se describen en el brief, sin bugs ni regresiones funcionales detectados. La carga inicial quedó reducida de ~1 MB a ~100 KB (solo imágenes de la portada: `apose` 19.4 KB preloaded + `clay-front` 15.5 KB + `front` 23.1 KB + 2 apose del trio ~41 KB), verificado en disco (49/49 WebP, 2.08 MB total, sin rutas rotas). Quedan solo remates menores de acabado (thumbs sin srcset, 1 mismatch de atributos intrínsecos, micro-tipografías de 10–10.5 px en la portada móvil). Listo para publicación; nada bloqueante.

**Nota global Ronda 2: 9.3 / 10** (Ronda 1: 8.2 / 10) — +1.1 por rendimiento de arranque, accesibilidad y robustez teclado/modal.

## Estado de los hallazgos de Ronda 1

| R1 # | Tema | Estado | Evidencia (líneas actuales) |
|---|---|---|---|
| 1 | Carga ansiosa de slides ocultas (~1 MB) | ✅ RESUELTO | `dirtySlides` (2612), `ensureSlideRendered` (2668–2678) invocado en `goToSlide` (2684); los `<img>` de slides 1–6 nacen sin `src` (p. ej. 1603, 1607, 1612, 1705, 1709, 1844, 1848, 1963, 1967, 2057, 2063, 2067, 2194, 2200, 2204); `renderFinalCards` también diferido (2677). Preload de `apose.webp` (10) + `fetchpriority="high"` (1464). |
| 2 | Sin `prefers-reduced-motion` | ✅ RESUELTO | Bloque CSS (1401–1409) + `prefersReducedMotion()` en `scrollTo` del rail (2611, 2664). |
| 3 | Lightbox sin gestión de foco | ✅ RESUELTO | `lightboxOpenerEl` guarda `activeElement` (2974), `btnCloseLightbox.focus()` al abrir (2980), restauración al cerrar (2985–2986). Paridad con el drawer (3098–3110). |
| 4 | Búsqueda de glosario sin debounce | ✅ RESUELTO | Debounce 130 ms en `glossarySearch` (3220–3225) y `drawerSearch` (3234–3239). |
| 5 | Cinco capas con `backdrop-filter` | ✅ RESUELTO | `.card` ya sin `backdrop-filter` (342–351); los 5 overlays restantes (topbar 97–98, bottom-nav 1189–1190, toast 1101–1102, drawer 1071–1072, lightbox 1119–1120) se desactivan en ≤560px (1353–1357). |
| 6 | Flechas secuestran scroll de controles | ✅ RESUELTO | `Escape` antes del guard (3249), guard INPUT/TEXTAREA/SELECT/contentEditable (3255), guard `.glossary-scroll,.drawer-body` (3256), bloqueo total de flechas con modal abierto (3250–3251). |
| 7 | Thumbs de 54/190 px usando imágenes completas | ⚠️ PARCIAL | Sin cambiar: `heroTrio` usa `ch.apose` completo (2752) y `finalCharCards` `ch.turntable` completo (2706), sin `srcset`. Mitigado porque hoy cargan diferido (trio en slide 0 ~41 KB extra; finalCards solo al llegar a slide 8, ~70–78 KB por imagen). Pendiente como quick win menor. |
| 8 | `<img>` sin `width`/`height` intrínsecos | ✅ RESUELTO | Todos los `<img>` estáticos y dinámicos tienen atributos (1464–1475, 1603–1612, 1705–1714, 1844–1858, 1963–1972, 2057–2067, 2194–2204, 2706, 2752). Única excepción razonable: `lightboxImg` (2304), modal acotado. Ver hallazgo nuevo #2 por un mismatch puntual. |
| 9 | `buildProgressRail` reconstruido por cambio | ✅ RESUELTO | Construido una vez en init (3300); `updateProgressRail` solo alterna clases/`aria-current` y auto-scroll (2646–2666). |
| 10 | Clase `in-iframe` muerta | ✅ RESUELTO | Ahora con 3 reglas CSS reales: `.in-iframe .bottom-nav` sticky (1397), `.app-shell` sin padding (1398), `.nav-kbd-hint` oculto (1399). |
| 11 | `.final-hero` podría recortar botones | ✅ RESUELTO | `.final-hero { overflow-y: auto }` en desktop (1262–1265) y `.hero-card-wrap { overflow-y: auto }` (1244–1250); compactación `max-height: 760px` (1268–1295) con `height` de imágenes reducida (1294, 1339). |
| 12 | Cortina sin indicador de foco | ✅ RESUELTO | `:has(.curtain-range:focus-visible)` + fallback hermano (827–834): outline en `curtain-divider` y halo en `curtain-knob`. |
| 13 | `findTerm` fallback silencioso a «IA» | ✅ RESUELTO | `console.warn` + `return null` (3017–3022); `showTermToast` aborta si `!g` (3078–3079). |
| 14 | Cifras IoU inconsistentes | ✅ RESUELTO | Criterio unificado «≥97%» en portada (1494), etapa 3 (1778, 1791), tools (1797), badge (1866) y glosario (2488, «97.8%–99.4%» coincide con los datos por vista de `CHARS`, 2342–2346/2371–2375/2400–2404). |
| 15 | Tipografías mínimas ilegibles | ✅ RESUELTO (esencial) | `.ba-pane-tag` 10→11px (747), `.g-stage` 9.5→11px (1061). Quedan micro-etiquetas de 10–10.5px en portada: ver hallazgo nuevo #1. |
| 16 | Targets táctiles <36px | ✅ RESUELTO | `tab-btn/zoom-btn` 40px (1340, 1347), `term-chip/rig-pill` 36px (1341, 1348), `step-pill` 38px (1342, 1349), switcher y botones topbar 36px (1329–1330), bottom-nav 40px (1381), ajustes ≤420px (1384–1389). |

## Nuevos hallazgos y regresiones

| # | Severidad | Área | Línea(s) | Problema | Propuesta |
|---|---|---|---|---|---|
| 1 | Baja | Tipografía móvil | 395–397, 1367 | `.hero-mini-step span` sigue en 10.5px y baja a 10px en ≤560px, contradiciendo la meta declarada de «tipografías mínimas ≥11px» en la portada (la vista más vista). | Subir a 11px en ambas reglas; con `white-space: nowrap` no rompe el layout. |
| 2 | Baja | CLS/atributos intrínsecos | 1603 + 2815 | `#s1BeforeImg` declara `width="1400" height="788"` (hoja de Sakumi) pero en Zorosuke/Naluffy recibe `turntable.webp` (1440×960): el `aspect-ratio` reservado difiere del real hasta cargar. Sin distorsión (CSS manda con `object-fit: contain`), pero el espacio reservado «salta» al swap de personaje. | Ajustar los atributos dentro de `updateSlide1` según `c.sheet` (1400×788 vs 1440×960), o dar al pane un `aspect-ratio` CSS fijo. |
| 3 | Baja | Rendimiento (pendiente R1 #7) | 2706, 2752 | `finalCharCards` (cards de 190px) usa `turntable.webp` completo (~70–78 KB ×3) y `heroTrio` (thumbs de 54px) usa `apose.webp` completo (~19–22 KB ×3); sin `srcset`/`sizes`. | Generar thumbs WebP ≤200px (ahorro ~60–70% en esas 6 imágenes) o `srcset` con el mismo fichero escalado. |
| 4 | Baja | Rendimiento fino | 2879–2882, 2927–2929, 2937–2939 | Al renderizar por primera vez la slide 3/5/6, `updateSlideN` asigna `src` también de imágenes de modos ocultos (cortina en split, before/after en modo full): 1–2 descargas WebP extra por visita que quizá nunca se vean. | Asignar `src` solo a las imágenes del modo activo (o al cambiar de modo); los contenedores ya existen con `display:none`. |
| 5 | Info | Accesibilidad | 2972–2991 | El lightbox mueve el foco dentro y lo restaura (bien), pero no hay trampa de Tab: con Tab se puede salir al fondo mientras `aria-modal="true"` está activo. | Trampa de foco en `keydown Tab` dentro del lightbox (mismo patrón pedido para drawer en R1, que tampoco la tiene) o `inert` en `.app-shell` mientras el modal está abierto. |
| 6 | Info | UX | 2990 | Clic sobre la imagen del lightbox lo cierra (además del botón y el backdrop): puede sorprender a quien intenta «seleccionar/copiar» la imagen ampliada. | Cerrar solo con botón/backdrop/Escape, o dejarlo como decisión documentada. |

Sin bugs funcionales ni regresiones detectados: la lógica de `dirtySlides` + `ensureSlideRendered` re-renderiza correctamente al cambiar de personaje (2781–2782), `?char=`/`?slide=` se respetan en init (3285–3288), el reset de `s1Mode` al ocultar la pestaña «Lámina» en Zorosuke/Naluffy es correcto (2765–2771), `goToViewer` hace `_blank`+fallback en iframe (2614–2622), y la batería de guards de teclado (3248–3259) y swipe (3262–3283) no interfiere con la cortina ni con inputs.

## Quick wins restantes

1. Thumbs WebP o `srcset` para `heroTrio`/`finalCharCards` (#3, R1 #7) — único ahorro relevante que queda (~0.4 MB en la slide final).
2. Subir `hero-mini-step span` a 11px (#1) — 2 líneas.
3. Sincronizar `width/height` de `#s1BeforeImg` por personaje (#2) — 4 líneas en `updateSlide1`.
4. Asignar `src` solo de imágenes del modo visible en slides 3/5/6 (#4) — ~6 líneas.
