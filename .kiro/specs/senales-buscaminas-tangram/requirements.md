# Requirements Document

## Introduction

Esta función conecta el módulo de señales de jugada (`types/moveSignals.ts`, `lib/moveSignals.ts`, `hooks/useMoveSignals.ts`) a dos juegos más de Retos: **Buscaminas** y **Tangram**. Tras cada acción del jugador, métodos internos analizan lo que pasó y emiten señales tipadas, que se guardan en memoria con el hook existente. No hay pantallas nuevas y la jugabilidad queda intacta.

Es una función solo de frontend en `frontend/web/`, según `ARCHITECTURE.md`, `synapz-rules.md` y la sección "Señales de jugada" ya documentada, igual que se hizo con Ajedrez y Juego del 15: tipos en `src/types/`, analizadores puros en `src/lib/games/`, estado en `src/hooks/`. TypeScript estricto sin `any`, sin dependencias nuevas.

### Señales de cada juego

**Buscaminas:** `safe_reveal`, `zone_expanded`, `mine_hit`, `flag_correct`, `flag_wrong`, `guess_move`.

**Tangram:** `piece_moved`, `alignment_improved`, `alignment_worsened`, `piece_overlap`, `out_of_bounds`, `piece_fixed`.

### Supuestos

1. **Adivinanza (Buscaminas).** Una jugada es una adivinanza si no se podía deducir con certeza lógica a partir de los números ya revelados. Se deduce con reglas simples (casilla con número cumplido, casilla con todas las vecinas ocultas minadas y comparación de dos números cuyos conjuntos de vecinas ocultas se contienen). Las banderas del jugador no cuentan como información, porque pueden ser erróneas. La primera revelación de la partida no se considera adivinanza, porque no hay información previa. Una bandera puesta antes de la primera revelación no se evalúa, porque aún no hay minas.
2. **Bandera acertada o errónea.** Se evalúa al colocarla, contra la mina real. Quitar una bandera no emite señal.
3. **Ajuste con la figura (Tangram).** El error de ajuste de una pieza es la distancia al hueco compatible más cercano (mismo tipo), medida como el mayor desvío entre los vértices de la pieza y los del hueco, en unidades del tangram. Una pieza está bien colocada cuando ese error es menor o igual que la tolerancia que ya usa el juego (0.2). Cambios menores de 0.05 unidades no se consideran mejora ni empeoramiento.
4. **Solapamiento.** Dos piezas se solapan cuando el área común supera 0.02 unidades cuadradas. Solo se señala cuando la acción crea un solapamiento nuevo con la pieza movida.
5. **Salida de límites.** El juego ya mantiene las piezas dentro del tablero (las desplaza al borde). La señal indica que el jugador intentó sacar la pieza del tablero, en cualquier momento de un arrastre o en una acción de teclado, y cuánto se pasó.
6. **Momento de las señales del Tangram.** Un arrastre emite señales al soltar la pieza, no mientras se mueve. Las acciones de teclado (mover, girar, voltear) emiten al ejecutarse. Seleccionar una pieza no emite señal.
7. Una señal derivada de una acción hereda el resultado (`outcome`) de esa acción. Todas las señales de esta función usan `applied`.
8. Las señales no llevan calificaciones, puntajes ni cálculos de mejora. Las distancias y áreas del payload son mediciones, no puntajes.

### Fuera de alcance

- Vistas de estadísticas, reportes para el profesor y cálculo de calificación final.
- Backend, APIs, base de datos, almacenamiento local y cualquier conexión externa.
- Cambios en la interfaz, las reglas o los estados de los dos juegos.
- Conectar las señales a los demás juegos.

## Glossary

- **Señal**: registro tipado de una acción del jugador (`MoveSignal`), ya existente.
- **Entrada de señal**: `MoveSignalInput`, lo que el analizador entrega al hook para emitir.
- **Analizador**: función pura que recibe estados antes y después de una acción y devuelve entradas de señal.
- **Certeza lógica**: que una casilla sea segura o minada se deduce de los números ya revelados.
- **Error de ajuste**: distancia de una pieza al hueco compatible más cercano de la figura objetivo.
- **Gesto de arrastre**: desde la primera vez que se mueve la pieza con el puntero hasta que se suelta.
- **Sistema**: los analizadores y su conexión con los hooks de los dos juegos.

