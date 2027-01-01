# Despliegue público y operación

## Estado

El despliegue no se ha ejecutado. No existe una URL pública verificada y `__DOMAIN__` en los archivos de Nginx es solo un marcador. No se ha comprado un dominio, contratado un servidor ni cargado datos de ventas.

## Opción económica propuesta

- VPS Ubuntu LTS de 2 GB RAM/1 vCPU en DigitalOcean, región Atlanta (`ATL1`) como primera opción de latencia para Ecuador. La tarifa pública consultada para el plan Basic de 2 GB es USD 12/mes; el precio final, impuestos, IPv4, snapshots y backup remoto deben confirmarse en el checkout. Fuentes: [precios DigitalOcean](https://www.digitalocean.com/pricing/droplets) y [regiones](https://docs.digitalocean.com/platform/regional-availability/).
- Usar un dominio propio existente o registrar uno. Cloudflare Registrar publica precio a costo, pero el TLD y precio exacto se deben revisar antes de comprar: [Cloudflare Registrar](https://www.cloudflare.com/domains/). `admin.tpvbus.com` no se ha comprobado ni registrado.
- Nginx termina TLS; Let's Encrypt emite certificados sin costo, sujetos a validación DNS/HTTP: [documentación Let's Encrypt](https://letsencrypt.org/docs/).
- El almacenamiento remoto de copias es un costo aparte y depende del proveedor/retención escogidos. No se ha configurado.

No se debe incurrir en estos gastos sin aprobación explícita. El acceso a la cuenta del proveedor, dominio, DNS y método de pago es imprescindible para publicar y comprobar la URL.

## Topología preparada

Internet → Nginx HTTPS :443 → backend Python en `127.0.0.1:8080` → SQLite bajo `/var/lib/tpvbus`. Solo se deben abrir públicamente 80/443 y SSH restringido. No publicar el puerto 8080 ni SQLite.

Archivos de plantilla:

- `deploy/tpvbus.env.example`
- `deploy/nginx/tpvbus.conf`, `tpvbus-limits.conf`, `tpvbus-proxy.conf`
- `deploy/systemd/tpvbus.service`
- `deploy/backup.env.example`
- `deploy/systemd/tpvbus-backup.service` y `.timer`

Genere los archivos con el dominio ya registrado sin editar las plantillas a mano:

```
python deploy/preparar_despliegue.py admin.midominio.ec
```

El comando valida el dominio, sustituye `__DOMAIN__` en Nginx y crea una carpeta `deploy/generado/admin.midominio.ec/` (ignorada por Git) con la estructura lista para copiar al servidor: `nginx/tpvbus.conf`, `nginx/snippets/tpvbus-proxy.conf`, `nginx/conf.d/tpvbus-limits.conf`, `tpvbus.env.example`, `backup.env.example` y `systemd/*`. También puede indicar otra salida con `--out`. Copie el fragmento de proxy a `/etc/nginx/snippets/tpvbus-proxy.conf` y el límite de login a `/etc/nginx/conf.d/`. Configure `TPV_TRUST_PROXY=1` solo con el backend enlazado a loopback y el proxy local configurado para sobrescribir `X-Real-IP` y `X-Forwarded-Proto`.

## Preparación del servidor

1. Cree una VPS con Ubuntu LTS, active firewall del proveedor y permita solo SSH restringido y TCP 80/443. Aplique actualizaciones del sistema. Cree usuario `tpvbus` sin login SSH y directorios `/opt/tpv-bus`, `/etc/tpvbus` y `/var/lib/tpvbus` con permisos mínimos.
2. Copie una versión revisada del proyecto a `/opt/tpv-bus`; no copie `.tools`, `.gradle`, emuladores ni carpetas `backups`. Cree un entorno Python 3.11+ y no instale paquetes externos para el backend.
3. Copie `deploy/tpvbus.env.example` a `/etc/tpvbus/tpvbus.env`. Proteja el archivo y configure la ruta de base de datos. Instale el servicio systemd; manténgalo detenido hasta crear el administrador.
4. Cree la cuenta desde consola local del servidor como usuario `tpvbus`: `python -m backend.setup_admin`. Guarde el secreto TOTP y códigos de recuperación fuera del servidor. Si migra la configuración anterior, use `python -m backend.setup_admin --upgrade-mfa`.
5. Si se usa una base preexistente, detenga el servicio, cree y restaure/verifique una copia externa cifrada y solo entonces habilite `TPV_ALLOW_SCHEMA_MIGRATION=1` durante el arranque de migración. El cambio añade columnas/tablas e índices; no borra filas. Quite la variable al terminar. Una base nueva no requiere esta autorización.
6. Configure DNS `A`/`AAAA` con la IP de la VPS. Instale Nginx y Certbot, configure el dominio real y emita el certificado. Compruebe `nginx -t`, active el servicio backend y Nginx.
7. Desde una red externa, compruebe HTTPS, redirección HTTP→HTTPS, inicio con contraseña+TOTP, sesión, CSRF, catálogo público y verificación QR. Confirme que `:8080` no responde desde Internet.
8. En el panel, cargue paradas, tarifas, conductor operativo y bus oficiales; cree la terminal y guarde su secreto en un gestor seguro.

No reutilice automáticamente la base local del ordenador como base de producción. Si contiene ventas que deban migrarse, acuerde una ventana de corte y prepare/verifique una copia consistente antes de cualquier transferencia. Esta migración no está ejecutada.

## Copias externas cifradas

El generador `python -m backend.backup` usa `sqlite3.Connection.backup()` para crear una instantánea coherente, valida `PRAGMA integrity_check`, la cifra con `age` y la envía con `rclone`. No guarda el contenido en claro como archivo de respaldo. Requiere `age`, `rclone`, `TPV_BACKUP_RECIPIENT` (clave pública) y `TPV_BACKUP_REMOTE` (destino remoto). Configure `RCLONE_CONFIG` con permisos restringidos; no guarde claves en el repositorio.

Genere la identidad `age` fuera del servidor y mantenga la clave privada fuera del destino remoto. Ejemplo en el equipo del operador:

```
age-keygen -o tpvbus-identity.txt
age-keygen -y tpvbus-identity.txt        # muestra la clave pública (age1...)
rclone config                            # cree un remoto, p. ej. "remote"
```

Guarde `tpvbus-identity.txt` fuera del servidor y del repositorio. En el servidor copie la clave pública a `TPV_BACKUP_RECIPIENT`, el destino a `TPV_BACKUP_REMOTE` (`remote:tpvbus-production`), configure `RCLONE_CONFIG=/etc/tpvbus/rclone.conf` con permisos restringidos y verifique que `age` y `rclone` están instalados en el PATH. Configure `deploy/backup.env.example` en `/etc/tpvbus/backup.env`, instale el servicio y timer systemd y revise los fallos con `journalctl -u tpvbus-backup`. La copia no queda verificada externamente hasta que un operador configure destino y claves y pruebe una restauración. `backend.backup` avisa con un mensaje claro si falta `age` o `rclone`.

Verificación y recuperación (el archivo de salida nunca sobrescribe uno existente):

1. Descargue una copia y su `.sha256` desde el remoto. Verifique solo el hash:
   `python -m backend.backup --verify tpvbus-AAAAMMDDTHHMMSSZ.sqlite3.age`
2. Descifre a un archivo nuevo y valide `PRAGMA integrity_check` en un solo paso:
   `python -m backend.backup --verify tpvbus-AAAAMMDDTHHMMSSZ.sqlite3.age --identity tpvbus-identity.txt --output /tmp/restaurada.sqlite3`
3. Revise la fecha y las ventas del archivo restaurado antes de restaurar.
4. Detenga el servicio y conserve el archivo actual; restaure solo con autorización operativa y tras verificar que la copia es la correcta.

No sobrescriba la base productiva como parte de una comprobación.

## Puesta en marcha Android

La versión 0.3.0-piloto ya tiene APK release firmado: `android-app/TPV-BUS-release-firmado.apk` (esquemas v2; SHA-256 del certificado `a9ad53c156a1906b03acc9554434aa9b3de50931945e3180650e05bc041adcad`). La clave release se creó fuera del proyecto con `android-app\crear-keystore.ps1` en `%USERPROFILE%\Documents\TPV-BUS-keys` (`tpvbus-release.jks` y `keystore.properties`), protegida con permisos del usuario y con una contraseña aleatoria. **Custodie una copia de ambos archivos y de la contraseña en un lugar seguro**: si se pierde la clave no se podrán publicar actualizaciones con la misma firma. Nunca copie esos archivos al repositorio. Para recompilar:

```
powershell -ExecutionPolicy Bypass -File android-app\compilar-release.ps1
```

El script toma la configuración de `keystore.properties` (o de la ruta indicada en la variable `TPV_KEYSTORE_PROPERTIES`) y deja el APK en `android-app\TPV-BUS-release-firmado.apk`. El APK de depuración (`android-app\TPV-BUS-debug.apk`) sigue disponible solo para pruebas.

La app requiere una URL HTTPS real, catálogo oficial y secreto de terminal creado en el panel. Se debe confirmar en el dispositivo físico que la impresora SUNMI concreta acepta el adaptador y que el QR se lee desde papel. El piloto actual cubre un solo administrador y una sola terminal PDA; no incluye roles multiusuario ni cuentas/PIN de conductor.

## Bloqueos externos

- Dominio registrado o autorización para usar un subdominio existente.
- Cuenta de VPS, región, tarjeta/presupuesto aprobado y acceso SSH/DNS.
- Cuenta o destino de almacenamiento remoto y clave pública `age`.
- Logotipo/nombres/rutas/tarifas oficiales y conductor autorizado.
- Marca/modelo exacto de terminal, firmware Android y prueba física de impresión.
- Custodia de la clave release ya generada (copia de seguridad fuera del equipo) y política de distribución del APK.
