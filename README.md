# Auditoría y corrección del dashboard financiero

## TODO 0. Diagnóstico inicial

La revisión empezó con el commit base `bb1d899`. El orden de trabajo elegido fue aislamiento, serie financiera, idempotencia, estado del navegador y pruebas de regresión. Así se valida primero quién puede operar sobre la cuenta, después cómo se calcula su saldo y por último cómo se conserva y se muestra ese resultado.

| Síntoma | Hipótesis inicial y evidencia en el código base |
| --- | --- |
| El servicio no garantiza el aislamiento entre empresas. | La función común a la consulta de serie y a la mutación exige `accounts.read` y comprueba que la cuenta exista. No comprueba su estado ni compara la empresa de la cuenta con la de la sesión. Se diagnosticó mediante revisión del código. |
| El saldo y el calendario de Banco son incorrectos. | La serie parte del saldo base sin sumar los movimientos anteriores. Agrupa también los movimientos inactivos y recorre las fechas presentes en los grupos. |
| Dos envíos con la misma llave generan movimientos diferentes. | El almacén toma el siguiente identificador y agrega directamente el movimiento en cada llamada, aunque ya exista otro con la misma llave. |
| Una consulta lenta puede sobrescribir la consulta más reciente. | `loadSeries` actualiza el gráfico y la tabla cuando termina cada respuesta. La fecha de inicio de la solicitud no interviene al decidir si esa respuesta sigue vigente. |

Antes de editar el código, la ejecución de `pytest` dio 4 aprobadas, 6 fallidas, 3 omitidas y 2 de aislamiento sin ejecutar en esa corrida. En Chromium, Banco del 1 al 7 mostró `1000.00` de apertura, `11249.00` de cierre y 4 filas. El doble envío devolvió `tx-100` y `tx-101`, con un aumento de `20.00`. Al cruzar una solicitud del 1 al 7 con retraso de 1.2 s y otra del 4 al 7 sin retraso, el navegador mostró primero el período nuevo y regresó al anterior cuando llegó la respuesta lenta.

## Ejecución

Se requiere Git y Python 3.10 o superior. Verificado con Python 3.12.16.

```bash
git clone https://github.com/Cab5ter/proyecto-examen-dashboard-financiero.git
cd proyecto-examen-dashboard-financiero
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
pytest
uvicorn app.main:app --reload
```

