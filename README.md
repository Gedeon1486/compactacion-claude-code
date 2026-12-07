# Compactar a tiempo: cuánto ahorró un flujo de compactación con checkpoint en Claude Code

*Y por qué el nuevo selector «Compactar automáticamente» de la app terminó en el mismo rango que nuestros datos.*

**Eduin Carrillo Navarro** · análisis y redacción asistidos por Claude Code (Opus 5.5) · 7 de diciembre de 2026

[Read in English](README.en.md)

---

## Resumen

Uso Claude Code a diario en trabajo de ingeniería que exige rigor y precisión numérica. Son sesiones largas, de 100 a 350 llamadas, en las que el contexto crece hasta cientos de miles de tokens. Cada llamada **relee todo ese contexto desde la caché**, así que el costo no lo marca lo que se escribe sino lo que se arrastra.

El 11 de noviembre de 2026 adopté un flujo para compactar **antes**, con control: un *hook* que avisa al pasar de 250 K tokens, un comando que guarda un *checkpoint* verificable del estado del trabajo antes de compactar y otro *hook* que, después del `/compact`, reinyecta lo que no puede perderse.

Medido sobre los registros locales de Claude Code (134 sesiones, 9-oct a 7-dic de 2026):

| | Antes del flujo<br>(9-oct a 10-nov) | Con el flujo<br>(11-nov a 7-dic) | Cambio |
|---|---:|---:|---:|
| Sesiones largas (≥ 60 llamadas) | 33 | 20 | |
| Contexto medio releído por llamada | **414 K** | **271 K** | **−35 %** |
| Pico de contexto (mediana de sesiones) | 573 K | 344 K | −40 % |
| Peso por llamada (USD a tarifa de API) | 0,135 | 0,101 | −25 % |
| Tamaño medio al compactar | 805 K (casi todas automáticas, a ≈ 967 K) | 369 K (manuales) | |

Las **14 compactaciones manuales** hechas con el flujo evitaron releer **≈ 347 millones de tokens de caché** (≈ USD 64 a tarifa de API; ≈ USD 59 netos tras descontar lo que cuesta compactar). Sin ellas, la lectura de caché del periodo habría sido un **31 % mayor**.

Y el 7 de diciembre apareció en la app de escritorio un selector nuevo, «Compactar automáticamente», cuyo valor recomendado (400 K, que autocompacta hacia ≈ 367 K) cae justo en el rango en que nuestro flujo venía compactando. Más abajo discuto qué se puede y qué no se puede concluir de esa coincidencia.

![Tamaño del contexto en cada compactación](figuras/compactaciones.png)

---

## 1. El problema: la caché es barata por token, pero se relee en cada llamada

En una sesión de Claude Code, cada llamada al modelo vuelve a enviar toda la conversación. Gracias a la caché, ese contexto se cobra a una fracción del precio de entrada (para Opus, USD 0,20 por millón frente a USD 4), pero **se cobra en cada llamada**. Si una tarea tiene 120 llamadas y el contexto medio es de 400 K, se releen 48 millones de tokens.

La primera medición (10-nov-2026) fue clara:

- Por volumen, **≈ 98 % de los tokens eran lectura de caché**.
- Ponderado con los precios oficiales, la lectura de caché era **≈ 55 % del consumo**; la escritura de caché, ≈ 26 %; la salida, ≈ 19 %.
- Dos sesiones de Opus con un contexto medio de ≈ 440 K, y llamadas de hasta ≈ 970 K, se llevaron la mayor parte de la cuota semanal en dos días.

La autocompactación de entonces saltaba al **97 % de una ventana de 1 M (≈ 967 K)**. Es decir: no abarataba nada, porque llegaba cuando ya se había pagado casi todo el arrastre. La figura lo muestra: antes del 11-nov, los puntos rojos están pegados al techo.

### Por qué no bastaba con «compactar más seguido»

