# Requirements Document

## Introduction

Esta función crea un módulo base de **señales de jugada** en el frontend. Una señal es un registro pequeño y tipado que describe una acción del jugador y su resultado (por ejemplo, "tocó una casilla y la jugada se aplicó"). El módulo permite construir, normalizar y guardar esas señales en memoria, con funciones puras y un hook de estado local reutilizables por cualquier juego de Retos.

Es una función solo de frontend en `frontend/web/`, según `ARCHITECTURE.md`, `synapz-rules.md` y las convenciones de carpetas del repo: tipos en `src/types/`, lógica pura en `src/lib/` y estado en `src/hooks/`. TypeScript estricto sin `any`, sin dependencias nuevas.

### Supuestos

1. Es un módulo base: no se conecta todavía a ningún juego. Los juegos lo usarán más adelante.
2. Una señal describe una acción y su resultado. No lleva ninguna calificación.
3. Las señales viven solo en memoria. Se pierden al recargar la página.
4. El módulo no añade datos personales. Lo que va en `payload` lo decide quien emite la señal, y el módulo lo limita a valores simples y cortos.

### Fuera de alcance

- Backend, APIs, base de datos y cualquier envío de señales fuera del navegador.
- Vistas de estadísticas o reportes para el profesor.
- Fórmulas de calificación final y cálculo de mejora lógica.
- Persistencia en `localStorage` u otro almacenamiento.
- Conectar el módulo a los juegos existentes.

## Glossary

- **Señal**: registro de una acción del jugador y su resultado (`MoveSignal`).
- **Sesión de señales**: una partida de un juego, identificada por un id y la hora de inicio.
- **Resultado**: lo que pasó con la acción: `applied` (se aplicó), `ignored` (no hizo nada) o `invalid` (era inválida).
- **Registro**: colección en memoria de señales, con capacidad máxima.
- **Payload**: datos simples que acompañan a la señal (texto corto, número, booleano o nulo).
- **Normalizar**: dejar una entrada en su forma canónica, o rechazarla con un motivo.
- **Sistema**: el módulo de señales de jugada.

## Requirements

### Requirement 1: Modelo de señal tipado

**User Story:** Como desarrollador, quiero un modelo de señal tipado y simple, para que todos los juegos registren sus acciones con la misma forma.

#### Acceptance Criteria

1. THE Sistema SHALL definir una Señal con los campos `id`, `gameId`, `sessionId`, `sequence`, `action`, `outcome`, `payload`, `at` y `elapsedMs`.
2. THE Sistema SHALL tipar `gameId` con el tipo `GameId` ya existente de los juegos de Retos.
3. THE Sistema SHALL tipar `outcome` como `applied`, `ignored` o `invalid`, y `payload` como un objeto de valores de texto, número, booleano o nulo, de modo que toda Señal se pueda convertir a JSON sin pérdida.
4. THE Sistema SHALL definir los tipos de entrada (acción, resultado y payload sin normalizar) y el tipo de resultado de normalizar, con un motivo cuando se rechaza.

### Requirement 2: Construcción de señales

**User Story:** Como desarrollador, quiero construir una señal con una función pura, para poder probarla y reutilizarla sin depender de React ni del reloj.

#### Acceptance Criteria

1. THE Sistema SHALL ofrecer una función que construya una Señal a partir de una Sesión de señales, un número de secuencia, una entrada y un contexto con el `id` y la hora actual.
2. THE Sistema SHALL devolver siempre el mismo resultado para las mismas entradas y SHALL no modificar sus argumentos.
3. THE Sistema SHALL calcular `at` como fecha y hora ISO 8601 UTC y `elapsedMs` como el tiempo desde el inicio de la Sesión de señales, sin permitir valores negativos.
4. THE Sistema SHALL usar el `id` recibido en el contexto, sin generarlo dentro de la función pura.
5. IF la entrada no se puede normalizar, THEN THE Sistema SHALL devolver un resultado de rechazo con su motivo, sin lanzar errores.

### Requirement 3: Normalización de entradas

**User Story:** Como desarrollador, quiero que las acciones y los datos se normalicen, para que las señales de distintos juegos se puedan comparar y no crezcan sin control.

#### Acceptance Criteria

