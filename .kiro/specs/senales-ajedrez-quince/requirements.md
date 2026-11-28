# Requirements Document

## Introduction

Esta función conecta el módulo base de señales de jugada (`types/moveSignals.ts`, `lib/moveSignals.ts`, `hooks/useMoveSignals.ts`) a dos juegos de Retos: **Ajedrez** y **Juego del 15**. Después de cada acción del jugador, métodos internos analizan lo que pasó y emiten señales tipadas. Las señales se guardan en memoria con el hook existente. No hay pantallas nuevas: la jugabilidad y la interfaz de los dos juegos quedan como están.

Es una función solo de frontend en `frontend/web/`, según `ARCHITECTURE.md`, `synapz-rules.md` y la sección "Señales de jugada" ya documentada: tipos en `src/types/`, lógica pura en `src/lib/games/`, estado en `src/hooks/`. TypeScript estricto sin `any`, sin dependencias nuevas.

### Señales de cada juego

**Ajedrez:** `legal_move`, `illegal_attempt`, `capture`, `piece_left_undefended`, `check_given`, `check_escaped`, `repeated_error`.

**Juego del 15:** `tile_moved`, `closer_to_goal`, `farther_from_goal`, `backtrack`, `line_completed`, `move_blocked`.

### Supuestos

1. "Intento ilegal" en ajedrez es tocar, con una pieza propia seleccionada, una casilla que no es un destino legal de esa pieza. Tocar otra pieza propia cambia la selección y tocar la misma pieza la deselecciona: ninguno de los dos es un intento.
2. "Pieza dejada sin defensa" es una pieza propia (no rey) atacada por el rival y sin ninguna pieza propia que la defienda, que no estaba en esa situación antes de la jugada. No se calcula valor de material ni se busca más allá de ataques directos.
3. "Repetición de error o patrón similar" se detecta sobre dos tipos de error: intentos ilegales y piezas dejadas sin defensa. Dos errores son "similares" si comparten tipo, motivo y tipo de pieza. Se mira una ventana de los últimos 12 errores.
4. En el Juego del 15, la distancia Manhattan es la de cada ficha a su casilla meta (la ficha N va en la posición N, y el hueco al final). Una "fila o columna clave" es una línea que queda completa y sigue el orden clásico de resolución: fila 1, columna 1, fila 2, columna 2, fila 3, columna 3, con todas las anteriores ya completas.
5. Una señal derivada de una acción hereda el resultado (`outcome`) de esa acción.
6. Las señales no llevan calificaciones, puntajes ni cálculos de mejora.

### Fuera de alcance

- Vistas de estadísticas, reportes para el profesor y cálculo de calificación final.
- Backend, APIs, base de datos, almacenamiento local y cualquier conexión externa.
- Cambios en la interfaz, las reglas o los estados de los dos juegos.
- Conectar las señales a los demás juegos.

## Glossary

- **Señal**: registro tipado de una acción del jugador (`MoveSignal`), ya existente.
- **Entrada de señal**: `MoveSignalInput`, lo que el analizador entrega al hook para emitir.
- **Analizador**: función pura que recibe estados antes y después de una acción y devuelve entradas de señal.
- **Memoria de señales**: estado pequeño e inmutable que el analizador recibe y devuelve para detectar patrones entre jugadas.
- **Distancia Manhattan**: suma de la diferencia de filas y de columnas entre la posición actual de una ficha y su meta.
- **Retroceso inmediato**: mover la misma ficha de vuelta a la casilla de la que acaba de salir.
- **Sistema**: los analizadores y su conexión con los hooks de los dos juegos.

## Requirements

### Requirement 1: Señales del Ajedrez

**User Story:** Como equipo, quiero que el ajedrez emita señales tras cada jugada, para contar con un registro interno de lo que hizo el jugador.

#### Acceptance Criteria

1. WHEN el jugador completa un movimiento legal, THE Sistema SHALL emitir una señal `legal_move` con resultado `applied` y el payload `piece`, `from`, `to`, `san` y `ply`.
2. WHEN el jugador tiene una pieza propia seleccionada y toca una casilla que no es destino legal, no es otra pieza propia y no es la casilla seleccionada, THE Sistema SHALL emitir una señal `illegal_attempt` con resultado `invalid` y el payload `piece`, `from`, `to` y `reason`, donde `reason` es `still_in_check` si el rey propio está en jaque, `king_exposed` si el movimiento sería válido para la pieza pero dejaría al rey en jaque, o `not_a_legal_move` en otro caso.
3. WHEN un movimiento legal captura una pieza, incluida la captura al paso, THE Sistema SHALL emitir una señal `capture` con el payload `captured`, `by`, `square` y `en_passant`.
4. WHEN, tras un movimiento legal, una pieza propia que no es el rey queda atacada por el rival y sin defensa, y no estaba en esa situación antes del movimiento, THE Sistema SHALL emitir una señal `piece_left_undefended` con el payload `piece`, `square`, `count` y `moved`, donde `moved` indica si la pieza es la que se movió.
5. WHEN un movimiento legal deja en jaque al rey rival, THE Sistema SHALL emitir una señal `check_given` con el payload `piece` y `mate`, donde `mate` indica si es jaque mate.
6. WHEN el jugador mueve estando en jaque, THE Sistema SHALL emitir una señal `check_escaped` con el payload `piece` y `by_king_move`.
7. WHEN un intento ilegal o una pieza dejada sin defensa repite un error similar a otro de los últimos 12 errores, THE Sistema SHALL emitir además una señal `repeated_error` con el payload `pattern` y `times`.
8. THE Sistema SHALL emitir las señales de una misma acción en este orden: la acción base (`legal_move` o `illegal_attempt`), `capture`, `check_given`, `check_escaped`, `piece_left_undefended` y `repeated_error`, y SHALL dar a las señales derivadas el resultado de la acción base.
9. WHEN el jugador completa una promoción, THE Sistema SHALL emitir las mismas señales que para cualquier movimiento legal, y SHALL no emitir señales al elegir la pieza de promoción pendiente ni al cancelarla.
10. WHEN el jugador pulsa "Nueva partida", THE Sistema SHALL iniciar una sesión de señales nueva y olvidar los errores recientes.

