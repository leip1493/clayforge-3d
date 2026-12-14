# Auditoría de `pipeline-3d-guide.html`

## Resumen

- La guía prioriza las comparaciones visuales y en móvil pone la parte visual antes del texto; las rutas locales del visor y de los assets muestreados existen.
- Nota global: **7/10**. Hay mejoras claras en carga inicial y accesibilidad de controles antes de considerar la experiencia cerrada.
- Se detectaron una interpolación insegura del filtro del glosario y deficiencias de foco en los overlays y el slider de cortina.
- Revisión estática, sin navegador: no certifica el ajuste sin scroll a 1280×720/1440×840 ni el comportamiento real dentro de Google Sites.

## Hallazgos

| # | Severidad (Alta/Media/Baja) | Área | Línea(s) | Problema | Optimización propuesta (con snippet si aplica) |
|---|---|---|---|---|---|
| 1 | Media | Rendimiento | 2485–2537, 2566–2714, 3034; `<img>` de ejemplo: 1440–1451 | Al inicializar se llama `updateCharacterViews()`, que asigna `src` a imágenes de las seis etapas aunque estén ocultas, además de las tarjetas de los tres personajes. Las imágenes no declaran `loading`, `decoding` ni dimensiones; se solicitan más recursos de los necesarios para la primera vista. | Cargar las imágenes al activar cada etapa y usar `loading="lazy" decoding="async"` en las que no sean LCP. Añadir dimensiones o `aspect-ratio` cuando se conozcan para reservar el espacio. Priorizar únicamente la imagen visible de portada. |
| 2 | Media | Robustez JS | 2780–2790, 2968, 2976 | Si la búsqueda no encuentra resultados, el texto escrito por el usuario se concatena en `innerHTML`. El contenido se interpreta como HTML en vez de texto. | Construir el contenedor con nodos y asignar `textContent` al mensaje/consulta; no interpolar el valor de búsqueda en HTML. |
| 3 | Media | Accesibilidad | 2135–2159, 2742–2751, 2853–2865, 2990 | El lightbox declara `aria-modal="true"`, pero no lleva el foco al abrir, no lo confina ni lo devuelve al elemento que lo abrió. El drawer enfoca el buscador y restaura el foco, pero no declara `aria-modal` ni impide tabular al contenido de fondo. | Aplicar un patrón modal completo (idealmente `<dialog>`): nombre accesible, foco inicial, ciclo de foco, fondo inerte y restauración del foco al cerrar. |
| 4 | Media | Accesibilidad / cortina | 746–755, 1690–1698 | El `input[type=range]` ocupa toda la cortina y tiene `opacity: 0`; por tanto, su foco de teclado tampoco es visible. La regla global de foco no incluye inputs (53–56). | Mantener el control operable y añadir un indicador visible con `:focus-visible` al slider/knob o a su wrapper; exponer también el valor actual de forma comprensible. |
| 5 | Baja | Accesibilidad / estado | 1281–1284, 1421–1427, 2568–2569, 2906–2914 | La selección de personaje y los modos de visualización se indican cambiando la clase `active`, pero ese estado no se comunica a tecnología asistiva. Son botones, pero lectores de pantalla no anuncian cuál está seleccionado. | Para grupos de botones, sincronizar `aria-pressed="true|false"`; si se implementan como pestañas, usar el patrón completo `tablist`/`tab`/`tabpanel` y `aria-selected`. |
| 6 | Baja | Accesibilidad / movimiento | 247–255, 213–214, 543–550 | La entrada de etapas anima con `fadeSlide` y hay transiciones en controles; no hay una regla `prefers-reduced-motion`. | Respetar la preferencia del sistema, por ejemplo: `@media (prefers-reduced-motion: reduce) { .slide, .btn, .tab-btn { animation: none; transition: none; } }`. |

## Top 5 quick wins

1. Diferir las imágenes de etapas ocultas y decodificar de forma asíncrona; reservar tamaño y priorizar solo el visual inicial.
2. Cambiar el mensaje de “sin resultados” a creación de nodos y `textContent` para que la búsqueda nunca se interprete como HTML.
3. Completar el ciclo de foco y el aislamiento de fondo del drawer y del lightbox.
4. Hacer visible el foco de teclado de la cortina, aunque su input de rango sea visualmente transparente.
5. Añadir estados accesibles a los toggles y una excepción `prefers-reduced-motion` para las animaciones.

## Alcance y comprobaciones

- Solo lectura de `pipeline-3d-guide.html`, `BRIEF.md`, skills relevantes y rutas relacionadas; este reporte es el único archivo creado.
- `assets/experimental/naluffy-3d/viewer-3d.html` y assets locales muestreados están presentes. Los enlaces externos usan `target="_blank"` con `rel="noopener noreferrer"` en los casos revisados; no se verificó exhaustivamente su disponibilidad.
- No se ejecutó la presentación en navegador ni se midieron scroll/alturas en los tamaños solicitados o en Google Sites.