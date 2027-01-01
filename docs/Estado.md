# Estado y límites

## Administración

El panel requiere contraseña scrypt y TOTP. En el servidor, ejecute `python -m backend.setup_admin` en una consola local para crear la primera cuenta. El asistente muestra una vez el secreto TOTP y diez códigos de recuperación; almacene estos factores fuera del servidor. Para una configuración heredada use `python -m backend.setup_admin --upgrade-mfa`. Para rotar credenciales con un código de recuperación, ejecute `python -m backend.recover_admin` localmente. No hay credenciales predeterminadas.

El panel usa sesiones de servidor con cookie `HttpOnly`, `Secure` y `SameSite=Strict`; las mutaciones requieren CSRF y mismo origen. Las lecturas administrativas, operaciones, terminales y actividad requieren sesión. Las respuestas HTML envían `Content-Security-Policy` estricta, `X-Frame-Options: DENY` y `Referrer-Policy: no-referrer`; el script de verificación QR se sirve como archivo externo (`verify.js`).

El servidor escucha en loopback por defecto. Para enlazarlo fuera de loopback es obligatorio configurar `TPV_TLS_CERT` y `TPV_TLS_KEY`. No exponer el servicio local a Internet.

Correcciones de robustez aplicadas en esta fase: validación estricta de booleanos y de paradas existentes, control de errores de base de datos en lecturas, rechazo de JSON inválido, unicidad de cierres por bus/conductor/día (con índice único) y registro de la venta anulada en la actividad. `database/schema.sql` ya incluye las columnas de terminal en `sales`, de modo que una base creada desde el esquema no exige migración.

## Panel portátil

`Panel-Portatil` se sincronizó con el panel web actual (incluido `verify.js`) y el esquema vigente. `TPV-BUS-Panel.exe` se recompiló con PyInstaller y, en la primera ejecución, ofrece crear la cuenta de administrador (usuario, contraseña, secreto TOTP y códigos de recuperación) antes de abrir http://127.0.0.1:8081. La base demo se regeneró limpia con 12 paradas y 132 tarifas de demostración. Está pensado para una sola PC y una sola terminal en el piloto.

## Terminal Android y sincronización

El administrador crea credenciales aleatorias por terminal desde **Terminales**. El servidor guarda solo un hash scrypt; el secreto se muestra una sola vez y puede revocarse. La APK guarda el secreto cifrado con Android Keystore y usa HTTPS y rutas autenticadas para sync, heartbeat, cierres y reservas de números. Las rutas legacy anónimas `/api/sync`, `/api/heartbeat` y `/api/close` continúan respondiendo 401.

El terminal reserva bloques de 1.000 números para cada uno de los próximos siete días. El servidor no vuelve a entregar un bloque reservado, aplica unicidad por terminal/fecha/número y rechaza conflictos sin borrar la venta local. Las ventas usan además una referencia única terminal+UUID. Si se agotan los números sin conexión, la venta se pausa hasta renovar una reserva.

Versión 0.3.0-piloto: se añadió configuración de firma release con keystore externo, se desactivaron las copias automáticas de Android (`allowBackup=false`) y el tráfico en claro (`usesCleartextTraffic=false`), el secreto de terminal ya no se conserva en el estado guardado de la actividad y las sincronizaciones manuales usan trabajo único para no acumularse. El APK firmado está en `android-app/TPV-BUS-release-firmado.apk` (esquema v2; SHA-256 del certificado `a9ad53c156a1906b03acc9554434aa9b3de50931945e3180650e05bc041adcad`). La clave está en `%USERPROFILE%\Documents\TPV-BUS-keys` y es responsabilidad del propietario custodiarla.

El catálogo de solo lectura y la ruta pública de verificación QR permanecen disponibles. La verificación QR conserva el comportamiento y los datos de respuesta anteriores.

## Límites aún pendientes antes de uso comercial

El APK release ya está firmado, pero no se ha probado en el terminal físico ni se ha confirmado la salida real del papel. El conductor sigue identificándose mediante nombre configurado localmente; no hay cuentas/PIN de conductor (pendiente para la ampliación). El dispositivo debe estar online al menos para enrolar, descargar datos y obtener reservas.

No se han cargado paradas, tarifas ni autobús oficiales. El servidor no está desplegado; no existe aún URL pública ni certificado emitido. Copias cifradas `age` y transferencia `rclone` están preparadas, pero requieren configurar un destino remoto y claves del operador. El panel tiene un rol administrativo único; no hay RBAC multiusuario ni multi-terminal operativa, por decisión de alcance del piloto. Consulte [Despliegue](Despliegue.md) antes de exponerlo.
