# Implementation Plan: Señales de jugada

## Overview

Rutas relativas a `Synapz/frontend/web/src/`, salvo que se indique otra cosa. Los comandos de `pnpm` se ejecutan en `Synapz/frontend/web`. Cada tarea termina con `pnpm exec tsc -b` y `pnpm lint` sin errores en sus archivos. No se añaden dependencias, no se ejecuta `pnpm dev` y los scripts de verificación van en `/tmp` (Node 22 con `--experimental-strip-types`), nunca dentro del repo. Ver `design.md` para las firmas exactas. El módulo no se conecta a ningún juego ni pantalla.

## Tasks

- [x] 1. Tipos y funciones puras
  - [x] 1.1 Tipos y funciones puras de señales
    - Crear `types/moveSignals.ts` y `lib/moveSignals.ts` con las firmas, constantes y reglas del diseño: `createSession`, `normalizeName`, `normalizePayload`, `normalizeInput`, `buildSignal`, `createLog`, `resolveCapacity`, `nextSequence`, `appendSignal`, `clearLog`, `signalsOfSession` y `lastSignal`. Reutilizar `GameId` de `types/games.ts`. Sin `any`, sin `Date.now()` ni azar dentro de `lib/moveSignals.ts` (el `id` y la hora llegan por parámetro).
    - Verificar con un script en `/tmp` las propiedades 1 a 10 del diseño: forma JSON-segura de la señal, pureza, rechazos sin errores, nombres e idempotencia (acentos, vacíos, 200 caracteres, símbolos), payload seguro (anidados, arreglos, funciones, `undefined`, `NaN`, `Infinity`, textos largos, más de 12 claves, claves repetidas y `__proto__`), `outcome` por defecto, registro inmutable y acotado (capacidad por defecto 500 y capacidades 1, 3 y no válidas), secuencia por sesión con descarte de señales, consultas y `clearLog`.
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 2.1, 2.2, 2.3, 2.4, 2.5, 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 6.1, 6.2, 6.3, 6.4_

- [x] 2. Hook de estado local
  - [x] 2.1 Hook y reducer
    - Crear `hooks/useMoveSignals.ts` con `useMoveSignals`, `signalsReducer`, `initSignalsState` y los tipos exportados del diseño. Sesión nueva al montar, `emit` que normaliza, devuelve la señal o el rechazo y no cambia el estado si es inválida, `startSession` que conserva las señales anteriores y reinicia la secuencia, `clear`, y varias emisiones seguidas con secuencias consecutivas (referencia al último estado calculado). Sin `useEffect`, temporizadores, listeners, `localStorage` ni red.
    - Verificar con un script en `/tmp` el reducer (propiedad 11) con series de acciones aleatorias, y renderizar el hook con `react-dom/server` (compilado con `vite build --ssr` en `/tmp`) para comprobar la forma de lo que devuelve.
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 6.3, 6.4, 6.5_

- [x] 3. Documentación y verificación final
  - [x] 3.1 Documentar el módulo en ARCHITECTURE.md
    - Añadir en `Synapz/ARCHITECTURE.md` una sección breve "Señales de jugada (solo frontend)" dentro de la parte del frontend: qué es una señal, dónde vive cada archivo, la forma de `MoveSignal`, la regla de que el payload no debe llevar datos personales, que viven solo en memoria, que no se envían a ningún sitio y que no incluyen calificaciones ni cálculos de mejora. No modificar otras secciones.
    - _Requirements: 6.6_
  - [x] 3.2 Verificación final
    - Ejecutar `pnpm build` y `pnpm lint` sin errores. Con `grep` en los archivos nuevos: ningún `any`, `console.`, `localStorage`, `fetch(`, `useEffect`, `setInterval` ni `setTimeout`. Confirmar con `git status` que solo hay tres archivos nuevos (`types/moveSignals.ts`, `lib/moveSignals.ts`, `hooks/useMoveSignals.ts`) y el cambio de `ARCHITECTURE.md`, y que `package.json` no cambió. Revisar por código las propiedades 1 a 11 contra la implementación.
    - _Requirements: 5.7, 6.1, 6.2, 6.3, 6.4, 6.5_

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 1, "tasks": ["1.1"] },
    { "id": 2, "tasks": ["2.1"] },
    { "id": 3, "tasks": ["3.1"] },
    { "id": 4, "tasks": ["3.2"] }
  ]
}
```

## Notes

- La tarea 2.1 depende de 1.1 porque el hook usa las funciones puras y los tipos.
- Las señales no incluyen calificaciones ni cálculo de mejora, y no se conectan todavía a los juegos.
