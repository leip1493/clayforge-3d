# Reglas del proyecto — ClayForge 3D

- **Visor genérico (`viewer-3d.html`):** nunca incrustar props específicos de un personaje vía JavaScript (`bone.add`). Todo prop permanente debe fusionarse dentro del `.glb` en Python con *skinning* rígido (`JOINTS_0` / `WEIGHTS_0 = 1.0`).
- **Props y pose de manos:** inspeccionar las manos y coordenadas reales del `.glb` antes de colocar armas. Con palmas abiertas, integrar props envainados en `Hips`/`Spine2` y conservar variantes con y sin props cuando sea opcional.
- **Optimización de texturas GLB:** comprimir únicamente `baseColorTexture` (`albedo`), **nunca** `pbr-mr` ni mapas lineales. Usar `-webp.glb` (`EXT_texture_webp`) en `viewer-3d.html` / presentaciones, `-jpg.glb` para compatibilidad glTF 2.0 sin extensiones, y mantener el maestro PNG intacto.
- **Sculta en este repo:** usar Sculta solo para props *hard-surface*, QA geométrico (`lint`/`features`), placas *clay* o LOD pre-bake; **prohibido** hacer round-trip o `remesh` sobre el `.glb` final texturizado/animado. Ver `.agents/skills/clayforge-props-optimization/SKILL.md`.
- **Entorno Windows:** en PowerShell 5.1 usar `curl.exe` (no el alias `curl`), y no usar el módulo `implicits`/`gsl` de Sculta en Windows (sin soporte nativo).
