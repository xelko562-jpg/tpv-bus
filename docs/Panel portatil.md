# Panel portátil para Windows (piloto de una sola terminal)

1. Copie toda la carpeta Panel-Portatil al ordenador de destino.
2. Abra TPV-BUS-Panel.exe con doble clic.
3. **Primera vez:** la ventana pide crear el usuario administrador y una contraseña de 14 a 128 caracteres. Luego muestra un secreto TOTP y diez códigos de recuperación de un solo uso. Añada el secreto a una aplicación TOTP y guarde los códigos fuera del equipo. Pulse Enter cuando los haya guardado.
4. El navegador abrirá el panel local en http://127.0.0.1:8081. Inicie sesión con usuario, contraseña y el código de 6 dígitos.
5. Mantenga abierta la ventana del programa mientras usa el panel.
6. Para terminar, cierre esa ventana. La base queda en la carpeta database.

La cuenta se guarda fuera de la carpeta del programa, en `%APPDATA%\TPV-BUS\admin.json`, con permisos restringidos para el usuario de Windows. No se guarda la contraseña en texto claro. Si se pierde el acceso, use `python -m backend.recover_admin` con un código de recuperación desde el proyecto, o elimine ese archivo para volver a crear la cuenta (la base de datos no se borra).

El paquete incluye datos de demostración (12 paradas y 132 tarifas ficticias). Cada copia conserva su propia base de datos. Para trabajar desde varios ordenadores con los mismos datos se requiere un servidor central que todavía no está desplegado.

Use un ordenador Windows de 64 bits. No necesita instalar Python para ejecutar el archivo. Conserve juntos el ejecutable y las carpetas admin-web y database.
