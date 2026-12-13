import { Menu } from "lucide-react";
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
      setUnpaired({ reason: "Se revoco el acceso de este dispositivo." });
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
  if (fatal) return <div className="grid h-full place-items-center p-8 text-danger">{fatal}</div>;
  if (!conn) return <div className="grid h-full place-items-center text-muted">Arrancando el motor…</div>;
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
    const created = await api.createConversation(project ? { project_id: project } : {});
    await refresh();
    setShowSettings(false);
    setEditingProject(null);
    setSelected(created.id);
  };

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
        aria-label="Abrir menu"
        className="btn-icon fixed left-2 top-2 z-20 md:hidden"
        onClick={() => setMenu(true)}
      >
        <Menu className="size-5" />
      </button>
      <div
        className={`${menu ? "fixed inset-0 z-30 flex bg-black/30" : "hidden"} md:static md:flex md:bg-transparent`}
        onClick={(e) => e.target === e.currentTarget && setMenu(false)}
      >
      <Sidebar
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
        onSettings={() => setShowSettings(true)}
        api={api}
        projects={projects}
        project={project}
        onProject={(id) => {
          setProject(id);
          setSelected(null);
          setShowSettings(false);
          setEditingProject(null);
        }}
        onNewProject={() => {
          const name = window.prompt("Nombre del proyecto");
          if (!name?.trim()) return;
          void api.createProject(name.trim()).then((created) => {
            setProject(created.id);
            setSelected(null);
            setShowSettings(false);
            setEditingProject(created.id);
          });
        }}
        onEditProject={(id) => {
          setShowSettings(false);
          setEditingProject(id);
        }}
      />
      </div>
      <main className="flex min-w-0 flex-1 flex-col">
        <UpdateBanner api={api} />
        {error && <div className="bg-danger/10 px-4 py-2 text-sm text-danger">{error}</div>}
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
          <div className="grid h-full place-items-center">
            <button type="button" className="btn-primary" onClick={() => void newConversation()}>
              Empezar una conversacion
            </button>
          </div>
        )}
        </div>
      </main>
    </div>
  );
}
