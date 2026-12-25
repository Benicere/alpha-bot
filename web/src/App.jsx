import { useState, useEffect, useCallback, useMemo } from "react";
import { ERAS, TIPOS, BALANCE } from "./contenido.js";
import { HILO, ubicar } from "./hilo.js";
import { EVIDENCIA, COMPARACIONES } from "./evidencia.js";
import { CORRECCIONES, PAISAJE, PAISAJE_META, MECANICAS, VENTANA } from "./libro.js";
import { DobleEntrada } from "./Comparacion.jsx";
import Bloques from "./Bloques.jsx";
import { useRuta } from "./useRuta.js";

const MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio",
  "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"];

/* ═══════════════════════════════════════════════════════ portada ══ */
function Portada() {
  return (
    <header className="portada">
      <div className="wrap portada-in">
        <div className="credencial">
          <span>Alpha Bot</span>
          <span>2026</span>
          <span>un servidor de US$5/mes</span>
        </div>
        <h1>El bot no funcionó. Lo que importa es cómo lo descubrí.</h1>
        <p className="entrada">
          Durante meses los números decían que ganaba. Los números venían de tres
          herramientas que asumían cosas que el bot no hacía. Al corregirlas, el
          mismo barrido pasó de ganar a perder — y la decisión que define el
          proyecto fue no quedarme con el candidato menos malo.
        </p>
        <div className="correccion">
          <div className="corr-col">
            <span className="corr-et">Profit factor declarado</span>
            <span className="corr-v">1,75</span>
          </div>
          <span className="corr-flecha" aria-hidden="true">→</span>
          <div className="corr-col real">
            <span className="corr-et">Profit factor real</span>
            <span className="corr-v">0,85</span>
          </div>
          <p className="corr-nota">
            El plan era operar con dinero real la configuración que perdía. El
            resultado del proyecto es una pérdida evitada.
          </p>
        </div>
      </div>
    </header>
  );
}

