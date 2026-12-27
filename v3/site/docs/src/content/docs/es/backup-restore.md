---
title: Copia de seguridad y restauración
description: Un botón descarga una copia de tus memorias y ajustes. Aquí ves qué contiene ese archivo y cómo recuperarlo.
translated_from:
  _frontmatter: "1873ccff3f"
  _intro: "e3b0c44298"
  back-up: "89d8f4b0e2"
  encrypt-your-backups-with-a-password: "2d56b2c294"
  have-palaia-write-the-file-for-you: "d83df780a5"
  back-up-on-a-schedule: "ad3fd601e2"
  copy-notes-to-git: "9831b6fde1"
  restore: "20c90c37d3"
  where-palaias-data-is: "f1c66ad569"
  an-encrypted-backup-zip: "1d00595e2f"
  a-backup-without-a-password-targz: "e80dae57f4"
  not-yet-supported: "cd93988382"
---

## Hacer una copia de seguridad {#back-up}

En el panel, **Ajustes › Copias de seguridad › Descargar copia de
seguridad** guarda un archivo con todo lo que palaia ha guardado por ti:
todas las memorias de la carpeta de datos de palaia con su historial, los
ajustes de palaia, tu cuenta de propietario, la clave de acceso de cada app
de IA, las claves guardadas para complementos y herramientas conectadas, y
tus automatizaciones y webhooks.

Una memoria que creaste en una carpeta propia (la opción **Carpeta** al
crearla) no está en ese archivo. Ajustes › Copias de seguridad indica cada
una de esas memorias y su carpeta; haz tú mismo la copia de esas carpetas.

Lo que un complemento guarda para sí mismo (por ejemplo, una cartera o una
lista de seguimiento que llevas en él) tampoco está en ese archivo: se guarda
fuera de la carpeta de datos de palaia. Se queda en el equipo en el que está,
así que en un equipo nuevo ese complemento empieza vacío.

**Sin contraseña de copia de seguridad, guarda ese archivo como si fuera una
contraseña.** Incluye datos privados y claves de acceso: quien lo tenga
puede leer todo lo que contiene y, si lo restaura en otro sitio, usar esas
claves. Guárdalo en un gestor de contraseñas o en una unidad cifrada, nunca
en un sitio normal, compartido o público, y no lo envíes a la ligera por
correo o por chat. Con una contraseña de copia de seguridad (siguiente
sección), el archivo va cifrado, y una copia no sirve de nada sin la
contraseña.

Para descargarlo tienes que haber iniciado sesión en el panel. Si el panel
no pide a nadie que inicie sesión (lo predeterminado cuando palaia solo
funciona en tu propia red), Ajustes › Copias de seguridad te ofrece en su
lugar **Activar el inicio de sesión del panel**, y muestra cómo crear el
mismo archivo en el servidor: `palaia backup` en una instalación normal, o
para la instalación con Docker

```sh
docker exec palaia sh -c 'palaia backup --out /tmp/palaia-backup.tar.gz >&2 && cat /tmp/palaia-backup.tar.gz && rm /tmp/palaia-backup.tar.gz' > palaia-backup.tar.gz
```

Con una contraseña de copia de seguridad, el archivo es un `.zip`: usa
`palaia-backup.zip` en lugar de `palaia-backup.tar.gz` en los cuatro sitios.

El archivo sale por la salida del comando porque el `/tmp` del contenedor
vive en la memoria, donde `docker cp` no puede leerlo.

No hagas la copia de seguridad archivando tú mismo el volumen de datos de
palaia (con `tar`, por ejemplo). Una copia así contiene sin cifrar las
claves que guarda palaia y la clave que las desbloquea, aunque tengas una
contraseña de copia de seguridad; solo la copia de seguridad propia de
palaia se cifra con ella.

Dos cosas se dejan fuera a propósito para que el archivo sea más pequeño. La
parte que hace rápida la búsqueda no es un registro de nada: se reconstruye
automáticamente a partir de tus notas en cuanto arranca una instalación
restaurada. El modelo pequeño que palaia descarga para encontrar notas por
su significado (unos 90 MB) se vuelve a descargar la primera vez que lo
necesita una instalación restaurada. Dejarlos fuera no te cuesta nada.

