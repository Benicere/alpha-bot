"""
El chat de la maqueta 3D: preguntas sobre el proyecto, contestadas por DeepSeek.

Corre SOLO en la PC y no toca al bot: no lee la base, no escribe nada en el VPS y
DeepSeek no puede hacer otra cosa que leer archivos y devolver una respuesta.

  corpus.py     → qué archivos puede leer DeepSeek, limpios de secretos, y el buscador.
  guion.py      → la animación que devuelve: vocabulario cerrado y su validación.
  consejero.py  → la conversación con DeepSeek.
  servidor.py   → el servidor local: sirve la página y guarda la clave de este lado.
"""
