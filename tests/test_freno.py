"""Freno de Nómada (perfil backoffice) contra un Odoo simulado en memoria."""

import pytest

from mcp_server_odoo.freno import Freno, FrenoError

ALBA = 54

PARTNERS = {
    100: {"commercial_partner_id": [100, "Cliente normal"], "category_id": []},
    101: {"commercial_partner_id": [100, "Cliente normal"], "category_id": []},  # contacto hijo
    200: {"commercial_partner_id": [200, "Cecotec"], "category_id": [90]},  # reservada
    201: {"commercial_partner_id": [200, "Cecotec"], "category_id": []},  # hijo de reservada
    300: {"commercial_partner_id": [300, "Margen OK SL"], "category_id": [88]},
    789: {"commercial_partner_id": [789, "AEOL"], "category_id": []},
}
PEDIDOS = {
    1: {"name": "S1", "state": "draft", "user_id": [ALBA, "Alba"], "partner_id": [100, "x"], "order_line": [11]},
    2: {"name": "S2", "state": "sent", "user_id": [ALBA, "Alba"], "partner_id": [100, "x"], "order_line": []},
    3: {"name": "S3", "state": "draft", "user_id": [7, "Iván"], "partner_id": [100, "x"], "order_line": []},
    4: {"name": "S4", "state": "sale", "user_id": [ALBA, "Alba"], "partner_id": [100, "x"], "order_line": [11]},
    5: {"name": "S5", "state": "sale", "user_id": [7, "Iván"], "partner_id": [200, "Cecotec"], "order_line": [11]},
}
COMPRAS = {  # coste presupuestado de S4: 100 × 2,00 = 200 €
    31: {"name": "P31", "state": "draft", "user_id": [ALBA, "Alba"], "origin": "S4", "order_line": [41], "amount_untaxed": 150.0},
    32: {"name": "P32", "state": "purchase", "user_id": [ALBA, "Alba"], "origin": "S4", "order_line": [], "amount_untaxed": 30.0},
}
LINEAS_COMPRA = {41: {"product_qty": 100, "price_unit": 1.5, "display_type": False}}
LINEAS = {
    11: {"product_id": [500, "Taza"], "name": "Taza", "product_uom_qty": 100, "price_unit": 3.0,
         "purchase_price": 2.0, "discount": 0, "display_type": False, "sequence": 10},
}
EMAILS = {"ya@existe.com": {"id": 101, "name": "Ya", "display_name": "Ya existe", "commercial_partner_id": [100, "x"]},
          "cecotec@cecotec.es": {"id": 201, "name": "C", "display_name": "C", "commercial_partner_id": [200, "Cecotec"]}}


def rpc(model, method, args, kwargs):
    if model == "res.partner" and method == "read":
        return [dict(PARTNERS[i], id=i) for i in args[0] if i in PARTNERS]
    if model == "res.partner" and method == "search_read":
        campo, _, valor = args[0][0]
        if campo == "email" and valor in EMAILS:
            return [EMAILS[valor]]
        return []
    if model == "sale.order" and method == "search_read":
        nombre = args[0][0][2]
        return [dict(v, id=k) for k, v in PEDIDOS.items() if v["name"] == nombre]
    if model == "purchase.order" and method == "search_read":
        origen = args[0][0][2]
        return [{"id": k, "amount_untaxed": v["amount_untaxed"]} for k, v in COMPRAS.items() if v["origin"] == origen]
    if model == "purchase.order" and method == "read":
        return [dict(COMPRAS[i], id=i) for i in args[0] if i in COMPRAS]
    if model == "purchase.order.line" and method == "read":
        return [dict(LINEAS_COMPRA[i], id=i) for i in args[0]]
    if model == "sale.order" and method == "read":
        return [dict(PEDIDOS[i], id=i) for i in args[0] if i in PEDIDOS]
    if model == "sale.order.line" and method == "read":
        return [dict(LINEAS[i], id=i) for i in args[0]]
    if model == "ir.model" and method == "read":
        return [{"id": args[0][0], "model": {603: "crm.lead", 499: "sale.order", 1: "account.move"}[args[0][0]]}]
    if method == "search":
        return [1]
    if model == "crm.lead" and method == "read":
        return [{"id": i, "user_id": [ALBA if i == 1 else 7, "u"], "probability": 10, "active": True} for i in args[0]]
    if model == "mail.activity" and method == "read":
        return [{"id": i, "user_id": [ALBA if i == 1 else 7, "u"]} for i in args[0]]
    raise AssertionError(f"llamada inesperada {model}.{method}")


