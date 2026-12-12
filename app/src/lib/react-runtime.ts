// Builds CJS de produccion de React para el iframe de artefactos. Se importa con import()
// para que estos ~600 KB solo se carguen al abrir un artefacto React.
// Rutas relativas: los "exports" de los paquetes no publican cjs/*.
import reactDomClient from "../../node_modules/react-dom/cjs/react-dom-client.production.js?raw";
import reactDom from "../../node_modules/react-dom/cjs/react-dom.production.js?raw";
import jsxRuntime from "../../node_modules/react/cjs/react-jsx-runtime.production.js?raw";
import react from "../../node_modules/react/cjs/react.production.js?raw";
import scheduler from "../../node_modules/scheduler/cjs/scheduler.production.js?raw";
import { transform } from "sucrase";

export const REACT_MODULES: Record<string, string> = {
  react,
  "react/jsx-runtime": jsxRuntime,
  scheduler,
  "react-dom": reactDom,
  "react-dom/client": reactDomClient,
};

/** JSX/TSX con imports ES -> CommonJS que entiende el `require` del iframe. */
export function compileComponent(source: string): string {
  return transform(source, {
    transforms: ["jsx", "typescript", "imports"],
    jsxRuntime: "automatic",
    production: true,
  }).code;
}