En Windows, activa el entorno con `.venv\Scripts\Activate.ps1` en PowerShell. Abre [el dashboard](http://127.0.0.1:8000). Si el puerto 8000 está ocupado, inicia Uvicorn con `--port 8001` y abre ese puerto. No se requiere una base de datos ni configurar variables de entorno. Los movimientos de prueba se guardan en memoria y el reinicio del servidor restaura los datos iniciales.

En el dashboard, selecciona una sesión. Para ejecutar los ejemplos de [operaciones.graphql](operaciones.graphql) en [GraphiQL](http://127.0.0.1:8000/graphql), usa el panel **Headers** con el encabezado `{"Authorization": "Bearer admin-empresa-a"}`. Todos los valores de la tabla son tokens de demostración.

| Sesión | Empresa | Permisos |
| --- | --- | --- |
| `admin-empresa-a` | A | Lectura de cuentas y movimientos, escritura de movimientos |
| `consulta-empresa-a` | A | Lectura de cuentas y movimientos |
| `admin-empresa-b` | B | Lectura de cuentas y movimientos, escritura de movimientos |
| `sin-lectura-empresa-a` | A | Sin permisos financieros |

El resultado esperado de `pytest` es **15 pruebas aprobadas, 0 fallidas y 0 omitidas**.

## Diagnóstico y decisiones

El alcance y la evidencia previos al cambio quedaron registrados en el TODO 0. Se empezó por revisar los caminos de ejecución y sus resultados para orientar cada corrección. Se descartó corregir directamente a partir de los valores esperados, porque eso habría ocultado la causa de los fallos.

| TODO | Causa, decisión y alternativa descartada | Comprobación |
| --- | --- | --- |
| 1. Aislamiento | El servicio devolvía cualquier cuenta existente. La consulta y la mutación usan el mismo control de `accounts.read`, cuenta activa y pertenencia a la empresa de la sesión, además de sus permisos de movimientos. Las cuentas inexistentes, ajenas e inactivas devuelven `Cuenta no disponible`. Se descartó filtrar solo en el selector del dashboard porque GraphQL admite solicitudes directas. | Los administradores A y B pueden leer sus propias cuentas. Se rechazan la lectura y la escritura ajenas, la lectura de la cuenta cerrada, el token inválido o ausente y la sesión sin permiso. La mutación rechazada deja intactos los movimientos. |
| 2. Serie financiera | El cálculo omitía el historial anterior, incluía movimientos inactivos y recorría solo fechas agrupadas. Se excluyen los registros inactivos y posteriores al cierre, se aplican los anteriores a la apertura y se recorre el intervalo inclusivo con `Decimal`. Se descartó completar huecos en el navegador porque la API también debe devolver la serie diaria íntegra. | Se verificaron los siete días de Banco, el período parcial, el saldo negativo de Caja, Ahorro en cero, un intervalo de un solo día y la fecha máxima de Python. |
| 3. Idempotencia | El almacén insertaba en cada intento. La búsqueda, comparación y eventual inserción ocurren bajo el mismo bloqueo. La llave tiene alcance por empresa y se compara cuenta, fecha, tipo e importe normalizados. Un cambio de datos devuelve `ValidationError` con la frase `otros datos`. Se descartó una llave global porque el uso de una llave por una empresa no debe condicionar a otra. | Se verificaron reintentos equivalentes, conflicto con otro importe u otra cuenta de la misma empresa, llaves distintas, la misma llave en dos empresas y ocho reintentos simultáneos que crearon una sola fila. |
| 4. Orden de las respuestas | Las solicitudes se aplicaban por orden de llegada. Las cargas de cuentas y de series comparten un número de secuencia. Solo la solicitud vigente puede cambiar el estado. La anterior puede terminar en el servidor y su éxito o error se ignora en la interfaz. Se eligió esta estrategia en vez de cancelar solicitudes para conservar el retraso de demostración y controlar el orden de las respuestas de forma explícita. | En Chromium, tras pedir el 1–7 con 1.2 s de retraso y enseguida el 4–7 sin retraso, permanecieron la gráfica y las cuatro filas del período nuevo. Un error atrasado tampoco borró los datos y una consulta de la sesión anterior no reapareció al cambiar a Samuel. |
| 5. Pruebas propias | Los tres marcadores de omisión no comprobaban comportamiento. Se reemplazaron por casos sobre los límites del período, una escritura ajena que deja intacto el almacén y la comparación de datos normalizados con llaves iguales y distintas. Se descartó repetir los mismos casos de la suite visible porque habría dejado estas reglas adicionales sin verificar. | Las tres pruebas nuevas y las doce originales pasan. `tests/test_visible.py` conserva su contenido original. |
| 6. Documentación | El repositorio base carecía de README. Se documentaron aquí los comandos, las sesiones, la evidencia, la decisión arquitectónica y el uso de IA. Se descartó depender de pasos acordados en clase para que la ejecución pueda repetirse desde la raíz. | Se ejecutaron las pruebas y se levantaron el dashboard y GraphiQL en Python 3.12.16. |

## Resultados

En los datos iniciales, Banco del **1 al 7 de noviembre de 2026** abre en **$1,200.00 MXN** y cierra en **$1,450.00 MXN**. El ingreso de $200.00 del 31 de octubre forma parte de la apertura. Durante el período hay $350.00 de ingresos activos y $100.00 de egresos. El 3 de noviembre solo hay un movimiento inactivo. Ese día aparece con ingresos, egresos y neto en $0.00, y conserva el saldo de $1,400.00 del día anterior.

En un servidor recién iniciado, al ejecutar **Ejecutar doble envío** una vez para Banco con el intervalo anterior, la interfaz devolvió `tx-100` y `tx-100`. El saldo de cierre pasó a $1,460.00, que refleja un único ingreso de $10.00. `pytest` aprobó los 15 casos.

## Propuesta de arquitectura para alertas de saldo negativo

Usaría una cola duradera para el cálculo en segundo plano y SSE para avisar al navegador. La cola permite reintentar el procesamiento interno. SSE entrega avisos en una sola dirección sobre HTTP y permite reanudar el flujo. Polling añadiría consultas periódicas y retrasaría el aviso. Un WebSocket sería útil si el navegador también necesitara enviar eventos por esa misma conexión.

1. Al confirmar un movimiento, el backend guarda también un registro pendiente de publicación en la misma transacción de base de datos. Un publicador entrega ese registro, con su ID y los datos de empresa y cuenta, a la cola.
2. Un trabajador procesa los movimientos en orden por cuenta, actualiza el saldo y registra un aviso cuando el saldo anterior es mayor o igual a cero y el nuevo es menor a cero. Persiste el cambio de saldo, el ID procesado y el aviso en una misma transacción. Confirma el mensaje de la cola tras guardar los cambios.
3. El servidor SSE lee los avisos persistidos y entrega al navegador solo los correspondientes a cuentas que puede consultar según su sesión. Cada aviso tiene un ID que permite reanudar la lectura.
4. Si el trabajador se desconecta, la cola conserva los mensajes pendientes y puede reenviar los que quedaron sin confirmar. Si se desconecta el navegador, vuelve a conectar con `Last-Event-ID` y recibe los avisos pendientes mientras estén retenidos. Si el ID ya quedó fuera de retención, recarga el saldo actual y retoma el flujo desde un punto vigente.
5. Una restricción única por consumidor e ID de evento protege el efecto del trabajador si se reentrega un mensaje. La interfaz también descarta IDs de avisos que ya mostró para evitar notificaciones repetidas tras reconectar.

## Uso de IA

Se usó IA para revisar los flujos, preparar las correcciones y los casos de regresión, y redactar el README. Se ajustó el planteamiento inicial de numerar solo las consultas de serie, porque eso permitía que una consulta pendiente repintara datos después de cambiar de sesión. También se protegió la ruta de errores. Las invariantes se comprobaron con la suite intacta de referencia, tres pruebas adicionales, comprobaciones locales de concurrencia y corridas en Chromium antes y después de los cambios.
