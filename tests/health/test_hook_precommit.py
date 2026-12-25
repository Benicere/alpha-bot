"""El hook de pre-commit tiene que abortar cuando los tests fallan.

Por qué existe (21/11/2026): desde que se creó el hook (09/09/2026) la línea era
`if ! pytest ... | tail -15`. En sh, el resultado de una tubería es el del último
comando, y `tail` siempre termina bien: el hook imprimía los tests rojos y dejaba
pasar el commit igual. Nadie lo notó porque la suite estaba en verde.

Estos tests corren el hook DE VERDAD, con un Python falso que hace de pytest, en
una carpeta temporal: uno que falla tiene que frenar el commit y uno que pasa no.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[2] / "scripts" / "hooks" / "pre-commit"


def _sh() -> str:
    sh = shutil.which("sh")
    if sh is None:
        git = shutil.which("git")
        if git:
            candidato = Path(git).resolve().parents[1] / "bin" / "sh.exe"
            if candidato.exists():
                sh = str(candidato)
    if sh is None:
        pytest.skip("no hay sh para correr el hook")
    return sh


def _correr_hook(tmp_path: Path, codigo_pytest: int) -> subprocess.CompletedProcess:
    venv = tmp_path / ".venv" / "bin"
    venv.mkdir(parents=True)
    falso = venv / "python"
    # Hace de pytest (y de ruff): imprime algo y sale con el código pedido
    # cuando lo llaman como pytest; como ruff siempre sale bien.
    falso.write_text(
        "#!/bin/sh\n"
        'if [ "$2" = "pytest" ]; then echo "1 failed o passed"; exit '
        f"{codigo_pytest}; fi\n"
        "exit 0\n",
        encoding="utf-8",
        newline="\n",
    )
    falso.chmod(0o755)
    return subprocess.run(
        [_sh(), str(HOOK)], cwd=tmp_path, capture_output=True, text=True, timeout=60
    )


def test_tests_rojos_abortan_el_commit(tmp_path):
    r = _correr_hook(tmp_path, codigo_pytest=1)
    assert r.returncode != 0, r.stdout + r.stderr
    assert "COMMIT ABORTADO" in r.stdout


def test_tests_verdes_dejan_pasar_el_commit(tmp_path):
    r = _correr_hook(tmp_path, codigo_pytest=0)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "pre-commit: OK" in r.stdout