![La página de copias de seguridad en los ajustes, con el botón para descargar una, el aviso de que el archivo contiene claves de acceso y, debajo, la contraseña de las copias](./images/backup-download.webp)

## Cifra tus copias de seguridad con una contraseña {#encrypt-your-backups-with-a-password}

En **Ajustes › Copias de seguridad › Contraseña de la copia de seguridad**,
elige una contraseña de al menos 12 caracteres y escríbela dos veces. A
partir de ahí, todas las copias de seguridad se cifran con ella: la
descarga, las copias que palaia escribe por sí solo en carpetas y
`palaia backup` en el servidor. Una copia de un archivo así no le sirve de
nada a nadie sin la contraseña.

- **Si pierdes la contraseña, pierdes sus copias de seguridad.** Nadie puede
  abrirlas sin ella, tampoco palaia. Guárdala en tu gestor de contraseñas.
- **palaia no guarda la contraseña.** Guarda una clave que solo la
  contraseña desbloquea; por eso puede escribir copias cifradas por la noche
  sin ti. Cada copia de seguridad lleva dentro esa clave bloqueada, así que
  el archivo y la contraseña son todo lo que necesitas para restaurar, en
  cualquier equipo.
- **Cambiar contraseña** te pide la actual. Las copias hechas antes del
  cambio siguen necesitando la contraseña antigua.
- **La he olvidado** pone una contraseña nueva con una clave nueva. Solo
  protege las copias nuevas; las anteriores siguen necesitando la
  contraseña antigua.
- palaia te pide una contraseña de copia de seguridad antes de guardar
  claves de otros servicios, porque esas claves van en cada copia de
  seguridad.
- Una carpeta llamada `.palaia-restore-old-…` en los datos de palaia
  contiene los archivos de antes de una restauración que falló en una
  versión anterior. Las copias de seguridad la incluyen. Si contiene
  secretos o claves guardados (claves de otros servicios, un token de bot de
  Telegram, la clave de copia de seguridad de una contraseña), palaia no
  escribe ninguna copia de seguridad hasta que
  pongas una contraseña de copia de seguridad, o hasta que recuperes lo que
  necesites de esa carpeta y la borres.

En un servidor cuyo panel no tiene inicio de sesión, `palaia backup-password`
la pone desde la terminal (`--change` para cambiarla, `--forgot` para
sustituir una perdida; en Docker, pon `docker exec -it palaia` delante).

Una copia de seguridad cifrada es un archivo `.zip` con tres archivos dentro:
`key.age` (la clave bloqueada), `backup.tar.gz.age` (tus datos) y un
`README.txt` que explica cómo abrirla. Sin contraseña de copia de seguridad
no cambia nada: la copia es el mismo `.tar.gz` de siempre.

## Deja que palaia escriba el archivo por ti {#have-palaia-write-the-file-for-you}

Para descargar hacen falta un navegador y tú. En su lugar, puedes indicar una
carpeta una vez y dejar que palaia escriba allí exactamente el mismo
archivo: un disco externo, o una carpeta de tu almacenamiento en red a la
que llegue el equipo donde funciona palaia. No pasa nada por tu navegador,
así que el tamaño del archivo deja de importar.

Añádela a `config.yaml` en la carpeta de datos de palaia:

```yaml
backup:
  targets:
    - type: local_directory
      name: nas
      path: /mnt/nas/palaia-backups
      keep_last: 7
```

`name` es el nombre con el que te referirás a esa carpeta: letras
minúsculas, dígitos y guiones. `path` tiene que ser la ruta completa tal
como la ve palaia (en Docker, la ruta dentro del contenedor; ver más
abajo), y la carpeta se crea si no existe. `keep_last` borra los archivos
de copia de seguridad más antiguos de esa carpeta en cuanto hay más de ese
número; sin una línea `keep_last`, palaia conserva las 7 más recientes.
Cuenta cualquier archivo llamado `palaia-backup-….tar.gz` o
`palaia-backup-….zip`, también uno que pongas tú allí, así que dale a
palaia una carpeta solo para él; los demás archivos nunca se tocan. Escribe
`keep_last: null` para conservarlos todos.

