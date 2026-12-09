# dsh-boveda

Una bóveda de notas tipo Obsidian **dentro** de DeepSeek Harness. Es tu segundo cerebro, compartido por todos tus proyectos. DeepSeek la consulta solo antes de suponer cosas, guarda ahí lo que aprende, y tú la ves y la editas con su propia interfaz.

## Qué trae

- **Notas en Markdown** dentro de una carpeta tuya (por defecto `~/Boveda`; en Windows, `C:\Users\<tú>\Boveda`). Son archivos de texto normales, compatibles con Obsidian por si algún día quieres abrirlos allí.
- **Enlaces `[[Nota]]`** (también `[[Nota|texto]]`, `[[Nota#Sección]]` y `![[imagen.png]]`), **retroenlaces** (qué notas enlazan a esta y en qué línea) y **menciones sin enlace**.
- **Etiquetas `#etiqueta`**, propiedades al inicio de la nota (`tags`, `aliases`…), **tareas** `- [ ]`, **diario** por día y **plantillas** (Proyecto, Diario, Error resuelto).
- **Grafo** de todas las notas (o solo las vecinas de la nota abierta), con colores por carpeta.
- **Historial**: cada vez que una nota cambia se guarda la versión anterior (las últimas 20) y se puede restaurar. Borrar manda a una papelera.
- **Renombrar o mover** una nota actualiza todos los enlaces que la apuntan.

## Cómo la usa DeepSeek

- **Recuerdo automático:** en cada mensaje tuyo, el plugin busca en la bóveda lo relacionado y se lo pasa a DeepSeek antes de responder. La primera vez en cada conversación le pasa también la **nota del proyecto** (`Proyectos/<carpeta del proyecto>`). Así no se le olvida lo que ya está escrito.
- **Reglas:** antes de suponer decisiones, datos o soluciones pasadas, busca en la bóveda. Guarda lo que sirve más allá de la conversación: errores resueltos (síntoma, causa, solución), decisiones con su porqué y recetas. Mantiene al día la nota del proyecto y anota en el diario lo importante. Nunca guarda claves ni contraseñas (se ocultan solas).
- **Herramientas:**

| Herramienta | Qué hace |
| --- | --- |
| `boveda_buscar` | Busca por palabras, `#etiqueta` o carpeta, con fragmentos. |
| `boveda_leer` | Lee una nota con sus enlaces, retroenlaces y tareas. |
| `boveda_escribir` | Crea o cambia notas: crear, agregar, sección (reemplaza o añade bajo `## Sección`) o reemplazar. |
| `boveda_diario` | Anota con la hora en el diario de hoy. |
| `boveda_tareas` | Lista las tareas pendientes de toda la bóveda y las marca. |
| `boveda_mapa` | Resumen del grafo: lo más conectado, notas huérfanas, enlaces a notas que no existen, etiquetas. |
| `boveda_mover` | Renombra o mueve actualizando los enlaces. |
| `boveda_abrir` | Da el enlace de la interfaz. |

## La interfaz

Pídele a DeepSeek *"ábreme la bóveda"* y abre el enlace en el navegador del panel de Harness (o en tu navegador). Tiene:

- Árbol de carpetas, buscador (`#etiqueta` filtra por etiqueta), lista de etiquetas.
- Vista de lectura (Markdown, avisos `> [!tip]`, tablas, tareas que se marcan con un clic) y editor con **autocompletar al escribir `[[`**.
- Panel derecho con retroenlaces, menciones sin enlace, esquema y enlaces salientes.
- Grafo, tareas pendientes de toda la bóveda, diario de hoy y versiones anteriores.
- Atajos: `Ctrl+O` abrir o crear nota · `Ctrl+E` leer/editar · `Ctrl+G` grafo · `Ctrl+D` diario · `Ctrl+S` guardar.
- Se guarda sola y se actualiza sola cuando DeepSeek escribe en la nota que tienes abierta. Si los dos cambian la misma nota, te pregunta con cuál quedarte.
- Funciona en celular (si entras a Harness desde otro dispositivo) y en modo oscuro.

Seguridad: el servidor solo escucha en `127.0.0.1`, la dirección lleva una clave que cambia cada vez que Harness arranca, y otros sitios web no pueden escribir en tu bóveda.

## Instalar

En Harness Desktop: Settings → Plugins → Add plugin con:

```
github:carcardenas20-sudo/dsh-plugins#path:plugins/dsh-boveda
```

Perfil web:

```
dsh plugin --profile web add "github:carcardenas20-sudo/dsh-plugins#path:plugins/dsh-boveda"
```

## Junto con dsh-memoria

Se complementan:
- **dsh-memoria** es la memoria **de un proyecto**: la bitácora de cada turno y el bloque de `AGENTS.md`.
- **dsh-boveda** es el conocimiento **entre proyectos**: lo que aprendiste en uno y sirve en otro, tus notas y tus ideas.

## En varios equipos

La bóveda es una carpeta. Si la pones dentro de Google Drive, OneDrive o Syncthing (con `carpeta` en la configuración o la variable `DSH_BOVEDA`), tienes las mismas notas en el portátil y en el PC de escritorio.

## Configuración (opcional)

| Clave | Por defecto | Qué hace |
| --- | --- | --- |
| `carpeta` | `DSH_BOVEDA` o `~/Boveda` | Dónde está la bóveda. |
| `carpetaProyectos` | `Proyectos` | Carpeta de las notas de proyecto. |
| `carpetaDiario` | `Diario` | Carpeta del diario. |
| `recuerdo` | `true` | Pasar notas relacionadas en cada mensaje. |
| `recuerdoMax` | `1800` | Caracteres máximos del recuerdo. |
| `versiones` | `20` | Versiones anteriores que se guardan por nota. |
| `puerto` | `47831` | Puerto de la interfaz (si está ocupado, usa otro). |
