---
title: Editar en Obsidian
description: "Tu memoria es una carpeta de archivos Markdown en un repositorio git, así que puedes abrirla en Obsidian. Aquí ves cómo leerla desde un hub de tu red y cómo editarla cuando palaia funciona en tu propio equipo."
translated_from:
  _frontmatter: "f036e8b9b2"
  _intro: "a18af2f2b9"
  the-normal-setup-hub-on-your-network-obsidian-on-your-machine: "1a23f15ceb"
  the-shortcut-palaia-on-the-same-machine-as-obsidian: "588d53e09f"
  good-to-know: "a2c524e8de"
---

palaia guarda cada memoria como archivos Markdown normales en un repositorio
git, no dentro de una base de datos que solo palaia sabe leer. Por eso puedes
abrir tu memoria en [Obsidian](https://obsidian.md) (o en cualquier editor
de Markdown) y editar las mismas notas que tus herramientas de IA. No se
exporta ni se copia nada: editas los archivos reales.

Hay dos formas de trabajar a mano con tu memoria, y palaia está hecho para
las dos:

- **El camino habitual: el panel.** **Memorias**, en el panel de palaia
  (por ejemplo `http://palaia.local:8420`), lee y muestra tus notas en el navegador, funcione
  donde funcione el hub. No hay nada que instalar. Esto se explica en
  [Tu memoria](/memory/).
- **El camino avanzado: Obsidian.** Abre tu memoria como biblioteca de
  Obsidian: una copia que git trae a tu equipo para leerla o, cuando palaia
  funciona en ese equipo, la carpeta real para editarla. Esta página trata
  de ese camino.

## La configuración normal: el hub en tu red, Obsidian en tu equipo {#the-normal-setup-hub-on-your-network-obsidian-on-your-machine}

palaia demuestra su valor como hub siempre encendido: una memoria compartida
a la que todas tus herramientas de IA y todos tus dispositivos llegan en un
mismo punto, igual que Home Assistant está en tu red. Por eso casi siempre
funciona en un **equipo aparte** (un NAS, un servidor de casa, una Raspberry
Pi), no en el portátil en el que estás escribiendo. Obsidian funciona en ese
portátil.

Obsidian solo abre carpetas **locales**, y palaia, a propósito, **no** ofrece
esa memoria como unidad de red: eso iría en contra de su diseño, en el que
todo es local y los archivos son la fuente de verdad. El puente es **git**,
y precisamente por eso palaia convierte cada memoria en un repositorio git
real con commits automáticos que indican quién hizo cada cambio.

Así es la configuración:

1. **Haz que palaia copie la memoria a un repositorio Git.** En el panel,
   **Ajustes › Copias de seguridad › Copiar notas a Git** copia las notas de
   una memoria y su historial a un repositorio privado tuyo, por ejemplo en
   GitHub (los pasos están en [Copiar notas a Git](/backup-restore/#copy-notes-to-git)).
   Copia cada vez que pulsas **Copiar ahora** y con cada copia de seguridad
   programada.
2. **Clona ese repositorio en tu portátil y ábrelo en Obsidian**:
   `Open folder as vault` sobre la carpeta clonada.
3. **Instala el plugin de la comunidad [Obsidian Git](https://github.com/Vinzent03/obsidian-git)**
   y apúntalo al clon. Configúralo para que haga pull al arrancar (o cada
   cierto tiempo), así te llegan las notas más recientes de palaia.

**Esta copia es para leer.** Va en un solo sentido, de palaia al
repositorio; palaia nunca toma cambios de ella. Un cambio del que hagas commit
allí no llega a palaia, y en cuanto la rama tiene un commit que no vino de
palaia, palaia deja de copiar a ella en lugar de sobrescribir nada. Así que
desactiva el commit y el push de Obsidian Git en este clon. Para cambiar una
nota, pídeselo a una de tus herramientas de IA, o haz funcionar palaia en el
equipo en el que editas (siguiente sección).

## El atajo: palaia en el mismo equipo que Obsidian {#the-shortcut-palaia-on-the-same-machine-as-obsidian}

Tener palaia en el mismo equipo desde el que editas es poco habitual: un hub
que solo sirve al portátil en el que vive renuncia a casi todo lo que hace
útil a palaia (siempre encendido, accesible desde tu móvil y tus otras
herramientas). Pero si esa es tu configuración, olvídate de git: la memoria
ya es una carpeta local.

1. Busca la carpeta de la memoria. palaia enumera cada memoria con su
   carpeta en `vaults.yaml`, dentro de su carpeta de datos; en las
   configuraciones habituales es `vaults/<name>` dentro de esa carpeta de
   datos. Una memoria que creaste con la opción **Carpeta** está en la
   carpeta que elegiste, que también aparece en Ajustes › Copias de
   seguridad.
2. En Obsidian: `Open folder as vault` → elige esa carpeta.

Edita con libertad: palaia vigila la carpeta y vuelve a indexar una nota
cambiada en unos instantes, y sigue haciendo commit automático de cada
cambio en git en segundo plano, así que conservas el mismo historial para
consultar.

## Conviene saber {#good-to-know}

- **El estado del editor no entra en tu historial.** El `.gitignore` de la
  memoria de palaia ignora los archivos de espacio de trabajo `.obsidian/`
  de Obsidian (y `.trash/`), así que la configuración de Obsidian, que se
  reescribe constantemente, nunca se convierte en un commit del historial de
  tu memoria ni se confunde con una nota que escribiste tú.
- **No es una segunda copia de seguridad.** Tener un clon en tu portátil es
  cómodo, pero no te protege: una copia de seguridad de verdad es una copia
  aparte que se puede restaurar. Consulta
  [Copia de seguridad y restauración](/backup-restore/).
- **Formato.** palaia y Obsidian usan el mismo dialecto de Markdown
  (`[[wikilinks]]`, etiquetas). Los extras propios de Obsidian se ven bien
  en Obsidian; palaia lee el Markdown normal que hay debajo.