## Requirements

### Requirement 1: Señales del Buscaminas

**User Story:** Como equipo, quiero que el Buscaminas emita señales tras cada acción, para contar con un registro interno de cómo juega el alumno.

#### Acceptance Criteria

1. WHEN el jugador revela una casilla sin mina, THE Sistema SHALL emitir una señal `safe_reveal` con el payload `row`, `col`, `adjacent` y `revealed`, donde `row` y `col` empiezan en 1, `adjacent` es el número de minas vecinas y `revealed` es la cantidad de casillas que quedaron reveladas con esa acción.
2. WHEN revelar una casilla con cero minas vecinas revela además otras casillas, THE Sistema SHALL emitir una señal `zone_expanded` con el payload `row`, `col` y `cells`, donde `cells` es el total de casillas reveladas por la expansión.
3. WHEN el jugador revela una mina, THE Sistema SHALL emitir una señal `mine_hit` con el payload `row` y `col`, en lugar de `safe_reveal`.
4. WHEN el jugador coloca una bandera sobre una mina, THE Sistema SHALL emitir una señal `flag_correct`, y WHEN la coloca sobre una casilla sin mina, una señal `flag_wrong`, ambas con el payload `row` y `col`.
5. WHEN el jugador revela o marca una casilla cuyo estado no se podía deducir con certeza lógica de los números ya revelados, THE Sistema SHALL emitir una señal `guess_move` con el payload `kind` (`reveal` o `flag`), `row`, `col` y `lucky`, donde `lucky` indica que la casilla resultó segura al revelarla o minada al marcarla.
6. THE Sistema SHALL no emitir `guess_move` en la primera revelación de la partida ni evaluar las banderas puestas antes de ella.
7. THE Sistema SHALL emitir las señales de una misma acción en este orden: la señal base (`safe_reveal`, `mine_hit`, `flag_correct` o `flag_wrong`), `zone_expanded` y `guess_move`, todas con resultado `applied`.
8. WHEN el motor ignora la acción (casilla ya revelada o con bandera, partida terminada o índice inválido) o el jugador quita una bandera, THE Sistema SHALL no emitir señales.
9. WHEN el jugador cambia la dificultad o pulsa "Nueva partida", THE Sistema SHALL iniciar una sesión de señales nueva.

### Requirement 2: Señales del Tangram

**User Story:** Como equipo, quiero que el Tangram emita señales tras cada acción sobre una pieza, para contar con un registro interno de cómo se acerca el alumno a la figura.

#### Acceptance Criteria

1. WHEN el jugador suelta una pieza tras arrastrarla, o la mueve, gira o voltea con el teclado, y la pieza cambia de posición, giro o volteo, THE Sistema SHALL emitir una señal `piece_moved` con el payload `piece`, `kind`, `via` (`drag`, `nudge`, `rotate` o `flip`), `x`, `y`, `rotation` y `flipped`.
2. WHEN el error de ajuste de la pieza movida baja más de 0.05 unidades, THE Sistema SHALL emitir una señal `alignment_improved`, y WHEN sube más de 0.05, una señal `alignment_worsened`, ambas con el payload `piece`, `kind`, `error_before` y `error_after`, redondeados a 2 decimales.
3. WHEN la acción crea un solapamiento nuevo entre la pieza movida y otra pieza, THE Sistema SHALL emitir una señal `piece_overlap` con el payload `piece`, `with`, `area` y `count`, donde `with` es la pieza con mayor área común, `area` esa área y `count` el número de piezas solapadas.
4. WHEN el jugador intenta sacar la pieza del tablero, en cualquier momento de un arrastre o con una acción de teclado, THE Sistema SHALL emitir una señal `out_of_bounds` con el payload `piece`, `via` y `overflow`, donde `overflow` es lo máximo que se pasó del borde.
5. WHEN una acción deja una pieza correctamente colocada que antes no lo estaba, THE Sistema SHALL emitir una señal `piece_fixed` por cada pieza nueva, con el payload `piece`, `kind`, `matched_count` y `complete`, donde `complete` indica que la figura quedó completa.
6. THE Sistema SHALL emitir las señales de una misma acción en este orden: `piece_moved`, `alignment_improved` o `alignment_worsened`, `piece_overlap`, `out_of_bounds` y `piece_fixed`, todas con resultado `applied`.
7. THE Sistema SHALL no emitir señales mientras la pieza se arrastra, al seleccionar una pieza, al elegir o reiniciar la figura, ni cuando la figura ya está completa y el juego ignora las acciones, con una excepción: WHEN un arrastre deja la figura completa antes de soltar la pieza, THE Sistema SHALL emitir al soltar las señales de ese gesto, incluida `piece_fixed` con `complete: true`, sin cambiar el estado del juego.
8. WHEN el jugador reinicia la figura o elige otra, THE Sistema SHALL iniciar una sesión de señales nueva y olvidar el estado del arrastre.

