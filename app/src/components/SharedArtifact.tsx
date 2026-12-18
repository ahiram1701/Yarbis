import { Code2, Eye, Loader2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { ArtifactDetail } from "../api/types";
import { connectBridge } from "../lib/artifact-bridge";
import { ArtifactBody } from "./ArtifactPanel";

const READ_ONLY = () => Promise.reject(new Error("Esta app es de solo lectura fuera de Yarbis"));

/** Vista publica de un enlace compartido (`/?share=TOKEN`): solo lectura, sin sesion ni token. */
export function SharedArtifact({ token }: { token: string }) {
  const [artifact, setArtifact] = useState<ArtifactDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [code, setCode] = useState(false);
  const frame = useRef<HTMLIFrameElement | null>(null);

  useEffect(() => {
    fetch(`/share/${encodeURIComponent(token)}.json`)
      .then(async (r) => {
        if (!r.ok) throw new Error(r.status === 404 ? "Este enlace no existe o ya no se comparte." : `Error ${r.status}`);
        const found = (await r.json()) as ArtifactDetail;
        setArtifact(found);
        document.title = found.title;
      })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)));
  }, [token]);

  useEffect(() => connectBridge(() => frame.current, { get: READ_ONLY, set: READ_ONLY, delete: READ_ONLY, keys: READ_ONLY, ask: READ_ONLY }), []);

  if (error) return <div className="grid h-full place-items-center p-6 text-center text-muted">{error}</div>;
  if (!artifact)
    return (
      <div className="grid h-full place-items-center text-muted">
        <Loader2 className="size-5 animate-spin" />
      </div>
    );
  return (
    <div className="flex h-full flex-col bg-panel pt-safe">
      <header className="flex items-center gap-2 border-b border-border px-4 py-2">
        <h1 className="min-w-0 truncate font-medium">{artifact.title}</h1>
        <span className="text-xs text-muted">compartido desde Yarbis</span>
        <button type="button" className="btn ml-auto px-2 py-1 text-xs" onClick={() => setCode(!code)}>
          {code ? <Eye className="mr-1 inline size-3.5" /> : <Code2 className="mr-1 inline size-3.5" />}
          {code ? "Vista" : "Código"}
        </button>
      </header>
      <div className="min-h-0 flex-1 overflow-auto">
        <ArtifactBody artifact={artifact} showCode={code} frameRef={frame} />
      </div>
    </div>
  );
}
