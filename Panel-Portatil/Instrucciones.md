# Panel portátil para Windows (piloto de una sola terminal)

1. Copie toda la carpeta Panel-Portatil al ordenador de destino.
2. Abra TPV-BUS-Panel.exe con doble clic.
3. **Primera vez:** la ventana le pedirá crear el usuario administrador y una contraseña de 14 a 128 caracteres. Después mostrará un secreto TOTP y diez códigos de recuperación de un solo uso. Añada el secreto a una aplicación TOTP (Google Authenticator, Authy, Microsoft Authenticator, etc.) y guarde los códigos fuera del equipo. Pulse Enter cuando los haya guardado.
4. El navegador abrirá el panel local en http://127.0.0.1:8081. Inicie sesión con usuario, contraseña y el código de 6 dígitos de la aplicación TOTP.
5. Mantenga abierta la ventana del programa mientras usa el panel.
6. Para terminar, cierre esa ventana. La base queda en la carpeta database.

La cuenta y sus credenciales se guardan fuera de la carpeta del programa, en `%APPDATA%\TPV-BUS\admin.json`, protegidas para el usuario de Windows. No se guarda la contraseña en texto claro. Si se pierde el acceso, ejecute `python -m backend.recover_admin` desde el proyecto con un código de recuperación, o elimine ese archivo para volver a crear la cuenta (la base de datos no se borra).

El paquete incluye datos de demostración (paradas y tarifas ficticias). Cada copia conserva su propia base de datos. Para vender en modo real, cree primero una base sin `demo-catalog.json` y cargue paradas y tarifas oficiales en el panel.

Use un ordenador Windows de 64 bits. No necesita instalar Python para ejecutar el archivo. Conserve juntos el ejecutable y las carpetas admin-web y database.

Este panel está pensado para un solo equipo y una sola terminal PDA en el piloto. Para trabajar desde varios ordenadores con los mismos datos se requiere un servidor central (consulte docs/Despliegue.md).