### Requirement 2: Señales del Juego del 15

**User Story:** Como equipo, quiero que el Juego del 15 emita señales tras cada movimiento, para contar con un registro interno de cómo se acerca el jugador a la solución.

#### Acceptance Criteria

1. WHEN el jugador mueve una ficha, THE Sistema SHALL emitir una señal `tile_moved` con resultado `applied` y el payload `tile`, `from`, `to`, `direction` y `board_distance`, donde `board_distance` es la suma de las distancias Manhattan de todas las fichas tras el movimiento.
2. WHEN el movimiento acerca la ficha a su casilla meta, THE Sistema SHALL emitir una señal `closer_to_goal`, y WHEN la aleja, una señal `farther_from_goal`, ambas con el payload `tile`, `distance_before`, `distance_after` y `board_distance`.
3. WHEN el jugador mueve la misma ficha de vuelta a la casilla de la que acaba de salir, THE Sistema SHALL emitir una señal `backtrack` con el payload `tile`.
4. WHEN un movimiento deja completa una fila o columna que antes no lo estaba, THE Sistema SHALL emitir una señal `line_completed` por cada línea nueva, con el payload `line` (`row` o `col`), `index` (desde 1) y `key`, donde `key` indica si es una fila o columna clave según el orden clásico de resolución.
5. WHEN el jugador toca una ficha que no se puede mover o pulsa una flecha sin ficha en esa dirección, THE Sistema SHALL emitir una señal `move_blocked` con resultado `ignored` y el payload `via` (`tap` o `key`) y, según el caso, `tile` o `direction`.
6. WHILE la partida está ganada, THE Sistema SHALL no emitir señales por los toques o las flechas, que el juego ya ignora.
7. WHEN el jugador pulsa "Nueva partida", THE Sistema SHALL iniciar una sesión de señales nueva y olvidar el último movimiento.
8. THE Sistema SHALL emitir las señales de un mismo movimiento en este orden: `tile_moved`, `closer_to_goal` o `farther_from_goal`, `backtrack` y `line_completed`.

### Requirement 3: Métodos internos modulares

**User Story:** Como desarrollador, quiero métodos internos claros y fáciles de invocar, para reutilizarlos y probarlos sin depender de React.

#### Acceptance Criteria

1. THE Sistema SHALL ubicar los analizadores de cada juego en un archivo propio de `src/lib/games/`, como funciones puras que devuelven listas de entradas de señal (`MoveSignalInput`), sin React, sin reloj, sin azar y sin `console`.
2. THE Sistema SHALL exportar cada detector por separado (por ejemplo, el de captura, el de jaque, la distancia Manhattan o el retroceso) además de una función compuesta por juego que los combina.
3. THE Sistema SHALL pasar la memoria de señales como argumento y devolverla actualizada, sin guardar estado dentro de los módulos ni modificar los argumentos.
4. THE Sistema SHALL conectar los analizadores a los hooks `useChess` y `useSlidingPuzzle` con `useMoveSignals`, sin duplicar lógica de análisis dentro de los hooks.
5. THE Sistema SHALL exponer en cada hook las señales registradas (`signals`) sin cambiar los campos que ya devolvía.

### Requirement 4: Jugabilidad sin regresiones

**User Story:** Como alumno, quiero que los dos juegos se sigan jugando igual, para que las señales no cambien mi experiencia.

#### Acceptance Criteria

1. THE Sistema SHALL conservar las reglas, los movimientos legales, los estados de la partida y la interfaz de los dos juegos, de modo que los resultados de perft del ajedrez y las propiedades del motor del Juego del 15 verificadas antes sigan iguales.
2. THE Sistema SHALL mantener compatible la API de `useChess` y `useSlidingPuzzle`, sin cambiar los componentes de interfaz de los juegos.
3. THE Sistema SHALL analizar solo cuando se completa un movimiento o se produce un intento ilegal o bloqueado, y no al seleccionar, deseleccionar ni en cada render.
4. THE Sistema SHALL mantener el costo del análisis acotado a una pasada por el tablero y a las jugadas legales ya calculadas, sin búsquedas en profundidad.
5. IF una señal es rechazada por el módulo de señales, THEN THE Sistema SHALL ignorar el rechazo y continuar la partida sin error.
6. THE Sistema SHALL no añadir temporizadores, listeners ni efectos, y SHALL no producir errores ni avisos en la consola.

### Requirement 5: Restricciones y documentación

**User Story:** Como equipo, quiero que la función respete los límites acordados.

#### Acceptance Criteria

1. THE Sistema SHALL no incluir vistas de estadísticas, reportes para el profesor, cálculo de calificación final ni de mejora, backend, APIs, base de datos, almacenamiento local ni conexiones externas.
2. THE Sistema SHALL usar TypeScript estricto sin `any`, sin dependencias nuevas, con imports con extensión y export nombrado.
3. THE Sistema SHALL emitir payloads solo con texto, número, booleano o nulo, sin datos personales.
4. THE Sistema SHALL documentar en `ARCHITECTURE.md` las señales de cada juego y dónde viven los analizadores.
