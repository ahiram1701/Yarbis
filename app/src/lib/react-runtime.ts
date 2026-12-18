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

/**
 * Librerias extra que un artefacto puede importar. Cada una se descarga solo si el
 * componente la usa (lucide-react pesa 1,3 MB). Son builds UMD/CJS de un solo fichero.
 */
const EXTRA_MODULES: Record<string, { load: () => Promise<{ default: string }>; deps: string[] }> = {
  recharts: { load: () => import("../../node_modules/recharts/umd/Recharts.js?raw"), deps: ["prop-types"] },
  "prop-types": { load: () => import("../../node_modules/prop-types/prop-types.min.js?raw"), deps: [] },
  d3: { load: () => import("../../node_modules/d3/dist/d3.min.js?raw"), deps: [] },
  "lucide-react": { load: () => import("../../node_modules/lucide-react/dist/cjs/lucide-react.js?raw"), deps: [] },
};

export const ARTIFACT_LIBRARIES = ["react", "recharts", "d3", "lucide-react"];

/** Nombres que el codigo compilado pide con require("..."). */
export function requiredModules(compiled: string): string[] {
  return [...new Set([...compiled.matchAll(/require\((["'])([^"']+)\1\)/g)].map((m) => m[2]!))];
}

/** Modulos para el iframe: React siempre, y las librerias extra que use el codigo (con sus dependencias). */
export async function modulesFor(compiled: string): Promise<Record<string, string>> {
  const wanted = new Set<string>();
  const visit = (name: string) => {
    const extra = EXTRA_MODULES[name];
    if (!extra || wanted.has(name)) return;
    wanted.add(name);
    extra.deps.forEach(visit);
  };
  requiredModules(compiled).forEach(visit);
  const loaded = await Promise.all([...wanted].map(async (name) => [name, (await EXTRA_MODULES[name]!.load()).default] as const));
  return { ...REACT_MODULES, ...Object.fromEntries(loaded) };
}

/** JSX/TSX con imports ES -> CommonJS que entiende el `require` del iframe. */
export function compileComponent(source: string): string {
  return transform(source, {
    transforms: ["jsx", "typescript", "imports"],
    jsxRuntime: "automatic",
    production: true,
  }).code;
}
