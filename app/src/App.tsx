import { Menu, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiClient } from "./api/client";
import { forgetConnection, isPaired, NotPairedError, resolveConnection, type EngineConnection } from "./api/connection";
import type { ConversationInfo, Mode, ProjectInfo } from "./api/types";
import { ChatView } from "./components/ChatView";
import { PairScreen } from "./components/PairScreen";
import { ProjectPanel } from "./components/ProjectPanel";
import { SettingsPanel } from "./components/SettingsPanel";
import { Sidebar } from "./components/Sidebar";
import { UpdateBanner } from "./components/UpdateBanner";
import { syncAppIcon } from "./lib/app-icon";
import { applyAppearance } from "./lib/appearance";
import { onTrayNewConversation } from "./lib/desktop";

export function App({ connection }: { connection?: EngineConnection }) {
  const [conn, setConn] = useState<EngineConnection | null>(connection ?? null);
  const [fatal, setFatal] = useState<string | null>(null);
  // Movil sin emparejar: pantalla del codigo (con el motivo, si se revoco el acceso).
  const [unpaired, setUnpaired] = useState<{ reason?: string } | null>(null);

  useEffect(() => {
    if (conn) return;
    resolveConnection()
      .then(setConn)
      .catch((e: unknown) =>
        e instanceof NotPairedError ? setUnpaired({}) : setFatal(String(e instanceof Error ? e.message : e)),
      );
  }, [conn]);

  useEffect(() => {
    if (!conn) return;
    // Movil: si se revoca el token, olvidar el emparejado y pedir escanear de nuevo.
    return api(conn).onEngineEvent((event) => {
      if (event.type !== "unauthorized" || !isPaired()) return;
      forgetConnection();
      setConn(null);
      setUnpaired({ reason: "Se revocó el acceso de este dispositivo." });
    });
  }, [conn]);

  if (unpaired)
    return (
      <PairScreen
        reason={unpaired.reason}
        onPaired={(paired) => {
          setUnpaired(null);
          setConn(paired);
        }}
      />
    );
  if (fatal)
    return (
      <div className="grid h-full place-items-center p-8">
        <div className="max-w-md space-y-3 text-center">
          <p className="font-medium text-danger">No se pudo conectar con el motor</p>
          <p className="break-words text-sm text-muted">{fatal}</p>
          <button type="button" className="btn" onClick={() => window.location.reload()}>
            Reintentar
          </button>
        </div>
      </div>
    );
  if (!conn)
    return (
      <div className="grid h-full place-items-center text-muted" role="status">
        <span className="flex items-center gap-3">
          <span className="typing" aria-hidden>
            <span />
            <span />
            <span />
          </span>
          Arrancando el motor…
        </span>
      </div>
    );
  return <Workspace api={api(conn)} />;
}

const clients = new WeakMap<EngineConnection, ApiClient>();
function api(conn: EngineConnection): ApiClient {
  let client = clients.get(conn);
  if (!client) clients.set(conn, (client = new ApiClient(conn)));
  return client;
}

