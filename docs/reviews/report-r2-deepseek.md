# Re-auditoría Ronda 2 — `pipeline-3d-guide.html` (revisor: **deepseek**)

## Veredicto Ronda 2

Salto grande y bien ejecutado: la carga inicial baja de **~674 KB a ~102 KB** (medido: 3 × `apose` + `clay-front` + `front`; el resto de etapas se pide al entrar), el **1280×720 ya no recorta** la portada ni el CTA final (medido: portada 486/480 px, cierre 567/567 px, etapa 496/496 px), y 14 de los 24 hallazgos de R1 quedan cerrados con el código actual.

Pero quedan **dos defectos que atacan justo el requisito de Google Sites**: (1) la salida al visor en iframe sigue navegando el iframe porque `window.open(..., 'noopener')` devuelve `null` por especificación y dispara el fallback (verificado en Edge); (2) la barra inferior `sticky` del embed es **inerte** porque `overflow-x:hidden` en `html/body/.app-shell` rompe `position:sticky` (medido: nav a 1509 px tras scroll 300; esperado 860).

Fuera de eso, el trabajo es sólido: carga diferida real, foco de lightbox, `aria-pressed`, debounce/escape del glosario, IoU unificado y `prefers-reduced-motion`.

**Nota R2: 8,7 / 10** (R1: 7,5 / 10).

## Método (solo lectura)

Leído el archivo completo (3096 líneas) y verificados tamaños/dimensiones de los 49 WebP en disco; `node --check` del script embebido (OK); auditoría estática (39 términos, 38 `data-term` distintos y **0 huérfanos**, 110 ids sin duplicados, 25/25 `<img>` con `alt` y `draggable="false"`, 41 enlaces con `noopener` cuando abren pestaña). Layout medido con Edge headless (`--dump-dom` sobre la página real servida en un iframe de 412×915 / 960×640 / 1280×720; Edge viejo limita el layout a 492 px con `--window-size=412`, por eso se midió dentro de un iframe de 412 px: `scrollWidth` = 412 px, **sin desborde horizontal**). Comportamiento de `window.open` y de `position:sticky` probado con páginas mínimas en el mismo Edge. Solo se ha escrito este reporte; los artefactos de prueba quedaron en `%TEMP%`.

## 1. Estado de los 24 hallazgos de R1

