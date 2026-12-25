"""
Tests sobre src/pairs.py — la unica fuente de verdad de pares.

Verifica que el registro carga correctamente desde config/pairs.yaml y que
las funciones de consulta (whitelist, approved, is_blacklisted) devuelven
exactamente lo que esta en el YAML, sin agregados ni omisiones.
"""

from src import pairs


def test_whitelist_no_vacia():
    """La whitelist tiene que tener al menos un par para que el bot opere."""
    wl = pairs.whitelist()
    assert len(wl) > 0, "Whitelist vacia: el bot no operaria nada"


def test_approved_es_superconjunto_de_whitelist():
    """La whitelist es un subconjunto de approved (todo whitelisted debe estar aprobado).

    Si esto falla significa que en config/pairs.yaml se whitelisteo un par que no
    paso el filtro de calidad. Riesgo: operar en pares con poco historial."""
    wl = set(pairs.whitelist())
    appr = set(pairs.approved())
    diff = wl - appr
    assert diff == set(), (
        f"Pares en whitelist pero no en approved: {diff}. "
        "Cualquier par operado debe haber pasado el filtro de calidad."
    )


def test_aria_siren_river_estan_blacklisteados():
    """Casos confirmados de manipulacion (CLAUDE.md). NUNCA pueden volver."""
    bl = pairs.permanent_blacklist()
    assert "ARIA" in bl, "ARIA debe estar en blacklist (colapso -80% del 14/04)"
    assert "SIREN" in bl, "SIREN debe estar en blacklist (pump-and-dump confirmado)"
    assert "RIVER" in bl, "RIVER debe estar en blacklist (whale 30-40% supply)"


def test_is_blacklisted_para_simbolos_completos():
    """is_blacklisted recibe un simbolo completo (ej "ARIA/USDT:USDT") y debe
    extraer la base correctamente."""
    assert pairs.is_blacklisted("ARIA/USDT:USDT") is True
    assert pairs.is_blacklisted("SIREN/USDT:USDT") is True
    assert pairs.is_blacklisted("RIVER/USDT:USDT") is True


def test_is_blacklisted_falso_para_pares_legitimos():
    """Pares aprobados nunca deben caer como blacklisteados."""
    assert pairs.is_blacklisted("BTC/USDT:USDT") is False
    assert pairs.is_blacklisted("ETH/USDT:USDT") is False
    assert pairs.is_blacklisted("AAVE/USDT:USDT") is False


def test_is_blacklisted_para_no_crypto():
    """Tokenized stocks/forex/commodities tambien son blacklist (NON_CRYPTO_BASES)."""
    assert pairs.is_blacklisted("TSLA/USDT:USDT") is True  # stock tokenizado
    assert pairs.is_blacklisted("PAXG/USDT:USDT") is True  # gold-backed
    assert pairs.is_blacklisted("XAU/USDT:USDT") is True   # gold


def test_min_history_years_es_razonable():
    """El threshold de historia minima debe ser >= 2 anios. Menos seria muy laxo."""
    assert pairs.min_history_years() >= 2


def test_blacklist_no_overlap_con_whitelist():
    """Sanity check: ningun par de la whitelist debe estar simultaneamente en blacklist.
    Esto solo podria pasar si se desincronizan las listas — un test es la red de
    seguridad para que no ocurra."""
    wl_bases = {s.split("/")[0] for s in pairs.whitelist()}
    bl = pairs.permanent_blacklist()
    overlap = wl_bases & bl
    assert overlap == set(), f"Pares en whitelist Y blacklist: {overlap}"


def test_reload_funciona():
    """pairs.reload() debe limpiar el cache. Verificamos que no rompe."""
    wl_before = pairs.whitelist()
    pairs.reload()
    wl_after = pairs.whitelist()
    assert wl_before == wl_after, "El reload no debe cambiar el resultado si el YAML no cambio"
