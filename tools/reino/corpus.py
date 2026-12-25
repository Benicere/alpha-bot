"""
Lo que DeepSeek puede leer del proyecto.

El texto del repo son unos 2,7 MB: mandarlo entero en cada pregunta costaría
decenas de centavos. Por eso se le da un buscador y un lector, y él va a buscar
lo que necesita.

Lo que se lee sale de la PC y va a un servicio externo, y de ahí las dos reglas:
1. Entra lo que está en la lista de extensiones. Una lista de permitidos falla
   cerrada: un archivo nuevo con un formato raro queda afuera hasta que alguien
   decida. Por eso .env, backups y dumps no entran, aunque nadie se acuerde.
2. Todo se limpia ANTES de guardarse en memoria: leer y buscar trabajan sobre el
   texto limpio y nunca vuelven a tocar el disco. Sin esa barrera, cada camino
   nuevo hacia un archivo sería un lugar más donde acordarse de limpiar.

Limpiar tiene dos capas. Las expresiones reconocen la forma de un secreto; además,
cada valor del .env se tapa por coincidencia exacta, porque un secreto con forma
de nada no lo reconoce ninguna expresión: el ID del chat de Telegram es un número
común y corriente, y estaba escrito en la guía.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

EXTENSIONES = {".md", ".tex", ".py", ".yaml", ".yml", ".ps1", ".bat", ".sql", ".txt", ".js", ".jsx"}
CARPETAS_FUERA = {".git", ".venv", ".claude", "backups", "logs", "tmp", "node_modules", "dist",
                  "build", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
MAX_BYTES_ARCHIVO = 600_000       # lo que pasa de esto no es documentación: son salidas o datos
MAX_CARACTERES_LECTURA = 14_000   # ~4.000 tokens por lectura: el tope de lo que cuesta una
LINEAS_TROZO = 30                 # unidad de búsqueda
SOLAPE_TROZO = 5                  # para no partir al medio lo que cae en el borde de un trozo
CARACTERES_EXTRACTO = 360

PALABRAS_VACIAS = set("de la el que y en los las por con para un una del se es no lo al como "
                      "su o a mas pero sus le ya este esta si".split())

# Del .env, lo único que se deja pasar: nombres que ya están por todo el código. Es
# una lista de permitidos: una variable nueva queda tapada hasta que alguien decida.
NO_SON_SECRETOS = {"POSTGRES_HOST", "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PORT"}
LARGO_MINIMO_SECRETO = 6

_IP = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_IP_INOFENSIVAS = {"127.0.0.1", "0.0.0.0"}
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_CLAVE_SK = re.compile(r"\bsk-[A-Za-z0-9_-]{16,}")
_TOKEN_TELEGRAM = re.compile(r"\b\d{6,}:[A-Za-z0-9_-]{30,}")
_ASIGNACION = re.compile(r"(?i)\b([\w-]*(?:password|passwd|secret|token|api[_-]?key)[\w-]*)"
                         r"(\s*[:=]\s*)(['\"]?)([^\s'\"]{8,})")
_PALABRA = re.compile(r"[a-z0-9_]{2,}")


def limpiar(texto: str) -> str:
    """Tapa lo que no debe salir de la PC. Tapar de más cuesta poco; de menos, mucho."""
    texto = _IP.sub(lambda m: m.group() if m.group() in _IP_INOFENSIVAS else "<VPS_IP>", texto)
    texto = _CLAVE_SK.sub("<oculto>", texto)
    texto = _TOKEN_TELEGRAM.sub("<oculto>", texto)
    texto = _EMAIL.sub("<email>", texto)
    return _ASIGNACION.sub(lambda m: f"{m.group(1)}{m.group(2)}{m.group(3)}<oculto>", texto)


def secretos_del_env(raiz: Path) -> list[str]:
    """Los valores del .env que no pueden salir, de mayor a menor largo."""
    try:
        filas = (raiz / ".env").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    valores = set()
    for fila in filas:
        if "=" in fila and not fila.lstrip().startswith("#"):
            nombre, valor = fila.split("=", 1)
            valor = valor.strip().strip("'\"")
            if nombre.strip() not in NO_SON_SECRETOS and len(valor) >= LARGO_MINIMO_SECRETO:
                valores.add(valor)
    return sorted(valores, key=len, reverse=True)


def normalizar(texto: str) -> str:
    """Minúsculas y sin acentos: 'decisión' y 'decision' son la misma búsqueda."""
    sin = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in sin if unicodedata.category(c) != "Mn")


def palabras(texto: str) -> list[str]:
    """Las palabras de un texto. `data_cfg` también cuenta como `data` y `cfg`."""
    salida = []
    for p in _PALABRA.findall(normalizar(texto)):
        if p not in PALABRAS_VACIAS:
            salida.append(p)
        if "_" in p:
            salida.extend(q for q in p.split("_") if len(q) > 1 and q not in PALABRAS_VACIAS)
    return salida


def _peso(archivo: str) -> float:
    """Ante dos resultados parecidos, primero la explicación que el test que la verifica."""
    if archivo.startswith("tests/"):
        return 0.5
    if archivo.endswith((".md", ".tex")):
        return 1.4
    return 0.9 if archivo.startswith("tools/") else 1.0


@dataclass(frozen=True)
class Trozo:
    archivo: str
    desde: int      # primera línea, contando desde 1
    hasta: int
    largo: int      # cuántas palabras tiene


@dataclass
class Corpus:
    lineas: dict[str, list[str]] = field(default_factory=dict)
    trozos: list[Trozo] = field(default_factory=list)
    indice: dict[str, list[tuple[int, int]]] = field(default_factory=dict)
    largo_medio: float = 1.0

    def buscar(self, consulta: str, carpeta: str = "", n: int = 8) -> list[dict]:
        """Los pasajes que mejor coinciden, por BM25. Sin dependencias ni embeddings."""
        terminos = list(dict.fromkeys(palabras(consulta)))
        puntos: defaultdict[int, float] = defaultdict(float)
        total = len(self.trozos)
        for t in terminos:
            aciertos = self.indice.get(t, [])
            if not aciertos:
                continue
            idf = math.log(1 + (total - len(aciertos) + .5) / (len(aciertos) + .5))
            for i, veces in aciertos:
                trozo = self.trozos[i]
                if carpeta and not trozo.archivo.startswith(carpeta):
                    continue
                norma = veces + 1.2 * (.25 + .75 * trozo.largo / self.largo_medio)
                puntos[i] += idf * veces * 2.2 / norma * _peso(trozo.archivo)
        salida: list[dict] = []
        vistos: Counter[str] = Counter()
        for i in sorted(puntos, key=lambda k: -puntos[k])[:60]:
            trozo = self.trozos[i]
            if vistos[trozo.archivo] >= 2:      # que un solo archivo no llene los resultados
                continue
            vistos[trozo.archivo] += 1
            linea, texto = self._extracto(trozo, terminos)
            salida.append({"archivo": trozo.archivo, "linea": linea, "texto": texto})
            if len(salida) >= n:
                break
        return salida

    def _extracto(self, trozo: Trozo, terminos: list[str]) -> tuple[int, str]:
        """La línea del trozo con más términos, recortada alrededor del primero."""
        lineas = self.lineas[trozo.archivo]
        mejor, puntos = trozo.desde, -1
        for n in range(trozo.desde, trozo.hasta + 1):
            norma = normalizar(lineas[n - 1])
            cuantos = sum(t in norma for t in terminos)
            if cuantos > puntos:
                mejor, puntos = n, cuantos
        linea = lineas[mejor - 1].strip()
        if len(linea) > CARACTERES_EXTRACTO:
            norma = normalizar(linea)
            pos = min((norma.find(t) for t in terminos if t in norma), default=0)
            ini = max(pos - 80, 0)
            linea = linea[ini:ini + CARACTERES_EXTRACTO]
        return mejor, linea

    def leer(self, archivo: str, desde: int = 1, hasta: int | None = None) -> str | None:
        """
        Las líneas pedidas, numeradas. None si el archivo no está en el corpus.

        Solo mira el diccionario en memoria: `../.env` o una ruta absoluta no
        pueden llegar a ningún lado porque acá no se toca el disco.
        """
        lineas = self.lineas.get(archivo.replace("\\", "/").removeprefix("./"))
        if lineas is None:
            return None
        desde = max(int(desde), 1)
        tope = min(int(hasta) if hasta else len(lineas), len(lineas))
        salida: list[str] = []
        usados = 0
        for n in range(desde, tope + 1):
            fila = f"{n}: {lineas[n - 1]}"
            if usados + len(fila) > MAX_CARACTERES_LECTURA and salida:
                salida.append(f"[... recortado: seguí leyendo desde la línea {n}, de {len(lineas)}]")
                break
            salida.append(fila[:MAX_CARACTERES_LECTURA])
            usados += len(fila)
        return "\n".join(salida) or f"El archivo tiene {len(lineas)} líneas."

    def mapa(self) -> str:
        """La lista de archivos con su tamaño en líneas, para saber qué se puede pedir."""
        return "\n".join(f"{a} ({len(ls)})" for a, ls in sorted(self.lineas.items()))


def _entra(ruta: Path, raiz: Path) -> bool:
    relativa = ruta.relative_to(raiz)
    if any(p in CARPETAS_FUERA for p in relativa.parts[:-1]):
        return False
    if ruta.name.startswith(".env") or ruta.suffix.lower() not in EXTENSIONES:
        return False
    return ruta.stat().st_size <= MAX_BYTES_ARCHIVO


def cargar(raiz: Path) -> Corpus:
    """Lee, limpia e indexa. Tarda un par de segundos, una sola vez al arrancar."""
    corpus = Corpus()
    secretos = secretos_del_env(raiz)
    apariciones: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for ruta in sorted(raiz.rglob("*")):
        if not ruta.is_file() or not _entra(ruta, raiz):
            continue
        try:
            texto = ruta.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        archivo = ruta.relative_to(raiz).as_posix()
        for secreto in secretos:
            texto = texto.replace(secreto, "<oculto>")
        lineas = limpiar(texto).splitlines()
        corpus.lineas[archivo] = lineas
        for ini in range(0, max(len(lineas), 1), LINEAS_TROZO - SOLAPE_TROZO):
            fin = min(ini + LINEAS_TROZO, len(lineas))
            cuenta = Counter(palabras("\n".join(lineas[ini:fin])))
            if cuenta:
                i = len(corpus.trozos)
                corpus.trozos.append(Trozo(archivo, ini + 1, fin, sum(cuenta.values())))
                for palabra, veces in cuenta.items():
                    apariciones[palabra].append((i, veces))
            if fin >= len(lineas):
                break
    corpus.indice = dict(apariciones)
    corpus.largo_medio = sum(t.largo for t in corpus.trozos) / max(len(corpus.trozos), 1)
    return corpus