| # | Hallazgo (R1) | Estado | Línea(s) actuales | Comprobación |
|---|---|---|---|---|
| 1 | Portada/cierre recortados a 720p | **Resuelto** | 1244–1250, 1262–1265, 1268–1295, 1294 | `overflow-y:auto` + compactación + `clamp()`; 1280×720 verificado sin recorte. Borde 960×640 → N5. |
| 2 | Carga ansiosa (~674 KB) | **Resuelto** | 10, 1464, 2612, 2668–2678, 2702–2722, 2781–2782 | `preload`/`fetchpriority` + `dirtySlides`/`ensureSlideRendered`; imágenes de etapas sin `src` hasta visitarlas. Inicial ≈ **101,8 KB**. |
| 3 | CTA del visor atrapado en el iframe | **Parcial (regresión)** | 2614–2622, 2731, 2736, 3130, 3243 | `goToViewer()` existe, pero `noopener` devuelve `null` → el fallback navega el iframe. Ver N1. |
| 4 | `Escape` y flechas con modales/inputs | **Resuelto** | 3248–3259 | `Escape` va primero; guarda de modal y de `.glossary-scroll`/`.drawer-body`. |
| 5 | Foco del lightbox + `aria-modal` del drawer | **Parcial** | 2310, 2311, 2970–2991, 3099–3110 | Foco inicial/retorno y `aria-modal` sí; **no hay trampa de foco** ni `inert`. Ver N4. |
| 6 | Estados de pestañas sin ARIA | **Resuelto** | 2624–2630, 2726, 2793, 2841, 2876–2877, 2893, 2924, 2936, 2947, 2962, 3145–3151, 3227–3230 | `syncPressed()` sincroniza `aria-pressed` en todos los grupos. |
| 7 | Objetivos táctiles pequeños | **Parcial** | 1329, 1340–1349, 2290, 2301, 2316 | Pestañas/chips/pills/rail a 36–40 px en móvil/coarse; cierres de modales siguen a 28–34 px. Ver N7. |
| 8 | Textos auxiliares de 9,5–11 px | **Parcial** | 225, 539, 747, 879, 1061, 1363–1364; restos en 238, 395, 420, 516, 573, 901, 994, 1212, 1367 | Los principales suben a 11–13,8 px; quedan 8 etiquetas a 10,5 px y una a 10 px. Ver N7. |
| 9 | `backdrop-filter` en tarjetas | **Resuelto** | 342–343, 1354–1357 | `.card` opaca; blur solo en chrome y desactivado ≤560 px, con prefijo `-webkit-`. |
| 10 | Rail reconstruida en cada navegación | **Resuelto** | 2633–2644 (una sola llamada en 3300), 2646–2666 | Solo clases/`aria-current`; un `scrollTo` por navegación. |
| 11 | XSS y re-render del glosario | **Resuelto** | 3015, 3032–3034, 3220–3225, 3234–3239 | `escHtml()` en el vacío + debounce de 130 ms en ambos buscadores. |
| 12 | Tres umbrales de IoU | **Resuelto** | 1493, 1778, 1791, 1797, 2325 | Todo a ≥97 % (y 97,8–99,4 % medido); grep de “98 %”/“95 %” = 0. |
| 13 | “Antes” de Zorosuke/Naluffy era el resultado | **Parcial** | 2802–2812, 1603 | Etiqueta honesta (“Referencia 6 vistas · resultado”), pero el `alt` y el `width/height` siguen siendo los de una entrada 2D. Ver N8. |
| 14 | 4,4 MB repetido como entrada y salida | **Resuelto** | 2051, 2080 | Ahora dice “Entrada: .GLB recién exportado (4.4 MB)”. |
| 15 | `findTerm()` silencioso | **Resuelto** | 3017–3022, 3079 | `console.warn` + `null`; `showTermToast` sale si no existe. |
| 16 | CSS/JS muerto | **Parcial** | 1397–1399, 3295, 1432 | `.in-iframe` ya tiene reglas, `--rose` y el `position:static` duplicado desaparecieron; `.top-viewer-btn` sigue sin CSS. |
| 17 | `transition: all` y hovers | **Resuelto** | 176, 182–184, 888, 897–899, 925, 1169, 1172–1174 | Propiedades enumeradas y `translateY` solo con `hover:hover`. |
| 18 | Sin `srcset` en móvil | **Pendiente** | Todo el archivo (grep = 0) | Sigue sirviendo 1024²/1440 px a 412 px. Impacto bajo con 2,08 MB totales. |
| 19 | Costura de la cortina + foco invisible | **Parcial** | 763–767, 781–786, 827–834, 1860–1861 | Costura corregida (ambos `#f4f6fb`); foco solo vía `:has()` y el selector `+` es inerte (ver N9). |
| 20 | Lightbox genérico / sin cierre / arrastre | **Resuelto** | 2972–2980, 2989–2991, 2304 | `alt` = título, clic en imagen cierra y 25/25 imágenes con `draggable="false"`. |
| 21 | Scroll interno persistente por etapa | **Resuelto** | 2688–2689 | `scrollTop = 0` en tarjeta/portada/cierre al cambiar de slide. |
| 22 | Nav inferior atrapada al fondo del iframe | **No resuelto** | 47, 81, 1300, 1397–1398 | La regla `sticky` existe pero es inerte por `overflow-x:hidden` (evidencia en N2). |
| 23 | Portada sin visual grande | **Resuelto** | 1462–1477 | Tira A-Pose → Molde → Pintado (58 px, 46 px en compacto). |
| 24 | Meta e higiene | **Parcial** | 6–8, 47, 81 | Añadidos `description`, `color-scheme` y `theme-color`; sigue `overflow-x:hidden`, que además causa N2. |

**Resumen:** 14 resueltos · 8 parciales · 1 pendiente · 1 no resuelto.

## 2. Nuevos hallazgos y regresiones

