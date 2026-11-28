# Implementation Plan: Señales del Ajedrez y el Juego del 15

## Overview

Rutas relativas a `Synapz/frontend/web/src/`, salvo que se indique otra cosa. Los comandos de `pnpm` se ejecutan en `Synapz/frontend/web`. Cada tarea termina con `pnpm exec tsc -b` y `pnpm lint` sin errores en sus archivos. No se añaden dependencias, no se ejecuta `pnpm dev` y los scripts de verificación van en `/tmp` (Node 22 con `--experimental-strip-types`), nunca dentro del repo. Los analizadores son funciones puras en `lib/games/` que devuelven `MoveSignalInput[]` (tipo de `types/moveSignals.ts`). Ver `design.md` para las firmas y reglas. No se cambian los componentes de interfaz de los juegos ni `lib/moveSignals.ts`, `types/moveSignals.ts` y `hooks/useMoveSignals.ts`.

## Tasks

- [x] 1. Analizadores puros
  - [x] 1.1 Analizadores del Ajedrez
    - Añadir los tipos de `types/chess.ts` del diseño. En `lib/games/chess.ts` exportar `isAttacked` (y el generador pseudo-legal de una pieza solo si ya existe como interno) sin cambiar ninguna regla. Crear `lib/games/chessSignals.ts` con los detectores individuales y las funciones compuestas `analyzeChessMove` y `analyzeChessAttempt` del diseño.
    - Verificar con un script en `/tmp`: regresión de perft (inicial 20, 400, 8902, 197281; Kiwipete 48, 2039, 97862; posición 3 y 4 como en la tarea 2.1 del spec juegos-retos) y propiedades 1 a 7 y 12 sobre partidas aleatorias de al menos 3000 movimientos, con cálculos independientes de captura, jaque y piezas sin defensa por fuerza bruta, y casos fijos (captura al paso, promoción con captura, jaque mate, intento con una clavada y desde un jaque).
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 3.1, 3.2, 3.3, 4.1, 4.4, 5.2, 5.3_
  - [x] 1.2 Analizadores del Juego del 15
    - Añadir los tipos de `types/slidingPuzzle.ts` del diseño y crear `lib/games/slidingSignals.ts` con `goalIndexOf`, `manhattanDistance`, `boardDistance`, `diffMove`, `directionOf`, `isBacktrack`, `completedLines`, `newlyCompletedLines`, `isKeyLine`, `analyzeSlideMove` y `analyzeSlideBlocked`. No modificar `lib/games/slidingPuzzle.ts`.
    - Verificar con un script en `/tmp` las propiedades 8 a 12 sobre al menos 5000 tableros y movimientos aleatorios, con cálculos independientes de distancia y de líneas completas, y casos fijos (retroceso inmediato frente a A, B, A; fila 1 completa como línea clave; columna 3 completada antes que la fila 1 como línea no clave; movimiento que completa una fila y una columna a la vez).
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.8, 3.1, 3.2, 3.3, 4.1, 4.4, 5.2, 5.3_

- [x] 2. Conexión con los hooks
  - [x] 2.1 Conectar `useChess`
    - Modificar `hooks/useChess.ts` según el diseño: `useMoveSignals("ajedrez")`, referencias al último estado y a la memoria, `tapSquare` y `choosePromotion` que analizan y emiten tras calcular el siguiente estado fuera de `setState`, `cancelPromotion` sin señales, `reset` que inicia sesión nueva y vacía la memoria, y `signals` en el valor devuelto. Conservar los reductores exportados y todos los campos que ya devolvía.
    - Verificar con un script en `/tmp` que los reductores dan los mismos estados que la versión anterior para secuencias aleatorias de toques (compara con una copia del archivo anterior obtenida con `git show HEAD:Synapz/frontend/web/src/hooks/useChess.ts`) y que el flujo de señales de una partida corta (e4, intento ilegal, captura, jaque, mate del pastor) coincide con lo esperado.
    - _Requirements: 1.1, 1.2, 1.9, 1.10, 3.4, 3.5, 4.2, 4.3, 4.5, 4.6_
  - [x] 2.2 Conectar `useSlidingPuzzle`
    - Modificar `hooks/useSlidingPuzzle.ts` según el diseño: `useMoveSignals("quince")`, referencias al último estado y a la memoria, `tapTile` y `move` que analizan y emiten, `move_blocked` en toques y flechas bloqueados (no en el hueco ni con la partida ganada), `reset` que inicia sesión nueva y vacía la memoria, y `signals` en el valor devuelto. Conservar todos los campos que ya devolvía.
    - Verificar con un script en `/tmp` que el estado del juego (`board`, `moves`) es idéntico al de la versión anterior para secuencias aleatorias de toques y flechas (compara con `git show HEAD:...`) y que el flujo de señales de un tablero casi resuelto coincide con lo esperado.
    - _Requirements: 2.1, 2.5, 2.6, 2.7, 3.4, 3.5, 4.2, 4.3, 4.5, 4.6_

- [x] 3. Documentación y verificación final
  - [x] 3.1 Documentar en ARCHITECTURE.md
    - En la subsección "Señales de jugada (solo frontend)" de `Synapz/ARCHITECTURE.md` añadir una tabla con las señales de Ajedrez y del Juego del 15 (acción, cuándo se emite, payload) y dónde viven los analizadores (`lib/games/chessSignals.ts`, `lib/games/slidingSignals.ts`), y actualizar la frase de que "aún no están conectadas a ningún juego". No modificar otras secciones.
    - _Requirements: 5.4_
  - [x] 3.2 Verificación final
    - Ejecutar `pnpm build` y `pnpm lint` sin errores. Búsqueda de restos en los archivos nuevos o modificados (sin `any`, `console.`, `localStorage`, `fetch(`, `useEffect`, `setInterval` ni `setTimeout`) y `package.json` sin cambios. Prueba en Firefox headless con `useChess` y `useSlidingPuzzle` reales (también bajo `StrictMode`) y renderizado de `ChessGame` y `SlidingPuzzleGame` con `react-dom/server`. Revisar por código las propiedades 1 a 14.
    - _Requirements: 4.1, 4.2, 4.3, 4.5, 4.6, 5.1, 5.2, 5.3_

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 1, "tasks": ["1.1", "1.2"] },
    { "id": 2, "tasks": ["2.1", "2.2"] },
    { "id": 3, "tasks": ["3.1"] },
    { "id": 4, "tasks": ["3.2"] }
  ]
}
```

## Notes

- Las tareas 1.1 y 1.2 no comparten archivos y se pueden hacer en paralelo, igual que 2.1 y 2.2.
- La tarea 1.1 solo exporta utilidades que ya existían como internas del motor de ajedrez. Si el motor ya las exporta, no cambia nada.
- Las señales no incluyen calificaciones ni cálculo de mejora, y no hay vistas nuevas.