@pytest.fixture
def freno():
    return Freno("backoffice", lambda: ALBA, rpc)


def linea(**kw):
    base = {"product_id": 500, "name": "Taza blanca", "product_uom_qty": 100,
            "price_unit": 3.0, "purchase_price": 2.0}
    base.update(kw)
    return [0, 0, base]


def crear_so(freno, **vals):
    freno.comprobar("sale.order", "create", [vals], {})


# --- lo que SÍ puede -----------------------------------------------------------------

def test_lecturas_siempre(freno):
    for m in ("search_read", "read", "fields_get", "search_count", "check_access_rights"):
        freno.comprobar("account.move", m, [[]], {})


def test_presupuesto_bueno(freno):
    crear_so(freno, partner_id=101, order_line=[linea(), [0, 0, {"display_type": "line_section", "name": "Opción A"}]])


def test_presupuesto_envio_a_coste_no_cuenta_en_margen(freno):
    crear_so(freno, partner_id=100, order_line=[linea(), linea(product_id=30, name="Envío", product_uom_qty=1, price_unit=12, purchase_price=12)])


def test_presupuesto_tramos_cuenta_el_mayor(freno):
    # 3 tramos del mismo producto: 4.500 € el mayor, 9.000 € sumados → pasa
    crear_so(freno, partner_id=100, order_line=[
        linea(product_uom_qty=500, price_unit=3.0), linea(product_uom_qty=1000, price_unit=2.5),
        linea(product_uom_qty=1500, price_unit=3.0)])


def test_margen_ok_exento_de_suelo(freno):
    crear_so(freno, partner_id=300, order_line=[linea(price_unit=2.2)])


def test_aeol_suelo_18(freno):
    crear_so(freno, partner_id=789, order_line=[linea(price_unit=2.5)])  # 20 %


def test_corregir_su_borrador(freno):
    freno.comprobar("sale.order", "write", [[1], {"order_line": [[1, 11, {"price_unit": 3.2}], linea()], "note": "x"}], {})


def test_nota_interna(freno):
    freno.comprobar("mail.message", "create", [{"model": "crm.lead", "res_id": 5, "body": "Llamada", "message_type": "comment", "subtype_id": 2}], {})


def test_actividad_para_ivan(freno):
    freno.comprobar("mail.activity", "create", [{"res_model_id": 603, "res_id": 5, "summary": "Es de Iván", "user_id": 7}], {})


def test_lead_nuevo(freno):
    freno.comprobar("crm.lead", "create", [{"name": "Tazas 200", "email_from": "nuevo@x.com", "contact_name": "Ana"}], {})


def test_contacto_nuevo(freno):
    freno.comprobar("res.partner", "create", [{"name": "Nueva SL", "is_company": True, "email": "hola@nueva.es"}], {})


# --- lo que NO puede -----------------------------------------------------------------

@pytest.mark.parametrize("method", ["unlink", "load", "action_confirm", "action_quotation_send",
                                    "message_post", "copy", "action_feedback", "action_cancel"])
def test_metodos_prohibidos(freno, method):
    with pytest.raises(FrenoError):
        freno.comprobar("sale.order", method, [[1]], {})


@pytest.mark.parametrize("model", ["account.move", "purchase.order", "product.product", "res.users",
                                   "ir.config_parameter", "base.automation", "mail.template", "mail.mail"])
def test_modelos_prohibidos(freno, model):
    with pytest.raises(FrenoError):
        freno.comprobar(model, "create", [{"name": "x"}], {})
    with pytest.raises(FrenoError):
        freno.comprobar(model, "write", [[1], {"name": "x"}], {})


@pytest.mark.parametrize("partner", [200, 201])
def test_cuenta_reservada(freno, partner):
    with pytest.raises(FrenoError, match="reservada"):
        crear_so(freno, partner_id=partner, order_line=[linea()])


@pytest.mark.parametrize("campo,valor", [("state", "sale"), ("tag_ids", [[6, 0, [41]]]),
                                         ("require_signature", True), ("company_id", 2)])
def test_campos_prohibidos(freno, campo, valor):
    with pytest.raises(FrenoError):
        crear_so(freno, partner_id=100, order_line=[linea()], **{campo: valor})


