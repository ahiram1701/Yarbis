/**
 * Documentos para el iframe de artefactos.
 *
 * El iframe va con sandbox="allow-scripts" (sin allow-same-origin): su origen es opaco,
 * asi que no ve el token, las cookies ni la API del motor. La CSP corta ademas toda la red:
 * solo hay scripts y estilos en linea, e imagenes y fuentes como data:/blob:.
 */

export const FRAME_CSP =
  "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:";

const HEAD = `<!DOCTYPE html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${FRAME_CSP}">`;

/**
 * `window.yarbis` dentro del iframe: guardar datos entre visitas y preguntar a la IA.
 * Habla con la ventana de Yarbis por postMessage (el iframe no tiene red ni token); la
 * ventana valida que el mensaje viene de este iframe y hace la llamada al motor.
 */
export const BRIDGE_SCRIPT = `(function(){var seq=0,wait={};
window.addEventListener("message",function(e){var d=e.data;if(e.source!==parent||!d)return;if(d.yarbisPrint){window.print();return}if(d.yarbisReply===undefined)return;var w=wait[d.yarbisReply];if(!w)return;delete wait[d.yarbisReply];d.error?w[1](new Error(d.error)):w[0](d.value);});
function call(op,args){return new Promise(function(ok,ko){var id=++seq;wait[id]=[ok,ko];parent.postMessage({yarbisCall:id,op:op,args:args||{}},"*");});}
window.yarbis={storage:{get:function(k){return call("get",{key:String(k)})},set:function(k,v){return call("set",{key:String(k),value:v===undefined?null:JSON.parse(JSON.stringify(v))})},delete:function(k){return call("delete",{key:String(k)})},keys:function(){return call("keys")}},ask:function(p,o){return call("ask",{prompt:String(p),system:o&&o.system?String(o.system):undefined})}};})();`;

/** Evita que un "</script" dentro del codigo cierre la etiqueta que lo contiene. */
export function escapeScript(source: string): string {
  return source.replace(/<\/(script)/gi, "<\\/$1").replace(/<!--/g, "<\\!--");
}

export function htmlDocument(content: string): string {
  return `${HEAD}<script>${BRIDGE_SCRIPT}</script>${content}`;
}

export function svgDocument(svg: string): string {
  return `${HEAD}<style>html,body{margin:0;height:100%;background:#fff}body{display:grid;place-items:center}svg{max-width:100%;max-height:100vh}</style>${svg}`;
}

/**
 * Documento que ejecuta un componente React ya transpilado a CommonJS.
 * `modules` son los builds CJS de produccion de react, react-dom y scheduler; un `require`
 * minimo los enlaza dentro del iframe, sin red ni eval.
 */
export function reactDocument(compiled: string, modules: Record<string, string>): string {
  const defs = Object.entries(modules)
    .map(([name, source]) => `defs[${JSON.stringify(name)}]=function(module,exports,require){${source}\n};`)
    .join("\n");
  const script = `
window.process={env:{NODE_ENV:"production"}};
var defs={},cache={};
function show(e){var p=document.createElement("pre");p.style.cssText="color:#b00020;white-space:pre-wrap;padding:12px;font:13px monospace";p.textContent=String((e&&e.stack)||e);document.body.replaceChildren(p);}
window.addEventListener("error",function(e){show(e.error||e.message)});
function req(name){if(cache[name])return cache[name].exports;var d=defs[name];if(!d)throw new Error("Modulo no disponible en artefactos: "+name+" (hay react, recharts, d3 y lucide-react)");var m={exports:{}};cache[name]=m;d(m,m.exports,req);return m.exports;}
${defs}
defs["__artifact"]=function(module,exports,require){${compiled}\n};
try{var mod=req("__artifact");var App=mod.default||mod;if(typeof App!=="function")throw new Error("El artefacto debe exportar un componente por defecto (export default)");req("react-dom/client").createRoot(document.getElementById("root")).render(req("react").createElement(App));}catch(e){show(e)}
`;
  return `${HEAD}<script>${BRIDGE_SCRIPT}</script><style>body{margin:0;font-family:system-ui,sans-serif}</style><div id="root"></div><script>${escapeScript(script)}</script>`;
}

/** Extension de descarga segun el tipo ("code:python" -> ".py"). */
export function artifactExtension(kind: string): string {
  const [base, language] = kind.split(":");
  if (base === "code") {
    const map: Record<string, string> = {
      python: "py",
      javascript: "js",
      typescript: "ts",
      rust: "rs",
      bash: "sh",
      shell: "sh",
      powershell: "ps1",
      markdown: "md",
      csharp: "cs",
    };
    return language ? (map[language] ?? language) : "txt";
  }
  return { markdown: "md", html: "html", svg: "svg", react: "jsx", mermaid: "mmd" }[base ?? ""] ?? "txt";
}
