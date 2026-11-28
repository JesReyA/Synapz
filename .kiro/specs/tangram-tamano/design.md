# Design Document

## Overview

El cambio es de geometría y presentación, sin tocar las reglas.

1. **Geometría del cuadro** (`lib/games/tangram.ts`): se redefinen `FIGURE_AREA`, `RESERVE_AREA` y `BOARD_AREA` y la colocación inicial `initialLayout()`. Las colocaciones de las figuras se recalculan al centrarlas en la nueva zona (`buildFigure` ya lo hace); deben seguir en múltiplos de 0.25.
2. **Reserva compacta:** las piezas se reparten en menos filas. Los dos triángulos grandes se entrelazan (uno apuntando hacia arriba y otro hacia abajo, que forman un bloque de 6×2 en lugar de 8×2), y las piezas pequeñas se apilan, de modo que la reserva baja de 6.5 a unas 5 unidades de alto.
3. **Proporción y altura del cuadro** (`TangramBoard.tsx`): el `<svg>` usa la proporción del `viewBox` con `aspect-ratio` y un ancho calculado a partir de una altura máxima, de modo que no hay bandas vacías (el fondo del `<svg>` coincide con el `viewBox`). La escala resultante es única para silueta y piezas porque todo vive en el mismo `viewBox`.
4. **Ancho máximo:** `max-w` pasa a un valor que da al menos 40 px por unidad cuando hay espacio (por ejemplo, `ancho = unidades × 44 px` como máximo), y `w-full` en pantallas estrechas.

Decisiones:

1. **Se conserva el paso de la rejilla (0.25) y la tolerancia (0.2), pero `snap` alinea un vértice, no el centroide.** Los vértices de todas las siluetas están en la rejilla de 0.25 (los vértices de las figuras son enteros y el centrado usa múltiplos de 0.25). `snap(piece)` calcula el primer vértice de `polygonOf(piece)`, lo lleva al punto de la rejilla más cercano y desplaza la pieza esa diferencia. Una pieza con el giro y el volteo correctos, soltada a menos de 0.125 por eje de su hueco, queda exactamente sobre él. Es idempotente y los pasos de teclado de 0.25 mantienen la alineación.
2. **Sin cambios de comportamiento.** `BOARD_AREA` sigue siendo la referencia del límite del tablero para `clampToBoard` y para las señales.
3. **Verificación con capturas.** Se mide la escala real y se capturan imágenes en Firefox a varios anchos para comprobar visualmente que no hay recortes.

## Architecture

```mermaid
flowchart LR
  G[tangram.ts<br/>FIGURE_AREA, RESERVE_AREA, BOARD_AREA, initialLayout] --> B[TangramBoard<br/>svg viewBox + aspect-ratio]
  G --> H[useTangram<br/>clampToBoard con BOARD_AREA]
  G --> S[tangramSignals<br/>boardOverflow con BOARD_AREA]
  B --> U[TangramGame]
```

## Components and Interfaces

| Archivo | Cambio |
|---|---|
| `lib/games/tangram.ts` | Nuevas constantes de área, nueva `initialLayout()` y `snap` alineado por vértice. Sin cambios en `polygonOf`, `matchPieces`, `isFigureComplete`, `FIGURES` (las colocaciones se recalculan al cargar). |
| `components/games/TangramBoard.tsx` | `aspect-ratio` del `viewBox`, ancho máximo por escala y altura limitada. |
| `components/games/TangramGame.tsx` | Solo si hace falta un contenedor para limitar el ancho. |
| `frontend/web/DESIGN.md` | Sección del Tangram: nuevas medidas y escala. |

Medidas objetivo (orientativas; la tarea fija las definitivas con el cálculo):

