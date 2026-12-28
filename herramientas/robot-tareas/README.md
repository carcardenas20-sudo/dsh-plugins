# Robot de tareas

Repite trabajo en programas de Windows: abre, inicia sesión, hace clic, escribe, elige, lee y guarda. Toma las tareas de una base de datos y las hace una por una. No usa inteligencia artificial: son reglas y pasos, así que corre gratis, siempre igual y sin mandar pantallas a ninguna parte.

## Instalar

1. Descomprime `RobotDeTareas.zip` en una carpeta fija, por ejemplo `C:\RobotDeTareas`.
2. Abre `RobotDeTareas.exe`. Si Windows muestra «Windows protegió su PC», es porque el programa no está firmado: **Más información → Ejecutar de todas formas**.
3. Se abre el panel en el navegador y queda un ícono junto al reloj. El panel solo se puede abrir desde este PC.

## Primera prueba, con el programa de práctica

Hazla antes de tocar tu programa de verdad. En la carpeta `practica` hay un programa de facturas falso con inicio de sesión y diálogos que salen a veces.

1. **Configuración → Contraseñas de tus programas.** Nombre: `practica`. Contraseña: `1234`. **Guardar contraseña**.
2. **Flujos → Crear flujo → Ver como código.** Borra lo que hay y pega el contenido de `practica\practica.json`. Cambia `"programa": "Practica.exe"` por la ruta completa, con doble barra: `"C:\\RobotDeTareas\\practica\\Practica.exe"`. Arriba ponle el nombre `practica` y dale **Guardar**.
3. **Tareas → Agregar tarea.** Cliente `Ana`, valor `1500`, tipo `Contado`. Agrega otra con valor `5000000` y tipo `Crédito`.
4. **Inicio → Iniciar.** Suelta el mouse. La segunda tarea saca un diálogo que el robot no conoce: se detiene, te lo muestra y tú le enseñas qué botón dar.

## Armar tu propio flujo

1. Abre tu programa.
2. **Flujos → Crear flujo.** Un flujo tiene tres partes:
   - **Dejar el programa listo:** abrirlo e iniciar sesión.
   - **Lo que se repite en cada tarea.**
   - **Si algo falla:** normalmente, *Cerrar programa*, para que la siguiente empiece limpia.
3. En cada parte puedes darle a **Grabar** y hacerlo una vez a mano.
4. Revisa lo grabado:
   - **Es un dato:** en lo que cambia de una tarea a otra. Si lo llamas `cliente`, el robot escribirá lo que diga la columna `cliente`.
   - **Este guarda:** en el clic que guarda de verdad. **Es lo más importante.** Si algo falla antes de ese clic, la tarea se repite sola. Si falla después, no se repite: te la deja en *Por revisar*, para no hacerla dos veces.
5. Agrega al final un **Leer** (por ejemplo, el número que genera el programa) y un **Comprobar**. Sin eso, el robot no tiene cómo saber que quedó bien.
6. En **El programa ya está listo cuando se ve**, pon un botón de la pantalla principal.
7. Pruébalo con **Probar**. Es de verdad: si guarda, guarda.

## Diálogos que a veces salen

Cada regla dice «si sale esto, haz esto». Si no sale, no pasa nada. Las hay de un flujo y para todos (**Reglas**).

Cuando sale uno sin regla, el robot no adivina: se detiene, guarda la captura, avisa y espera. Le enseñas una vez y queda aprendido.

## De dónde salen las tareas

| Base | Para qué |
|---|---|
| Este PC | Lo más simple. No necesita internet. |
| Supabase | Varios computadores, o tus sistemas creando tareas. |
| Google Sheets | Llenar las tareas en una hoja. |

Los datos de las tareas viven donde elijas: con Supabase o Sheets salen de tu PC. Las contraseñas y las capturas nunca salen.

### Supabase

1. Entra a <https://supabase.com/dashboard>, abre tu proyecto y ve a **SQL Editor** → **New query**. Pega todo `base-de-datos\supabase.sql` y dale **Run**.
2. Ve a **Authentication → Users → Add user → Create new user**. Pon un correo y una contraseña larga solo para el robot, deja marcado **Auto Confirm User** y créalo.
3. Vuelve a **SQL Editor** y corre esto con el correo que pusiste:
   ```sql
   insert into public.robot_miembros (usuario)
   select id from auth.users where email = 'EL-CORREO-DEL-ROBOT';
   ```
