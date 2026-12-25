


/**
 * La doble entrada: el número que se creía, al lado del número que quedó al
 * medirlo honestamente. Es la forma del proyecto entero puesta en una tabla.
 *
 * La barra no es decorativa: está a escala. Cuando el número honesto es la
 * mitad, la barra mide la mitad — se ve antes de leerlo.
 */

function aNumero(s) {
  const m = String(s).replace(/[^\d,.\-–−]/g, "").replace("−", "-").replace("–", "-");
  const n = parseFloat(m.replace(/\./g, "").replace(",", "."));
  return Number.isFinite(n) ? Math.abs(n) : null;
}

export function DobleEntrada({ d, compacto = false }) {
  const a = aNumero(d.antes.v);
  const b = aNumero(d.despues.v);
  const max = a !== null && b !== null ? Math.max(a, b) : null;
  const anchoA = max ? Math.max(6, (a / max) * 100) : 100;
  const anchoB = max ? Math.max(6, (b / max) * 100) : 100;

  return (
    <div className={"de" + (compacto ? " compacto" : "")}>
      <div className="de-tit">{d.titulo}</div>
      <div className="de-cols">
        <div className="de-col antes">
          <span className="de-et">{d.antes.et}</span>
          <span className="de-v mono">{d.antes.v}</span>
          <div className="de-barra"><i style={{ width: anchoA + "%" }} /></div>
          <span className="de-pie">{d.antes.pie}</span>
        </div>
        <div className="de-flecha" aria-hidden="true">→</div>
        <div className="de-col despues">
          <span className="de-et">{d.despues.et}</span>
          <span className="de-v mono">{d.despues.v}</span>
          <div className="de-barra"><i style={{ width: anchoB + "%" }} /></div>
          <span className="de-pie">{d.despues.pie}</span>
        </div>
      </div>
      {d.lectura && <p className="de-lectura">{d.lectura}</p>}
    </div>
  );
}
