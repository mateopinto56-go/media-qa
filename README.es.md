[English](README.md) | Español

# media-qa

Dos comprobaciones de calidad de vídeo y audio por línea de comandos, sin dependencias, basadas en `ffmpeg` y `ffprobe`.

| Herramienta | Qué hace |
| --- | --- |
| `bin/video-a11y-check` | Comprobaciones mecánicas de dos criterios WCAG 2.x: **1.2.2 Subtítulos (pregrabado)** (¿los subtítulos cubren el habla?) y **2.3.1 Tres destellos o por debajo del umbral** (análisis de destellos de luminancia por bloques en ventanas de 1 segundo). |
| `bin/audio-loudness` | Mide la sonoridad en LUFS, la compara con un objetivo y un límite de pico real, normaliza en dos pasadas (`loudnorm` lineal) y mezcla voz sobre música con ducking por sidechain. |

> **Problema conocido (22 de diciembre de 2026):** `video-a11y-check` puede aprobar un vídeo con destellos peligrosos. Pasa cuando mira menos cuadros por segundo de los que tiene el vídeo (vídeos de 50 y 60 fps con el valor de fábrica, o un `--fps` bajo) y cuando el parpadeo sube y baja alrededor del brillo del primer cuadro sin alejarse mucho de él. No te fíes de un `PASS 2.3.1` hasta que este aviso desaparezca y, entonces, vuelve a comprobar tus vídeos.

## Instalación

```sh
git clone <este repositorio> && cd media-qa && chmod +x bin/*
export PATH="$PWD/bin:$PATH"
```

Python 3.8+ y `ffmpeg`/`ffprobe` en el PATH (una compilación con los filtros `loudnorm`, `silencedetect` y `sidechaincompress`, que es lo habitual).

## Ejemplos

```sh
video-a11y-check talk.mp4                         # usa talk.srt / talk.vtt junto al vídeo o una pista de subtítulos incrustada
video-a11y-check talk.mp4 --captions subs.vtt --min-coverage 0.8 --json
video-a11y-check promo.mp4 --skip-captions        # solo destellos

audio-loudness measure episode.wav
audio-loudness check episode.wav --lufs -16 --tolerance 1 --max-true-peak -1
audio-loudness normalize raw.wav episode.wav --lufs -16 --true-peak -1.5
audio-loudness mix voice.wav music.wav final.wav --music-db -10 --lufs -14
```

Los nombres de vídeo, audio y subtítulos (`talk.mp4`, `subs.vtt`, `raw.wav`, `voice.wav`, ...) representan tus propios archivos; el repositorio no trae medios. En `normalize` y `mix` el último nombre es la salida. Una comprobación superada puede imprimir solo `PASS` y el número del criterio (por ejemplo `PASS 1.2.2`).

Códigos de salida: `0` pasa, `1` falla, `2` error. Hay archivos de ejemplo en `examples/`.

## Cómo se definen las comprobaciones

- **Subtítulos:** el habla es `--speech INICIO:FIN` o todo lo que no es silencio (`silencedetect`, -35 dB). Falla si el primer subtítulo empieza más de `--lead` segundos (por defecto 1) después de que empiece el habla, si el último termina más de `--lead` segundos antes de que acabe, o si los subtítulos cubren menos de `--min-coverage` (por defecto 70 %) del tiempo de habla. Un vídeo sin pista de audio no necesita subtítulos.
- **Destellos:** el cuadro se reduce a una rejilla; un bloque cambia cuando su luminancia relativa se mueve al menos 0,10 y el valor más oscuro está por debajo de 0,80; fallan al menos 7 cambios alternos en 1 segundo (más de tres destellos) en bloques que juntos cubran al menos el 25 % del cuadro. Los detalles y límites están en `lib/flash.py`.

## Límites

Es ayuda mecánica, **no una declaración de conformidad**. No juzga la exactitud de los subtítulos ni las etiquetas de hablante, no analiza destellos de rojo saturado, aproxima la luminancia desde el gris a la frecuencia de muestreo (30 fps por defecto) y mide el área como fracción del cuadro y no del campo visual del espectador. Un PASS de destellos exige que la imagen decodificada alcance la duración de vídeo que declara el archivo; el truncamiento no se puede detectar en archivos que no declaran ninguna o solo una estimación (WebM grabado en directo, MPEG-TS/PS, AVI, WMV). Revisa a mano el contenido dudoso. Los valores de sonoridad salen del filtro `loudnorm` de `ffmpeg` (sonoridad integrada EBU R128).

## Pruebas

```sh
bash tests/run.sh
```

Las pruebas de lógica pura siempre se ejecutan; las que generan medios con `ffmpeg` se omiten si no está instalado.

## Licencia

MIT, ver [LICENSE](LICENSE).

---

¿Lo quieres montado en tu equipo o negocio? → [Lo instalamos por ti](https://github.com/mateopinto56-go/agent-ops-toolkit/blob/main/docs/lo-instalamos.md?utm_source=github&utm_medium=readme&utm_campaign=media-qa)