4. Copia la **URL del proyecto** y la llave **publishable** (**Project Settings → API Keys**). La llave *secret* no: el robot la rechaza.
5. En el robot, **Configuración → Las tareas viven en → Supabase**. Llena los cuatro datos y dale **Guardar y probar**.

Para crear tareas desde otro sistema tuyo, desde el servidor:

```sql
insert into public.robot_tareas (flujo, datos, clave)
values ('practica', '{"cliente": "Ana", "valor": "1500", "tipo": "Contado"}', 'factura-1025')
on conflict (clave) do nothing;
```

`clave` es opcional pero conviene: si tu sistema manda la misma dos veces, queda una sola. El resultado aparece en la misma fila (`estado`, `resultado`, `error`).

### Google Sheets

1. Crea una hoja nueva en <https://sheets.new>.
2. **Extensiones → Apps Script.** Borra lo que hay, pega todo `base-de-datos\Codigo.gs` y guarda.
3. Arriba elige la función **instalar** y dale **Ejecutar**. Google pide permiso: acéptalo. En el **Registro de ejecución** sale la clave para el robot; cópiala.
4. **Implementar → Nueva implementación → Aplicación web.** Ejecutar como: **Yo**. Quién tiene acceso: **Cualquier usuario**. Dale **Implementar** y copia la URL que termina en `/exec`. Sin la clave, esa dirección no entrega nada.
5. En el robot, **Configuración → Google Sheets**. Pega la URL y la clave, y dale **Guardar y probar**.

En la hoja, agrega a la derecha una columna por cada dato (`cliente`, `valor`…). Para crear una tarea, llena `flujo` y sus datos. No ordenes ni borres filas mientras el robot trabaja.

### Excel o CSV

**Tareas → Importar.** La primera fila lleva los títulos, iguales a los datos del flujo. El mismo archivo importado dos veces no repite nada.

## Qué hace cuando algo sale mal

| Pasa esto | Hace esto |
|---|---|
| El botón todavía no aparece | Lo espera (15 segundos, o lo que le digas). |
| Algo tapa el botón | No da clic. Revisa los diálogos y lo intenta otra vez. |
| Un campo no quedó como debía | Lo lee, lo vuelve a escribir y, si no, marca la falla. |
| Falla antes de guardar | Repite a los 30 segundos, 2 minutos y 10 minutos. Al tercer intento la deja en *Error*. |
| Falla después de guardar | No la repite. La deja en *Por revisar*. |
| Se cae internet | Guarda el resultado en el PC y lo manda cuando vuelve. |
| Se va la luz o se cuelga | Al volver lee su diario y sabe en qué iba. |
| Fallan 3 tareas seguidas | Freno automático: se detiene y avisa. Si lo que falla es la entrada al programa, a la segunda, para no bloquear tu usuario. |
| Bloqueas la pantalla | Espera. Sigue cuando la desbloquees. |

## Lo que tienes que saber

- **Usa el mouse y el teclado de verdad.** Mientras trabaja no uses ese PC. Lo ideal es un computador o una máquina virtual para él, con la sesión abierta y sin bloquear.
- Si tu programa corre **como administrador**, abre también el robot como administrador.
- **Programas en Java (Swing), Citrix, escritorio remoto o muy dibujados a mano:** Windows no deja ver sus botones por dentro y el robot no los encuentra. Prueba con **Grabar**: si los pasos salen con el nombre de los botones, sirve.
- **Es a prueba de repetidas solo si marcas «Este guarda»** en el clic correcto.
- Los flujos, las capturas y el registro están en `%LOCALAPPDATA%\RobotDeTareas`. Las capturas muestran lo que había en pantalla; se borran solas a los 30 días.

## Para desarrolladores

`python -m pytest tests` prueba el núcleo en cualquier sistema (con Postgres y Node también prueba Supabase y Sheets). `tests/test_windows.py` usa mouse y teclado de verdad y solo corre en Windows. El `.exe` se arma con `pyinstaller RobotDeTareas.spec`; el flujo de GitHub Actions hace todo eso.