def test_otro_comercial(freno):
    with pytest.raises(FrenoError, match="a tu nombre"):
        crear_so(freno, partner_id=100, user_id=7, order_line=[linea()])


def test_generico_merchandising(freno):
    with pytest.raises(FrenoError, match="genérico"):
        crear_so(freno, partner_id=100, order_line=[linea(product_id=74)])


def test_sin_coste(freno):
    with pytest.raises(FrenoError, match="purchase_price"):
        crear_so(freno, partner_id=100, order_line=[linea(purchase_price=0)])


def test_bajo_suelo(freno):
    with pytest.raises(FrenoError, match="suelo"):
        crear_so(freno, partner_id=100, order_line=[linea(price_unit=2.5)])  # 20 %


def test_suelo_23_por_encima_de_2500(freno):
    # 1.200 uds a 2,60 € = 3.120 € con coste 2 € → 23,1 %: pasa por encima de 2.500 €.
    crear_so(freno, partner_id=100, order_line=[linea(product_uom_qty=1200, price_unit=2.6)])
    # Mismo margen por debajo de 2.500 €: para (suelo del 25 %).
    with pytest.raises(FrenoError, match="25%"):
        crear_so(freno, partner_id=100, order_line=[linea(product_uom_qty=500, price_unit=2.6)])
    # Por encima de 2.500 € y al 22 %: para (suelo del 23 %).
    with pytest.raises(FrenoError, match="23%"):
        crear_so(freno, partner_id=100, order_line=[linea(product_uom_qty=1200, price_unit=2.56)])


def test_bajo_coste(freno):
    with pytest.raises(FrenoError, match="negativo"):
        crear_so(freno, partner_id=300, order_line=[linea(price_unit=1.9)])  # ni con Margen OK


def test_mas_de_5000(freno):
    with pytest.raises(FrenoError, match="Iván"):
        crear_so(freno, partner_id=100, order_line=[linea(product_uom_qty=1000, price_unit=3.0),
                                                     linea(product_id=501, name="Libreta", product_uom_qty=1000, price_unit=3.0)])


def test_linea_suelta(freno):
    with pytest.raises(FrenoError):
        freno.comprobar("sale.order.line", "create", [{"order_id": 1, "product_id": 500}], {})


@pytest.mark.parametrize("pedido", [2, 3])  # enviado · de Iván
def test_editar_ajeno_o_enviado(freno, pedido):
    with pytest.raises(FrenoError):
        freno.comprobar("sale.order", "write", [[pedido], {"note": "x"}], {})


def test_editar_linea_de_otro_pedido(freno):
    with pytest.raises(FrenoError):
        freno.comprobar("sale.order", "write", [[1], {"order_line": [[1, 999, {"price_unit": 9}]]}], {})


def test_editar_baja_margen(freno):
    with pytest.raises(FrenoError, match="suelo"):
        freno.comprobar("sale.order", "write", [[1], {"order_line": [[1, 11, {"price_unit": 2.4}]]}], {})


def test_vaciar_lineas(freno):
    with pytest.raises(FrenoError):
        freno.comprobar("sale.order", "write", [[1], {"order_line": [[5]]}], {})


def test_nota_que_seria_correo(freno):
    with pytest.raises(FrenoError, match="internas"):
        freno.comprobar("mail.message", "create", [{"model": "crm.lead", "res_id": 5, "body": "Hola", "message_type": "comment", "subtype_id": 1}], {})
    with pytest.raises(FrenoError):
        freno.comprobar("mail.message", "create", [{"model": "crm.lead", "res_id": 5, "body": "Hola", "message_type": "comment", "subtype_id": 2, "partner_ids": [[6, 0, [100]]]}], {})


def test_actividad_sin_modelo_o_en_factura(freno):
    with pytest.raises(FrenoError, match="res_model_id"):
        freno.comprobar("mail.activity", "create", [{"res_model": "crm.lead", "res_id": 5}], {})
    with pytest.raises(FrenoError):
        freno.comprobar("mail.activity", "create", [{"res_model_id": 1, "res_id": 5}], {})


def test_actividad_para_otro(freno):
    with pytest.raises(FrenoError):
        freno.comprobar("mail.activity", "create", [{"res_model_id": 603, "res_id": 5, "user_id": 18}], {})


def test_editar_actividad_ajena(freno):
    with pytest.raises(FrenoError):
        freno.comprobar("mail.activity", "write", [[2], {"note": "x"}], {})


