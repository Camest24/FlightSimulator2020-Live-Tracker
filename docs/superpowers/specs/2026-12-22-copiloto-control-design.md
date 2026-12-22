# El copiloto controla el avión

Aprobado por el usuario el 2026-12-22. Pidió "activa el piloto automático y establece una altura de 5000ft",
que sea lo más pulido del copiloto y que avise cuando el avión no se deja.

## Reglas
- Órdenes: piloto automático, altura, rumbo, velocidad y régimen de subida o bajada. Tren, flaps y luces, después.
- Se entienden con reglas fijas (`server/control.py`), nunca con la IA. Una pregunta ("¿puedo subir a 9000?") no es una orden.
- Todo o nada: si una parte no se entiende o sobra un número, pregunta y no manda nada.
- Pide un sí (vale 30 s y una sola vez) para quitar el piloto, para una altura cerca del suelo y para lo que contradice al avión.
- Solo dice "listo" si lee el cambio en el avión. Si no cambia: "No puedo controlar este avión" y la guía para hacerlo a mano.

## Enfoques
- Eventos estándar para todos: simple, pero PMDG y FlyByWire los ignoran.
- **Una familia por tipo de avión (elegido)**: `estandar`, `fbw` (`A32NX.FCU_*`, se lee con `L:A32NX_*`) y `pmdg`
  (SDK oficial, `#<69632+n>`, se lee con `server/pmdg.py`).
- Simular el teclado: frágil y necesita el juego al frente. Descartado.

## Sin comprobar hasta volar con el juego
Todo lo que pasa dentro de MSFS: que cada avión obedezca, los tiempos de espera y si el PMDG manda sus datos.