En trabajo de ingeniería la exactitud es la que manda. Una conclusión técnica depende de valores puntuales y de su fuente exacta. Un resumen automático puede degradarlos **sin avisar**. Por eso descarté bajar el umbral a ciegas: la compactación tenía que ir acompañada de una forma de **no perder nada importante y de saber si algo se perdió**.

## 2. El flujo de compactación con checkpoint

Está implementado en un *skill* propio de Claude Code (scripts en Python más dos *hooks* en `~/.claude/settings.json`):

1. **Aviso** (`aviso_contexto.py`, *hooks* `UserPromptSubmit` y `PostToolUse`). Lee el uso real de la sesión desde el transcript. Al pasar de **250 K** y luego cada +50 K muestra el tamaño, una tabla de ahorro estimado si se compacta ahora (según cuántas llamadas falten: 10, 25, 50 o 100) y la fase en que va el trabajo. Claude estima cuánto falta y pregunta «¿Compactas?».
2. **Regla de decisión** (acordada con datos de 20 sesiones de trabajo): si faltan **≥ 25 llamadas**, compactar; entre 10 y 25, solo si la cuota semanal aprieta; **menos de 10, no**, porque compactar cuesta lo que 3–5 llamadas. Compactar sigue siendo decisión del usuario: si digo que no, Claude lo respeta y solo deja una línea con el tamaño en cada aviso.
3. **Checkpoint** (`compactar-ok`). Antes de compactar, verifica que los archivos de estado (notas, resultados y `puntos_criticos.md`) estén al día, sin plantilla y con fuente; exige «Siguiente paso exacto» y «Datos de partida» no vacíos; copia todo a `checkpoints\compactar_<fecha>\` con SHA-256 y **solo entonces** imprime el `/compact` a pegar, con instrucciones de qué conservar y una lista «POR RELEER».
4. **Reinyección** (`post_compact.py`, *hook* `SessionStart` con filtro `compact`). Después de compactar, verifica el checkpoint e inyecta `puntos_criticos.md` en la conversación nueva.
5. **Reanudación** (`reanudar`). Lo primero tras compactar: compara los archivos con el checkpoint y responde ÍNTEGRO o FALTA (con opción de restaurar).
6. **Regla de procedencia.** El resumen nunca es fuente. Un dato que vaya a un cálculo o a una conclusión y no esté en los archivos se relee del documento original. El chequeo final marca FALTA cualquier resultado posterior a la primera compactación que no tenga fuente.

La idea de fondo: **el estado del trabajo vive en archivos, no en el chat**. Así, compactar deja de ser un riesgo y pasa a ser una operación barata y verificable.

## 3. Método de medición

- **Datos.** Los transcripts locales de Claude Code (`~/.claude/projects/*/*.jsonl`, con los de sus subagentes): el `usage` de cada llamada y los eventos `compact_boundary`, que registran el disparador (`auto` o `manual`) y los tokens antes y después. Solo cuenta lo hecho en este PC.
- **Ahorro de una compactación.** (contexto antes − contexto después) × número de llamadas siguientes, hasta la próxima compactación o el fin de la sesión, **cortando** en la llamada en que la sesión sin compactar habría llegado de todos modos a la autocompactación de ≈ 967 K. Es un contrafactual conservador: no cuenta que una sesión sin compactar también habría escrito más caché.
- **Costo.** Precios de API por millón de tokens (Opus: 4 / 20 / 0,20; Sonnet: 2 / 10 / 0,10 para entrada / salida / lectura de caché; escritura = 1,25 × entrada). Con suscripción no se paga por token, pero la cuota semanal se comporta en proporción a este peso (lo calibré contra el porcentaje que marca el plan: dispersión ≈ 3 %).
- **Periodos.** *Antes*: 9-oct (cuando adopté «una sesión por tarea») al 10-nov. *Después*: 11-nov al 7-dic. Sesiones de 60 llamadas o más.
- Todo se reproduce con `python scripts/analizar.py`; los resultados están en `datos/`.

## 4. Resultados

### 4.1 Compactaciones

| Periodo | Disparador | N.º | Contexto medio al compactar | Tokens de caché evitados | USD (API) |
|---|---|---:|---:|---:|---:|
| Antes | automática | 33 | 805 K | 124 M* | 22,9* |
| Antes | manual | 5 | 789 K | 2 M | 0,2 |
| Después | automática | 3 | 332 K | 39 M | 7,8 |
| **Después** | **manual (flujo)** | **14** | **369 K** | **347 M** | **64,3** |

\* Casi todo de unas pocas autocompactaciones por debajo del techo (sesiones de Sonnet con ventana de 200 K, o cambios de modelo dentro de una sesión). Las que saltaron a ≈ 967 K ahorran **cero** por construcción: llegan cuando ya no queda nada por ahorrar.

Cada compactación del flujo cuesta del orden de USD 0,3–0,4 (releer el contexto una vez más, escribir el resumen y volver a poblar la caché). Las 14 suman ≈ USD 5, así que el ahorro neto es de **≈ USD 59**. Con mi calibración de noviembre (1 % de cuota semanal ≈ USD 3,9), son **≈ 15 puntos de cuota semanal** recuperados en casi cuatro semanas.

### 4.2 Sesiones largas, antes y después

![Contexto medio por llamada](figuras/contexto_medio.png)

| | Antes | Después |
|---|---:|---:|
| Sesiones / llamadas | 33 / 7 541 | 20 / 2 911 |
| Contexto medio por llamada | 414 K | 271 K |
| Pico de contexto (mediana) | 573 K | 344 K |
| Lectura de caché | 3 069 M | 775 M |
| Peso por llamada (USD API) | 0,135 | 0,101 |
| Sesiones con alguna compactación | 10 de 33 | 9 de 20 |

### 4.3 Un caso completo

El primer ciclo real completo fue un trabajo de diseño (Opus, 11 y 12 de noviembre). En dos días hubo **cuatro compactaciones con checkpoint**: 621 K → 25 K, 422 K → 27 K, 408 K → 25 K y 575 K → 29 K. En las cuatro el *hook* reinyectó el estado y `reanudar` respondió **ÍNTEGRO**. El ahorro fue de ≈ 100 M tokens de caché, del orden del **50 % de la lectura de caché de esos días**. La compactación que más pesó fue la que se hizo justo **antes** de leer un archivo HTML de 22 MB con el contexto en 612 K.

## 5. Lo que estos números no prueban

- **No es un experimento controlado.** Entre los dos periodos cambiaron otras cosas: más sesiones cortas, más disciplina de «una sesión por tarea» y mezcla distinta de modelos. La caída del contexto medio (−35 %) es el efecto combinado. La cifra atribuible directamente a las compactaciones es la del contrafactual (347 M tokens, −31 % de lectura de caché), que no depende de esa comparación.
- **Contrafactual simple.** Supone que, sin compactar, cada llamada siguiente habría arrastrado la misma diferencia de contexto, hasta el techo de la autocompactación vieja.
- **Un solo PC y un solo usuario.** Lo que se usó desde el celular o la web no aparece en estos registros.
- **La exactitud no se midió con tokens.** Se controló con el checkpoint y con `reanudar`: en el caso documentado (sección 4.3), las cuatro reanudaciones dieron ÍNTEGRO. No llevé un conteo sistemático de las demás.

## 6. La app cambió: el selector «Compactar automáticamente»

El 7 de diciembre de 2026, durante una sesión de trabajo, el panel **Contexto** de la app de escritorio de Claude mostró un ajuste que no existía cuando diseñé el flujo:

- **«Compactar automáticamente»**, con las opciones **Automático (400 k, «Recomendado»)**, 1 M, 500 k, 400 k y 300 k. Venía marcado en Automático.
- Con Automático, la ventana se mostraba como «290,4 k / 400 k», con un búfer de autocompactación de 33 K: **la autocompactación salta hacia ≈ 367 K**, no hacia ≈ 967 K.
- El ajuste queda en `~/.claude/settings.json` por modelo, por ejemplo `"modelSettings": { "claude-opus-5-5": { "autoCompactWindow": 1000000 } }`.

Los registros muestran señales anteriores a ese día. Desde el 17 de noviembre hubo **tres autocompactaciones en Opus muy por debajo del techo viejo** (328 K, 419 K y 250 K), en versiones 2.1.321 a 2.1.335 de Claude Code. Antes del 11-nov, las autocompactaciones de Opus saltaban siempre hacia ≈ 967 K. Todo indica que el umbral se fue moviendo hacia abajo antes de que el selector apareciera en la interfaz.

### ¿Coincidencia o señal?

Nuestro flujo, diseñado a partir de datos y no de intuición, terminó compactando en un rango de **250–620 K, con media de 369 K**. El nuevo valor recomendado de la app autocompacta en **≈ 367 K**. Es difícil no notarlo.

Lo honesto es decirlo así: **no tengo forma de saber si este flujo influyó en la decisión de Anthropic**, y no lo afirmo. Lo que sí sugieren los datos es que **la economía de la caché es la misma para todos**: con ventanas de 1 M, dejar crecer el contexto hasta el 97 % sale caro, y el punto en que compactar empieza a rendir está entre 250 K y 450 K en sesiones de trabajo real. Que la app haya llegado al mismo sitio es una validación independiente del razonamiento, venga de donde venga. Si Anthropic usa la telemetría agregada de los usuarios, cada usuario que compacta temprano y sigue trabajando bien aporta evidencia en esa dirección. Este flujo es un caso más, documentado y medido.

Una nota de transparencia: ese mismo día, antes de ver la captura, Claude me aseguró que la autocompactación no había cambiado. Se equivocó. Los datos de este artículo vienen de los registros, no de lo que el modelo creía.

### Lo que la autocompactación de la app todavía no hace

La autocompactación automática ahorra tokens, pero **no pasa por el checkpoint**: no verifica que el estado esté en archivos, no deja copia con huella y no le dice a la sesión siguiente qué releer. Para trabajo en el que un número mal resumido puede terminar en un entregable técnico, eso importa. Mi configuración quedó así:

- **Selector en 1 M** para Opus. La compactación sigue siendo mía, con checkpoint.
- **Aviso a los 250 K** y la regla de las 25 llamadas.
- Para quien prefiera dejarlo en Automático: el aviso de 250 K es **la última oportunidad de compactar con checkpoint** antes de que la app lo haga sola, hacia los 367 K.

## 7. Conclusiones

1. **Sí ahorró.** Compactar a tiempo y con checkpoint evitó releer ≈ 347 M tokens de caché en cuatro semanas (−31 % frente al contrafactual; ≈ USD 59 netos; ≈ 15 puntos de cuota semanal), y el contexto medio por llamada bajó un 35 %.
2. **Lo que vale no es compactar más, sino compactar cuando aún falta trabajo.** Una compactación a 250–450 K con 25 o más llamadas por delante rinde. Una a 967 K, o con menos de 10 llamadas por delante, no.
3. **La exactitud se protege con archivos, no con resúmenes.** El checkpoint y la reanudación verificada convierten la compactación en algo auditable.
4. **La app llegó al mismo rango.** El nuevo valor recomendado (≈ 367 K) coincide con lo que estos datos señalaban. No afirmo causalidad, pero sí que el criterio era correcto.

## Reproducir

```powershell
python scripts/analizar.py --flujo 2026-11-11 --desde 2026-10-09
```

Lee `~/.claude/projects` del PC donde se ejecute y regenera `datos/compactaciones.csv`, `datos/periodos.csv` y las figuras, en español y en inglés (sufijo `_en`). `--solo-figuras` las redibuja desde los CSV sin releer los registros. Los CSV de este repositorio no contienen texto de las conversaciones, solo fechas, modelos y conteos de tokens.

---

*Licencia: CC BY 4.0 para el texto y las figuras; MIT para el script.*
