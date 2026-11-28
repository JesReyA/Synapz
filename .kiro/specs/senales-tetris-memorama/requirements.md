# Requirements Document

## Introduction

Esta función conecta el módulo de señales de jugada (`types/moveSignals.ts`, `lib/moveSignals.ts`, `hooks/useMoveSignals.ts`) a los dos últimos juegos de Retos que faltan: **Tetris** y **Memorama**. Tras cada jugada o turno, métodos internos analizan lo que pasó y emiten señales tipadas, que se guardan en memoria con el hook existente. No hay pantallas nuevas y la jugabilidad queda intacta.

Es una función solo de frontend en `frontend/web/`, según `ARCHITECTURE.md`, `synapz-rules.md` y la sección "Señales de jugada" ya documentada, igual que se hizo con Ajedrez, Juego del 15, Buscaminas y Tangram: tipos en `src/types/`, analizadores puros en `src/lib/games/`, estado en `src/hooks/`. TypeScript estricto sin `any`, sin dependencias nuevas.

### Señales de cada juego

**Tetris:** `hard_drop`, `piece_locked`, `lines_cleared`, `holes_created`, `height_increased`, `height_decreased`.

**Memorama:** `pair_found`, `pair_recalled`, `miss_new_cards`, `miss_repeated_card`.

### Supuestos

1. **Jugada de Tetris.** Una jugada es una pieza que se fija en el tablero, sea por caída rápida, por caída suave que toca el fondo o por la gravedad. Mover, rotar y pausar no emiten señales, para no saturar el registro. La caída rápida emite además su propia señal.
2. **Hueco (Tetris).** Una celda vacía que tiene al menos una celda ocupada por encima en su misma columna. Se compara el número de huecos del tablero antes y después de fijar la pieza y limpiar las líneas.
3. **Altura y riesgo (Tetris).** La altura es la distancia desde el fondo hasta la celda ocupada más alta. Hay riesgo cuando la altura llega a 16 o más de las 20 filas, porque las piezas aparecen en las 4 filas de arriba.
4. **Turno de Memorama.** Un turno son dos volteos. Las señales salen al voltear la segunda carta. El primer volteo solo anota la carta como vista.
5. **Carta vista.** Una carta que ya se volteó boca arriba en un turno anterior. Las cartas encontradas dejan de contar.
6. **Acierto recordando.** Una pareja encontrada cuya segunda carta ya se había visto en un turno anterior, es decir, el jugador volteó una ubicación conocida.
7. **Fallo al repetir una carta.** Un fallo en el que al menos una de las dos cartas ya se había visto antes. Se informa además si el hueco de la gemela de la primera carta ya era conocido.
8. Una señal derivada de una acción hereda su resultado (`outcome`). Todas las señales de esta función usan `applied`.
9. Las señales no llevan calificaciones, puntajes ni cálculos de mejora. Las cantidades del payload son mediciones del estado del tablero o del turno.

### Fuera de alcance

- Vistas de estadísticas, reportes para el profesor y cálculo de calificación final.
- Backend, APIs, base de datos, almacenamiento local y cualquier conexión externa.
- Cambios en la interfaz, las reglas o los estados de los dos juegos.

## Glossary

- **Señal**: registro tipado de una acción del jugador (`MoveSignal`), ya existente.
- **Entrada de señal**: `MoveSignalInput`, lo que el analizador entrega al hook para emitir.
- **Analizador**: función pura que recibe estados antes y después de una acción y devuelve entradas de señal.
- **Fijar una pieza**: el momento en que la pieza activa del Tetris pasa a formar parte del tablero.
- **Hueco**: celda vacía cubierta por una celda ocupada en su columna.
- **Altura del montón**: altura de la columna más alta.
- **Turno**: dos volteos consecutivos del Memorama.
- **Memoria de turno**: estado pequeño e inmutable con las cartas vistas y el primer volteo del turno en curso.
- **Sistema**: los analizadores y su conexión con los hooks de los dos juegos.

## Requirements

### Requirement 1: Señales del Tetris

**User Story:** Como equipo, quiero que el Tetris emita señales cada vez que se fija una pieza, para contar con un registro interno de cómo evoluciona el tablero.

#### Acceptance Criteria

1. WHEN una pieza se fija en el tablero, por caída rápida, caída suave o gravedad, THE Sistema SHALL emitir una señal `piece_locked` con resultado `applied` y el payload `piece`, `via` (`hard_drop`, `soft_drop` o `gravity`), `rotation`, `col`, `row` y `game_over`.
2. WHEN el jugador usa la caída rápida, THE Sistema SHALL emitir antes de `piece_locked` una señal `hard_drop` con el payload `piece` y `rows`, donde `rows` es el número de filas que descendió la pieza.
3. WHEN al fijar la pieza se completan una o más líneas, THE Sistema SHALL emitir una señal `lines_cleared` con el payload `count` (de 1 a 4), `multiple` (verdadero si `count` es mayor que 1), `lines_total` y `level`, donde `level` es el nivel con el que se puntuó la jugada.
4. WHEN, tras fijar la pieza y limpiar las líneas, el tablero tiene más huecos que antes, THE Sistema SHALL emitir una señal `holes_created` con el payload `count` (los huecos añadidos) y `total` (los huecos del tablero).
5. WHEN, tras fijar la pieza y limpiar las líneas, la altura del montón sube, THE Sistema SHALL emitir una señal `height_increased`, y WHEN baja, una señal `height_decreased`, ambas con el payload `before`, `after` y `risk`, donde `risk` es verdadero si la altura de después es 16 o más.
6. THE Sistema SHALL no emitir señales al mover, rotar, pausar o bajar la pieza sin fijarla, ni cuando el juego ignora la acción (partida pausada o terminada).
7. THE Sistema SHALL emitir las señales de una misma jugada en este orden: `hard_drop`, `piece_locked`, `lines_cleared`, `holes_created` y `height_increased` o `height_decreased`, todas con resultado `applied`.
8. WHEN el jugador pulsa "Nueva partida", THE Sistema SHALL iniciar una sesión de señales nueva.