| # | Severidad | Área | Línea(s) | Problema | Propuesta |
|---|---|---|---|---|---|
| N1 | **Alta** | iframe / salida al visor | 2614–2622, 3130, 3243 | `window.open(href,'_blank','noopener,noreferrer')` devuelve **`null` por especificación** cuando se usa `noopener` (verificado en Edge: `noopener_return_is_null=true`, `plain_return_is_null=false`). Por tanto `if (!win) window.location.href = href` **siempre** se ejecuta: el botón “Abrir Visor 3D” del pie y la auto-redirección navegan el iframe (y además pueden abrir la pestaña), reapareciendo el problema de R1 #3. | Detectar el bloqueo sin `noopener` en features: ```js\nfunction goToViewer(charId = currentChar){\n  const href = `./viewer-3d.html?char=${charId}`;\n  if (!isEmbeddedIframe) { location.href = href; return; }\n  const win = window.open(href, '_blank');\n  if (win) { try { win.opener = null; } catch (_) {} return; }\n  location.href = href; // solo si el popup está bloqueado\n}\n``` (o `a.target='_blank'; a.rel='noopener'; a.click()` sin fallback). |
| N2 | **Media** | iframe / nav inferior | 47, 81, 1300, 1397–1398 | `.in-iframe .bottom-nav{position:sticky}` **no funciona**: `html, body` y `.app-shell` tienen `overflow-x:hidden`, lo que convierte a esos ancestros en contenedores de scroll que no scrollean. Medido en la página real a 412×915: tras `scrollTo(0,300)`, `nav.top` = **1509 px** (esperado 860); prueba mínima: sticky normal = 550, con `overflow-x:hidden` = 1700. En Google Sites móvil la nav se va con el scroll, que era el hallazgo #22. | Sustituir `overflow-x:hidden` por `overflow-x:clip` (no crea scroll container; verificado: sticky = 550), al menos en `html`, `body` y `.app-shell`; o quitar el `hidden` y corregir lo que desborde en QA. |
| N3 | **Media** | iframe / auto-redirección | 3119–3135, 3130 | El `setTimeout` de 5 s pierde la activación de usuario: en Safari/iOS (y al límite en Chrome) el `window.open` del temporizador se bloquea; con N1 acaba navegando el iframe. | En iframe, ejecutar `goToViewer()` **dentro del clic** (sin cuenta atrás) o desactivar la auto-redirección y dejar solo los enlaces `_blank`. |
| N4 | **Media** | Accesibilidad de modales | 1078–1092, 2298–2306, 2972–2991, 3099–3110 | `aria-modal` y foco inicial/retorno están, pero **no hay trampa de foco** ni fondo inerte: con Tab se sale del lightbox/drawer a la página oculta. Además, elegir un personaje en `.char-launch-card` (2702–2722) o `.trio-card` (2749–2763) re-renderiza la rejilla y **pierde el foco** en `body`. | Al abrir: `document.querySelector('.app-shell').inert = true` + ciclo de Tab entre focusables del modal; al cerrar, `inert = false`. Tras `renderFinalCards`/`heroTrio`, devolver foco a `[data-launch="${id}"]` / `[data-pick="${id}"]`. |
| N5 | **Baja** | Layout en el borde del modo cero-scroll | 1216–1266, 1268–1295, 1311–1323 | A 960×640 (mínimo del modo) la rail salta a **dos filas (68 px)** y la portada necesita scroll interno: **517 px de contenido / 373 visibles** (medido). No recorta porque la válvula funciona, pero incumple “sin scroll vertical” en el borde y el cierre sí cabe (454/454). | Extender el carrusel `nowrap` de la rail hasta ~1100 px (o acortar etiquetas) y, bajo `max-height:700px`, ocultar/compactar la tira del trío para recuperar ~60 px. |
| N6 | **Baja** | CSS latente en el cierre | 1145–1155, 1262–1265 | `.final-hero{justify-content:center}` + `overflow-y:auto`: si el contenido crece (zoom de texto, traducción, fuente del sistema más grande), la parte superior se recorta **arriba** y no se puede alcanzar con scroll. Hoy 1280×720 (567/567) y 960×640 (454/454) caben exactos. | `justify-content: safe center` (o `flex-start` + márgenes `auto` en el primer/último hijo). |
| N7 | **Baja** | Táctil y microtextos | 2290, 2301, 2316, 238, 395, 420, 516, 573, 901, 994, 1212, 1367 | Los cierres de toast/lightbox/drawer miden 28/34/34 px, por debajo de los 36–40 del resto en móvil; y quedan 8 etiquetas a 10,5 px (y la tira de la portada a 10 px ≤560), así que la afirmación “tipografías mínimas ≥11 px” no se cumple al 100 %. | ```css\n@media (pointer:coarse){\n  #btnCloseToast,#btnCloseLightbox,#btnCloseDrawer{min-height:40px}\n}\n``` y subir `.tools-box .lbl`, `.terms-row .lbl`, `.analogy-box .tag`, `.hero-mini-step span`, `.st-num`, `.kbd` a 11–11,5 px. |
| N8 | **Baja** | Accesibilidad / contenido de la nueva portada | 1462–1477, 2994–2999, 1603, 2808–2811 | Las miniaturas de la tira nueva abren el lightbox con clic pero **no son enfocables** (el resto de etapas tiene su botón “🔍 Ampliar”); y para Zorosuke/Naluffy el “Antes” inyecta la turntable (1440×960) con `alt` “Imagen 2D inicial antes del recorte” y `width/height` 1400×788, que no corresponden. | Añadir `tabindex="0" role="button"` + `Enter/Space` a `.hero-mini-step img` (o envolverlas en `<button>`); actualizar `alt` y `width/height` de `#s1BeforeImg` cuando `!c.sheet`. |
| N9 | **Baja** | Higiene / rendimiento menor | 827–831 vs 1860–1861, 1432, 1464–1474, 1844–1858, 2752, 2304 | (a) `.curtain-range:focus-visible + .curtain-divider` **nunca** coincide: el divider va antes del input en el DOM; solo salva `:has()` (sin fallback en navegadores viejos). (b) `.top-viewer-btn` sigue sin regla. (c) 8 `<img>` sin `decoding="async"` (3 previews de portada, 4 de la cortina y la plantilla del trío). (d) `#lightboxImg` sin `width/height` (aceptable, pero CLS en el modal). | Mover el `<input>` antes del divider o borrar el selector muerto y añadir `.curtain-wrap:focus-within .curtain-divider`; quitar la clase o estilizarla; añadir `decoding="async"` a las 8; fijar dimensiones al abrir el lightbox con `naturalWidth/Height`. |
| N10 | **Baja** | Documentación del embed | 2258–2260, 2614–2622 | No se documenta el `sandbox` de Google Sites: con `sandbox` sin `allow-popups`, los `target="_blank"` se bloquean en silencio y el usuario no ve reacción. | Incluir el snippet de embed con `allow-popups allow-popups-to-escape-sandbox` (o un aviso de “si no abre, desactiva el sandbox”). |

