# Funcionalidades y decisiones técnicas

Resumen de lo que hace FinMicro y de las razones detrás de las principales decisiones de diseño.
Estado al 27-11-2026 (rama `main`, 141 pruebas automatizadas).

## 1. Arquitectura en breve

| Componente | Tecnología | Por qué |
|---|---|---|
| Aplicación | Django 6 (Python 3.13), una app por dominio | Incluye autenticación, administrador, ORM, migraciones y protección CSRF. Un monolito modular es suficiente para el volumen de un MVP y se despliega en una sola instancia. |
| Base de datos | SQLite o PostgreSQL 17, según `DB_ENGINE` | SQLite no requiere administración en desarrollo y en la primera etapa; PostgreSQL queda listo para producción sin cambiar código. La CI prueba ambos motores. |
| Servidor | Gunicorn detrás de Nginx, en Docker sobre EC2 | Nginx maneja HTTPS y cabeceras de seguridad; la aplicación solo escucha en `127.0.0.1`. Docker garantiza el mismo entorno en desarrollo, CI y producción. |
| Interfaz | Plantillas de Django, CSS propio y Chart.js | Sin framework de frontend: menos piezas que mantener y páginas livianas para celulares. |

Apps: `accounts` (usuario y negocio), `finances` (movimientos e indicadores), `taxes` (impuestos),
`projections` (proyecciones), `subscriptions` (planes y pagos) y `core` (portada, alertas, auditoría
y asistente).

## 2. Funcionalidades

### Cuenta y negocio (`accounts`)

| Función | Qué hace |
|---|---|
| Registro | Usuario, correo, RUT con dígito verificador, nombre y rubro del negocio. Queda en Plan Básico y registra la aceptación de los términos. |
| Inicio de sesión y recuperación de clave | Enlace de un solo uso enviado por correo. |
| Perfil y configuración | Datos del negocio, régimen tributario, afecto a IVA, boletas de honorarios, meta de ventas y caja inicial. |
| Colaboradores | El dueño invita por correo con rol de lectura o de edición; el colaborador cambia entre negocios y el dueño puede revocar el acceso. |
| Datos personales | Descarga de todos los datos en JSON y eliminación de la cuenta con confirmación (Ley 19.628). |
| Términos y privacidad | Documentos versionados; cada versión nueva debe aceptarse antes de seguir. |

### Finanzas (`finances`)

| Función | Qué hace |
|---|---|
| Movimientos | Registrar, editar y eliminar ingresos y gastos; categorías del sistema y propias. |
| Búsqueda y filtros | Por mes, año, tipo y texto, sin distinguir mayúsculas ni tildes. |
| Catálogo | Productos y servicios con precio; al vender, el monto se calcula con precio × cantidad. |
| Importación | Archivos .xlsx o .csv con plantilla, vista previa, errores por fila y detección de duplicados. |
| Exportación | Movimientos filtrados a Excel o CSV. |
| Panel | Balance del mes, gráfico de seis meses, avance de la meta, alertas y recomendaciones. |
| Indicadores | Margen bruto, punto de equilibrio, ticket promedio y proporción de gastos fijos y variables. |
| Flujo de caja | Saldo inicial, entradas, salidas y saldo final por mes, comparado con el ingreso proyectado. |
| Recomendaciones | Sugerencias por reglas: pérdidas, margen bajo, ventas bajo el punto de equilibrio, alza de gasto en una categoría, entre otras. |
| Reporte PDF | Resumen mensual financiero y tributario descargable. |

### Impuestos (`taxes`)

| Función | Qué hace |
|---|---|
| IVA del mes | Débito, crédito, remanente e IVA a pagar calculados con los movimientos afectos. |
| Calculadoras | IVA a partir de montos netos; retención de honorarios desde el bruto o desde el líquido. |
| Tasas editables | Tasas con fecha de vigencia, administradas desde el panel de Django. |
| Calendario tributario | Vencimientos de F29 y F22 según el régimen, con feriados. |

### Proyecciones (`projections`)

| Función | Qué hace |
|---|---|
| Proyección de ingresos | Tendencia lineal de los últimos meses completos, a tres meses. |
| Escenarios | Optimista, base y pesimista, con los supuestos visibles. |
| Evaluador de viabilidad (Premium) | VAN, TIR, payback y relación beneficio/costo de una inversión. |