### Requirement 2: Señales del Memorama

**User Story:** Como equipo, quiero que el Memorama emita señales tras cada turno, para contar con un registro interno de cómo recuerda el alumno.

#### Acceptance Criteria

1. WHEN el jugador voltea la segunda carta de un turno y forma una pareja, THE Sistema SHALL emitir una señal `pair_found` con resultado `applied` y el payload `symbol`, `attempts` y `pairs`.
2. WHEN la pareja se forma con una segunda carta que ya se había visto en un turno anterior, THE Sistema SHALL emitir además una señal `pair_recalled` con el payload `symbol` y `first_seen_before`, donde `first_seen_before` indica que la primera carta del turno también se había visto antes.
3. WHEN el jugador falla y ninguna de las dos cartas se había visto en un turno anterior, THE Sistema SHALL emitir una señal `miss_new_cards` con el payload `attempts`.
4. WHEN el jugador falla y al menos una de las dos cartas ya se había visto en un turno anterior, THE Sistema SHALL emitir una señal `miss_repeated_card` con el payload `seen`, `known_pair` y `attempts`, donde `seen` es cuántas de las dos cartas ya se habían visto (1 o 2) y `known_pair` indica que la gemela de la primera carta ya se había visto antes del segundo volteo.
5. THE Sistema SHALL no emitir señales al voltear la primera carta de un turno, que solo se anota como vista, ni cuando el juego ignora el volteo, ni al ocultar el par fallido.
6. THE Sistema SHALL emitir las señales de un mismo turno en este orden: `pair_found` y `pair_recalled`, o una sola señal de fallo, todas con resultado `applied`.
7. WHEN el jugador pulsa "Nueva partida" o cambia de nivel, THE Sistema SHALL iniciar una sesión de señales nueva y olvidar las cartas vistas.

### Requirement 3: Métodos internos modulares y documentados

**User Story:** Como desarrollador, quiero métodos internos claros, documentados y fáciles de invocar, para integrarlos más adelante sin depender de React.

#### Acceptance Criteria

1. THE Sistema SHALL ubicar los analizadores de cada juego en un archivo propio de `src/lib/games/`, como funciones puras que devuelven listas de entradas de señal (`MoveSignalInput`), sin React, sin reloj, sin azar y sin `console`.
2. THE Sistema SHALL exportar cada detector por separado (por ejemplo, el conteo de huecos, la altura del montón o la descripción del turno del Memorama) además de una función compuesta por juego que los combina.
3. THE Sistema SHALL no guardar estado dentro de los módulos ni modificar los argumentos, y SHALL pasar la memoria del Memorama como argumento y devolverla actualizada.
4. THE Sistema SHALL documentar cada función exportada con un comentario breve que indique qué recibe, qué devuelve y cuándo se usa.
5. THE Sistema SHALL conectar los analizadores a los hooks `useTetris` y `useMemoryGame` con `useMoveSignals`, sin duplicar lógica de análisis dentro de los hooks.
6. THE Sistema SHALL exponer en cada hook las señales registradas (`signals`) sin cambiar los campos que ya devolvía.

### Requirement 4: Jugabilidad intacta y fluida

**User Story:** Como alumno, quiero que los dos juegos se sigan jugando igual de fluido, para que las señales no cambien mi experiencia.

#### Acceptance Criteria

1. THE Sistema SHALL conservar las reglas, los estados y la interfaz de los dos juegos, de modo que para las mismas secuencias de acciones los estados del Tetris (`TetrisState`) y del Memorama (`MemoryState`, `started` y `locked`) sean los mismos que antes del cambio.
2. THE Sistema SHALL mantener compatible la API de `useTetris` y `useMemoryGame`, sin cambiar los componentes de interfaz de los juegos.
3. THE Sistema SHALL analizar el Tetris solo cuando se fija una pieza y el Memorama solo al voltear una carta aceptada, y no en cada movimiento, rotación, render ni tic de gravedad que solo baja la pieza.
4. THE Sistema SHALL conservar la gravedad del Tetris y la espera del par fallido del Memorama con el mismo comportamiento, y SHALL no añadir efectos, temporizadores ni listeners nuevos.
5. THE Sistema SHALL mantener el costo del análisis muy por debajo de un fotograma (16 ms) en el peor caso de cada juego.
6. IF una señal es rechazada por el módulo de señales, THEN THE Sistema SHALL ignorar el rechazo y continuar la partida sin error.
7. THE Sistema SHALL no producir errores ni avisos en la consola.

### Requirement 5: Restricciones y documentación

**User Story:** Como equipo, quiero que la función respete los límites acordados.

#### Acceptance Criteria

1. THE Sistema SHALL no incluir vistas de estadísticas, reportes para el profesor, cálculo de calificación final ni de mejora, backend, APIs, base de datos, almacenamiento local ni conexiones externas.
2. THE Sistema SHALL usar TypeScript estricto sin `any`, sin dependencias nuevas, con imports con extensión y export nombrado.
3. THE Sistema SHALL emitir payloads solo con texto, número, booleano o nulo, sin datos personales.
4. THE Sistema SHALL documentar en `ARCHITECTURE.md` las señales de cada juego y dónde viven los analizadores.
