# Manual de uso

## Panel administrativo

En local, cree el primer administrador con `python -m backend.setup_admin`, añada el secreto TOTP a una aplicación autenticadora y guarde los códigos de recuperación fuera del servidor. Después ejecute **Iniciar panel.cmd** y abra http://127.0.0.1:8080. En despliegue público, use la dirección real asignada tras configurar el dominio y HTTPS (instrucciones en `docs/Despliegue.md`).

En **Paradas** y **Tarifas**, cargue únicamente datos oficiales. **Terminales** genera credenciales de un solo uso y permite revocar. **Ventas**, **Cierres de caja**, **Actividad** y **Resumen** muestran las operaciones registradas. El panel no debe exponerse directamente desde el puerto interno 8080.

### Panel portátil (Windows, sin Python)

1. Copie la carpeta `Panel-Portatil` al ordenador de destino y abra `TPV-BUS-Panel.exe`.
2. La primera vez, cree el usuario administrador y la contraseña (14-128 caracteres). Anote el secreto TOTP y los códigos de recuperación que se muestran una sola vez.
3. El navegador abrirá http://127.0.0.1:8081. Inicie sesión con usuario, contraseña y código TOTP.
4. Mantenga la ventana abierta mientras usa el panel. La base de datos está en `Panel-Portatil\database\tpv.sqlite3`.

El panel portátil es para una sola PC y una sola terminal en el piloto. No se conecta automáticamente con el panel del proyecto ni con un servidor central.

## Terminal Android

El APK release firmado se encuentra en `android-app/TPV-BUS-release-firmado.apk` (versión 0.3.0-piloto). El APK de depuración está en `android-app/TPV-BUS-debug.apk`; no use la versión de depuración para vender.

Primero registre la terminal y su autobús en el panel. Copie su ID y secreto (se muestra una sola vez) a **Ajustes**, junto con el nombre de conductor y la URL HTTPS. Con conexión, pulse **Guardar y sincronizar**. La app descarga el catálogo y reserva numeración para los próximos siete días.

Seleccione subida y bajada, compruebe la tarifa e introduzca el efectivo recibido. Al cobrar, la aplicación guarda la venta localmente antes de solicitar impresión. **Historial** permite reimprimir la misma venta/QR; **Caja** registra el efectivo declarado. La cola se sincroniza al recuperar la conexión y las ventas no se eliminan por errores de red.

La integración SUNMI está incluida, pero el modelo exacto y la impresión física deben comprobarse en el dispositivo real. El estado «enviado al servicio» no confirma que el papel haya salido.

## Alcance actual

La URL pública y el HTTPS no están desplegados ni comprobados. No use el piloto para cobrar en producción hasta validar hosting, datos oficiales, conductor, dispositivo y papel impreso. Un QR de venta pendiente no puede consultarse públicamente hasta sincronizar. El piloto está pensado para un solo administrador y una sola terminal PDA; las cuentas de conductor con PIN y los roles multiusuario quedan pendientes para una ampliación.