### Requirement 3: Métodos internos modulares

**User Story:** Como desarrollador, quiero métodos internos claros y fáciles de invocar, para reutilizarlos y probarlos sin depender de React.

#### Acceptance Criteria

1. THE Sistema SHALL ubicar los analizadores de cada juego en un archivo propio de `src/lib/games/`, como funciones puras que devuelven listas de entradas de señal (`MoveSignalInput`), sin React, sin reloj, sin azar y sin `console`.
2. THE Sistema SHALL exportar cada detector por separado (por ejemplo, la deducción lógica del Buscaminas, la distancia de ajuste o el área de solapamiento del Tangram) además de una función compuesta por juego que los combina.
3. THE Sistema SHALL no guardar estado dentro de los módulos ni modificar los argumentos.
4. THE Sistema SHALL conectar los analizadores a los hooks `useMinesweeper` y `useTangram` con `useMoveSignals`, sin duplicar lógica de análisis dentro de los hooks.
5. THE Sistema SHALL exponer en cada hook las señales registradas (`signals`) sin cambiar los campos que ya devolvía.

### Requirement 4: Jugabilidad intacta

**User Story:** Como alumno, quiero que los dos juegos se sigan jugando igual, para que las señales no cambien mi experiencia.

#### Acceptance Criteria

1. THE Sistema SHALL conservar las reglas, los estados y la interfaz de los dos juegos, de modo que para las mismas secuencias de acciones los estados del Buscaminas (`MineState`) y del Tangram (posiciones de las piezas, selección y arranque del cronómetro) sean los mismos que antes del cambio.
2. THE Sistema SHALL mantener compatible la API de `useMinesweeper` y `useTangram`, sin cambiar los componentes de interfaz de los juegos.
3. THE Sistema SHALL analizar el Buscaminas solo cuando el motor acepta una revelación o una bandera, y el Tangram solo al soltar una pieza o al ejecutar una acción de teclado, y no en cada movimiento del puntero ni en cada render.
4. WHILE el jugador arrastra una pieza del Tangram, THE Sistema SHALL limitarse a un registro mínimo del gesto (pieza, posición inicial y máximo desborde), sin análisis geométrico por movimiento.
5. THE Sistema SHALL mantener el costo del análisis muy por debajo de un fotograma (16 ms) en el peor caso de cada juego.
6. IF una señal es rechazada por el módulo de señales, THEN THE Sistema SHALL ignorar el rechazo y continuar la partida sin error.
7. THE Sistema SHALL no añadir temporizadores, listeners ni efectos, y SHALL no producir errores ni avisos en la consola.

### Requirement 5: Restricciones y documentación

**User Story:** Como equipo, quiero que la función respete los límites acordados.

#### Acceptance Criteria

1. THE Sistema SHALL no incluir vistas de estadísticas, reportes para el profesor, cálculo de calificación final ni de mejora, backend, APIs, base de datos, almacenamiento local ni conexiones externas.
2. THE Sistema SHALL usar TypeScript estricto sin `any`, sin dependencias nuevas, con imports con extensión y export nombrado.
3. THE Sistema SHALL emitir payloads solo con texto, número, booleano o nulo, sin datos personales.
4. THE Sistema SHALL documentar en `ARCHITECTURE.md` las señales de cada juego y dónde viven los analizadores.
