# Reporte de auditoría — `pipeline-3d-guide.html` (revisor: glm-flash)

## Resumen

Guía muy sólida: comparaciones Antes/Después grandes en todas las etapas, modo desktop sin scroll vertical bien resuelto con `100dvh`, móvil con orden visual invertido (imagen primero), glosario de 39 términos verificados con popover hover/tap y slider cortina accesible por rango nativo. Verifiqué en disco las 49 imágenes WebP referenciadas (0 faltantes, ~2.1 MB total, mayor 187 KB) y que `viewer-3d.html` existe junto al HTML. Los puntos débiles son de acabado: carga ansiosa de imágenes de slides ocultas al arrancar (~1 MB innecesario), ausencia de `prefers-reduced-motion`, lightbox sin gestión de foco, y flechas de teclado que secuestran el scroll de controles internos. Nada bloqueante para publicación.

**Nota global: 8.2 / 10**

## Tabla de hallazgos

| # | Severidad | Área | Línea(s) | Problema | Optimización propuesta |
|---|---|---|---|---|---|
| 1 | Media | Rendimiento | 2525–2537, 2566–2715, 3034 | `updateCharacterViews()` asigna el `.src` de imágenes de TODAS las slides (1–6 + heroTrio + finalCards) al arrancar, aunque solo la slide 0 es visible: ~15–18 WebP (~1 MB) se descargan de golpe, penalizando TTI móvil e iframe. | Carga diferida: asignar `src` solo al activar cada slide (en `goToSlide`) o al menos añadir `loading="lazy" decoding="async"` a todos los `<img>` dinámicos. |
| 2 | Media | Accesibilidad | 253–256, 250–256 (anims), 2464 (smooth) | No existe `@media (prefers-reduced-motion: reduce)` para `fadeSlide`, transiciones (`transition: all .16s`) ni `scrollTo smooth`. | `@media (prefers-reduced-motion: reduce){ *,*::before,*::after{animation-duration:.01ms!important;transition-duration:.01ms!important} }`. |
| 3 | Media | Accesibilidad | 2135–2143, 2742–2751 | El lightbox (`role="dialog" aria-modal="true"`) no mueve el foco dentro al abrirlo ni lo restaura al cerrarlo (el drawer sí lo hace, 2853–2865 — inconsistente). | En `openLightbox`: guardar `document.activeElement` y `btnCloseLightbox.focus()`; en `closeLightbox`: restaurar el foco guardado. |
| 4 | Media | Rendimiento | 2968, 2976 | La búsqueda del glosario re-renderiza las 39 tarjetas con `innerHTML` en cada tecla, sin debounce (también `drawerSearch`). | Debounce ~150 ms: `let t; input.addEventListener('input', e => { clearTimeout(t); t = setTimeout(() => renderGlossaryCards(...), 150); })`. |
| 5 | Media | Rendimiento/iframe | 86–90, 1097–1108, 1013–1028, 987–994 | Cinco capas con `backdrop-filter: blur(4–12px)` (topbar, bottom-nav, toast, drawer, lightbox): coste GPU notable en gama baja dentro de iframe de Google Sites. | Reducir a 6–8px o desactivar en móvil: `@media (max-width: 560px){ .topbar,.bottom-nav{backdrop-filter:none} }`. |
| 6 | Media | Robustez JS | 2985–2993 | Las flechas ←/→ cambian de slide aunque el foco esté dentro de un contenedor desplazable (`glossary-scroll`, `drawer-body`, cards con `overflow-y` del modo desktop), impidiendo navegar listas con teclado. | Salir temprano si `e.target.closest('.glossary-scroll,.drawer-body,[data-pane]')` o si el foco está en un botón dentro de un scroll contenedor; o exigir `e.target === document.body`. |
| 7 | Baja | Rendimiento | 2502–2511, 2540–2553 | `heroTrio` usa `apose.webp` completo para miniaturas de 54px y `finalCharCards` usa `turntable.webp` completo para tarjetas de 190px: bytes desperdiciados (×3 cada uno). | Generar thumbs WebP (~96–200px) por personaje o `img` con `srcset`/`sizes`. |
| 8 | Baja | Rendimiento | 591–598, 1440–1444, 1542, 1693–1695 | Todos los `<img>` carecen de `width`/`height` intrínsecos (riesgo de CLS en red lenta; los contenedores acotados lo mitigan pero no lo eliminan). | Añadir `width`/`height` reales de cada WebP (o `aspect-ratio` CSS por clase). |
| 9 | Baja | Rendimiento | 2450–2466 | `buildProgressRail()` destruye y reconstruye el rail (9 botones + listeners) en cada `goToSlide`. | Construir una vez en init y solo actualizar clases `active/done` y `aria-current` en el cambio. |
| 10 | Baja | Compatibilidad iframe | 3029 | `document.body.classList.add('in-iframe')` no tiene ninguna regla CSS asociada (clase muerta; el único ajuste real de iframe es JS inline en 2496). | Eliminarla o explotarla: p. ej. `.in-iframe .nav-kbd-hint{display:none}` para ocultar el hint de teclado en embed. |
| 11 | Baja | Responsividad | 1173–1175 | En desktop sin scroll, `.final-hero { overflow: hidden }` puede recortar los botones de lanzamiento en alturas justas (960×640) sin posibilidad de scrollear. | Cambiar a `overflow-y: auto` como fallback (mantener `hidden` solo si quepa garantizado), o reducir `height: 190px` de las imágenes (1089–1092) con `min-height` bajo. |
| 12 | Baja | Accesibilidad | 746–755, 1697–1698 | El `input.curtain-range` es `opacity:0` y cubre todo el wrap: recibe foco pero no hay indicador visible de foco (el outline global de 53–58 queda invisible). | `#s3CurtainWrap:has(.curtain-range:focus-visible) .curtain-divider { outline: 2px solid var(--cyan); }` o resaltar el knob. |
| 13 | Baja | Robustez JS | 2775–2778 | `findTerm()` hace fallback silencioso a `GLOSSARY[0]` («IA») si un `data-term` no existe: un typo futuro mostraría un tooltip engañoso sin error. | Devolver `null` y no abrir el toast (o `console.warn(key)`) en su lugar. |
| 14 | Baja | Contenido/UX | 1615 vs 1703/2179, 2325 | Cifras inconsistentes del IoU: el texto promete «al 98%+», el badge de Sakumi/frente muestra **97.8%** y el glosario dice «al menos 95%–97%». | Unificar criterio («≥97%» o el mínimo real por personaje/vista). |
| 15 | Baja | Accesibilidad/UX | 980, 669–684, 2287 | Etiquetas con fuente muy pequeña: `.g-stage` 9.5px, `.ba-pane-tag` 10px, metas a 11.5px — poco legibles para el público-niño y en Pixel 6. | Subir mínimo a 11px (g-stage/ba-pane-tag) manteniendo uppercase. |
| 16 | Baja | UX móvil | 534–544, 200–214 | Targets táctiles de 32–34px (`tab-btn`, `step-pill`) por debajo de la referencia ~44px, especialmente en la rail desplazable. | En `@media (pointer: coarse)` subir `min-height` a 40–44px de esos controles. |

