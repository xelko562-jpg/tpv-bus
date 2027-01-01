"""Render deployment templates with a real domain (no network access needed).

Usage:
    python deploy/preparar_despliegue.py admin.midominio.ec
    python deploy/preparar_despliegue.py admin.midominio.ec --out C:\\temp\\tpvbus-deploy
"""

import argparse
import re
import sys
from pathlib import Path

DOMAIN_PATTERN = re.compile(
    r"^(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$"
)
TEMPLATES = {
    "nginx/tpvbus.conf": "nginx/tpvbus.conf",
    "nginx/tpvbus-proxy.conf": "nginx/snippets/tpvbus-proxy.conf",
    "nginx/tpvbus-limits.conf": "nginx/conf.d/tpvbus-limits.conf",
    "tpvbus.env.example": "tpvbus.env.example",
    "backup.env.example": "backup.env.example",
    "systemd/tpvbus.service": "systemd/tpvbus.service",
    "systemd/tpvbus-backup.service": "systemd/tpvbus-backup.service",
    "systemd/tpvbus-backup.timer": "systemd/tpvbus-backup.timer",
}


def render_deployment(domain, output_dir, templates_dir=None):
    domain = (domain or "").strip().lower()
    if not DOMAIN_PATTERN.fullmatch(domain):
        raise ValueError("Dominio no válido; use un nombre como admin.midominio.ec")
    templates_dir = Path(templates_dir) if templates_dir else Path(__file__).resolve().parent
    output_dir = Path(output_dir).expanduser().resolve()
    written = []
    for source_name, target_name in TEMPLATES.items():
        source = templates_dir / source_name
        if not source.is_file():
            raise FileNotFoundError(f"No existe la plantilla: {source}")
        content = source.read_text(encoding="utf-8").replace("__DOMAIN__", domain)
        target = output_dir / target_name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        written.append(target)
    return written


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Genera los archivos de despliegue con el dominio real ya sustituido."
    )
    parser.add_argument("domain", nargs="?", help="Dominio público, p. ej. admin.midominio.ec")
    parser.add_argument("--out", help="Carpeta de salida (por defecto deploy/generado/<dominio>)")
    args = parser.parse_args(argv)
    if not args.domain:
        parser.print_help()
        return 2
    repo_root = Path(__file__).resolve().parents[1]
    domain = args.domain.strip().lower()
    output = Path(args.out) if args.out else repo_root / "deploy" / "generado" / domain
    try:
        written = render_deployment(domain, output)
    except (ValueError, OSError) as exc:
        print("Error:", exc, file=sys.stderr)
        return 1
    print("Archivos generados en:", output)
    for path in written:
        print(" -", path.relative_to(output))
    print()
    print("Siguientes pasos (ver docs/Despliegue.md):")
    print(" 1. Copie nginx/tpvbus.conf a /etc/nginx/sites-available/tpvbus.conf")
    print(" 2. Copie nginx/snippets/tpvbus-proxy.conf a /etc/nginx/snippets/tpvbus-proxy.conf")
    print(" 3. Copie nginx/conf.d/tpvbus-limits.conf a /etc/nginx/conf.d/tpvbus-limits.conf")
    print(" 4. Copie systemd/*.service y *.timer a /etc/systemd/system/")
    print(" 5. Configure /etc/tpvbus/tpvbus.env con TPV_ADMIN_CONFIG=/etc/tpvbus/admin.json")
    print(" 6. Cree la cuenta con: sudo -u tpvbus /opt/tpv-bus/.venv/bin/python -m backend.setup_admin")
    print(" 7. Emita el certificado con certbot y active nginx y tpvbus.service")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
