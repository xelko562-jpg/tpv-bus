# TPV BUS – Cooperativa 22 de Julio

Sistema de boletería para Ecuador. El servidor local utiliza SQLite y Python 3; la aplicación Android está escrita en Kotlin y Compose. La moneda se almacena en centavos de USD.

**Alcance actual del piloto:** un solo administrador, un solo equipo con el panel y una sola terminal PDA. Las cuentas multiusuario con roles y las cuentas/PIN de conductor quedan para una ampliación posterior.

## Panel administrativo

Para trabajar localmente, ejecute `python -m backend.setup_admin`, use **Iniciar panel.cmd** y abra http://127.0.0.1:8080. El asistente crea contraseña scrypt, secreto TOTP y códigos de recuperación; guarda los verificadores fuera del proyecto y muestra los factores una sola vez. Si existe una cuenta de la Fase 1, active MFA con `python -m backend.setup_admin --upgrade-mfa`.

Para una PC Windows sin Python use la carpeta **Panel-Portatil**: el ejecutable `TPV-BUS-Panel.exe` abre el panel en http://127.0.0.1:8081, pide crear la cuenta en la primera ejecución y conserva la base en `Panel-Portatil\database`. Consulte [docs/Panel portatil.md](docs/Panel%20portatil.md).

El panel local no es el panel público. El paquete de despliegue, proxy HTTPS, copias cifradas y dependencias externas se describen en [docs/Despliegue.md](docs/Despliegue.md). No se ha registrado un dominio ni desplegado un servidor.

## Copias y pruebas

Haga doble clic en **Crear copia.cmd** para guardar una copia local en backups. Para copias cifradas externas y verificación/restauración use `backend.backup` (ver [docs/Despliegue.md](docs/Despliegue.md)). Para ejecutar las pruebas desde la carpeta del proyecto use `python -m unittest discover -s tests -v`.

## Android

La app está en `android-app` (SDK 35, Java 17, Gradle 8.9). El APK de depuración se genera con `:app:assembleDebug`. El **APK release firmado** de esta versión (0.3.0-piloto) está en `android-app/TPV-BUS-release-firmado.apk`; la clave de firma se guarda fuera del proyecto en `%USERPROFILE%\Documents\TPV-BUS-keys` y no debe perderse ni subirse al repositorio. Para regenerarlo use `android-app\compilar-release.ps1`; para crear otra clave, `android-app\crear-keystore.ps1`.

Antes de vender, registre la terminal en el panel y copie su ID y secreto de un solo uso en Ajustes; el secreto queda cifrado con Android Keystore. Configure conductor, bus y URL HTTPS. El terminal necesita conectarse inicialmente para descargar catálogo y reservar numeración. Después conserva ventas y cierres localmente, y reintenta sincronizar cuando hay conexión.

El adaptador SUNMI está integrado, pero la impresión física, el modelo exacto del terminal y el comportamiento en el dispositivo real no se han validado todavía. La URL QR debe apuntar al servidor real.
