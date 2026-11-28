# Implementation Plan: Tamaño del cuadro y las piezas del Tangram

## Overview

Rutas relativas a `Synapz/frontend/web/src/`, salvo que se indique otra cosa. Los comandos de `pnpm` se ejecutan en `Synapz/frontend/web`. No se añaden dependencias, no se ejecuta `pnpm dev` y los scripts de verificación van en `/tmp`. Las capturas de pantalla se guardan en `/tmp/tangram-shots/` y NO se borran al terminar (el orquestador las revisa).

## Tasks

- [x] 1. Geometría y presentación del cuadro
  - [x] 1.1 Nuevas medidas del cuadro y reserva compacta
    - En `lib/games/tangram.ts` redefinir `FIGURE_AREA`, `RESERVE_AREA` y `BOARD_AREA`, reescribir `initialLayout()` según el diseño (dos triángulos grandes entrelazados, piezas pequeñas apiladas) y cambiar `snap` para alinear a la rejilla de 0.25 el primer vértice de la pieza en lugar de su centroide, sin cambiar `polygonOf`, `matchPieces`, `isFigureComplete` ni las definiciones de las figuras. Verificar con scripts en `/tmp` las propiedades 1 a 5.
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 4.1, 4.2, 4.3, 4.4, 5.2, 5.3, 5.4_
  - [x] 1.2 Proporción, escala y altura del tablero
    - En `components/games/TangramBoard.tsx` (y `TangramGame.tsx` si hace falta) usar la proporción del `viewBox` con `aspect-ratio`, sin bandas vacías, con un ancho máximo que dé al menos 40 px por unidad cuando hay espacio. Medir la escala real y capturar pantallas en Firefox.
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 2.1, 2.2, 2.3, 2.4, 5.1, 5.4_

- [x] 2. Documentación y verificación
  - [x] 2.1 Documentar el tamaño en DESIGN.md
    - En la sección del Tangram de `frontend/web/DESIGN.md`, actualizar las medidas del cuadro, las zonas y la escala.
    - _Requirements: 5.5_
  - [x] 2.2 Verificación final
    - `pnpm build` y `pnpm lint` sin errores; regresión del hook y de las señales del Tangram; prueba en Firefox con el bundle de producción (capturas a 320, 375, 768, 1366 y 1920 px, arrastre real de piezas hasta completar una figura).
    - _Requirements: 1.2, 1.3, 2.4, 5.1, 5.2, 5.3_

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 1, "tasks": ["1.1"] },
    { "id": 2, "tasks": ["1.2"] },
    { "id": 3, "tasks": ["2.1"] },
    { "id": 4, "tasks": ["2.2"] }
  ]
}
```

## Notes

- La tarea 1.2 depende de las medidas definitivas de 1.1.
