# Reauditoría Ronda 2 — `pipeline-3d-guide.html`

**Veredicto:** Las optimizaciones resuelven cinco de mis seis hallazgos de R1 y mejoran carga diferida, seguridad del glosario y accesibilidad de controles. El manejo de foco de los diálogos sigue incompleto y detecté una regresión al abrir el visor desde un iframe, además de un bloqueo parcial de las flechas en áreas desplazables. **Nota: 8/10 (↑1 respecto a 7/10 en R1).** Revisión estática; no se validó el comportamiento visual en navegador ni en dispositivos.

## Estado de hallazgos de R1

- **Resueltos:** #1 carga diferida por etapa y dimensiones intrínsecas (`10`, `1464–1474`, `2612`, `2668–2678`, `2744–2746`); #2 escape del texto de búsqueda (`3015`, `3032–3034`); #4 foco visible de la cortina (`827–834`); #5 estados `aria-pressed` sincronizados (`2624–2629`, `2876–2877`, `3227–3231`); #6 movimiento reducido (`1401–1409`).
- **Parcial / pendiente:** #3 el lightbox y el drawer reciben foco inicial y lo restauran al cerrar (`2972–2987`, `3098–3109`), y ambos declaran `aria-modal` (`2298`, `2310`); falta confinar el foco dentro del diálogo y aislar el contenido de fondo, por lo que el foco puede escapar.

## Nuevos hallazgos o regresiones

| # | Severidad | Área | Línea(s) | Problema | Propuesta |
|---|---|---|---|---|---|
| 1 | Media | Iframe / navegación | 2614–2619 | Con `noopener` (también implícito por `noreferrer`), `window.open()` devuelve `null` aunque haya abierto la pestaña. El fallback interpreta ese retorno como bloqueo y navega también el iframe actual al visor. | Usar un enlace nativo con `target="_blank"` y `rel="noopener noreferrer"` para esta acción, sin inferir bloqueo a partir del retorno `null`. |
| 2 | Baja | Teclado / áreas desplazables | 1235–1239, 1311–1322, 3255–3258 | El manejador de flechas solo excluye `.glossary-scroll` y `.drawer-body`; no excluye el carril horizontal ni las tarjetas desplazables. Con un control dentro de esas áreas enfocado, las flechas pueden cambiar de etapa en vez de operar el área. | Excluir también los contenedores desplazables relevantes (o detectar si el objetivo está dentro de uno antes de ejecutar la navegación global). |