## Top 5 quick wins

1. **`loading="lazy" decoding="async"`** en todos los `<img>` (y asignar `src` de slides no visibles solo al llegar a ellas) — quita ~1 MB del arranque sin tocar diseño (#1).
2. **`prefers-reduced-motion`** en 3 líneas de CSS (#2) — requisito de accesibilidad casi gratis.
3. **Gestión de foco en el lightbox** (#3) — copiar el patrón ya existente del drawer (`drawerOpenerEl`, 2853–2865).
4. **Debounce del buscador de glosario** (#4) — 5 líneas, elimina re-render por tecla.
5. **`width`/`height` en `<img>`** (#8) — elimina CLS residual; los 49 ficheros están en disco y sus dimensiones son medibles con un script.

## Verificaciones positivas (sin hallazgo)

- **Assets**: 49/49 rutas `./guide-webp/**` existen en disco, 0 rotas; total ~2.1 MB (WebP ligero, mayor `albedo.webp` 187 KB) — requisito de peso cumplido.
- **Glosario**: exactamente 39 términos (contador dinámico en 3024–3027 coherente con el titular de 2060); aliases `skinning`/`swiftshader` (2414); término `iframe` presente.
- **Enlaces**: todos los externos con `target="_blank" rel="noopener noreferrer"`; herramientas citadas (Gemini, Hunyuan3D-2, xatlas, Three.js, Make-It-Animatable, Mixamo, Python/Pillow, glTF, Edge) tienen enlace; `viewer-3d.html` existe en el mismo directorio y los links llevan `?char=` propagado (2490–2497).
- **Iframe Google Sites**: detección robusta con try/catch (`window.self !== window.top`, 2447), botón «Pantalla completa» solo en embed (2494–2496), `100dvh` en shell y toast, cero uso de `localStorage` (sin riesgo sandbox), navegación final `window.location.href` dentro del propio iframe con alternativa `target="_blank"`.
- **Teclado/táctil**: Esc cierra lightbox/drawer/toast (2990); swipe móvil con umbral y exclusión de cortina/rail (2996–3017); `touch-action: pan-y`; `input[type=search]` a 16px en ≤720px (1233) evita zoom iOS; `aria-current="step"` en la rail; roles/tabindex añadidos dinámicamente a `.term`, zonas de rig y checklist QA.
