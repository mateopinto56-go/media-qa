[English](README.md) | Español

# media-qa

Revisa un vídeo o una grabación desde la terminal antes de publicarlos:

- ¿Los subtítulos cubren lo que se dice? (WCAG 1.2.2)
- ¿La imagen parpadea más de lo que es seguro? (WCAG 2.3.1)
- ¿El sonido está al volumen que quieres? Si no, ajústalo, y mezcla una voz con música.

Dos órdenes de Python sin dependencias, sobre `ffmpeg` y `ffprobe`.

![Terminal: video-a11y-check no aprueba una charla con subtítulos que acaban 7 segundos antes que la voz, ni un vídeo que parpadea. audio-loudness no aprueba una grabación demasiado baja, de -30,7 LUFS, escribe una copia con el volumen correcto, y la copia pasa.](docs/demo.gif)

| Herramienta | Qué hace |
| --- | --- |
| `bin/video-a11y-check` | Falla si los subtítulos empiezan tarde, acaban pronto o se dejan demasiada habla, y si parpadea una zona bastante grande: alrededor del 3 % de una imagen 16:9. |
| `bin/audio-loudness` | `measure` da la sonoridad en LUFS, `check` la compara con un objetivo y un límite de pico real, `normalize` la ajusta en dos pasadas y `mix` baja la música mientras alguien habla. |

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

Los nombres de los archivos representan los tuyos; el repositorio no trae medios. En `normalize` y `mix` el último es la salida. Si la entrada es una lista de archivos, como `.m3u8`, `.ffconcat` o `.txt`, no escribas la salida sobre un archivo que aparezca en ella: la herramienta no mira dentro de la lista, y ese archivo se pierde sin aviso.

- **Subtítulos:** sin `--captions`, `video-a11y-check` usa `talk.srt` o `talk.vtt` junto al vídeo, o una pista de subtítulos incrustada. `--skip-captions` revisa solo los destellos. `examples/talk.example.srt` es un archivo de muestra.
- **Códigos de salida:** `0` pasa, `1` falla, `2` error. Una comprobación superada puede imprimir solo `PASS` y el número del criterio.
- **Sin límite:** `inf` en `--tolerance`, `--max-true-peak` y `--lead`. `nan` es un error, porque apagaría una comprobación sin decirlo.

## Antes de fiarte de un PASS

Es ayuda mecánica, **no una declaración de conformidad**. Mira tú el contenido dudoso.

- No sabe si los subtítulos dicen lo que se dice, solo cuándo están en pantalla.
- No aplica la regla aparte de WCAG para el rojo saturado, así que un destello entre rojo y un color de brillo parecido puede aprobar. Puede no ver los muy pequeños y los muy tenues.
- Supone que el vídeo llena una pantalla de 1024 x 768. En una imagen más grande, como a pantalla completa, un destello que aquí pasa puede incumplir WCAG.
- No ve todos los archivos cortados o dañados. Depende del formato.
- `normalize` y `mix` pueden quedar a más de 0,5 LUFS del objetivo. Avisan y salen igualmente con `0`.

[Cómo comprueba, y todo lo que puede no ver](docs/how-it-checks.es.md): qué cuenta como habla, cómo se mide un destello, en qué formatos se nota un corte y qué pasa con el archivo de salida.

## Pruebas

```sh
bash tests/run.sh
```

Las pruebas de lógica pura siempre se ejecutan; las que generan medios con `ffmpeg` se omiten si no está instalado.

## Licencia

MIT, ver [LICENSE](LICENSE).

---

¿Lo quieres montado en tu equipo o negocio? → [Lo instalamos por ti](https://github.com/mateopinto56-go/agent-ops-toolkit/blob/main/docs/lo-instalamos.md?utm_source=github&utm_medium=readme&utm_campaign=media-qa)