### Suscripciones (`subscriptions`)

| Función | Qué hace |
|---|---|
| Planes | Básico gratuito (60 movimientos al mes) y Premium mensual. |
| Pagos | Khipu o Flow.cl; modo simulado mientras no haya credenciales. |
| Renovación | Aviso antes del vencimiento, tres días de gracia y vuelta automática al Plan Básico. |

### Transversales (`core`)

| Función | Qué hace |
|---|---|
| Alertas | Vencimientos tributarios, límite del plan y gastos inusuales, en el panel y por correo. |
| Auditoría | Registro de inicios de sesión, cambios de plan, pagos, eliminaciones, importaciones y exportaciones. |
| Indicadores económicos | UF, UTM, dólar e IPC del día en la portada. |
| Asistente (Premium) | Responde preguntas sobre las finanzas del negocio en lenguaje natural. |

### Operación

Integración continua (pruebas en dos motores, análisis estático, dependencias vulnerables, cobertura,
checklist de despliegue e imagen Docker), migración de SQLite a PostgreSQL, respaldos con prueba de
restauración, tareas programadas y prueba de carga. Detalle en [19_operacion.md](19_operacion.md).

## 3. Decisiones y por qué

### Modelo de datos

**El usuario es el negocio.** Un usuario tiene un solo negocio en el MVP, así que los datos del negocio
viven en el modelo de usuario. Se usó un modelo propio desde el inicio porque cambiar el usuario de
Django después obliga a una migración compleja. Si una persona necesita varios negocios, se agrega una
tabla `Negocio` y el cambio queda acotado gracias al siguiente punto.

**`request.negocio` en lugar de `request.user`.** Un middleware define en cada petición qué negocio se
está viendo y con qué rol. Las vistas filtran siempre por ese negocio, lo que resuelve en un solo lugar
tanto el aislamiento entre clientes como el acceso de colaboradores.

**Montos en `Decimal`, redondeo al peso con mitad hacia arriba.** Los montos en coma flotante acumulan
errores de representación. El peso chileno no tiene decimales, por lo que todo resultado visible se
redondea a entero con un único criterio.

**Categorías del sistema con usuario nulo.** Las categorías comunes no se copian a cada negocio; un
negocio solo guarda las propias. La clasificación fija/variable vive en la categoría y no en cada
movimiento para no pedirle al usuario un dato más por registro.

### Cálculos

**Costo de ventas = gastos variables.** El microempresario no lleva inventario ni costeo por producto,
así que los gastos variables del mes son la mejor aproximación disponible del costo de lo vendido. Con
eso, el punto de equilibrio es `costos fijos / (1 − variables / ventas)`. El supuesto está en la
planilla de validación contable.

**IVA con montos que incluyen el impuesto.** El usuario registra lo que cobra y lo que paga, no los
netos. El neto se obtiene dividiendo por 1,19 y se redondea una sola vez sobre el total del mes para
no acumular diferencias de redondeo por movimiento.

**Regresión lineal implementada directamente.** Son pocas sumas sobre seis meses de datos; agregar
numpy o un modelo estadístico más complejo no mejora la estimación con tan poca historia. La
proyección se acota en cero y descarta los meses previos al primer ingreso, que corresponden a
meses en que el negocio aún no usaba la plataforma.

**TIR por bisección.** A diferencia de Newton-Raphson, siempre converge si hay cambio de signo y no
necesita una estimación inicial. El costo extra de iteraciones es irrelevante para una sola inversión.

**Mediana para detectar gastos inusuales.** Un gasto alto aislado eleva el promedio y haría que los
siguientes gastos altos parezcan normales; la mediana no se ve afectada. Se exigen tres gastos previos
para no generar avisos en cuentas nuevas.

**Escenarios con supuestos fijos y visibles** (+10 %/−5 % y −15 %/+5 % sobre ingresos y gastos). Son
fáciles de explicar al usuario y de discutir con el académico guía; un modelo estocástico daría una
precisión aparente que los datos no respaldan.

**Recomendaciones por reglas, no por IA.** Cada recomendación tiene un código (R00 a R08), un umbral
explícito y una prueba. Así son predecibles, auditables y no tienen costo por uso.

### Impuestos

