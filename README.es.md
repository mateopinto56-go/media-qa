[English](README.md) | Español

# media-qa

Dos comprobaciones de calidad de vídeo y audio por línea de comandos, sin dependencias, basadas en `ffmpeg` y `ffprobe`.

| Herramienta | Qué hace |
| --- | --- |
| `bin/video-a11y-check` | Comprobaciones mecánicas de dos criterios WCAG 2.x: **1.2.2 Subtítulos (pregrabado)** (¿los subtítulos cubren el habla?) y **2.3.1 Tres destellos o por debajo del umbral** (análisis de destellos de luminancia por bloques en ventanas de 1 segundo). |
| `bin/audio-loudness` | Mide la sonoridad en LUFS, la compara con un objetivo y un límite de pico real, normaliza en dos pasadas (`loudnorm`, lineal cuando se puede: ffmpeg pasa a modo dinámico si la ganancia rebasaría el límite de pico real, o si el rango de sonoridad de origen supera el objetivo o mide 0) y mezcla voz sobre música con ducking por sidechain. |

> **Si usas la v0.1.0, puedes perder una grabación:** su `audio-loudness normalize` y su `mix` pueden sobrescribir el original si la salida es el mismo archivo escrito de otra forma, como `./voz.wav`, un enlace o `file:voz.wav`. Está arreglado en la v0.2.0. Si sigues con la v0.1.0, escribe en un archivo con nombre nuevo y en otra carpeta.

## Instalación

```sh
git clone https://github.com/mateopinto56-go/media-qa.git && cd media-qa
export PATH="$PWD/bin:$PATH"
```

Python 3.8+ y `ffmpeg`/`ffprobe` en el PATH (una compilación con los filtros `loudnorm`, `silencedetect` y `sidechaincompress`, que ffmpeg incluye por defecto). `mix` no funciona con ffmpeg 4.4, el de Ubuntu 22.04.

## Ejemplos

```sh
video-a11y-check talk.mp4
video-a11y-check talk.mp4 --captions subs.vtt --min-coverage 0.8 --json
video-a11y-check promo.mp4 --skip-captions

audio-loudness measure episode.wav
audio-loudness check episode.wav --lufs -16 --tolerance 1 --max-true-peak -1
audio-loudness normalize raw.wav episode.wav --lufs -16 --true-peak -1.5
audio-loudness mix voice.wav music.wav final.wav --music-db -10 --lufs -14
```

Sin `--captions`, `video-a11y-check` usa `talk.srt` o `talk.vtt` junto al vídeo, o una pista de subtítulos incrustada. `--skip-captions` revisa solo los destellos.

Los nombres de vídeo, audio y subtítulos (`talk.mp4`, `subs.vtt`, `raw.wav`, `voice.wav`, ...) representan tus propios archivos; el repositorio no trae medios. En `normalize` y `mix` el último nombre es la salida. La salida tiene que ser una ruta normal o `file:`. Los prefijos de `ffmpeg` que pueden acabar en un archivo local, como `tee:` o `md5:`, se rechazan; las direcciones de red, como `icecast://`, se siguen admitiendo. Si la entrada es una lista que nombra otros archivos, como `.ffconcat` o `.m3u8`, la herramienta no mira dentro: no escribas la salida sobre un archivo que la lista nombre. Una comprobación superada puede imprimir solo `PASS` y el número del criterio (por ejemplo `PASS 1.2.2`).

`mix` dura lo que la voz: si la música es más larga, se corta ahí; si es más corta, la voz sigue sola. Con `--full-music`, la música más larga sigue hasta su final; si la voz es un vídeo, la imagen acaba donde acababa. `normalize` y `mix` pueden no acertar en `--lufs`, sobre todo en modo dinámico, por ejemplo cuando el rango de sonoridad de origen supera el objetivo (`--lra`, 11 por defecto). Miden el resultado y, si queda a más de 0,5 LUFS, avisan por stderr y salen igualmente con `0`. Si fallan, la salida que ya había se queda como estaba; en una salida HLS eso es la lista, no sus trozos. Sustituir una salida que ya existe necesita espacio temporal libre para una copia.

Códigos de salida: `0` pasa, `1` falla, `2` error. En `--tolerance`, `--max-true-peak` y `--lead`, `inf` significa sin límite; `nan` es un error, porque apagaría una comprobación sin decirlo. `examples/talk.example.srt` es un archivo de subtítulos de muestra; pásalo con `--captions`.

## Cómo se definen las comprobaciones

