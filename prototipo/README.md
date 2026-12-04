# NUAM — Aplicación DJ1948

## 1. Propuesta de valor

NUAM DJ1948 es una aplicación web navegable que controla la carga, validación, consulta y trazabilidad de declaraciones tributarias asociadas a calificaciones.

La aplicación busca reducir riesgo operativo al:

- validar estructura, RUT, período, monto y duplicados;
- guardar cada registro del lote con su estado y observación, incluidos los rechazados;
- diferenciar registros válidos, observados y rechazados;
- permitir consulta de declaraciones y exportación de resultados;
- registrar acciones realizadas durante la sesión;

En una carga, el navegador interpreta el archivo y envía las filas a la API. El backend vuelve a validar los datos, registra el lote y guarda cada fila con su identificador, estado y observación. El mantenedor y el dashboard consultan la base; las acciones de sesión, validación, consulta e informes quedan auditadas.

En local, la aplicación usa SQLite y escucha en `127.0.0.1:3000`. En Vercel se conecta a PostgreSQL mediante `DATABASE_URL`; las tablas se crean al iniciar la aplicación. La base SQLite no se usa en Vercel.

## 2. Perfiles y permisos

- **Administrador:** puede operar el sistema, cargar y validar lotes, consultar declaraciones, revisar auditoría y administrar cuentas. Puede crear usuarios, asignar perfiles, restablecer contraseñas y activar/desactivar cuentas. Las cuentas se desactivan en vez de eliminarse para conservar la trazabilidad; debe quedar al menos un administrador activo.
- **Analista tributario:** puede cargar y validar lotes, consultar declaraciones y exportar resultados. No puede administrar cuentas ni acceder a la bitácora.
- **Auditor:** puede consultar y exportar declaraciones, revisar y exportar la bitácora e imprimir informes. No puede cargar datos, modificar declaraciones ni administrar cuentas.

Los permisos se validan en la API además de ocultar las secciones correspondientes en la interfaz. La gestión de usuarios está disponible en el menú **Usuarios** para el administrador.

## 3. Ejecución en Windows

Si prefieres usar la terminal, abre una terminal **PowerShell** en la carpeta `prototipo` y ejecuta:

```powershell
py -m pip install -r requirements.txt
npm.cmd run migrate
npm.cmd run seed
npm.cmd start
```

`migrate` prepara las tablas, `seed` crea las cuentas y datos iniciales, y `start` inicia el servidor. Deja esa terminal abierta mientras uses la aplicación.

Luego abre `http://127.0.0.1:3000` en el navegador. Si PowerShell bloquea `npm`, usa `npm.cmd` como en los ejemplos. Para detener el servidor, vuelve a la terminal y presiona `Ctrl+C`.

## 4. Verificación técnica

```powershell
npm.cmd run check
npm.cmd test
```

La suite de backend verifica autenticación, permisos, expiración de sesión, validación, persistencia de declaraciones, duplicados y manejo de solicitudes incorrectas. Las pruebas utilizan una base temporal y no modifican los datos de ejecución en `nuam.db`.

## 5. Despliegue en Vercel con Neon

1. Crea una base PostgreSQL en Neon y copia su cadena de conexión con SSL habilitado. No la guardes en el repositorio ni la compartas en el chat.
2. En Vercel, importa el repositorio `xdcarlostobenyixd-bit/nuamdemo` y configura **Root Directory** como `prototipo`.
3. En las variables de entorno de Vercel, agrega `DATABASE_URL` con la cadena de conexión de Neon. Para previews, usa una base o rama separada para no mezclar sus datos con producción.
4. Vercel detectará la aplicación FastAPI desde `server.py` e instalará las dependencias de `requirements.txt`. Despliega el proyecto.
5. Agrega temporalmente `NUAM_SEED_PASSWORD` como variable **Secret** en Production. Elige una contraseña larga y única; el primer arranque crea las tablas y las cuentas/datos iniciales, usando esa contraseña para los perfiles `admin`, `analista` y `auditor`.
6. Cuando `/api/health` responda correctamente y puedas iniciar sesión, elimina `NUAM_SEED_PASSWORD` de Vercel y redepliega. La base ya conserva las cuentas; guarda la contraseña en un gestor seguro.

### Restablecer la contraseña de producción

Si olvidaste la contraseña inicial, rota primero la contraseña del rol PostgreSQL en Neon (**Connect → Reset password**) y actualiza `DATABASE_URL` en Vercel con la conexión nueva. Copia solo la URI que empieza con `postgresql://` (sin `psql`, comillas ni texto adicional). Ejecuta el bloque y pega la URI únicamente cuando aparezca el aviso seguro **Pega solo la URI de Neon**; no la pegues directamente en el prompt `PS>`.

```powershell
if (Test-Path .\prototipo\package.json) { Set-Location .\prototipo }
if (-not (Test-Path .\package.json)) { throw "Abre PowerShell en la raíz del proyecto NUAM." }
$secret = Read-Host "Pega solo la URI de Neon" -AsSecureString
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret)
try {
  $env:DATABASE_URL = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr).Trim()
  if ($env:DATABASE_URL -notmatch '^postgresql://\S+$') {
    throw "Copia solo la URI de Neon, comenzando con postgresql://."
  }
  py -c "import os; from psycopg.conninfo import conninfo_to_dict; conninfo_to_dict(os.environ['DATABASE_URL']); print('Formato de conexión válido')"
  if ($LASTEXITCODE -ne 0) {
    throw "La URI no tiene formato válido; no se intentó restablecer la contraseña."
  }
  npm.cmd run reset-password
} finally {
  Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
  [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
}
```

El programa pregunta qué usuario restablecer (`admin`, `analista` o `auditor`) y solicita dos veces la nueva contraseña, sin mostrarla. Solo cambia la cuenta elegida y la contraseña debe tener entre 12 y 1024 caracteres. La URI y la contraseña nunca deben compartirse en el chat.

Esta configuración es adecuada para una demostración. No ingreses datos tributarios personales reales sin una revisión de seguridad y de las reglas de negocio.

## 6. Demostración recomendada

1. Seleccionar un perfil y ingresar.
2. Mostrar el resumen, la persistencia y los datos almacenados.
3. Ir a Carga masiva.
4. Descargar la plantilla CSV.
5. Cargar el ejemplo mínimo incluido abajo.
6. Ejecutar la validación y explicar cada contador.
7. Abrir Mantenedor y aplicar filtros.
8. Mostrar el detalle e imprimir el reporte.
9. Exportar declaraciones.
10. Mostrar Auditoría y exportar la bitácora.

Ejemplo mínimo:

```csv
rut,periodo,monto
12.345.670-K,2028,12450000
12.345.671-8,2028,4850000
```

Para demostrar un rechazo, cambia el dígito verificador de uno de los RUT. La carga registra cada fila con su resultado y el mantenedor la muestra después de validarla.
