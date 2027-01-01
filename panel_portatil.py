"""Inicio del panel local portátil para Windows (piloto de una sola terminal)."""
import getpass
import sys
import threading
import webbrowser
from http.server import ThreadingHTTPServer

from backend import auth, setup_admin
from backend.app import Handler, initialize

PORT = 8081


def ensure_admin():
    try:
        auth.load_admin_config()
        return
    except auth.AuthenticationConfigurationError as exc:
        if "No existe la cuenta inicial" not in str(exc):
            raise
    print("TPV BUS - Configuracion inicial del panel")
    print("Cree la cuenta de administrador. Necesitara una aplicacion TOTP")
    print("(Google Authenticator, Authy, Microsoft Authenticator, etc.).")
    print()
    while True:
        try:
            username = auth.validate_username(input("Usuario administrador: ").strip())
            password = getpass.getpass("Contrasena nueva (14-128 caracteres): ")
            confirmation = getpass.getpass("Repita la contrasena: ")
            if password != confirmation:
                raise ValueError("Las contrasenas no coinciden")
            path, recovery_codes = setup_admin.write_admin_config(username, password)
            break
        except (ValueError, auth.AuthenticationConfigurationError, OSError) as exc:
            print("Error:", exc)
            if input("Intentar de nuevo? (s/N): ").strip().lower() != "s":
                raise SystemExit(1) from exc
    config = auth.load_admin_config(path)
    print()
    print("Cuenta creada. Configuracion guardada en:", path)
    print("Anada este secreto a su aplicacion TOTP:", config.totp_secret)
    print("Codigos de recuperacion de un solo uso (guardelos fuera del equipo):")
    for code in recovery_codes:
        print("  ", code)
    print()
    input("Pulse Enter cuando haya guardado el secreto y los codigos...")


def main():
    try:
        ensure_admin()
    except auth.AuthenticationConfigurationError as exc:
        print("Error de configuracion:", exc, file=sys.stderr)
        raise SystemExit(2) from exc
    try:
        initialize()
    except RuntimeError as exc:
        print("No se pudo preparar la base de datos:", exc, file=sys.stderr)
        raise SystemExit(2) from exc
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError as exc:
        print(
            "No se pudo abrir el puerto %d. Cierre otra copia del panel e intente de nuevo." % PORT,
            file=sys.stderr,
        )
        raise SystemExit(2) from exc
    server.is_https = False
    with server:
        url = "http://127.0.0.1:%d" % PORT
        print("TPV BUS - Panel local")
        print("Abrir:", url)
        print("Mantenga esta ventana abierta mientras utiliza el panel.")
        threading.Timer(1, lambda: webbrowser.open(url)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