- **Subtítulos:** el habla es `--speech INICIO:FIN` o todo el sonido que no es silencio (`silencedetect`, -35 dB). La imagen de antes de que empiece el audio o de después de que acabe no es habla. En los archivos que no dicen de forma fiable cuándo es eso, como AVI, FLV, WMV y MPEG-TS/PS, todavía puede contar; un hueco dentro de la pista de audio sí cuenta. En esos casos, usa `--speech`. Falla si el primer subtítulo empieza más de `--lead` segundos (por defecto 1) después de que empiece el habla, si el último termina más de `--lead` segundos antes de que acabe, o si los subtítulos cubren menos de `--min-coverage` (por defecto 70 %) del tiempo de habla. Un vídeo sin pista de audio no necesita subtítulos. Un subtítulo sin texto no cuenta. Un archivo `.vtt` se lee como lo hacen los navegadores: falla si su primera línea no es `WEBVTT` o si un tiempo no va escrito como `00:00:01.500` o `00:01.500`.
- **Destellos:** el cuadro se reduce a una rejilla; un bloque cambia cuando su luminancia relativa, que sale del rojo, el verde y el azul con los pesos de WCAG, se mueve al menos 0,10 y el valor más oscuro está por debajo de 0,80 (se mide igual una copia en gris de la imagen, y manda la peor de las dos); fallan al menos 7 cambios alternos en 1 segundo (tres destellos y medio, algo más estricto que el «más de tres» de WCAG) en bloques que juntos cubran al menos el 25 % de un campo visual de 10 grados, en cualquier punto de la imagen. Los bloques del borde de una zona de destello cuentan enteros, aunque solo los cubra en parte, y también los contiguos que cambian sin parar por otra causa, como una cámara en mano. Ese campo es la estimación que da WCAG: 341 x 256 píxeles en una pantalla de 1024 x 768, que se supone que el vídeo llena. Una imagen muy ancha y baja (un cartel de 640 x 32) o muy alta y estrecha (32 x 640) cubre menos del 25 % de ese campo, así que aprueba aunque parpadee entera. Se miden todos los cuadros del vídeo, cada uno en su momento, tenga los cuadros por segundo que tenga, fijos o variables; si no se pueden leer los tiempos de los cuadros, la comprobación sale con `2` en vez de aprobar. `--fps` se sigue aceptando, pero no hace nada: en la v0.1.0, un valor menor que los cuadros por segundo del vídeo, o el 30 por defecto en vídeos más rápidos, podía aprobar un destello peligroso. Repite las comprobaciones hechas así. Los detalles están en `lib/flash.py`; mira también Límites, más abajo.

## Límites

Es ayuda mecánica, **no una declaración de conformidad**. No juzga la exactitud de los subtítulos ni las etiquetas de hablante, no aplica la regla aparte de WCAG para los destellos de rojo saturado, así que uno entre rojo y un color de brillo parecido puede aprobar, y puede no ver dibujos del tamaño aproximado de un bloque de la rejilla o más finos, ni los tenues que no llenan ninguno. Las zonas de destello se redondean hacia arriba a bloques enteros, así que con la rejilla por defecto puede fallar una zona bastante menor que el límite, sobre todo varias luces pequeñas en una imagen en movimiento; una `--grid` más fina, como `96x54`, la mide con más exactitud, pero pide más tiempo y memoria. En destellos claros y de poco contraste, los bordes que cubren menos de un sexto de bloque, más o menos, pueden no verse, así que puede pasar una zona algo mayor que el límite. Un vídeo visto más grande de lo que supone la comprobación puede incumplir WCAG aunque aquí pase. Eso incluye la pantalla completa en un monitor corriente de 1920 x 1080: la guía del W3C cuenta el campo de 341 x 256 en píxeles CSS, y ahí es una parte mucho menor de la imagen. Un PASS de destellos exige que la imagen decodificada alcance la duración de vídeo que declara el archivo; el truncamiento no se puede detectar en archivos que no declaran ninguna o solo una estimación (WebM grabado en directo, MPEG-TS/PS, AVI, WMV). Un PASS de sonoridad solo detecta el truncamiento en archivos MP4/M4A, Matroska/WebM, FLAC y AIFF que declaran su duración, y nunca por una tubería; un WAV, CAF, MP3, Ogg, AVI o MPEG-TS cortado todavía puede pasar, y también un FLAC cortado justo entre dos tramas. También puede pasar un archivo cortado con más de una pista: con varias de audio solo se mira el final de la más corta, y en Matroska uno con imagen solo se mira si su pista de audio declara su propia duración, que un corte puede llevarse (mkvmerge la escribe al final). `measure`, `normalize` y `mix` no buscan el truncamiento. El rojo puro sale más oscuro de lo que es, así que un destello entre rojo y negro también puede escaparse como destello general. Si un archivo tiene dos pistas de vídeo, solo se mira una. El daño en medio de un archivo no se detecta: ffmpeg se salta las imágenes que no puede decodificar, así que lee sus mensajes antes de fiarte de un PASS. El vídeo entrelazado se lee por cuadros enteros, así que no se ve un destello entre los dos campos de un mismo cuadro. Revisa a mano el contenido dudoso. Los valores de sonoridad salen del filtro `loudnorm` de `ffmpeg` (sonoridad integrada EBU R128).

## Pruebas

```sh
bash tests/run.sh
```

Las pruebas de lógica pura siempre se ejecutan; las que generan medios con `ffmpeg` se omiten si no está instalado.

## Licencia

MIT, ver [LICENSE](LICENSE).

---

¿Lo quieres montado en tu equipo o negocio? → [Lo instalamos por ti](https://github.com/mateopinto56-go/agent-ops-toolkit/blob/main/docs/lo-instalamos.md?utm_source=github&utm_medium=readme&utm_campaign=media-qa)
