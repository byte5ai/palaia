---
title: Ordena tu memoria
description: Cómo une palaia los duplicados, coloca las notas importadas y marca las desfasadas, lo que nunca hace y cómo deshacerlo.
translated_from:
  _frontmatter: "654c47ad92"
  _intro: "62b9e08533"
  you-decide-per-memory: "64f98e216b"
  what-a-run-does: "658e0600c8"
  what-it-never-does: "845504508a"
  the-journal-and-undo: "9e578bc1d5"
  which-model-and-what-it-costs: "47de214ea9"
---

Con el tiempo, una memoria se desordena. El mismo dato acaba en tres notas,
las notas importadas se quedan en `imported/<source>/` en vez de en su sitio,
y una nota antigua dice algo que contradice otra más nueva. palaia puede
ordenarlo por ti. Solo lo hace después de que le hayas dicho si quieres y
cómo, para cada memoria.

## Tú decides, memoria por memoria {#you-decide-per-memory}

palaia lo pregunta en cuatro sitios, y no cambia nada hasta que respondas:

- al configurar palaia (el paso **Cuándo ordenar**),
- en el Resumen: sin modelo dice que palaia aún no ordena, con
  **Configurar** (que abre **Configurar el orden**) y **No ordenar**;
  después de esa respuesta no dice nada más. Con un modelo, nombra cada
  memoria sin respuesta sobre cuándo ordenar y lleva a ese paso. Las
  memorias que palaia solo puede leer nunca cuentan,
- antes de cada importación (la pantalla de importación del panel, tu IA en
  el chat o `palaia import` en la línea de comandos),
- en cualquier momento en **Memorias › Ordenar**.

Hay tres respuestas:

| Respuesta | Qué pasa |
|---|---|
| **No ordenar** | palaia nunca cambia tus notas por su cuenta. |
| **Sugerir cambios, yo decido** | palaia propone qué hacer; cada propuesta espera en **Memorias › Por revisar** hasta que la apruebes o la rechaces. |
| **Ordenar automáticamente** | palaia hace los cambios él mismo y los anota todos en el registro, donde puedes deshacerlos. |

También eliges cuándo: después de cada importación en la memoria, cada día o
cada semana a la hora que elijas, o solo cuando pulses **Ejecutar ahora**.
Tu IA también puede iniciar una ejecución cuando se lo pidas
(`<memory>_memory_consolidate_run`), y en la línea de comandos
`palaia consolidate <memory>` hace lo mismo.

Las horas valen en la zona horaria elegida en **Ajustes › Zona horaria** (si no
has elegido ninguna, la de tu servidor de palaia) y siguen el horario de verano. Una ejecución que toca mientras aún se está haciendo una importación
en la memoria la espera, y primero decide la respuesta que diste para esa
importación: con «No ordenar» la ejecución que espera se detiene, con
«Sugerir cambios, yo decido» solo sugiere. Si la importación sigue en marcha
después de seis horas, la ejecución se detiene sin cambiar nada.

## Qué hace una ejecución {#what-a-run-does}

palaia busca notas que van juntas: duplicados exactos, notas con el mismo
título, notas con un contenido muy parecido, notas que siguen en `imported/`
y enlaces que no llevan a ninguna parte. Solo mira las notas que han cambiado
desde la última ejecución, así que una ejecución sobre una memoria que no ha
cambiado no cuesta nada.

Para cada grupo, un modelo de IA juzga qué hacer. Puede proponer:

- **unir** dos notas en una (se conservan todos los datos y enlaces de las
  dos),
- **mover** una nota a la carpeta donde le corresponde,
- **renombrar** una nota,
- **añadir** a una nota una línea que falta,
- **reescribir** el texto de una nota, siempre que se conserven todos los
  datos, enlaces y fuentes; por su cuenta, palaia solo reordena y añade, y
  una reescritura que quita texto es siempre una sugerencia que tú apruebas,
- **marcar una nota como obsoleta** porque la sustituye otra más nueva.

El modelo solo lee; no puede escribir nada. palaia comprueba cada propuesta
con código normal antes de cambiar una nota y la rechaza si perdería un dato,
un enlace o una fuente, rompería un enlace a la nota, tocaría algo fuera del
grupo o iría a `inbox/`, `review/` o `meta/`. Sobre lo que el modelo deja
como está no se le vuelve a preguntar hasta que cambie una de esas notas.

## Lo que nunca hace {#what-it-never-does}

- **Nunca borra una nota.** Una nota unida a otra o desfasada se marca como
  `superseded` y pasa a `archive/`, con un enlace a la nota que la sustituye.
  Los enlaces a la nota antigua siguen funcionando.
- **No toca las notas que escribiste tú.** Una nota que editó una persona por
  última vez se queda como está, salvo que lo permitas en **Memorias ›
  Ordenar**. Eso incluye los cambios que confirmas tú mismo con git:
  solo cuenta como de palaia una nota que cambió palaia por última vez. Una
  nota con la línea `consolidation: locked` en su cabecera nunca se cambia.
- **No toca las entradas rápidas que esperan a ser ordenadas.** Las entradas
  de **Por ordenar** las coloca el proceso en segundo plano de palaia;
  consulta [Tu memoria](/memory/).
- **Hace como mucho 50 cambios por ejecución** (puedes elegir de 1 a 500), y
  le pregunta al modelo como mucho por 200 grupos, o por tantos como cambios
  permitas si son más. El resto espera a la siguiente ejecución, también un
  grupo cuyos cambios no caben en lo que queda de una ejecución.
- **Nunca sobrescribe un cambio más reciente.** Si tú o una de tus apps
  cambiáis una nota mientras palaia la mira, palaia la deja y vuelve a mirarla
  la próxima vez. Una sugerencia que apruebas más tarde no se aplica si una de
  sus notas ha cambiado mientras tanto.

## El registro y deshacer {#the-journal-and-undo}

Cada ejecución aparece en el registro de **Memorias › Ordenar**, la más
reciente primero, con cuántos grupos revisó palaia y cuántos quedan para la
próxima vez. Una ejecución que cambió algo es también una nota en
`meta/consolidation/`. **Mostrar detalles** enumera cada cambio y lo que quedó
igual, ambos con el motivo del modelo. **Deshacer** revierte un cambio o toda
la ejecución.

palaia solo deshace un cambio si nadie ha editado la nota desde entonces. Si
tú o una app de IA la cambiasteis después, no se deshace y se te indica qué
cambio posterior lo impide, así no se pierde nada de lo que hiciste después.
Deshacer deja cada nota exactamente como estaba, incluidos los comentarios de
su encabezado, y restaura todas las notas de un cambio o ninguna.

## Qué modelo y cuánto cuesta {#which-model-and-what-it-costs}

Una ejecución usa el modelo que elegiste en **Ajustes › Modelo** (consulta
[Herramientas de IA en tu servidor](/ai-tools/)); una memoria también puede
usar un modelo propio. Sin modelo no se ordena nada, respondas lo que
respondas. Con una clave de API se aplica el límite de gasto mensual que
pusiste allí: cuando se alcanza, las ejecuciones se pausan hasta el mes
siguiente y el registro lo indica. Cada grupo de notas es una llamada corta
al modelo; una memoria sin cambios no hace ninguna.

Si el modelo elegido no puede trabajar (la herramienta de IA tiene la sesión
cerrada o ya no está instalada, palaia no puede ejecutarla de forma segura
en este servidor, o la clave de API alcanzó su límite mensual), el Resumen
dice **palaia no puede ordenar ahora**, con **Arreglar**.
