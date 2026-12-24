import { Menu } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiClient } from "./api/client";
import { forgetConnection, isPaired, NotPairedError, resolveConnection, type EngineConnection } from "./api/connection";
import type { ConversationInfo, Mode, ProjectInfo } from "./api/types";
import { ArtifactGallery } from "./components/ArtifactGallery";
import { ArtifactPanel } from "./components/ArtifactPanel";
import { BootSequence } from "./components/BootSequence";
import { ChatView } from "./components/ChatView";
import { ConnectionBanner } from "./components/ConnectionBanner";
import { ConversationMenu } from "./components/ConversationMenu";
import { HandsFree } from "./components/HandsFree";
import { HoloBackdrop } from "./components/HoloBackdrop";
import { PairScreen } from "./components/PairScreen";
import { ProjectPanel } from "./components/ProjectPanel";
import { SettingsPanel } from "./components/SettingsPanel";
import { SharedArtifact } from "./components/SharedArtifact";
import { Sidebar } from "./components/Sidebar";
import { Toaster } from "./components/Toaster";
import { UpdateBanner } from "./components/UpdateBanner";
import { syncAppIcon } from "./lib/app-icon";
import { applyAppearance } from "./lib/appearance";
import { onOpenConversation, onTrayNewConversation } from "./lib/desktop";
import { QuickWindow } from "./components/QuickWindow";
import { VoiceBubble } from "./components/VoiceBubble";
import { startDesktopNotifications } from "./lib/desktop-notify";
import { startPresence, type PresenceHandle } from "./lib/presence";
import { feedback, unlockAudioOnGesture } from "./lib/sounds";
import { toast } from "./lib/toast";
import { followVisualViewport } from "./lib/viewport";

const PARAMS = new URLSearchParams(window.location.search);
/** Enlace publico de un artefacto: no necesita sesion ni motor emparejado. */
const SHARE_TOKEN = PARAMS.get("share");
/** Ventana propia de un artefacto (abierta desde el panel). */
const STANDALONE_ARTIFACT = PARAMS.get("artifact");
/** Ventana rapida del atajo global (escritorio). */
const QUICK = PARAMS.has("quick");
const BUBBLE = PARAMS.has("bubble");

export function App({ connection }: { connection?: EngineConnection }) {
  if (SHARE_TOKEN) return <SharedArtifact token={SHARE_TOKEN} />;
  return <EngineApp connection={connection} />;
}