function Workspace({ api: initialApi }: { api: ApiClient }) {
  const api = useMemo(() => initialApi, [initialApi]);
  const [conversations, setConversations] = useState<ConversationInfo[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [showSettings, setShowSettings] = useState(false);
  const [projects, setProjects] = useState<ProjectInfo[]>([]);
  const [project, setProject] = useState<string | null>(null);
  const [editingProject, setEditingProject] = useState<string | null>(null);
  const [menu, setMenu] = useState(false);
  const [defaultMode, setDefaultMode] = useState<Mode>("ask");
  const [defaultModel, setDefaultModel] = useState<{ provider: string; model: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const searchRef = useRef<HTMLInputElement>(null);

  // Quien llame a un refresh "viejo" (p. ej. al terminar una ejecucion) usa igualmente el
  // filtro actual, y solo se aplica la respuesta de la ultima peticion.
  const projectRef = useRef(project);
  projectRef.current = project;
  const refreshSeq = useRef(0);
  const refresh = useCallback(async () => {
    const seq = ++refreshSeq.current;
    try {
      const [list, projectList] = await Promise.all([
        api.listConversations(projectRef.current ?? undefined),
        api.listProjects(),
      ]);
      if (seq === refreshSeq.current) {
        setConversations(list);
        setProjects(projectList);
      }
      return list;
    } catch (e) {
      setError(String(e));
      return [];
    }
  }, [api, project]);

  const loadDefaults = useCallback(() => {
    api
      .getSettings()
      .then((v) => {
        setDefaultMode(v.settings.permissions.mode);
        applyAppearance(v.settings.appearance);
        void syncAppIcon(api).catch(() => {});
        document.title = v.settings.appearance.assistant_name || "Yarbis";
        const provider = v.settings.providers.find((p) => p.id === v.settings.default_provider);
        setDefaultModel(provider ? { provider: provider.id, model: provider.default_model } : null);
      })
      .catch(() => {});
  }, [api]);

  useEffect(() => {
    void refresh().then((list) => setSelected((current) => current ?? list[0]?.id ?? null));
    loadDefaults();
  }, [refresh, loadDefaults]);

  // Lo que hagan el movil u otra ventana aparece aqui sin recargar.
  const selectedRef = useRef(selected);
  selectedRef.current = selected;
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const soon = () => {
      clearTimeout(timer);
      timer = setTimeout(() => void refresh(), 150);
    };
    const off = api.onEngineEvent((event) => {
      if (event.type === "conversation.deleted" && event.conversation_id === selectedRef.current) {
        void refresh().then((list) => setSelected(list[0]?.id ?? null));
      } else if (
        event.type.startsWith("conversation.") ||
        event.type === "message.created" ||
        event.type === "run.finished" ||
        event.type === "resync"
      ) {
        soon();
      }
      if (event.type === "settings.updated" || event.type === "resync") loadDefaults();
    });
    return () => {
      clearTimeout(timer);
      off();
    };
  }, [api, refresh, loadDefaults]);

  const newConversation = async () => {
    setShowSettings(false);
    setEditingProject(null);
    setMenu(false);
    // Si ya hay una conversacion sin estrenar (sigue con el titulo inicial), se reutiliza
    // en vez de acumular "Nueva conversación" vacias en la lista.
    const blank = conversations.find((c) => DEFAULT_TITLES.has(c.title));
    if (blank) {
      setSelected(blank.id);
      return;
    }
    try {
      const created = await api.createConversation(project ? { project_id: project } : {});
      await refresh();
      setSelected(created.id);
    } catch (e) {
      setError(String(e));
    }
  };

  // Atajos: Ctrl/⌘+N nueva, Ctrl/⌘+K buscar, Ctrl/⌘+, ajustes, Esc cierra paneles.
  const shortcuts = useRef<(e: KeyboardEvent) => void>(() => {});
  shortcuts.current = (e: KeyboardEvent) => {
    const mod = e.ctrlKey || e.metaKey;
    if (mod && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "n") {
      e.preventDefault();
      void newConversation();
    } else if (mod && e.key.toLowerCase() === "k") {
      e.preventDefault();
      setMenu(true);
      requestAnimationFrame(() => searchRef.current?.focus());
    } else if (mod && e.key === ",") {
      e.preventDefault();
      setMenu(false);
      setEditingProject(null);
      setShowSettings(true);
    } else if (e.key === "Escape" && !e.defaultPrevented) {
      const target = e.target as HTMLElement | null;
      if (target?.closest("input, textarea, select, [role=dialog]")) return;
      if (menu) setMenu(false);
      else if (showSettings) setShowSettings(false);
      else if (editingProject) setEditingProject(null);
    }
  };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => shortcuts.current(e);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // "Nueva conversacion" desde el menu de la bandeja del sistema.
  const newConversationRef = useRef<() => Promise<void>>(async () => {});
  newConversationRef.current = newConversation;
  useEffect(() => {
    let off: (() => void) | undefined;
    let gone = false;
    void onTrayNewConversation(() => void newConversationRef.current()).then((unlisten) => {
      if (gone) unlisten();
      else off = unlisten;
    });
    return () => {
      gone = true;
      off?.();
    };
  }, []);

  const remove = async (id: string) => {
    try {
      await api.deleteConversation(id);
      const list = await refresh();
      if (selected === id) setSelected(list[0]?.id ?? null);
    } catch (e) {
      setError(String(e));
    }
  };

  return (
    <div className="flex h-full">
      <button
        type="button"
        aria-label="Abrir menú"
        aria-expanded={menu}
        className="btn-icon fixed left-2 top-2 z-20 md:hidden"
        onClick={() => setMenu(true)}
      >
        <Menu className="size-5" />
      </button>
      {/* Movil: cajon que entra desde la izquierda sobre un fondo oscurecido. Escritorio: fijo. */}
      <div
        aria-hidden
        className={`fixed inset-0 z-30 bg-black/40 transition-opacity md:hidden ${menu ? "opacity-100" : "pointer-events-none opacity-0"}`}
        onClick={() => setMenu(false)}
      />
      <div
        className={`fixed inset-y-0 left-0 z-40 transition-[translate,visibility] duration-200 ease-out md:visible md:static md:z-auto md:translate-none md:transition-none ${
          menu ? "visible translate-x-0 shadow-2xl" : "invisible -translate-x-full"
        }`}
      >
      <Sidebar
        ref={searchRef}
        settingsOpen={showSettings}
        conversations={conversations}
        selected={selected}
        onSelect={(id) => {
          setShowSettings(false);
          setEditingProject(null);
          setMenu(false);
          setSelected(id);
        }}
        onNew={() => void newConversation()}
        onDelete={(id) => void remove(id)}
        onSettings={() => {
          setMenu(false);
          setEditingProject(null);
          setShowSettings(true);
        }}
        api={api}
        projects={projects}
        project={project}
        onProject={(id) => {
          setProject(id);
          setSelected(null);
          setShowSettings(false);
          setEditingProject(null);
        }}
        onCreateProject={(name) => {
          void api
            .createProject(name)
            .then((created) => {
              setProject(created.id);
              setSelected(null);
              setShowSettings(false);
              setMenu(false);
              setEditingProject(created.id);
            })
            .catch((e: unknown) => setError(String(e)));
        }}
        onEditProject={(id) => {
          setShowSettings(false);
          setMenu(false);
          setEditingProject(id);
        }}
      />
      </div>
      <main className="flex min-w-0 flex-1 flex-col">
        <UpdateBanner api={api} />
        {error && (
          <div role="alert" className="flex items-start gap-2 bg-danger/10 py-2 pl-12 pr-3 text-sm text-danger md:px-4">
            <span className="min-w-0 flex-1 break-words">{error}</span>
            <button type="button" aria-label="Cerrar error" className="shrink-0 hover:opacity-70" onClick={() => setError(null)}>
              <X className="size-4" />
            </button>
          </div>
        )}
        <div className="min-h-0 flex-1">
        {showSettings ? (
          <SettingsPanel api={api} onClose={() => setShowSettings(false)} onSaved={loadDefaults} />
        ) : editingProject ? (
          <ProjectPanel
            key={editingProject}
            api={api}
            projectId={editingProject}
            onClose={() => setEditingProject(null)}
            onChanged={() => void refresh()}
            onDeleted={() => {
              setEditingProject(null);
              setProject(null);
              void refresh();
            }}
          />
        ) : selected ? (
          <ChatView key={selected} api={api} conversationId={selected} defaultMode={defaultMode} defaultModel={defaultModel} onActivity={() => void refresh()} />
        ) : (
          <div className="grid h-full place-items-center p-6">
            <div className="flex flex-col items-center gap-3 text-center">
              <p className="text-muted">
                {project ? "Este proyecto aún no tiene conversaciones." : "No hay ninguna conversación abierta."}
              </p>
              <button type="button" className="btn-primary" onClick={() => void newConversation()}>
                Empezar una conversación
              </button>
            </div>
          </div>
        )}
        </div>
      </main>
    </div>
  );
}

/** Titulo con el que nace una conversacion (con y sin tilde, por las ya guardadas). */
const DEFAULT_TITLES = new Set(["Nueva conversación", "Nueva conversacion"]);
