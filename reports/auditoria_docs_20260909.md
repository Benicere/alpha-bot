# Auditoría de documentación — 09/09/2026

Revisión de los 31 documentos versionados del proyecto, verificando cada
afirmación de estado **contra la realidad** (pytest, el código, el VPS por SSH)
antes de tocar nada. Se prohibió corregir de memoria: cada hallazgo dice con qué
se verificó.

---

## Clasificación por rol

**VIVOS (12)** — describen el estado actual y deben estar al día:
`CLAUDE.md`, `ROADMAP.md` (mixto: "Pendiente" vivo, "Hecho" histórico),
`README.md`, `README.es.md`, `README_SHOWCASE.md`, `De_Claude_Para_Claude.md`,
`tools/README.md`, `tests/health/README.md`, `tests/stress/README.md`,
`web/README.md`, `docs/guia_alpha_bot.tex`, `migrations/data/README.md`.

**REGLAS (2)** — cambian solo por decisión explícita:
`ARCHITECTURE.md`, `docs/STYLE_GUIDE_TEX.md`.

**HISTÓRICOS (17) — NO SE TOCAN**: `Alternativas/*` (7), `patio_de_recreo/HALLAZGO.md`,
`reports/experimentos/*` (4), `reports/sweep_summary.md`, `reports/split_comparison.md`,
`afuera/*` (3).

> **Por qué son intocables.** Varios son criterios de muerte **firmados antes de
> ver un solo resultado**. Su valor está en congelar lo que se sabía en una fecha:
> "actualizarles" los números destruiría exactamente lo que los hace evidencia.
> Un número viejo dentro de una entrada fechada no es un error, es un registro.

Fuera de alcance: `examen_proyecto.tex` y `.pytest_cache/README.md`, ninguno
versionado (verificado con `git ls-files`).

---

## Hallazgos

| # | Dónde | Dice | La realidad | Verificado con |
|---|---|---|---|---|
| 1 | `README.md:1051` | "Suite de tests (244 tests al 02/09/2026)" | **323** (227 health + 39 stress + 57 raíz) | `pytest -q --co` |
| 2 | `tools/README.md` | no menciona `simlab.py` ni `verificar_backup.py` | ambos existen | `ls tools/**/*.py` |
| 3 | **todos los vivos** | `afuera/` no aparece en ninguno (0 menciones) | existe: ~1.700 corridas, 5 agentes, el único hallazgo vivo | `grep -c 'afuera/'` |
| 4 | `README.md:864` | criterios de go-live "30 trades, PF > 1.3, edge > 0.5%" | son de la estrategia MUERTA; el trend no tiene trades con PF | `grep`, CLAUDE.md:829 |
| 5 | `CLAUDE.md:21` | "Equity $1041,59 (+4,2%)" al 02/09 | **$1.066,60 (+6,66%)**, 14 órdenes, caída 2,05% | `tools.ops.status` en el VPS |
| 6 | `tests/*/README.md` | índices sin los archivos nuevos | 31 archivos `test_*.py` | `ls tests/**/test_*.py` |
| 7 | vivos | no documentan: hook de pre-commit, ruff, mypy, Mandamiento 13, `db.fetch_required()`, `deploy_vps.ps1`, `status.py` reparado | todos existen | `ls`, `grep` en `ARCHITECTURE.md` y `src/db.py` |

### Lo que YA estaba bien (verificado, sin cambios)

- El **swap** quedó documentado el mismo día en `ROADMAP.md`, `CLAUDE.md` y el
  `.tex` (`sec:swap-vps`).
- El **bug latente de `src/ml/features.py`** ya figura como arreglado en CLAUDE.md.
- `migrations/data/README.md` describe un procedimiento atemporal: nada que
  actualizar.
- Los 17 históricos tienen números viejos **a propósito**. No se tocan.

### El hallazgo que más pesa

**El #3.** Un mes de trabajo —la exploración fuera de cripto, los cinco frentes
en paralelo, y la única combinación que sobrevivió a ~1.700 pruebas— es invisible
para cualquiera que abra `CLAUDE.md` o `README.md`. Una sesión futura de Claude
podría proponer explorar momentum multi-activo sin enterarse de que ya se hizo,
con veredicto y con datos.

### El más sutil

**El #4.** El README le ofrece a un tercero una lista de criterios para pasar a
dinero real que corresponde a una estrategia muerta en junio. CLAUDE.md ya aclara
que no aplican; el README todavía no.