## 3. Pendientes restantes (orden recomendado)

1. **N1** — corregir el fallback de `goToViewer()`: es lo único que mantiene roto el requisito de iframe.
2. **N2** — `overflow-x:clip` (o quitar `hidden`) para que la nav `sticky` del embed funcione de verdad.
3. **N3** — auto-redirección dentro del gesto o desactivada en iframe.
4. **N4** — trampa de foco/`inert` y foco tras re-render de tarjetas.
5. **N5/N6/N7** — borde 960×640, `safe center` del cierre, cierres táctiles y microtextos <11 px.
6. **R1 #18 y #19** — `srcset` opcional y fallback de foco sin `:has()`.

## 4. Verificado correcto (no romper)

- 39 términos de glosario, **0 `data-term` huérfanos**, 38 usados y alias correctos (`swiftshader`→`headless`).
- 25/25 `<img>` con `alt` y `draggable="false"`; 41 enlaces con `rel="noopener noreferrer"` cuando abren pestaña.
- `width`/`height` declarados coinciden con los WebP reales (768², 1500×495, 1440×960, 1440×1080, 1024², 1400×788); única excepción funcional: `#s1BeforeImg` con turntable (N8).
- 110 ids sin duplicados; `node --check` del script embebido OK.
- 412×915 sin desborde horizontal (`scrollWidth=412`); 1280×720 sin recorte en portada, etapa 1 y cierre.
- Assets totales: 2,08 MB; 49/49 WebP existen. Carga inicial ≈102 KB.