/* ══════════════════════════════ 01 — el libro de correcciones ══ */
function Libro({ irACap }) {
  const [abierta, setAbierta] = useState(null);
  return (
    <section className="seccion alt">
      <div className="wrap seccion-in">
        <div className="cabecera">
          <span className="rotulo">01 — Libro de correcciones</span>
          <h2>Seis veces la herramienta asumió una cosa y el bot hacía otra</h2>
          <p>
            Ninguna fue un bug en el sentido clásico: en las seis, alguien tomó lo
            que estaba a mano y tenía el nombre parecido. Tocá una fila para ver
            qué asumía y qué pasaba en realidad.
          </p>
        </div>

        <div className="libro">
          <div className="libro-cab">
            <span>#</span><span>Corrección</span><span>Lo que asumía</span>
            <span>Lo que hacía el bot</span><span className="der">Efecto</span>
          </div>
          {CORRECCIONES.map((c) => (
            <div className="libro-item" key={c.n}>
              <button
                className="libro-fila"
                onClick={() => setAbierta(abierta === c.n ? null : c.n)}
                aria-expanded={abierta === c.n}
              >
                <span className="lf-n">{c.n}</span>
                <span className="lf-t">{c.titulo}</span>
                <span className="lf-a">{c.asumia}</span>
                <span className="lf-b">{c.hacia}</span>
                <span className="lf-pf der">{c.efecto}</span>
              </button>
              {abierta === c.n && (
                <div className="libro-detalle">
                  <p>{c.detalle}</p>
                  <div className="firma">
                    <span className="firma-et">Lo que dejó</span>
                    <span className="firma-v">{c.firma}</span>
                  </div>
                  <button className="comp-ir" onClick={() => irACap(c.cap)}>
                    Leer el capítulo →
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

/* ═════════════════════════════ 02 — el paisaje que se hunde ══ */
function Paisaje() {
  const [sel, setSel] = useState(PAISAJE.length - 1);
  const c = PAISAJE[sel];

  const W = 600, H = 260, base = 215, techo = 40;
  const x = (i) => 30 + (i * (W - 70)) / (PAISAJE.length - 1);
  /* la altura mapea el porcentaje del paisaje sobre el break-even */
  const y = (p) => base - (p / 100) * (base - techo);
  const linea = PAISAJE.map((p, i) => `${x(i)},${y(p.sobre1)}`).join(" ");
  const linea13 = PAISAJE.map((p, i) => `${x(i)},${y(p.sobre13)}`).join(" ");

  return (
    <section className="seccion">
      <div className="wrap seccion-in">
        <div className="cabecera">
          <span className="rotulo">02 — El terreno se hunde</span>
          <h2>El mismo barrido, medido siete veces mientras se arreglaban las herramientas</h2>
          <p>
            Cada corrida evalúa miles de configuraciones. Lo que baja no es el
            mercado: es cuánto del paisaje quedaba por encima del break-even a
            medida que las herramientas dejaban de mentir. Tocá una corrida.
          </p>
        </div>

        <div className="desarme">
          <div className="panel-noche">
            <div className="pn-cab">
              <span className="pn-et">Configuraciones sobre el break-even</span>
              <span className="pn-v" style={{ color: c.sobre1 < 50 ? "var(--oxido)" : "var(--tachado)" }}>
                {c.sobre1.toFixed(1)}%
              </span>
            </div>
            <svg className="pn-svg" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img"
                 aria-label="Porcentaje del paisaje sobre el break-even, corrida por corrida">
              <line x1="0" y1={base} x2={W} y2={base} stroke="#3a352b" strokeWidth="1" />
              <line x1="0" y1={y(50)} x2={W} y2={y(50)} stroke="#26221b" strokeWidth="1" />
              <line x1="0" y1={techo} x2={W} y2={techo} stroke="#26221b" strokeWidth="1" />
              <polyline points={linea13} fill="none" stroke="#4a4436" strokeWidth="2" strokeDasharray="4 5" />
              <polyline points={linea} fill="none" stroke="var(--oxido)" strokeWidth="2.5" />
              {PAISAJE.map((p, i) => (
                <circle key={p.fecha} cx={x(i)} cy={y(p.sobre1)} r={i === sel ? 6 : 3.5}
                        fill={i === sel ? "var(--oxido)" : "#6b6558"} />
              ))}
            </svg>
            <div className="pn-pie">
              <span>—— sobre 1,0 · el break-even</span>
              <span>— — sobre 1,3 · el piso que el proyecto exigía</span>
            </div>
          </div>

          <div className="palancas">
            {PAISAJE.map((p, i) => (
              <button key={p.fecha} className={"palanca" + (i === sel ? " on" : "")}
                      onClick={() => setSel(i)}>
                <div className="palanca-cab">
                  <span className="palanca-n">{p.fecha}</span>
                  <span className="palanca-est mono">{p.medio.toFixed(3)}</span>
                </div>
                <span className="palanca-d">{p.nota}</span>
              </button>
            ))}
          </div>
        </div>

        <p className="corr-nota" style={{ maxWidth: "70ch", marginBottom: 0 }}>
          {PAISAJE_META.filas.toLocaleString("es-AR")} evaluaciones de{" "}
          {PAISAJE_META.unicas.toLocaleString("es-AR")} configuraciones únicas, en{" "}
          {PAISAJE_META.corridas} corridas, sobre{" "}
          {(PAISAJE_META.operaciones / 1e6).toFixed(0)} millones de operaciones
          simuladas. Consultado sobre la base local el 3 de septiembre de 2026.
        </p>
      </div>
    </section>
  );
}

/* ══════════════════════════════════════ 03 — lo que murió ══ */
function Muertes({ irACap }) {
  return (
    <section className="seccion alt">
      <div className="wrap seccion-in">
        <div className="cabecera">
          <span className="rotulo">03 — Lo que murió</span>
          <h2>{MECANICAS.length} mecánicas, y el criterio de muerte firmado antes de mirar los datos</h2>
          <p>
            Desde junio cada experimento arrancó escribiendo y commiteando qué
            resultado lo mataría, antes de tocar un dato. Es la vacuna contra la
            trampa más vieja del backtesting: el humano que, con los números a la
            vista, corre el arco hasta que la pelota entra.
          </p>
        </div>
        <div className="muertes">
          {MECANICAS.map((m) => (
            <button key={m.n} className={"muerte" + (m.viva ? " viva" : "")}
                    onClick={() => irACap(m.cap)}
                    style={{ textTransform: "none", letterSpacing: "normal", fontFamily: "var(--sans)" }}>
              <div className="muerte-cab">
                <span className="muerte-n">{m.n}</span>
                <span className="muerte-f">{m.f}</span>
              </div>
              <p className="muerte-d">{m.d}</p>
              <span className="muerte-veredicto">{m.v}</span>
            </button>
          ))}
        </div>
      </div>
    </section>
  );
}

/* ══════════════════════════ 04 — la ventana se cerró ══ */
function Ventana() {
  return (
    <section className="seccion">
      <div className="wrap seccion-in">
        <div className="cabecera">
          <span className="rotulo">04 — Y además, la ventana se cerró</span>
          <h2>La ineficiencia existió. Se la llevaron antes de que yo llegara.</h2>
          <p>
            El experimento más instructivo fue el que tenía razón. El filtro de
            interés abierto enriquecía la señal exactamente como predecía la
            hipótesis. Lo que había desaparecido era la materia prima.
          </p>
        </div>

        <div className="correccion">
          <div className="corr-col">
            <span className="corr-et">{VENTANA.antes.et}</span>
            <span className="corr-v">{VENTANA.antes.v}</span>
          </div>
          <span className="corr-flecha" aria-hidden="true">→</span>
          <div className="corr-col real">
            <span className="corr-et">{VENTANA.despues.et}</span>
            <span className="corr-v">{VENTANA.despues.v}</span>
          </div>
          <p className="corr-nota">
            Operaciones que la señal encontraba, y las que quedaban al llegar.
            Una caída del 92%.
          </p>
        </div>

        <div className="b-caja warn" style={{ maxWidth: "72ch", margin: 0 }}>
          <span className="b-caja-tit">La cuenta que cierra el capítulo</span>
          <p>
            Para una ganancia mensual significativa hacían falta unas <b>60
            operaciones por mes</b> con margen del 0,5%. Lo mejor que dejó la
            tesis en el período reciente: <b>1,7 por mes</b>. Aunque cada una
            fuera excelente, no paga ni el servidor. <b>Margen sin frecuencia no
            es negocio</b> — se puede tener razón sobre el mercado y no poder
            cobrarlo.
          </p>
        </div>
      </div>
    </section>
  );
}

/* ══════════════════════ 05 — las dobles entradas ══ */
function Comparaciones({ irACap }) {
  return (
    <section className="seccion alt">
      <div className="wrap seccion-in">
        <div className="cabecera">
          <span className="rotulo">05 — La columna de la derecha</span>
          <h2>{COMPARACIONES.length} números que cambiaron al medirlos</h2>
          <p>
            Ninguno cambió porque el mercado se moviera. Cambiaron porque alguien
            fue a mirar cómo se estaba calculando.
          </p>
        </div>
        <div className="comps">
          {COMPARACIONES.map((c) => (
            <div key={c.id}>
              <DobleEntrada d={c.doble} />
              <div className="comp-fuentes">
                <ul>
                  {c.fuentes.map((f) => (
                    <li key={f.k}><b>{f.k}:</b> {f.v}</li>
                  ))}
                </ul>
                {c.cap && (
                  <button className="comp-ir" onClick={() => irACap(c.cap)}>
                    Leer el capítulo →
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

/* ═══════════════════════════ 06 — el expediente ══ */
function Expediente({ irACap }) {
  return (
    <section className="seccion">
      <div className="wrap seccion-in">
        <div className="cabecera">
          <span className="rotulo">06 — El expediente</span>
          <h2>Toda la historia, {ERAS.reduce((n, e) => n + e.caps.length, 0)} capítulos, en orden</h2>
          <p>
            La historia completa, encadenada: cada capítulo dice de dónde viene y
            hacia dónde empuja. Los que están marcados en óxido son los que
            cambiaron el rumbo.
          </p>
        </div>
        <div className="indice">
          {ERAS.map((e) => (
            <div key={e.id}>
              <div className="indice-era">
                <span className="ie-num">{e.num}</span>
                <span className="ie-n">{e.n}</span>
                <span className="ie-r">{e.rango}</span>
              </div>
              {e.caps.map((c) => (
                <button key={c.id} className="indice-cap" onClick={() => irACap(c.id)}>
                  <span className="ic-f">{c.f}</span>
                  <span className="ic-n" style={c.destacado ? { color: "var(--oxido)" } : null}>
                    {c.n}
                  </span>
                  <span className="ic-s">{c.sub}</span>
                </button>
              ))}
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

/* ══════════════════════════════════ 07 — el balance ══ */
function Balance() {
  return (
    <section className="seccion alt">
      <div className="wrap seccion-in">
        <div className="cabecera">
          <span className="rotulo">07 — El balance</span>
          <h2>Una regla de los años setenta que no predice nada</h2>
        </div>
        <div className="pie-in" style={{ padding: 0 }}>
          {BALANCE.map((b) => (
            <div key={b.k}>
              <span className="b-caja-tit">{b.k}</span>
              <p style={{ fontSize: 16, lineHeight: 1.6, color: "var(--tinta-2)" }}>{b.v}</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

/* ═════════════════════════════════════ el lector ══ */
function Lector({ era, cap, ev, ir, cerrar }) {
  const h = HILO[cap.id] || {};
  const destino = h.sigue ? ubicar(ERAS, h.sigue) : null;
  const refs = (h.refs || []).map((r) => ubicar(ERAS, r)).filter(Boolean);
  const pruebas = useMemo(
    () => Object.entries(EVIDENCIA).filter(([, e]) => e.cap === cap.id),
    [cap.id]
  );
  const i = era.caps.findIndex((c) => c.id === cap.id);
  const prev = i > 0 ? era.caps[i - 1] : null;
  const next = i < era.caps.length - 1 ? era.caps[i + 1] : null;
  const e = ev ? EVIDENCIA[ev] : null;

  return (
    <div className="lector">
      <div className="lector-barra">
        <span className="lb-ruta">
          {era.num} · {era.n}{ev ? " · la prueba" : ""}
        </span>
        <span className="lb-sp" />
        {ev && (
          <button onClick={() => ir({ vista: "arbol", eraId: era.id, capId: cap.id })}>
            ← Al capítulo
          </button>
        )}
        <button onClick={cerrar}>Cerrar · Esc</button>
      </div>

      <div className="lector-in">
        {e ? (
          <>
            <div className="cap-rotulo">
              <span className="cap-tipo">La prueba</span>
              <span className="cap-fecha">{cap.n}</span>
            </div>
            <h1 className="mono">{e.dato}</h1>
            {e.doble && <DobleEntrada d={e.doble} compacto />}
            <div className="b-datos">
              {e.fuentes.map((f) => (
                <div className="b-dato" key={f.k}>
                  <dt>{f.k}</dt><dd>{f.v}</dd>
                </div>
              ))}
            </div>
            {e.nota && <p className="b-p" style={{ fontStyle: "italic" }}>{e.nota}</p>}
          </>
        ) : (
          <>
            <div className="cap-rotulo">
              <span className="cap-tipo">{TIPOS[cap.t].n}</span>
              <span className="cap-fecha">{cap.f} de 2026</span>
            </div>
            <h1>{cap.n}</h1>
            <p className="cap-bajada">{cap.sub}</p>

            {h.viene && (
              <div className="hilo viene" style={{ marginTop: 34 }}>
                <span className="hilo-et">Veníamos de acá</span>
                <p>{h.viene}</p>
              </div>
            )}

            <Bloques bloques={cap.bloques} />

            {pruebas.length > 0 && (
              <div className="pruebas">
                <span className="hilo-et">Bajar hasta la prueba</span>
                <div className="pruebas-lista">
                  {pruebas.map(([id, x]) => (
                    <button key={id} className="prueba-chip"
                            onClick={() => ir({ vista: "arbol", eraId: era.id, capId: cap.id, evId: id })}>
                      <span className="v">{x.dato}</span>
                      <em>{x.doble ? "doble entrada" : "fuentes"}</em>
                    </button>
                  ))}
                </div>
              </div>
            )}

            {refs.length > 0 && (
              <div className="refs">
                <span className="hilo-et">Se apoya en</span>
                <div className="refs-lista">
                  {refs.map(({ era: e2, cap: c2 }) => (
                    <button key={c2.id} className="ref"
                            onClick={() => ir({ vista: "arbol", eraId: e2.id, capId: c2.id })}>
                      {c2.n}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {h.lleva && (
              <div className="hilo lleva">
                <span className="hilo-et">Y esto llevó a</span>
                <p>{h.lleva}</p>
                {destino && (
                  <button className="hilo-cta"
                          onClick={() => ir({ vista: "arbol", eraId: destino.era.id, capId: destino.cap.id })}>
                    {destino.cap.n} →
                  </button>
                )}
              </div>
            )}

            <nav className="nav-cap">
              {prev ? (
                <button onClick={() => ir({ vista: "arbol", eraId: era.id, capId: prev.id })}>
                  <span className="nav-dir">← Anterior</span>
                  <span className="nav-nom">{prev.n}</span>
                </button>
              ) : <span />}
              {next ? (
                <button className="der" onClick={() => ir({ vista: "arbol", eraId: era.id, capId: next.id })}>
                  <span className="nav-dir">Siguiente →</span>
                  <span className="nav-nom">{next.n}</span>
                </button>
              ) : <span />}
            </nav>
          </>
        )}
      </div>
    </div>
  );
}

/* ══════════════════════════════════════════════════ app ══ */
export default function App() {
  const [ruta, ir] = useRuta();

  const era = ERAS.find((e) => e.id === ruta.eraId) || null;
  const cap = era ? era.caps.find((c) => c.id === ruta.capId) || null : null;
  const ev = cap && ruta.evId && EVIDENCIA[ruta.evId] ? ruta.evId : null;

  const irACap = useCallback((capId) => {
    const u = ubicar(ERAS, capId);
    if (u) ir({ vista: "arbol", eraId: u.era.id, capId: u.cap.id });
  }, [ir]);

  const cerrar = useCallback(() => ir({ vista: "arbol" }), [ir]);

  useEffect(() => {
    const k = (e) => {
      if (e.key !== "Escape" || !cap) return;
      if (ev) ir({ vista: "arbol", eraId: era.id, capId: cap.id });
      else cerrar();
      e.preventDefault();
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [cap, ev, era, ir, cerrar]);

  useEffect(() => {
    document.body.style.overflow = cap ? "hidden" : "";
    if (cap) window.scrollTo({ top: 0, behavior: "instant" });
  }, [cap, ev]);

  return (
    <>
      <Portada />
      <Libro irACap={irACap} />
      <Paisaje />
      <Muertes irACap={irACap} />
      <Ventana />
      <Comparaciones irACap={irACap} />
      <Expediente irACap={irACap} />
      <Balance />

      <footer className="pie">
        <div className="wrap pie-in">
          <p>
            <b>De dónde sale todo esto. </b>
            De la guía del proyecto —escrita para que el dueño entienda su propio
            bot— más la bitácora técnica, el roadmap, los registros de
            experimentos y el historial de commits. Los números del barrido se
            consultaron sobre la base local el 3 de septiembre de 2026; los del
            paper trading, sobre la base del servidor (los del trend al
            archivarlo, y los del trader DeepSeek la noche en que arrancó, el 2 de
            noviembre). Ninguna cifra de esta página es una estimación.
          </p>
          <p>
            <b>Lo que esta página no dice. </b>
            Que el trend funcione o no: corrió 87 días con un solo cambio de
            señal, y hacen falta años para distinguirlo de la suerte. Ni nada
            sobre si el modelo que lee noticias tiene criterio: su veredicto es el
            1 de mayo de 2027, y hasta entonces cualquier número de su capital es
            ruido. Lo único demostrado es que la plomería no gotea.
          </p>
        </div>
      </footer>

      {cap && <Lector era={era} cap={cap} ev={ev} ir={ir} cerrar={cerrar} />}
    </>
  );
}
