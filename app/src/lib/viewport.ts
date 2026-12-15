/**
 * Movil: con el teclado abierto, la app ocupa solo el alto visible (visualViewport) para que
 * el compositor quede pegado encima del teclado en vez de tapado o desplazado.
 *
 * iOS no encoge el viewport de diseno al abrir el teclado: desplaza la pagina. Ajustando el
 * alto de #root al visible y volviendo el scroll a 0, la cabecera y el compositor quedan a la vista.
 */
export function followVisualViewport(): () => void {
  const vv = window.visualViewport;
  if (!vv) return () => {};
  const root = document.documentElement;
  let frame = 0;
  const update = () => {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      const keyboard = window.innerHeight - vv.height > 120;
      if (keyboard) {
        root.style.setProperty("--app-height", `${Math.round(vv.height)}px`);
        root.dataset.keyboard = "open";
        if (window.scrollY) window.scrollTo(0, 0);
      } else {
        root.style.removeProperty("--app-height");
        delete root.dataset.keyboard;
      }
    });
  };
  vv.addEventListener("resize", update);
  vv.addEventListener("scroll", update);
  return () => {
    cancelAnimationFrame(frame);
    vv.removeEventListener("resize", update);
    vv.removeEventListener("scroll", update);
    root.style.removeProperty("--app-height");
    delete root.dataset.keyboard;
  };
}
