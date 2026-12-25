/**
 * Verifica que la historia se lea como una sola cadena continua.
 *
 * Un capítulo suelto no rompe la página: se ve igual de bien. Por eso hace
 * falta este chequeo — el problema no es visible mirando, solo recorriendo.
 *
 *   node verificar-hilo.mjs      (o: npm run hilo)
 */
import { ERAS } from "./src/contenido.js";
import { HILO } from "./src/hilo.js";

const ids = ERAS.flatMap((e) => e.caps.map((c) => c.id));
const orden = ERAS.flatMap((e) => e.caps.map((c) => ({ id: c.id, era: e.n, n: c.n })));
let problemas = 0;

const sinHilo = ids.filter((i) => !HILO[i]);
console.log(`Capítulos: ${ids.length} · con hilo: ${ids.length - sinHilo.length}`);
if (sinHilo.length) { console.log("  SIN HILO:", sinHilo); problemas += sinHilo.length; }

for (const [id, h] of Object.entries(HILO)) {
  if (!ids.includes(id)) { console.log(`  id inexistente en HILO: ${id}`); problemas++; }
  if (h.sigue && !ids.includes(h.sigue)) { console.log(`  ${id} -> sigue "${h.sigue}" NO EXISTE`); problemas++; }
  for (const r of h.refs || []) if (!ids.includes(r)) { console.log(`  ${id} -> ref "${r}" NO EXISTE`); problemas++; }
}

console.log("\nLa cadena, de principio a fin:");
let cur = orden[0].id, n = 1;
const visto = new Set();
while (cur && !visto.has(cur)) {
  visto.add(cur);
  const o = orden.find((x) => x.id === cur);
  console.log(`  ${String(n).padStart(2)}. [${o.era}] ${o.n}`);
  cur = HILO[cur]?.sigue;
  n++;
}

const sueltos = ids.filter((i) => !visto.has(i));
console.log(`\nEncadenados: ${visto.size} de ${ids.length}`);
if (sueltos.length) {
  console.log("  FUERA DE LA CADENA:", sueltos.map((i) => orden.find((x) => x.id === i).n));
  problemas += sueltos.length;
}

if (problemas) { console.log(`\n✗ ${problemas} problema(s) en el hilo.`); process.exit(1); }
console.log("\n✓ La historia se lee de corrido, sin capítulos sueltos.");