function EngineApp({ connection }: { connection?: EngineConnection }) {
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
  if (!conn && BUBBLE) return null; // la burbuja no muestra «Arrancando…»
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
  if (STANDALONE_ARTIFACT) return <ArtifactPanel api={api(conn)} artifactId={STANDALONE_ARTIFACT} refresh={0} standalone />;
  if (QUICK) return <QuickWindow api={api(conn)} />;
  if (BUBBLE) return <VoiceBubble api={api(conn)} />;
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
  // Chat temporal abierto: no esta en la lista y se borra al salir de el.
  const temporary = useRef<string | null>(null);
  const creatingTemporary = useRef(false); // una doble pulsacion crearia dos
  const runningRef = useRef<ReadonlySet<string>>(new Set());
  /** Unica forma de cambiar de conversacion. False: te quedas en el chat temporal. */
  const select = useCallback(
    (next: string | null | ((current: string | null) => string | null)): boolean => {
      const leaving = temporary.current;
      const target = typeof next === "function" ? next(selectedRef.current) : next;
      if (leaving && target !== leaving) {
        const working = runningRef.current.has(leaving);
        if (working && !window.confirm("Este chat temporal sigue trabajando. ¿Detenerlo y borrarlo?")) return false;
        temporary.current = null;
        api.deleteConversation(leaving).catch(toast.error);
      }
      selectedRef.current = target;
      setSelected(target);
      return true;
    },
    [api],
  );
  const selectedRef = useRef(selected);
  // Al cerrar o recargar la pagina tampoco queda nada (si no llega, lo borra el motor al arrancar).
  useEffect(() => {
    const leave = (e: PageTransitionEvent) => {
      if (!temporary.current || e.persisted) return;
      void api.deleteConversation(temporary.current, true).catch(() => {});
    };
    window.addEventListener("pagehide", leave);
    return () => window.removeEventListener("pagehide", leave);
  }, [api]);
  // Resultado de busqueda «en mensajes»: abrir la conversacion con la busqueda ya escrita.
  const [jumpSearch, setJumpSearch] = useState<{ id: string; query: string; n: number } | null>(null);
  const [showSettings, setShowSettings] = useState(false);
  const [showGallery, setShowGallery] = useState(false);
  const [projects, setProjects] = useState<ProjectInfo[]>([]);
  const [project, setProject] = useState<string | null>(null);
  const [editingProject, setEditingProject] = useState<string | null>(null);
  // ?menu=1 abre el cajon al cargar (lo usan las capturas del simulador de iPhone en CI).
  const [menu, setMenu] = useState(() => new URLSearchParams(window.location.search).get("menu") === "1");
  const swipe = useRef<{ x: number; y: number } | null>(null);
  const edge = useRef<{ x: number; y: number } | null>(null);
  useEffect(() => {
    if (selected) setUnread((set) => with_(set, selected, false));
  }, [selected]);
  // Conversaciones que estan respondiendo y respuestas que aun no has visto (barra lateral).
  const [running, setRunning] = useState<ReadonlySet<string>>(new Set());
  runningRef.current = running;
  const [unread, setUnread] = useState<ReadonlySet<string>>(new Set());
  const [defaultMode, setDefaultMode] = useState<Mode>("ask");
  const [defaultModel, setDefaultModel] = useState<{ provider: string; model: string } | null>(null);
  const [loading, setLoading] = useState(true);
  const [showArchived, setShowArchived] = useState(false);
  const [renaming, setRenaming] = useState<string | null>(null);
  const setError = (e: unknown) => toast.error(e);
  const searchRef = useRef<HTMLInputElement>(null);

  // Quien llame a un refresh "viejo" (p. ej. al terminar una ejecucion) usa igualmente el
  // filtro actual, y solo se aplica la respuesta de la ultima peticion.
  const projectRef = useRef(project);
  projectRef.current = project;
  const archivedRef = useRef(showArchived);
  archivedRef.current = showArchived;
  const refreshSeq = useRef(0);
  const refresh = useCallback(async () => {
    const seq = ++refreshSeq.current;
    try {
      const [list, projectList] = await Promise.all([
        api.listConversations(projectRef.current ?? undefined, archivedRef.current),
        api.listProjects(),
      ]);
      if (seq === refreshSeq.current) {
        setConversations(list);
        setProjects(projectList);
        // El listado sabe que ejecuciones siguen en curso (p. ej. tras recargar).
        // El chat temporal no sale en el: se conserva lo que dijeron los eventos.
        const ids = list.filter((c) => c.running).map((c) => c.id);
        setRunning((set) => new Set(temporary.current && set.has(temporary.current) ? [...ids, temporary.current] : ids));
      }
      return list;
    } catch (e) {
      toast.error(e);
      return [];
    } finally {
      if (seq === refreshSeq.current) setLoading(false);
    }
  }, [api, project, showArchived]);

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
    void refresh().then((list) => select((current) => current ?? list[0]?.id ?? null));
    loadDefaults();
  }, [refresh, loadDefaults]);

  // Lo que hagan el movil u otra ventana aparece aqui sin recargar.
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const soon = () => {
      clearTimeout(timer);
      timer = setTimeout(() => void refresh(), 150);
    };
    const off = api.onEngineEvent((event) => {
      const id = event.conversation_id;
      if (id && event.type === "run.started") setRunning((set) => with_(set, id, true));
      if (id && event.type === "run.finished") {
        setRunning((set) => with_(set, id, false));
        feedback("done");
        if (id !== selectedRef.current || document.visibilityState !== "visible") setUnread((set) => with_(set, id, true));
      }
      if (event.type === "conversation.deleted" && event.conversation_id === selectedRef.current) {
        temporary.current = null; // ya no existe: no hay que borrarlo otra vez
        void refresh().then((list) => select(list[0]?.id ?? null));
      } else if (
        event.type.startsWith("conversation.") ||
        event.type === "message.created" ||
        event.type === "followup.changed" ||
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
      select(blank.id);
      return;
    }
    try {
      const created = await api.createConversation(project ? { project_id: project } : {});
      await refresh();
      select(created.id);
    } catch (e) {
      setError(e);
    }
  };

  const newTemporary = async () => {
    setShowSettings(false);
    setEditingProject(null);
    setShowGallery(false);
    setMenu(false);
    if (creatingTemporary.current || !select(null)) return;
    creatingTemporary.current = true;
    try {
      const created = await api.createConversation({ title: "Chat temporal", temporary: true });
      temporary.current = created.id;
      select(created.id);
    } catch (e) {
      setError(e);
    } finally {
      creatingTemporary.current = false;
    }
  };

  /** Seguir en una copia: la original queda como esta. */
  const fork = async (id: string, until: { turn: number; text: string } | null = null) => {
    try {
      const created = await api.forkConversation(id, until);
      await refresh();
      select(created.id);
      toast.success("Sigues en una copia. La conversación original no cambia.");
    } catch (e) {
      setError(e);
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
    } else if (e.key === "F2" && selected && !showSettings && !editingProject) {
      const target = e.target as HTMLElement | null;
      if (target?.closest("input, textarea, select")) return;
      e.preventDefault();
      setMenu(true);
      setRenaming(selected);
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

  // "Abrir en Yarbis" desde la ventana rapida del atajo global.
  useEffect(() => {
    let off: (() => void) | undefined;
    let gone = false;
    void onOpenConversation((id) => {
      void refresh().then(() => select(id));
    }).then((unlisten) => {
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
      if (selected === id) select(list[0]?.id ?? null);
      toast.success("Conversación borrada.");
    } catch (e) {
      setError(e);
    }
  };

  const patch = async (id: string, body: Parameters<ApiClient["patchConversation"]>[1], done?: string, undo?: () => void) => {
    try {
      await api.patchConversation(id, body);
      await refresh();
      if (done) toast.success(done, undo ? { label: "Deshacer", run: undo } : undefined);
    } catch (e) {
      setError(e);
    }
  };
  const rename = (id: string, title: string) => void patch(id, { title });
  const pin = (id: string, pinned: boolean) => void patch(id, { pinned }, pinned ? "Fijada arriba." : undefined);
  const archive = (id: string, archived: boolean) =>
    void patch(id, { archived }, archived ? "Conversación archivada." : "Conversación recuperada.", () => void patch(id, { archived: !archived }));
  const move = (id: string, projectId: string | null) => {
    const name = projects.find((p) => p.id === projectId)?.name;
    const before = (conversations.find((c) => c.id === id)?.settings as { project_id?: string | null } | undefined)?.project_id ?? null;
    void patch(id, { project_id: projectId }, name ? `Movida a «${name}».` : "Quitada del proyecto.", () => void patch(id, { project_id: before }));
  };

  // Presencia: el motor solo avisa de lo que no tienes delante.
  const presence = useRef<PresenceHandle | null>(null);
  const viewing = showSettings || editingProject || showGallery ? null : selected;
  // Abrir ajustes, un proyecto u otra conversacion cierra la galeria.
  useEffect(() => {
    if (showSettings || editingProject) setShowGallery(false);
  }, [showSettings, editingProject]);
  useEffect(() => {
    presence.current = startPresence(api, null);
    return () => {
      presence.current?.stop();
      presence.current = null;
    };
  }, [api]);
  useEffect(() => {
    presence.current?.setConversation(viewing);
  }, [viewing]);

  // Avisos nativos del sistema en el escritorio (Tauri).
  const openFromNotification = useRef<(id: string) => void>(() => {});
  openFromNotification.current = (id: string) => {
    setShowGallery(false);
    setShowSettings(false);
    setEditingProject(null);
    setMenu(false);
    select(id);
  };
  useEffect(() => startDesktopNotifications(api, (id) => openFromNotification.current(id)), [api]);
  useEffect(() => unlockAudioOnGesture(), []);
  useEffect(() => followVisualViewport(), []);

  return (
    <div
      className="flex h-full"
      // Movil: deslizar desde el borde izquierdo abre el cajon.
      onTouchStart={(e) => {
        const t = e.touches[0]!;
        edge.current = !menu && t.clientX < 24 && window.innerWidth < 768 ? { x: t.clientX, y: t.clientY } : null;
      }}
      onTouchEnd={(e) => {
        const start = edge.current;
        edge.current = null;
        const t = e.changedTouches[0];
        if (!start || !t) return;
        const dx = t.clientX - start.x;
        if (dx > 50 && dx > Math.abs(t.clientY - start.y) * 1.5) setMenu(true);
      }}
    >
      <HoloBackdrop />
      <BootSequence />
      <ConnectionBanner api={api} />
      <HandsFree api={api} />
      <button
        type="button"
        aria-label="Abrir menú"
        aria-expanded={menu}
        className="btn-icon fixed left-2 top-[calc(env(safe-area-inset-top,0px)+0.5rem)] z-20 size-10 md:hidden"
        onClick={() => setMenu(true)}
      >
        <Menu className="size-5" />
      </button>
      {/* Movil: cajon que entra desde la izquierda sobre un fondo oscurecido. Escritorio: fijo. */}
      <div
        aria-hidden
        className={`fixed inset-0 z-30 bg-black/40 backdrop-blur-[2px] transition-opacity md:hidden ${menu ? "opacity-100" : "pointer-events-none opacity-0"}`}
        onClick={() => setMenu(false)}
      />
      <div
        className={`holo-layer fixed inset-y-0 left-0 z-40 pt-safe pb-safe bg-sidebar transition-[translate,visibility] duration-200 ease-out md:visible md:static md:z-auto md:translate-none md:bg-transparent md:p-0 md:transition-none ${
          menu ? "visible translate-x-0 shadow-2xl" : "invisible -translate-x-full"
        }`}
        // Movil: deslizar hacia la izquierda cierra el cajon; Esc tambien.
        onTouchStart={(e) => (swipe.current = { x: e.touches[0]!.clientX, y: e.touches[0]!.clientY })}
        onTouchEnd={(e) => {
          const start = swipe.current;
          swipe.current = null;
          const t = e.changedTouches[0];
          if (!start || !t) return;
          const dx = t.clientX - start.x;
          if (dx < -60 && Math.abs(dx) > Math.abs(t.clientY - start.y) * 1.5) setMenu(false);
        }}
        onKeyDown={(e) => {
          if (e.key === "Escape" && menu) setMenu(false);
        }}
      >
      <Sidebar
        ref={searchRef}
        settingsOpen={showSettings}
        conversations={conversations}
        selected={selected}
        onSelect={(id) => {
          setShowSettings(false);
          setEditingProject(null);
          setShowGallery(false);
          setMenu(false);
          select(id);
        }}
        onArtifacts={() => {
          setShowSettings(false);
          setEditingProject(null);
          setMenu(false);
          setShowGallery(true);
        }}
        artifactsOpen={showGallery}
        onOpenHit={(id, query) => {
          setShowSettings(false);
          setEditingProject(null);
          setMenu(false);
          setJumpSearch((j) => ({ id, query, n: (j?.n ?? 0) + 1 }));
          select(id);
        }}
        onNew={() => void newConversation()}
        onTemporary={() => void newTemporary()}
        onDelete={(id) => void remove(id)}
        onRename={rename}
        onMove={move}
        onArchive={archive}
        onPin={pin}
        running={running}
        unread={unread}
        renaming={renaming}
        onRenaming={setRenaming}
        showArchived={showArchived}
        onShowArchived={setShowArchived}
        loading={loading}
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
          select(null);
          setShowSettings(false);
          setEditingProject(null);
        }}
        onCreateProject={(name) => {
          void api
            .createProject(name)
            .then((created) => {
              setProject(created.id);
              select(null);
              setShowSettings(false);
              setMenu(false);
              setEditingProject(created.id);
            })
            .catch(setError);
        }}
        onEditProject={(id) => {
          setShowSettings(false);
          setMenu(false);
          setEditingProject(id);
        }}
      />
      </div>
      <main className="holo-layer flex min-w-0 flex-1 flex-col">
        <UpdateBanner api={api} />
        <div className="min-h-0 flex-1">
        {showGallery ? (
          <ArtifactGallery
            api={api}
            onClose={() => setShowGallery(false)}
            onOpenConversation={(id) => {
              setShowGallery(false);
              setProject(null);
              select(id);
            }}
          />
        ) : showSettings ? (
          <SettingsPanel api={api} onClose={() => setShowSettings(false)} onSaved={loadDefaults} onOpenConversation={(id) => openFromNotification.current(id)} />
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
          <ChatView
            key={jumpSearch?.id === selected ? `${selected}:${jumpSearch.n}` : selected}
            api={api}
            conversationId={selected}
            defaultMode={defaultMode}
            defaultModel={defaultModel}
            onActivity={() => void refresh()}
            onFork={(until) => void fork(selected, until)}
            onDiscard={() => select(conversations[0]?.id ?? null)}
            initialSearch={jumpSearch?.id === selected ? jumpSearch.query : undefined}
            onOpenGallery={() => {
              setMenu(false);
              setShowGallery(true);
            }}
            headerMenu={(c, actions) => (
              <ConversationMenu
                conversation={c}
                projects={projects}
                visible
                confirmDelete
                className="shrink-0"
                onPin={(pinned) => pin(c.id, pinned)}
                onRename={actions.rename}
                onMove={(projectId) => move(c.id, projectId)}
                onArchive={(archived) => archive(c.id, archived)}
                onDelete={() => void remove(c.id)}
                onFork={() => void fork(c.id)}
                onExport={actions.copyMarkdown}
              />
            )}
          />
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
      <Toaster />
    </div>
  );
}

/** Titulo con el que nace una conversacion (con y sin tilde, por las ya guardadas). */
const DEFAULT_TITLES = new Set(["Nueva conversación", "Nueva conversacion"]);

/** Copia de un conjunto con `id` dentro o fuera (sin cambiar la referencia si no cambia nada). */
function with_(set: ReadonlySet<string>, id: string, present: boolean): ReadonlySet<string> {
  if (set.has(id) === present) return set;
  const next = new Set(set);
  if (present) next.add(id);
  else next.delete(id);
  return next;
}