**palaia en Docker.** El contenedor de palaia solo ve sus propios datos, no
las carpetas del equipo en el que funciona. Primero pásale la carpeta, como
`/backups` dentro del contenedor, y escribe `path: /backups` en
`config.yaml`. palaia funciona con el ID de usuario `1000` en su
contenedor, así que ese usuario tiene que poder escribir en la carpeta
(para una carpeta local, `sudo chown 1000:1000 /mnt/nas/palaia-backups`;
para una carpeta compartida en red, la opción correspondiente de esa
carpeta compartida).

- **Archivo Compose**, también un proyecto de Synology: añade la carpeta en
  `volumes:` del hub y luego ejecuta `docker compose up -d` en la carpeta
  donde está tu archivo Compose.

  ```yaml
      volumes:
        - palaia_home:/data
        - palaia_addons_control:/run/palaia-addons
        - /mnt/nas/palaia-backups:/backups
  ```

- **Los comandos `docker run`** de [Instálalo](/install/): elimina el
  contenedor del hub con `docker rm -f palaia` (tus datos se quedan en su
  volumen) y vuelve a ejecutar su comando añadiendo
  `-v /mnt/nas/palaia-backups:/backups` después de
  `-v palaia_home:/data`. Vuelve a añadirlo cada vez que ejecutes de nuevo
  ese comando, también después de una actualización.
