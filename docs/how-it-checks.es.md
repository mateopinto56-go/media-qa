[English](how-it-checks.md) | Español

# Cómo comprueba media-qa, y qué puede no ver

## Subtítulos

**Qué cuenta como habla.** Lo que des en `--speech INICIO:FIN`, o todo el sonido que no es silencio (`silencedetect`, -35 dB).

- La imagen de antes de que empiece el audio o de después de que acabe no es habla. En los archivos que no dicen de forma fiable cuándo es eso, como AVI, FLV, WMV y MPEG-TS/PS, todavía puede contar: ahí, usa `--speech`.
- Un hueco dentro de la pista de audio sí cuenta. Ahí también, usa `--speech`.
- Un vídeo sin pista de audio no necesita subtítulos.

**Falla** si se cumple una de estas cosas:

- El primer subtítulo empieza más de `--lead` segundos (1 por defecto) después de que empiece el habla.
- El último termina más de `--lead` segundos antes de que acabe el habla.
- Los subtítulos cubren menos de `--min-coverage` (70 % por defecto) del tiempo de habla.

**Qué cuenta como subtítulo.** El que enseña algún texto. Un archivo `.vtt` se lee como lo hacen los navegadores: falla si su primera línea no es `WEBVTT` o si un tiempo no va escrito como `00:00:01.500` o `00:01.500`.

No juzga si los subtítulos dicen lo que se dice, ni las etiquetas de hablante.

## Destellos

**Cómo mide.** Cada cuadro se reduce a una rejilla de bloques.

- Un bloque cambia cuando su luminancia relativa, que sale del rojo, el verde y el azul con los pesos de WCAG, se mueve al menos 0,10 y el valor más oscuro está por debajo de 0,80. Una copia en gris de la imagen se mide igual, y manda la peor de las dos.
- Fallan al menos 7 cambios alternos en 1 segundo, en bloques que juntos cubran al menos el 25 % de un campo visual de 10 grados, en cualquier punto de la imagen. Son tres destellos y medio, algo más estricto que el «más de tres» de WCAG.
- El campo es la estimación que da WCAG: 341 x 256 píxeles en una pantalla de 1024 x 768, que se supone que el vídeo llena.
- Se miden todos los cuadros, cada uno en su momento, tenga el vídeo los cuadros por segundo que tenga, fijos o variables. Si no se pueden leer los tiempos de los cuadros, la comprobación sale con `2` en vez de aprobar.

`--fps` se sigue aceptando, pero no hace nada: en la v0.1.0, un valor menor que los cuadros por segundo del vídeo, o el 30 por defecto en vídeos más rápidos, podía aprobar un destello peligroso. Repite las comprobaciones hechas así. El código está en [`lib/flash.py`](../lib/flash.py).

**Puede aprobar un vídeo que debería fallar:**

- No se aplica la regla aparte de WCAG para los destellos de rojo saturado, así que uno entre rojo y un color de brillo parecido puede aprobar.
- Los dibujos del tamaño aproximado de un bloque o más finos, y los tenues que no llenan ninguno.
- En destellos claros y de poco contraste, los bordes que cubren menos de un sexto de bloque, más o menos: puede pasar una zona algo mayor que el límite.
- Una imagen muy ancha y baja (un cartel de 640 x 32) o muy alta y estrecha (32 x 640) cubre menos del 25 % del campo, así que aprueba aunque parpadee entera.
- Un vídeo visto más grande de lo que supone la comprobación. Eso incluye la pantalla completa en un monitor corriente de 1920 x 1080: la guía del W3C cuenta el campo de 341 x 256 en píxeles CSS, y ahí es una parte mucho menor de la imagen.
- El vídeo entrelazado se lee por cuadros enteros, así que no se ve un destello entre los dos campos de un mismo cuadro.

**Puede fallar un vídeo que debería aprobar:** las zonas de destello se redondean hacia arriba a bloques enteros, así que puede fallar una zona bastante menor que el límite, sobre todo varias luces pequeñas en una imagen en movimiento. También cuentan los bloques contiguos que cambian sin parar por otra causa, como una cámara en mano. Una `--grid` más fina, como `96x54`, la mide con más exactitud, pero pide más tiempo y memoria.

## Sonoridad

Los valores salen del filtro `loudnorm` de `ffmpeg` (sonoridad integrada EBU R128).

- `normalize` trabaja en dos pasadas, lineal cuando se puede. `ffmpeg` pasa a modo dinámico si la ganancia superaría el límite de pico real, o si el rango de sonoridad de origen supera el objetivo (`--lra`, 11 por defecto) o mide 0.
- `normalize` y `mix` pueden no acertar en `--lufs`, sobre todo en modo dinámico. Miden el resultado y, si queda a más de 0,5 LUFS, avisan por stderr y salen igualmente con `0`.

## Archivos dañados y cortados

- **Destellos:** para aprobar, la imagen decodificada tiene que alcanzar la duración de vídeo que declara el archivo. Un corte no se puede detectar en los que no declaran ninguna o solo una estimación: WebM grabado en directo, MPEG-TS/PS, AVI y WMV.
- **Sonoridad:** `check` solo detecta un corte en archivos MP4/M4A, Matroska/WebM, FLAC y AIFF que declaran su duración, y nunca por una tubería. Un WAV, CAF, MP3, Ogg, AVI o MPEG-TS cortado todavía puede pasar, y también un FLAC cortado justo entre dos tramas. `measure`, `normalize` y `mix` no buscan cortes.
- **Más de una pista:** con varias de audio solo se mira el final de la más corta. En Matroska, un archivo con imagen solo se mira si su pista de audio declara su propia duración, que un corte puede llevarse (mkvmerge la escribe al final). Si un archivo tiene dos pistas de vídeo, solo se mira una.
- **El daño en medio de un archivo** no se detecta: `ffmpeg` se salta las imágenes que no puede decodificar, así que lee sus mensajes antes de fiarte de un PASS.

## Archivos de salida

- En `normalize` y `mix` el último nombre es la salida. Tiene que ser una ruta normal o `file:`. Los prefijos de `ffmpeg` que pueden acabar en un archivo local, como `tee:` o `md5:`, se rechazan; las direcciones de red, como `icecast://`, se siguen admitiendo.
- Si la entrada es una lista que nombra otros archivos, como `.ffconcat` o `.m3u8`, la herramienta no mira dentro: no escribas la salida sobre un archivo que la lista nombre.
- Si fallan, la salida que ya había se queda como estaba; en una salida HLS eso es la lista, no sus trozos. Sustituir una salida que ya existe necesita espacio temporal libre para una copia.
- `mix` dura lo que la voz: si la música es más larga, se corta ahí; si es más corta, la voz sigue sola. Con `--full-music`, la música más larga sigue hasta su final; si la voz es un vídeo, la imagen acaba donde acababa.
