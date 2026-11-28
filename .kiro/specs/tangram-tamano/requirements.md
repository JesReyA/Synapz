# Requirements Document

## Introduction

Esta función ajusta el tamaño de las piezas y del cuadro de juego del Tangram. Hoy el cuadro mide 9×13 unidades (muy alto): en una pantalla de portátil no se ven a la vez la silueta y las siete piezas, y la reserva (la fila con el triángulo mediano, los dos pequeños y el cuadrado) es más ancha que el cuadro. El objetivo es un cuadro compacto que contenga la silueta y todas las piezas a la vez, con una escala fija y única para piezas y silueta, de modo que todas las piezas puedan colocarse y ajustarse en su sitio.

Es un cambio de frontend en `frontend/web/`: geometría del tablero en `lib/games/tangram.ts` y presentación en `components/games/TangramBoard.tsx` y `TangramGame.tsx`. Las reglas del juego, la validación, las señales y la API de `useTangram` no cambian.

### Supuestos

1. "Tamaño específico" significa una escala única: una unidad del tangram mide lo mismo para la silueta y para las siete piezas, y esa escala tiene un mínimo legible.
2. "Ajustadas" significa que cada pieza, al soltarla cerca de su hueco, queda exactamente sobre él. La medición mostró que hoy no siempre es posible: la rejilla de 0.25 se aplica al centroide de la pieza, y el centroide de los triángulos cae en tercios, de modo que el ajuste puede dejar la pieza hasta 0.083 unidades desviada y, con una suelta imprecisa, fuera de la tolerancia de 0.2. Por eso el ajuste a la rejilla pasa a medirse sobre un vértice de la pieza (los vértices de todas las siluetas están en la rejilla de 0.25). No se añade imán ni se cambia la tolerancia de 0.2.
3. El cuadro sigue siendo un `<svg>` con `viewBox`. Se cambian las medidas de las zonas y la colocación inicial de las piezas.
4. La figura "Pez" es la más alta (5 unidades) y la "Triángulo grande" la más ancha (8 unidades). El cuadro debe contener todas las figuras.

### Fuera de alcance

- Imán a los huecos, cambio de la tolerancia (0.2) o del paso de la rejilla (0.25), nuevas figuras o nuevas reglas. Sí se cambia el punto de la pieza que se alinea con la rejilla (de su centroide a un vértice).
- Cambios en las señales del Tangram, en `matchPieces` o en la API de `useTangram`.

## Glossary

- **Cuadro**: el área del `<svg>` donde se juega, formada por la zona de la silueta y la reserva.
- **Unidad**: la unidad de longitud del tangram (el cuadrado completo mide 4×4).
- **Escala**: píxeles de pantalla por unidad.
- **Reserva**: zona del cuadro donde empiezan las siete piezas.
- **Sistema**: el tablero del Tangram.

## Requirements

### Requirement 1: Cuadro compacto y visible

**User Story:** Como alumno, quiero ver la silueta y todas las piezas a la vez, para arrastrar cada pieza a su sitio sin desplazar la página.

#### Acceptance Criteria

1. THE Sistema SHALL mostrar el Cuadro con una proporción más compacta que la actual (9×13), con la zona de la silueta arriba y la reserva debajo, ambas dentro del mismo `viewBox`.
2. THE Sistema SHALL limitar la altura del Cuadro para que, en una pantalla de 1366×768 con el zoom al 100 %, el Cuadro completo se vea sin desplazar la página más allá de lo que ocupan los controles que tiene encima.
3. THE Sistema SHALL mantener el Cuadro centrado y con la misma proporción en cualquier ancho, sin recortarlo ni desbordar la página desde 320 px de ancho.
4. THE Sistema SHALL dibujar el fondo del Cuadro con la misma proporción del `viewBox`, sin bandas vacías a los lados.

### Requirement 2: Escala única y legible

**User Story:** Como alumno, quiero que todas las piezas tengan un tamaño cómodo y coherente con la silueta, para poder reconocerlas y manejarlas.

#### Acceptance Criteria

1. THE Sistema SHALL dibujar la silueta y las siete piezas con la misma escala.
2. WHILE el ancho disponible para el Cuadro es de 640 px o más, THE Sistema SHALL dibujar el Cuadro con una escala de al menos 40 px por unidad.
3. WHILE el ancho disponible es menor, THE Sistema SHALL ajustar la escala al ancho disponible, con un mínimo de 24 px por unidad a 320 px de ancho de pantalla.
4. THE Sistema SHALL informar en la respuesta de la tarea la escala resultante a 320, 375, 768, 1366 y 1920 px de ancho de pantalla.

### Requirement 3: Reserva con todas las piezas

**User Story:** Como alumno, quiero que las siete piezas empiecen completas dentro del cuadro, para no perder ninguna de vista.

#### Acceptance Criteria

1. THE Sistema SHALL colocar al empezar las siete piezas dentro de la reserva, con un margen de al menos 0.25 unidades hasta el borde del Cuadro y sin recortes.
2. THE Sistema SHALL colocar las piezas de la reserva sin solaparse entre sí y fuera de la silueta de cualquiera de las figuras.
3. THE Sistema SHALL ordenar la reserva de modo que ninguna pieza quede tapada por otra, y que ninguna figura quede completa al empezar.
4. THE Sistema SHALL mantener el cuadrado con el giro inicial que lo deja apoyado en un lado.

### Requirement 4: Silueta con espacio para todas las figuras

**User Story:** Como alumno, quiero que cada figura quepa entera en su zona, para poder armarla completa.

#### Acceptance Criteria

1. THE Sistema SHALL dimensionar la zona de la silueta para que las cuatro figuras (Cuadrado, Triángulo grande, Casa y Pez) quepan enteras, centradas y con un margen de al menos 0.25 unidades.
2. THE Sistema SHALL mantener las colocaciones de cada figura en múltiplos de 0.25 unidades, para que la rejilla de ajuste pueda alcanzar el hueco.
3. THE Sistema SHALL ajustar a la rejilla de 0.25 unidades un vértice de la pieza (el primero de su polígono), de modo que al soltar una pieza con su giro y volteo correctos a menos de 0.125 unidades por eje de su hueco, la pieza quede exactamente sobre el hueco, y SHALL poder completar así las cuatro figuras.
4. THE Sistema SHALL mantener el resultado del ajuste idempotente (ajustar una pieza ya ajustada no la mueve) y mantener los movimientos del teclado en pasos de 0.25 unidades.

### Requirement 5: Sin regresiones

**User Story:** Como equipo, quiero que este ajuste no cambie el comportamiento del juego.

#### Acceptance Criteria

1. THE Sistema SHALL conservar la API de `useTangram` y los componentes `TangramGame` y `TangramBoard` (arrastre, rotación, volteo, teclado, selección, accesibilidad).
2. THE Sistema SHALL conservar la validación (`matchPieces`, `isFigureComplete`, tolerancia 0.2, paso de rejilla 0.25) y las señales del Tangram, que usan `BOARD_AREA` para medir el desborde.
3. THE Sistema SHALL seguir manteniendo las piezas dentro del Cuadro al arrastrarlas o moverlas.
4. THE Sistema SHALL no añadir dependencias, efectos ni estilos en línea de color, y SHALL usar TypeScript estricto sin `any`.
5. THE Sistema SHALL documentar el nuevo tamaño del Cuadro y la escala en `frontend/web/DESIGN.md` (sección del Tangram).
