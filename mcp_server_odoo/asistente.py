"""Arranque del conector de la asistente de Iván: el freno va siempre puesto.

04/12/2026. Es el comando del Claude de Ana (`nomada-asistente-odoo`). Fuerza
ODOO_MCP_FRENO=asistente: el freno de backoffice, pero con las cuentas reservadas de
Iván abiertas. Cambiar la variable en Claude Desktop no quita el freno.
"""

import os


def main():
    os.environ["ODOO_MCP_FRENO"] = "asistente"
    from .__main__ import main as arrancar

    return arrancar()


if __name__ == "__main__":
    main()
