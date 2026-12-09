# Plugins para DeepSeek Harness

Diecinueve plugins para [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness) (dsh), sin dependencias y probados en dsh 0.2.2.

| Plugin | Para qué |
| --- | --- |
| [dsh-prueba-entrega](plugins/dsh-prueba-entrega) | El agente no puede decir "listo" sin evidencia: criterios aprobados por ti, verificación obligatoria antes de cerrar, recibo y regresiones. |
| [dsh-enrutador](plugins/dsh-enrutador) | Flash por defecto, V4 Pro solo cuando hace falta, con topes de gasto por tarea y por día. |
| [dsh-traductor-cambios](plugins/dsh-traductor-cambios) | Cada cambio de código explicado para quien no programa, con riesgo 🟢🟡🔴 que el agente no puede bajar. |
| [dsh-ojos](plugins/dsh-ojos) | Deja usar imágenes con V4 Pro: Flash las mira y le pasa a Pro una descripción detallada. |
| [dsh-rea](plugins/dsh-rea) | Ingeniería inversa con REA usando 3 herramientas en vez de 229 (ahorra ~70.000 tokens por llamada). |
| [dsh-planos](plugins/dsh-planos) | Planos visuales (flujos, mapa de la plataforma, arquitectura, base de datos) que se abren en el panel de dsh. |
| [dsh-memoria](plugins/dsh-memoria) | Memoria de proyecto: bitácora de cada turno, memoria viva en AGENTS.md que se carga en cada conversación, herramientas para buscar y anotar, e importar conversaciones anteriores. |
| [dsh-boveda](plugins/dsh-boveda) | Bóveda de notas tipo Obsidian dentro de Harness: [[enlaces]], retroenlaces, etiquetas, grafo, diario, tareas y plantillas, con interfaz propia; el agente la consulta sola en cada mensaje y guarda ahí lo que aprende. |
| [dsh-artefactos](plugins/dsh-artefactos) | Páginas interactivas (formularios, tablas, calculadoras, tableros, gráficos) que guardan lo que ingresas en el proyecto para que el agente lo lea. |
| [dsh-segunda-opinion](plugins/dsh-segunda-opinion) | Otro modelo (V4-Pro) revisa los cambios antes de entregar y obliga a corregir errores reales. |
| [dsh-piensa-antes](plugins/dsh-piensa-antes) | En tareas grandes obliga a planear (pasos, riesgos, pruebas) antes de editar; un arquitecto (V4-Pro) revisa el plan. |
| [dsh-escritorio](plugins/dsh-escritorio) | Convierte la interfaz en app de escritorio para Windows y Mac (Electron, Tauri con Rust o Java) con automatizaciones y robots que trabajan solos (horarios, carpetas, cambios en Supabase), datos en tiempo real, trabajo sin internet y actualizaciones; la prueba abriéndola y compila en GitHub Actions. |
| [dsh-escuadra](plugins/dsh-escuadra) | Varios agentes escribiendo código al tiempo: reparte con dueños de archivos y dependencias, cada agente en su copia del repo, integra por oleadas resolviendo conflictos, verifica, revisión independiente y aplica. |
| [dsh-cristal](plugins/dsh-cristal) | Interfaces modernas y animadas: sistema de diseño (componentes, movimiento, oscuro, celular, Tailwind) con color de marca accesible, y revisión en navegador real que obliga a corregir. |
| [dsh-transcriptor](plugins/dsh-transcriptor) | Voz a texto local (Whisper en tu PC): transcribe grabaciones con marcas de tiempo y avisos en lo que no se oyó bien, y dictado por voz desde una página local. |
| [dsh-encargo](plugins/dsh-encargo) | Convierte un pedido corto en un encargo completo (lo no dicho, lo afectado, la lista de terminado), verifica que se cumpla antes de entregar y aprende de las omisiones que corriges. |
| [dsh-lienzo](plugins/dsh-lienzo) | Páginas visuales de calidad (storyboard con maquetas de pantalla, KPIs, carriles, comparaciones) revisadas en un navegador real en escritorio y celular, con corrección obligatoria. |
| [dsh-automatizador](plugins/dsh-automatizador) | Automatizaciones serias en Java o Python: .env, registro sin secretos, reintentos, modo prueba, sin duplicados, avisos; listas para servidor (Docker, Fly.io) o Windows. |
| [dsh-confeccion-xt](plugins/dsh-confeccion-xt) | Costos de prenda, precios de venta y rentabilidad de lotes para confección. |

Los tres primeros funcionan juntos: si la Prueba de entrega falla, el Enrutador sube al modelo fuerte, y el Traductor deja el cambio explicado al final.

## Instalar

Perfil web (PowerShell, macOS o Linux):

```
dsh plugin --profile web add "github:carcardenas20-sudo/dsh-plugins#path:plugins/dsh-prueba-entrega"
dsh plugin --profile web add "github:carcardenas20-sudo/dsh-plugins#path:plugins/dsh-enrutador"
dsh plugin --profile web add "github:carcardenas20-sudo/dsh-plugins#path:plugins/dsh-traductor-cambios"
dsh plugin --profile web add "github:carcardenas20-sudo/dsh-plugins#path:plugins/dsh-ojos"
dsh plugin --profile web add "github:carcardenas20-sudo/dsh-plugins#path:plugins/dsh-rea"
dsh plugin --profile web add "github:carcardenas20-sudo/dsh-plugins#path:plugins/dsh-planos"
dsh plugin --profile web add "github:carcardenas20-sudo/dsh-plugins#path:plugins/dsh-memoria"
dsh plugin --profile web add "github:carcardenas20-sudo/dsh-plugins#path:plugins/dsh-boveda"
dsh plugin --profile web add "github:carcardenas20-sudo/dsh-plugins#path:plugins/dsh-artefactos"
dsh plugin --profile web add "github:carcardenas20-sudo/dsh-plugins#path:plugins/dsh-segunda-opinion"
dsh plugin --profile web add "github:carcardenas20-sudo/dsh-plugins#path:plugins/dsh-piensa-antes"
dsh plugin --profile web add "github:carcardenas20-sudo/dsh-plugins#path:plugins/dsh-automatizador"
dsh plugin --profile web add "github:carcardenas20-sudo/dsh-plugins#path:plugins/dsh-lienzo"
```

Harness Desktop: **solo desde la app** (Plugins → Add plugin) con el mismo enlace. No uses scripts ni la CLI sobre el perfil desktop: puede dañar la app.

Si la app dice "GitHub connection timed out" (la app solo le da 5 segundos a `git` para responder), instala el paquete directo, también desde Plugins → Add plugin:

```
https://raw.githubusercontent.com/carcardenas20-sudo/dsh-plugins/main/paquetes/<nombre>-<versión>.tgz
```

Los nombres exactos están en la carpeta [paquetes](paquetes), por ejemplo `dsh-lienzo-0.1.0.tgz`.

Quitar: `dsh plugin --profile web remove dsh-prueba-entrega` (igual para los demás).

## Desarrollo

```
npm test        # pruebas de comportamiento
npm run pack    # genera los .tgz en dist/
```

Licencia MIT.