- **Instalado con la línea de `get.palaia.ai` o con la imagen para Raspberry
  Pi**: palaia ya tiene una carpeta para esto, `/var/lib/palaia/backups/palaia`
  en el servidor, que palaia ve como `/backups`. Solo el usuario de palaia
  puede escribir en ella. Escribe `path: /backups` en `config.yaml`; no hay
  nada que pasarle. La carpeta se mantiene en cada actualización y cada vez
  que vuelves a ejecutar el instalador. Una instalación hecha antes de que
  existiera la carpeta la recibe con su siguiente actualización.

  Esa carpeta está en el mismo disco que los datos de palaia: te protege de
  errores, no de perder ese disco. Para poner los archivos en un disco
  externo o en una carpeta compartida en red, móntalo en esa carpeta, con
  permiso de escritura para el ID de usuario `1000`, y reinicia palaia:
  `docker restart palaia`, o `sudo systemctl restart palaia` en la Pi.
  ¿Lo instalaste con otro nombre usando `PALAIA_CONTAINER_NAME`? Entonces
  la carpeta lleva ese nombre en lugar del último `palaia`.

  Una Pi grabada con una imagen de `3.0.0-rc17` o anterior no tiene la
  carpeta, y sus actualizaciones no la añaden: solo llega con una imagen
  más reciente para la Pi. Hasta entonces, ejecuta allí el comando
  `docker exec palaia …` de [Hacer una copia de seguridad](#back-up), a
  mano o con un temporizador, y haz que escriba en una carpeta; no borra
  los archivos antiguos como hace `keep_last`.

`config.yaml` está en el volumen de datos de palaia, en `/data/config.yaml`.
El contenedor no tiene editor de texto, así que copia el archivo fuera,
edítalo y vuelve a escribirlo dentro:

```bash
docker exec palaia cat /data/config.yaml > config.yaml
# edit config.yaml: add the backup section, with path: /backups
docker exec -i palaia sh -c 'cat > /data/config.yaml' < config.yaml
docker restart palaia
```

Sin Docker, `path` es simplemente la carpeta en ese equipo.

Cuando palaia se haya reiniciado, la página **Ajustes › Copias de
seguridad** del panel muestra esa carpeta, cuándo hizo palaia la última
copia en ella y si funcionó, con un botón **Hacer copia ahora** al lado. El
archivo va directamente de palaia a la carpeta, nunca a través de tu
navegador. Solo tú puedes leerlo, desde su primer byte, y está entero en el
disco antes de que `keep_last` borre uno más antiguo, así que un corte de
luz justo después de una copia de seguridad nunca te deja sin ninguna.

En el equipo donde funciona palaia, lo mismo desde la línea de comandos:

```bash
palaia backup --target nas     # one folder
palaia backup --all-targets    # every folder you've configured
palaia backup --list-targets   # which ones are configured, and how the last backup went
```

Si funciona en Docker, pon `docker exec palaia` delante, por ejemplo
`docker exec palaia palaia backup --target nas`.

### Copias de seguridad programadas {#back-up-on-a-schedule}

Para que palaia haga copias de seguridad por sí solo, añade cada cuántas
horas, en la misma sección `backup`:

```yaml
backup:
  interval_hours: 24
  targets:
    - type: local_directory
      name: nas
      path: /mnt/nas/palaia-backups
      keep_last: 7
```

Después de un reinicio, palaia escribe una copia de seguridad en cada
carpeta que hayas indicado una vez al día, cada `24` horas; lo mínimo que
puedes poner es `1`. Junto con `keep_last`, eso te da una semana de copias
diarias que se renueva y se cuida sola. Ajustes › Copias de seguridad
muestra cuándo toca la siguiente.

Algunas cosas de las que se encarga por ti:

- **Los reinicios no ponen el reloj a cero.** palaia recuerda cuándo hizo
  la última copia. Si estaba apagado cuando tocaba una copia, escribe una
  más o menos un minuto después de volver a arrancar.
- **Una carpeta que falla no detiene a las demás.** Se avisa de un disco
  desconectado, y la siguiente carpeta recibe igualmente su copia.
- **Nunca dos a la vez.** Si pulsas **Hacer copia ahora** mientras se está
  escribiendo una copia programada en esa carpeta, solo te dice que ya está
  en camino.

Si antes ejecutabas `palaia backup --all-targets` con tu propio programador
(una entrada de `cron` o un temporizador), quítalo en cuanto hayas puesto
`interval_hours`: dos programadores escribiendo en la misma carpeta al mismo
tiempo pueden estorbarse.

**Sin contraseña de copia de seguridad, se aplica el mismo aviso, y con más
razón:** ese archivo puede hacerse pasar por tu hub.
Apúntalo solo a un sitio donde te parezca bien guardar una contraseña: un
disco cifrado o una carpeta compartida que solo tú puedas leer. Una carpeta
dentro de los propios datos guardados de palaia se rechaza directamente:
cada copia de seguridad contendría todas las anteriores, y perder ese disco
se las llevaría todas de golpe.

Si una copia de seguridad falla (el disco no está montado, la carpeta
compartida está llena), te enteras en el momento en lugar de descubrirlo más
tarde: Ajustes › Copias de seguridad muestra qué falló junto a esa carpeta,
y el comando dice exactamente qué falló y termina con un error. Cada copia
de seguridad que palaia escribe por sí solo o desde el panel también genera
un evento, que puedes convertir en una notificación como cualquier otro,
incluso distinguiendo una copia programada de una que iniciaste tú.

![Las copias automáticas con una carpeta: la última copia, el botón para hacer una ahora y la próxima ejecución](./images/backup-folders.webp)

## Copiar notas a Git {#copy-notes-to-git}

Cada memoria guarda sus notas con todo su historial. palaia puede copiar eso
a un repositorio Git tuyo, por ejemplo un repositorio privado en GitHub, para
que haya una copia de tus notas también en otro sitio. Solo van allí las
notas: ninguna clave, ninguna contraseña, ninguno de los ajustes propios de
palaia. Por eso esto puede ir a un servicio alojado, cuando una copia de
seguridad completa no debería.

Esto necesita el inicio de sesión del panel: solo un propietario con la
sesión iniciada puede configurarlo, porque el token de acceso que se
introduce aquí puede escribir en tu repositorio.

1. Crea un repositorio privado **vacío** y un token de acceso que pueda
   escribir en él. En GitHub: un token fine-grained para ese único
   repositorio con **Contents: read and write**.
2. En el panel, abre **Ajustes › Copias de seguridad**. En la tarjeta
   **Copiar notas a Git**, elige **Configurar** junto a la memoria.
3. Introduce la dirección HTTPS del repositorio (por ejemplo
   `https://github.com/you/notes.git`), una rama (`main` está bien) y el
   token. Deja vacío el nombre de usuario para GitHub; otros servicios piden
   el nombre de tu cuenta junto con el token. **Guardar.**
4. **Copiar ahora.**

A partir de ahí, las notas se copian cada vez que pulsas **Copiar ahora**, y
con cada copia de seguridad programada si has configurado una (ver más
arriba). La copia va en un solo sentido, de palaia al repositorio: palaia
nunca toma cambios de él.

- **El token se guarda cifrado** en el almacén de secretos de palaia y no se
  vuelve a mostrar nunca. Para sustituirlo, pulsa el lápiz (**Cambiar**) y
  escribe uno nuevo; deja el campo vacío para conservarlo.
- **Solo HTTPS.** Se rechaza una dirección `http://`, una dirección SSH
  (`git@…`) o una dirección que lleve una contraseña dentro.
- **Nunca se sobrescribe nada.** Si la rama ya tiene commits que no vienen
  de esta memoria, la copia se detiene y lo dice. Usa un repositorio vacío,
  o una rama en la que solo escriba esta memoria.
- **Dejar de copiar** olvida la dirección y borra el token. Lo que ya se
  copió se queda en tu repositorio.
- **Un token guardado con rc15 o rc16** con el que también está configurado
  un servidor externo o un bot de Telegram no se usa para ninguno de los dos
  hasta que digas de quién es: la fila de la memoria en **Copiar notas a
  Git** te lo pregunta, con **Es de esta copia** y **Es de la herramienta**.

## Restaurar {#restore}

Restaurar son unos pocos pasos manuales y no un botón, a propósito: recuperar
una descarga completa como esta es una acción más grande y menos frecuente
que cualquier otra cosa que hace el panel en el día a día, y es más seguro
hacerla paso a paso y con calma que lanzarla sin querer desde una página web.

La idea en tres pasos: **detén palaia, sustituye sus datos guardados por lo
que hay en tu descarga y vuelve a iniciarlo.**

### Dónde están los datos de palaia {#where-palaias-data-is}

Los pasos de abajo restauran en el volumen de Docker `palaia_home`, el
nombre que usan el instalador y los comandos `docker run`. Compose le pone
delante el nombre de su proyecto: si lo iniciaste desde `palaia/v3/deploy`,
los datos de palaia están en `deploy_palaia_home`. Restaurar en
`palaia_home` en ese caso llenaría un volumen nuevo y vacío, y palaia
arrancaría con los datos antiguos sin ningún error. Pregúntale primero a
Docker el nombre real, mientras el contenedor de palaia todavía existe:

```bash
docker inspect palaia --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}'
```

Si no muestra nada, el contenedor ya no existe: `docker volume ls` enumera
los volúmenes, y el de palaia es el que termina en `palaia_home`. Usa ese
nombre en todos los pasos de abajo donde ponga `palaia_home`.

### Una copia de seguridad cifrada (`.zip`) {#an-encrypted-backup-zip}

El comando `restore` propio de palaia te pide la contraseña de la copia de
seguridad, la comprueba antes de tocar nada y desempaqueta la copia en los
datos de palaia. Ejecuta esto desde la carpeta en la que está el archivo:

```bash
docker rm -f palaia

docker run --rm -it \
  -v palaia_home:/data \
  -v "$PWD":/backup \
  --entrypoint palaia \
  ghcr.io/byte5ai/palaia:stable \
  restore /backup/palaia-backup-YOUR-FILE.zip --into /data --replace
```

`--replace` borra primero los datos actuales de palaia, y solo después de
aceptar la contraseña: una contraseña incorrecta no cambia nada. Si la
restauración se interrumpe mientras sustituye los datos (porque se mata el
proceso o hay un corte de luz), la siguiente restauración, la siguiente
copia de seguridad o el siguiente arranque de palaia la terminan, así que la
carpeta contiene o los datos antiguos o la copia entera, nunca una mezcla.
Una copia de seguridad que empieza mientras se restaura se detiene con un
mensaje. Después, vuelve a iniciar
palaia de la misma forma en que lo instalaste:
`curl -fsSL https://get.palaia.ai | sh` para el instalador, el comando
`docker run -d …` de más abajo para la instalación de una línea, o
`docker compose up -d` para el archivo Compose. Con el archivo Compose,
detenlo con `docker compose down` en lugar de `docker rm -f palaia`, y usa
el nombre de su volumen de datos en lugar de `palaia_home` (consulta
[Dónde están los datos de palaia](#where-palaias-data-is)).

**Sin palaia**, la herramienta gratuita [age](https://age-encryption.org)
abre el archivo en cualquier ordenador, con la contraseña de la copia de
seguridad:

```bash
unzip palaia-backup-YOUR-FILE.zip
age -d -i key.age -o backup.tar.gz backup.tar.gz.age
```

age te pide la contraseña de la copia de seguridad. `backup.tar.gz` es
entonces una copia de seguridad normal, y los pasos de abajo la restauran,
con `backup.tar.gz` como nombre del archivo.

### Una copia de seguridad sin contraseña (`.tar.gz`) {#a-backup-without-a-password-targz}

Si instalaste en un servidor con `curl -fsSL https://get.palaia.ai | sh`:

```bash
docker rm -f palaia

docker run --rm \
  -v palaia_home:/data \
  -v "$PWD":/backup \
  alpine sh -c "rm -rf /data/* /data/.[!.]* /data/..?* 2>/dev/null; \
                tar xzf /backup/palaia-backup-YOUR-FILE.tar.gz -C /data && \
                chown -R 1000:1000 /data"

curl -fsSL https://get.palaia.ai | sh
```

La última línea es de nuevo el instalador: inicia palaia con los mismos
ajustes que antes y conserva los datos restaurados. Recuerda lo que
elegiste en tu primera instalación, como mantener palaia privado con
`PALAIA_CLOUD=0`, así que basta con la línea tal cual.

¿Volviste a empezar palaia de cero con `PALAIA_FRESH=1` (consulta
[Instálalo](/install/#update-or-start-fresh))? Su copia de los datos
antiguos está en `/var/backups/palaia/`, con el nombre
`palaia-backup-<date>T<time>Z.tar.gz`, y solo root puede leerla. Se restaura
con los mismos pasos: ejecútalos como root (`sudo -i`) desde esa carpeta,
con el nombre de ese archivo en lugar de `palaia-backup-YOUR-FILE.tar.gz`.
Con una contraseña de copia de seguridad es un `.zip`, cifrado como
cualquier otra copia, y se restaura como se describe en
[Una copia de seguridad cifrada](#an-encrypted-backup-zip), con la
contraseña. El `restore` de palaia funciona con el usuario propio de
palaia, que no puede leer esa carpeta, así que primero copia el archivo
fuera para él y ejecuta esos pasos desde `/tmp`:

```bash
sudo install -o 1000 -g 1000 -m 600 \
  /var/backups/palaia/palaia-backup-YOUR-FILE.zip /tmp/
cd /tmp
```

Si instalaste con el comando de una línea de [Instálalo](/install/):

```bash
docker rm -f palaia

docker run --rm \
  -v palaia_home:/data \
  -v "$PWD":/backup \
  alpine sh -c "rm -rf /data/* /data/.[!.]* /data/..?* 2>/dev/null; \
                tar xzf /backup/palaia-backup-YOUR-FILE.tar.gz -C /data && \
                chown -R 1000:1000 /data"

docker run -d --name palaia \
  --network host -e PALAIA_CLOUD_BIND=127.0.0.1 \
  -e PALAIA_INSTALL=docker \
  -v palaia_home:/data -v palaia_addons_control:/run/palaia-addons \
  --restart unless-stopped \
  --security-opt no-new-privileges:true --cap-drop ALL \
  --read-only --tmpfs /tmp --tmpfs /run \
  ghcr.io/byte5ai/palaia:stable
```

`docker rm -f palaia` no toca el supervisor de complementos
(`palaia-addons`); solo tiene que estar en marcha. Si también lo eliminaste,
vuelve a iniciarlo con el segundo comando de [Instálalo](/install/).

Ese último comando es el de Linux. Con Docker Desktop (macOS/Windows),
vuelve a iniciarlo con el comando para Docker Desktop de
[Instálalo](/install/): es el mismo, con `-p 8420:8420` en lugar de la línea
`--network host`.

<!-- rc-channel-note -->
> **Versión candidata:** hasta que `3.0.0` sea definitiva todavía no hay
> imagen `stable`. Donde un comando o un archivo de esta página diga
> `ghcr.io/byte5ai/palaia:stable`, usa por ahora
> `ghcr.io/byte5ai/palaia:beta`.

Si instalaste con el archivo docker-compose, las primeras líneas buscan el
nombre de su volumen de datos (consulta
[Dónde están los datos de palaia](#where-palaias-data-is)):

```bash
cd palaia/v3/deploy     # the folder with your docker-compose.yml
VOLUME=$(docker inspect palaia --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}')
echo "$VOLUME"          # for example deploy_palaia_home
docker compose down

docker run --rm \
  -v "$VOLUME":/data \
  -v "$HOME/Downloads":/backup \
  alpine sh -c "rm -rf /data/* /data/.[!.]* /data/..?* 2>/dev/null; \
                tar xzf /backup/palaia-backup-YOUR-FILE.tar.gz -C /data && \
                chown -R 1000:1000 /data"

docker compose up -d
```

`"$HOME/Downloads"` es la carpeta en la que está tu archivo de copia de
seguridad; cámbiala si lo guardaste en otro sitio. Ejecuta esto desde la
carpeta donde está tu archivo Compose, para que `docker compose` lo
encuentre.

Sustituye `palaia-backup-YOUR-FILE.tar.gz` por el nombre real del archivo
que descargaste; para las otras instalaciones, ejecuta los pasos desde la
carpeta en la que lo guardaste. El `chown` devuelve los archivos al usuario
con el que funciona palaia (`1000`); sin él, palaia no puede abrir sus
bases de datos después de restaurar una copia de seguridad antigua.

Abre el panel cuando vuelva a estar en marcha: todo debería verse
exactamente igual que cuando hiciste la copia de seguridad, incluidas tus
herramientas conectadas. La excepción es lo que los complementos guardaron
para sí mismos, que no está en ninguna copia de seguridad (consulta
[Hacer una copia de seguridad](#back-up)).

Los complementos que funcionan en el servidor de palaia vuelven por sí solos:
palaia descarga cada uno de nuevo y lo inicia exactamente en la versión que
aprobaste, con los mismos ajustes y por la misma ruta de red. Para eso el
servidor necesita internet, y puede tardar unos minutos. Mientras tanto,
**Complementos › Instalados** dice qué está haciendo palaia. Si un complemento
no se puede descargar o iniciar, ahí está el motivo, y palaia lo vuelve a
intentar por sí solo. Un complemento que palaia no puede iniciar exactamente
como lo aprobaste se queda apagado, y en el mismo sitio pone qué hacer.

Configurarlo en un equipo totalmente nuevo funciona
igual: instala palaia primero allí (para que exista el lugar vacío de los
datos guardados) y luego ejecuta los pasos de restauración sobre él antes de
conectar nada.

## Todavía no disponible {#not-yet-supported}

Todavía no se puede restaurar subiendo un archivo directamente desde el
panel: los pasos sin conexión de arriba son la única forma de volver en
esta versión.

Una copia de seguridad completa solo puede ir a una carpeta (un disco local
o una carpeta compartida montada). No existen otros tipos de destino, como
un bucket de almacenamiento en la nube.

Para restaurar desde una carpeta en la que escribió palaia, usa el archivo
`palaia-backup-*` más reciente que haya en ella (`.zip` con contraseña de
copia de seguridad, `.tar.gz` sin ella): es el mismo tipo de archivo que te
da el botón **Descargar copia de seguridad**, y los pasos de arriba
funcionan sin cambios.
