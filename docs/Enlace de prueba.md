# Enlace local de demostración

El enlace conecta el emulador `tpv-test` con el panel de este ordenador. Solo transmite ventas y cierres marcados como demostración: el puente escribe directamente en la base local del panel y nunca acepta registros reales.

1. Arranque el emulador `tpv-test` (AVD en `android-app\.tools\avd`) y abra el panel local en http://127.0.0.1:8080.
2. Inicie **Iniciar enlace de prueba.cmd** si el enlace no está funcionando.
3. Instale y abra la APK en el emulador. En **Ajustes** deje vacía la dirección del servidor, configure un conductor y un autobús de prueba, pulse **Guardar y sincronizar** y mantenga activado **Enlace local de prueba con el emulador**.
4. En **Venta**, elija parada de subida y de bajada, introduzca el efectivo y pulse **Cobrar y preparar boleto**. En modo demostración con el enlace activo no se necesitan ID, secreto de terminal ni reserva de numeración: la app usa una numeración local de prueba.
5. Espere unos segundos y consulte **Ventas** en el panel. El historial de Android indicará **Prueba sincronizada**.
6. En **Caja**, introduzca el efectivo declarado y pulse **Registrar cierre**; el cierre aparece en **Cierres de caja** del panel.

El intercambio funciona mientras la pantalla de la aplicación esté abierta. Las ventas se conservan en el dispositivo si el enlace se detiene. El diálogo de impresión de Android no confirma que un papel haya salido: la impresión SUNMI real solo se valida en el terminal físico. Para un TPV físico o el funcionamiento por Internet se necesita un servidor accesible con HTTPS y una terminal registrada en el panel; este enlace de emulador no cubre ese escenario.