def test_lead_con_etiqueta(freno):
    with pytest.raises(FrenoError, match="tag_ids"):
        freno.comprobar("crm.lead", "create", [{"name": "x", "tag_ids": [[6, 0, [15]]]}], {})


def test_lead_de_cuenta_reservada(freno):
    with pytest.raises(FrenoError, match="reservada"):
        freno.comprobar("crm.lead", "create", [{"name": "x", "email_from": "cecotec@cecotec.es"}], {})


def test_lead_ajeno_o_etapa(freno):
    with pytest.raises(FrenoError):
        freno.comprobar("crm.lead", "write", [[2], {"description": "x"}], {})
    with pytest.raises(FrenoError):
        freno.comprobar("crm.lead", "write", [[1], {"stage_id": 4}], {})


def test_contacto_duplicado(freno):
    with pytest.raises(FrenoError, match="101"):
        freno.comprobar("res.partner", "create", [{"name": "Ya", "email": "ya@existe.com"}], {})


def test_contacto_con_etiqueta(freno):
    with pytest.raises(FrenoError):
        freno.comprobar("res.partner", "create", [{"name": "x", "category_id": [[6, 0, [88]]]}], {})


def test_editar_contacto(freno):
    with pytest.raises(FrenoError):
        freno.comprobar("res.partner", "write", [[100], {"email": "x"}], {})


def test_create_en_lote(freno):
    with pytest.raises(FrenoError):
        freno.comprobar("sale.order", "create", [[{"partner_id": 100, "order_line": [linea()]},
                                                  {"partner_id": 200, "order_line": [linea()]}]], {})


# --- lanzar a proveedor ----------------------------------------------------------------

def lc(**kw):
    base = {"product_id": 35, "name": "Tarjetas 85×55", "product_qty": 100, "price_unit": 0.1, "date_planned": "2026-10-01 10:00:00"}
    base.update(kw)
    return [0, 0, base]


def compra(freno, **vals):
    freno.comprobar("purchase.order", "create", [vals], {})


def test_compra_buena(freno):
    compra(freno, partner_id=900, origin="S4", partner_ref="Truyol 123", order_line=[lc(price_unit=0.19)])  # 150+30+19 ≤ 210


def test_compra_pasa_coste(freno):
    with pytest.raises(FrenoError, match="coste presupuestado"):
        compra(freno, partner_id=900, origin="S4", order_line=[lc(price_unit=0.40)])  # 150+30+40 > 211


def test_compra_sin_origen_o_sin_confirmar(freno):
    with pytest.raises(FrenoError, match="origin"):
        compra(freno, partner_id=900, order_line=[lc()])
    with pytest.raises(FrenoError, match="no está confirmado"):
        compra(freno, partner_id=900, origin="S1", order_line=[lc()])
    with pytest.raises(FrenoError, match="no existe"):
        compra(freno, partner_id=900, origin="S999", order_line=[lc()])


def test_compra_cuenta_reservada(freno):
    with pytest.raises(FrenoError, match="reservada"):
        compra(freno, partner_id=900, origin="S5", order_line=[lc()])


@pytest.mark.parametrize("campo", ["state", "company_id", "picking_type_id", "currency_id"])
def test_compra_campos_prohibidos(freno, campo):
    with pytest.raises(FrenoError):
        compra(freno, partner_id=900, origin="S4", order_line=[lc()], **{campo: 1})


def test_compra_sin_lineas_o_sin_cantidad(freno):
    with pytest.raises(FrenoError):
        compra(freno, partner_id=900, origin="S4", order_line=[])
    with pytest.raises(FrenoError, match="cantidad"):
        compra(freno, partner_id=900, origin="S4", order_line=[lc(product_qty=0)])


def test_compra_corregir_borrador(freno):
    freno.comprobar("purchase.order", "write", [[31], {"order_line": [[1, 41, {"price_unit": 1.6}]], "partner_ref": "x"}], {})


def test_compra_corregir_pasa_coste(freno):
    with pytest.raises(FrenoError, match="coste presupuestado"):
        freno.comprobar("purchase.order", "write", [[31], {"order_line": [[1, 41, {"price_unit": 2.0}]]}], {})


def test_compra_confirmada_no_se_toca(freno):
    with pytest.raises(FrenoError, match="borrador"):
        freno.comprobar("purchase.order", "write", [[32], {"notes": "x"}], {})


