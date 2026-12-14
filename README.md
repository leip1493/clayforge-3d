# ClayForge 3D

Pipeline local de costo $0 para convertir referencias 2D en assets 3D PBR esculpidos (`.glb`), con proyección multivista *clay-locked*, auto-rigging, clips de animación, exportación compatible con Mixamo y visor interactivo Three.js.

Pensado como base evolutiva para **personajes, props, vehículos y otros assets 3D**.

## Estructura

| Ruta | Descripción |
|---|---|
| `index.html` | Entrada principal (redirige a `pipeline-3d-guide.html`) |
| `pipeline-3d-guide.html` | Presentación interactiva paso a paso con glosario y comparativas |
| `viewer-3d.html` | Visor WebGL PBR (Three.js) con soporte `.glb` y retargeting `.fbx` de Mixamo |
| `guide-webp/` | Capturas WebP optimizadas usadas por la guía |
| `assets/characters/` | Assets 3D actuales (`naluffy/`, `zorosuke/`, `sakumi/`: mallas `.obj`, vistas ortográficas, atlas PBR, `.glb` PNG/WebP/JPEG, props Sculta, Mixamo `.zip`/`.fbx`, scripts `.py`) |
| `scripts/` | Utilidades del pipeline ([`optimize_glb_textures.py`](scripts/optimize_glb_textures.py) para variantes WebP/JPEG) |
| `.agents/skills/` | Skills locales para agentes: [`sculta`](.agents/skills/sculta/SKILL.md) y [`clayforge-props-optimization`](.agents/skills/clayforge-props-optimization/SKILL.md) |
| `docs/reviews/` | Auditorías HTML y reportes consolidados de revisión |
| `docs/investigaciones/` | Análisis de herramientas y arquitectura: [`sculta/`](docs/investigaciones/sculta/), [pipeline intercambiable](docs/investigaciones/pipeline-intercambiable.md) y [optimización WebP/JPEG](docs/investigaciones/optimizacion-texturas-glb.md) |

## Vista local rápida

```powershell
python -m http.server 8001 --bind 0.0.0.0 --directory .
```

* Guía interactiva: `http://127.0.0.1:8001/pipeline-3d-guide.html`
* Visor 3D: `http://127.0.0.1:8001/viewer-3d.html`