**Tasas en una tabla con fecha de vigencia.** La retención de honorarios cambia cada año por la Ley
21.133. Con la tabla, un cambio legal se carga desde el administrador sin desplegar código. Si dos
vigencias se superponen gana la más reciente, para no obligar a cerrar la anterior a mano. Las tasas
del código quedan como respaldo si la tabla no tiene una vigente.

**Feriados en una tabla.** Los feriados móviles cambian cada año y algunos dependen de leyes
específicas; calcularlos con reglas fijas sería frágil. Basta con cargar los del año siguiente.

### Pagos y suscripciones

**Adaptadores de pasarela con una interfaz común.** Las vistas no conocen Khipu ni Flow; piden una
pasarela por nombre. Agregar una tercera no requiere tocar las vistas.

**El aviso de pago no activa el plan por sí solo.** Cualquiera puede enviar una petición al webhook.
Por eso el sistema consulta el estado a la pasarela con las credenciales del comercio, valida la orden
y el monto, y procesa cada pago una sola vez.

**Modo simulado.** Permite probar el alta a Premium de punta a punta sin una cuenta de comercio. Se
activa automáticamente mientras no haya credenciales y la pantalla de pago simulado deja de existir
fuera de ese modo.

**Renovación manual con período de gracia.** Un cobro recurrente exige la API de suscripciones de la
pasarela y más obligaciones con el cliente. Para el MVP, el usuario renueva cuando quiere (el mes se
suma al final del período vigente) y recibe avisos antes de vencer.

### Importación, exportación y reportes

**Importación todo o nada.** Una importación parcial deja al usuario sin saber qué entró y qué no. La
vista previa muestra todos los errores, y la confirmación vuelve a validar y guarda en una sola
transacción.

**Búsqueda sin tildes en Python.** SQLite no compara ignorando tildes de forma portable y PostgreSQL
requeriría una extensión. Un negocio pequeño tiene a lo más algunos miles de movimientos, así que
filtrar en Python es suficientemente rápido y funciona igual en ambos motores.

**Exportación protegida contra inyección de fórmulas.** Un texto que empieza con `=`, `+`, `-` o `@`
podría ejecutarse como fórmula al abrir el archivo en Excel; se antepone una comilla.

**PDF con reportlab.** Es Python puro: no necesita librerías gráficas del sistema en la imagen
Docker, a diferencia de WeasyPrint.

### Cumplimiento y seguridad

**Consentimiento con huella SHA-256.** Un documento publicado no se modifica; cada aceptación guarda
la versión, la fecha y la IP. La huella permite demostrar qué texto exacto aceptó cada usuario.

**Auditoría solo de inserción.** Ni el administrador puede editar o borrar registros. El nombre de
usuario se guarda como texto para conservar el rastro aunque la cuenta se elimine.

**Defensa en capas en el servidor.** Security Group de AWS, firewall del sistema operativo, SSH solo
con llave, `fail2ban`, HTTPS con HSTS y la aplicación escuchando solo de forma local.

### Integraciones externas

**mindicador.cl en lugar de la API del Banco Central.** Publica los mismos indicadores sin requerir
credenciales. El acceso está aislado en una clase con caché de seis horas, de modo que cambiar de
fuente no afecta al resto de la aplicación y la portada funciona aunque el servicio no responda.

**Asistente sin acceso a la base de datos.** La aplicación arma un resumen con los datos del negocio
activo y se lo entrega al modelo junto con la pregunta; el modelo no puede consultar otros negocios.
Se implementó con la API de Claude, aislada en un solo módulo para poder cambiar de proveedor. Queda desactivado sin clave, es exclusivo de Premium y tiene un tope diario de
preguntas para controlar el costo; cada pregunta se envía sin historial para mantener acotado el
tamaño de cada consulta.

### Calidad

**Pruebas sobre SQLite y PostgreSQL.** Evita descubrir diferencias entre motores en producción.

**Umbrales de cobertura diferenciados** (85 % total y 90 % en los módulos de cálculo). Los cálculos
financieros y tributarios son donde un error tiene más impacto, por lo que se les exige más.

## 4. Limitaciones conocidas

- Un usuario administra un solo negocio propio.
- La caché es local a cada proceso; con varias instancias convendría Redis.
- Las tasas, los feriados y los supuestos de IVA y margen deben validarse con la asesoría contable.
- Los pagos reales y el asistente requieren credenciales que aún no están configuradas.
- Los gráficos dependen de cargar Chart.js desde un CDN.