1. THE Sistema SHALL normalizar el nombre de la acción: recortar espacios, pasar a minúsculas, sustituir los separadores (espacios, guiones y puntos) por guion bajo, quitar acentos y los demás caracteres, y limitar el resultado a 40 caracteres de tipo `a-z`, `0-9` y `_`.
2. IF el nombre de la acción queda vacío tras normalizar, THEN THE Sistema SHALL rechazar la entrada con el motivo `empty_action`.
3. WHEN la entrada no trae `outcome`, THE Sistema SHALL usar `applied`. IF trae un valor distinto de `applied`, `ignored` o `invalid`, THEN THE Sistema SHALL rechazar la entrada con el motivo `invalid_outcome`.
4. THE Sistema SHALL normalizar el payload conservando solo valores de texto, número finito, booleano o nulo, con estas reglas: descartar `undefined`, funciones y objetos o arreglos anidados; convertir números no finitos a `null`; recortar los textos a 64 caracteres; normalizar las claves igual que las acciones; y conservar como máximo 12 claves.
5. THE Sistema SHALL devolver el mismo resultado al normalizar un valor ya normalizado.
6. THE Sistema SHALL no añadir por sí mismo ningún dato personal a una Señal.

### Requirement 4: Registro en memoria

**User Story:** Como desarrollador, quiero guardar las señales en un registro en memoria con límite, para no consumir memoria sin control durante una partida larga.

#### Acceptance Criteria

1. THE Sistema SHALL ofrecer funciones para crear un Registro vacío, agregar una Señal, vaciarlo, consultar las Señales de una Sesión de señales y obtener la última Señal, todas sin modificar el Registro recibido.
2. THE Sistema SHALL limitar el Registro a una capacidad máxima, 500 por defecto, y SHALL descartar las Señales más antiguas al superarla, conservando el orden.
3. IF la capacidad recibida no es un entero mayor o igual que 1, THEN THE Sistema SHALL usar la capacidad por defecto.
4. THE Sistema SHALL asignar a cada Señal un número de secuencia propio de su Sesión de señales: empieza en 1 y crece de uno en uno, sin repetirse aunque se descarten Señales antiguas.
5. WHEN se vacía el Registro, THE Sistema SHALL borrar las Señales y reiniciar las secuencias.
6. THE Sistema SHALL devolver las Señales de una Sesión de señales en el orden en que se registraron y sin mezclar las de otras sesiones.

### Requirement 5: Hook de estado local

**User Story:** Como desarrollador de un juego, quiero un hook que guarde las señales de mi partida en estado local, para emitirlas con una sola llamada.

#### Acceptance Criteria

1. THE Sistema SHALL ofrecer un hook que reciba el `gameId` y una capacidad opcional, y que devuelva la sesión actual, las señales, una función para emitir, una función para iniciar una sesión nueva y una función para vaciar.
2. WHEN el hook se monta, THE Sistema SHALL crear una Sesión de señales nueva con un `id` único y la hora de inicio.
3. WHEN el jugador llama a iniciar sesión nueva, THE Sistema SHALL crear otra Sesión de señales con secuencia desde 1 y conservar las señales de las sesiones anteriores en el Registro.
4. WHEN se emite una entrada válida, THE Sistema SHALL normalizarla, registrarla con el `id`, la hora y la secuencia correspondientes y devolver la Señal creada.
5. IF la entrada es inválida, THEN THE Sistema SHALL devolver el rechazo con su motivo y dejar el Registro sin cambios.
6. WHEN se emiten varias señales seguidas dentro del mismo evento, THE Sistema SHALL asignarles secuencias consecutivas sin repetir ni saltar números.
7. THE Sistema SHALL mantener las señales solo en memoria, sin `localStorage`, sin llamadas de red y sin temporizadores ni listeners que haya que limpiar.

### Requirement 6: Restricciones y documentación

**User Story:** Como equipo, quiero que el módulo respete el stack y los límites acordados, para que no arrastre trabajo que no corresponde.

#### Acceptance Criteria

1. THE Sistema SHALL ser solo de frontend, sin código de backend, APIs, base de datos ni vistas de estadísticas o reportes para el profesor.
2. THE Sistema SHALL no contener fórmulas de calificación final ni cálculo de mejora lógica.
3. THE Sistema SHALL usar TypeScript estricto sin `any`, sin dependencias nuevas, sin `console` y sin `localStorage`.
4. THE Sistema SHALL ubicar los tipos en `src/types/`, las funciones puras en `src/lib/` y el hook en `src/hooks/`, con export nombrado e imports con extensión.
5. THE Sistema SHALL no modificar los juegos existentes ni ninguna pantalla.
6. THE Sistema SHALL quedar documentado en `ARCHITECTURE.md`, con su ubicación, su forma y sus límites.