@pytest.mark.parametrize("method", ["button_confirm", "action_rfq_send", "button_cancel", "unlink"])
def test_compra_metodos(freno, method):
    with pytest.raises(FrenoError):
        freno.comprobar("purchase.order", method, [[31]], {})


def test_nota_en_compra(freno):
    freno.comprobar("mail.message", "create", [{"model": "purchase.order", "res_id": 31, "body": "Subido a la web de Truyol", "message_type": "comment", "subtype_id": 2}], {})


def test_perfil_desconocido():
    with pytest.raises(ValueError):
        Freno("todo", lambda: ALBA, rpc)


# --- el freno se activa de verdad al arrancar -------------------------------------
# El 24/09/2026 se perdió la lectura de ODOO_MCP_FRENO en config.py y el conector de
# Alba arrancó sin freno durante tres semanas sin que fallara ninguna prueba.


def test_config_lee_odoo_mcp_freno(monkeypatch):
    from mcp_server_odoo.config import load_config

    monkeypatch.setenv("ODOO_URL", "https://odoo.example.com")
    monkeypatch.setenv("ODOO_API_KEY", "x")
    monkeypatch.setenv("ODOO_MCP_FRENO", "backoffice")
    assert load_config().freno == "backoffice"


def test_conexion_con_freno(monkeypatch):
    from mcp_server_odoo.config import load_config
    from mcp_server_odoo.odoo_connection import OdooConnection

    monkeypatch.setenv("ODOO_URL", "https://odoo.example.com")
    monkeypatch.setenv("ODOO_API_KEY", "x")
    monkeypatch.setenv("ODOO_MCP_FRENO", "backoffice")
    conn = OdooConnection(load_config())
    with pytest.raises(FrenoError):
        conn.execute_kw("crm.lead", "message_post", [[1]], {"body": "x"})


def test_backoffice_fuerza_el_freno(monkeypatch):
    import mcp_server_odoo.__main__ as arranque
    from mcp_server_odoo import backoffice
    from mcp_server_odoo.config import load_config

    monkeypatch.setenv("ODOO_URL", "https://odoo.example.com")
    monkeypatch.setenv("ODOO_API_KEY", "x")
    monkeypatch.delenv("ODOO_MCP_FRENO", raising=False)
    monkeypatch.setattr(arranque, "main", lambda: load_config().freno)
    assert backoffice.main() == "backoffice"


def test_con_freno_no_se_ofrece_enviar():
    from unittest.mock import Mock

    from mcp_server_odoo.tools import OdooToolHandler

    app = Mock()
    app.tool = Mock(side_effect=lambda **kw: (lambda f: f))
    OdooToolHandler(app, Mock(), Mock(), Mock(freno="backoffice"))
    quitadas = {c.args[0] for c in app.remove_tool.call_args_list}
    assert {"post_message", "send_quotation", "delete_record", "import_records"} <= quitadas


# --- perfil asistente (Ana, 04/12/2026): cuentas de Iván abiertas, lo demás igual ----


@pytest.fixture
def asistente():
    return Freno("asistente", lambda: ALBA, rpc)


@pytest.mark.parametrize("partner", [200, 201])
def test_asistente_presupuesta_cuenta_reservada(asistente, partner):
    crear_so(asistente, partner_id=partner, order_line=[linea()])


def test_asistente_lead_de_cuenta_reservada(asistente):
    asistente.comprobar("crm.lead", "create", [{"name": "x", "email_from": "cecotec@cecotec.es"}], {})


def test_asistente_compra_cuenta_reservada(asistente):
    compra(asistente, partner_id=900, origin="S5", order_line=[lc()])


def test_asistente_sigue_sin_confirmar_ni_borrar(asistente):
    with pytest.raises(FrenoError):
        asistente.comprobar("sale.order", "action_confirm", [[1]], {})
    with pytest.raises(FrenoError):
        asistente.comprobar("sale.order", "unlink", [[1]], {})


def test_asistente_fuerza_el_freno(monkeypatch):
    import mcp_server_odoo.__main__ as arranque
    from mcp_server_odoo import asistente as arranque_asistente
    from mcp_server_odoo.config import load_config

    monkeypatch.setenv("ODOO_URL", "https://odoo.example.com")
    monkeypatch.setenv("ODOO_API_KEY", "x")
    monkeypatch.delenv("ODOO_MCP_FRENO", raising=False)
    monkeypatch.setattr(arranque, "main", lambda: load_config().freno)
    assert arranque_asistente.main() == "asistente"
