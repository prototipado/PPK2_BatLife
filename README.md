# BattLab-RD

Rediseño de [BattLab-One](https://github.com/petersdw1/BattLab-One) (Bluebird Labs,
código abierto) para trabajar con un **Nordic Power Profiler Kit II (PPK2)**.
Reemplaza el hardware de BattLab-One y moderniza su interfaz gráfica, conservando
la lógica de estimación de vida de batería.

## Qué hace
- Alimenta el dispositivo bajo prueba (DUT) desde el PPK2 (0.8–5 V, con presets
  por química de batería).
- Captura la corriente en estado activo y en sleep (hasta 100 kSPS).
- Estima la vida de batería con curvas OCV/SOC editables (`SOC_profiles/*.csv`).
- Análisis "what-if": cambia corrientes, duraciones, voltaje de corte o capacidad
  y compara el resultado.
- Guarda, exporta (CSV/JSON) y compara perfiles.
- Tema oscuro/claro y modo simulación (`--mock`) para probar sin hardware.

## Estado
Experimental. La lógica de cálculo está validada contra el caso de referencia del
manual original (Li-Ion 2600 mAh, corte 3.2 V → 2496 mAh efectivos, ≈417.86 h).
La exactitud de las mediciones con PPK2 real está en proceso de verificación.

## Créditos y licencia
Basado en BattLab-One, © 2020 Bluebird Labs LLC (MIT). Este proyecto no está
afiliado ni respaldado por Bluebird Labs ni por Nordic Semiconductor. "Nordic" y
"PPK2" son marcas de sus respectivos titulares. Licencia MIT.
