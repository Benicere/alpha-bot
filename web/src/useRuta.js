import { useState, useEffect, useCallback } from "react";

/**
 * Enrutado por hash. Cada nivel de la mamushka tiene su URL, así que se puede
 * compartir un capítulo, marcarlo, y el botón «atrás» del navegador funciona.
 *
 *   #/                      la vista general del árbol
 *   #/era/grietas           una era
 *   #/cap/grietas/aria      un capítulo
 *   #/ev/grietas/aria/pf-p12   la evidencia detrás de un número
 *   #/rama/carry            una mecánica del árbol
 *   #/comparaciones         la sección de doble entrada
 */

function leer() {
  const h = (window.location.hash || "#/").replace(/^#\/?/, "");
  const p = h.split("/").filter(Boolean).map(decodeURIComponent);
  if (!p.length) return { vista: "arbol" };
  if (p[0] === "era") return { vista: "arbol", eraId: p[1] };
  if (p[0] === "cap") return { vista: "arbol", eraId: p[1], capId: p[2] };
  if (p[0] === "ev") return { vista: "arbol", eraId: p[1], capId: p[2], evId: p[3] };
  if (p[0] === "rama") return { vista: "arbol", ramaId: p[1] };
  if (p[0] === "comparaciones") return { vista: "comparaciones" };
  if (p[0] === "patron") return { vista: "patron" };
  return { vista: "arbol" };
}

function escribir(r) {
  let h = "#/";
  if (r.vista === "comparaciones") h = "#/comparaciones";
  else if (r.vista === "patron") h = "#/patron";
  else if (r.evId) h = `#/ev/${r.eraId}/${r.capId}/${r.evId}`;
  else if (r.capId) h = `#/cap/${r.eraId}/${r.capId}`;
  else if (r.ramaId) h = `#/rama/${r.ramaId}`;
  else if (r.eraId) h = `#/era/${r.eraId}`;
  return h;
}

export function useRuta() {
  const [ruta, setRuta] = useState(leer);

  useEffect(() => {
    const onHash = () => setRuta(leer());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  /* Navegar SIEMPRE pasa por el hash: así el historial del navegador queda
     consistente y no hay dos fuentes de verdad sobre dónde estás parado. */
  const ir = useCallback((r) => {
    const h = escribir(r);
    if (h === (window.location.hash || "#/")) setRuta(r);
    else window.location.hash = h;
  }, []);

  return [ruta, ir];
}
