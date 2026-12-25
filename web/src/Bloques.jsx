/**
 * Renderiza los bloques de un capítulo. Cada tipo tiene su forma: el texto se
 * lee, los números se comparan, las citas se recuerdan.
 */
function Bloque({ b }) {
  switch (b.k) {
    case "h":
      return <h2 className="b-h">{b.v}</h2>;
    case "p":
      return <p className="b-p" dangerouslySetInnerHTML={{ __html: b.v }} />;
    case "cita":
      return <blockquote className="b-cita" dangerouslySetInnerHTML={{ __html: b.v }} />;
    case "caja":
      return (
        <aside className={`b-caja ${b.tono}`}>
          <span className="b-caja-tit">{b.tit}</span>
          <p dangerouslySetInnerHTML={{ __html: b.v }} />
        </aside>
      );
    case "lista":
      return (
        <ul className="b-lista">
          {b.items.map((it, k) => (
            <li key={k} dangerouslySetInnerHTML={{ __html: it }} />
          ))}
        </ul>
      );
    case "dato":
      return (
        <dl className="b-datos">
          {b.items.map(([k, v]) => (
            <div className="b-dato" key={k}>
              <dt>{k}</dt>
              <dd>{v}</dd>
            </div>
          ))}
        </dl>
      );
    case "tabla":
      return (
        <div className="b-tabla-wrap">
          <table className="b-tabla">
            <thead>
              <tr>
                {b.cols.map((c, k) => (
                  <th key={k} className={k === 0 ? "" : "num"}>{c}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {b.rows.map((r, k) => (
                <tr key={k}>
                  {r.map((celda, j) => (
                    <td key={j} className={j === 0 ? "" : "num"}>{celda}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    default:
      return null;
  }
}

export default function Bloques({ bloques }) {
  return (
    <div className="cuerpo">
      {bloques.map((b, i) => (
        <Bloque b={b} key={i} />
      ))}
    </div>
  );
}