- `FIGURE_AREA`: 9 de ancho y 5.5 de alto (el Pez mide 5×6; se centra con margen de 0.25).
- `RESERVE_AREA`: 9 de ancho y unas 5 de alto, justo debajo.
- `BOARD_AREA`: 9 × 10.5 aproximadamente (relación cercana a 6:7 frente a 9:13).
- Ancho en pantalla: `min(100 %, 9 × 48 px = 432 px)` en escritorio (48 px por unidad), de modo que el alto resultante ronda 504 px.

Reglas de `initialLayout()`:

- Fila 1: los dos triángulos grandes entrelazados y el triángulo mediano.
- Fila 2: los dos triángulos pequeños apilados, el cuadrado con giro de 45° y el paralelogramo.
- Cada pieza con margen de 0.25 hasta el borde de la reserva, sin solapes entre polígonos y fuera de la silueta de todas las figuras.

## Data Models

Sin tipos nuevos.

## Correctness Properties

### Property 1: Piezas dentro de la reserva

En `initialLayout()`, el rectángulo de cada pieza está dentro de `RESERVE_AREA` con margen de al menos 0.25 y dentro de `BOARD_AREA`.

**Validates: Requirements 3.1**

### Property 2: Sin solapes ni figuras resueltas

Los polígonos de `initialLayout()` no se solapan (área común menor que 1e-6), ninguno cae dentro de la silueta de ninguna figura y ninguna figura queda completa.

**Validates: Requirements 3.2, 3.3**

### Property 3: Figuras dentro de su zona

Para cada figura, `boundsOf(figure)` queda dentro de `FIGURE_AREA` con margen de al menos 0.25, y todas las colocaciones de `solution` son múltiplos de 0.25 en el centro de su pieza (o, si el centroide no es múltiplo, el desplazamiento de `snap` cumple el máximo ya verificado de 0.125 por eje).

**Validates: Requirements 4.1, 4.2**

### Property 4: Ajuste alcanzable

Para cada figura y cada pieza de su solución, colocar la pieza con su giro y volteo correctos a menos de 0.125 unidades por eje del hueco y ajustarla con `snap` la deja exactamente sobre el hueco (vértices iguales dentro de 1e-9), `matchPieces` la incluye y las siete piezas colocadas así completan la figura. `snap` es idempotente.

**Validates: Requirements 4.3, 4.4**

### Property 5: Sin regresiones del motor

`matchPieces`, `isFigureComplete`, `snap` y `polygonOf` dan los mismos resultados que antes para las mismas colocaciones relativas; las 4 figuras siguen completas con su solución; y las pruebas de los hooks y de las señales del Tangram que se hicieron antes siguen pasando.

**Validates: Requirements 5.1, 5.2, 5.3**

### Property 6: Escala

Con el ancho máximo definido, la escala es la misma para silueta y piezas (mismo `viewBox`) y es de al menos 40 px por unidad cuando el ancho disponible es de 640 px o más, y de al menos 24 px por unidad a 320 px de ancho de pantalla.

**Validates: Requirements 2.1, 2.2, 2.3**

## Error Handling

- Si una pieza no cabe en la reserva con el margen pedido, la tarea debe ajustar las medidas de la reserva en lugar de recortar o solapar.
- El arrastre sigue limitado a `BOARD_AREA` con `clampToBoard`.

## Testing Strategy

1. **Geometría en Node** (scripts temporales en `/tmp`): propiedades 1 a 5, con los cuatro cálculos de las figuras y las 7 piezas.
2. **Regresión:** reejecutar las comprobaciones del Tangram (hook contra la versión anterior con las mismas secuencias y señales) tras el cambio de medidas.
3. **Navegador real** (Firefox headless por WebDriver BiDi): bundle de producción, abrir Retos y Tangram, capturas de pantalla a 320, 375, 768, 1366 y 1920 px de ancho (y 1366×768 de pantalla), medir la escala del `<svg>` (`getBoundingClientRect().width / viewBox.width`), comprobar que no hay recortes ni desbordes y arrastrar piezas con el puntero real.
4. **Lint, build y búsqueda de restos:** sin `any`, `console.` ni estilos en línea de color.
