import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import "./index.css";
import { applyAppearance, cachedAppearance } from "./lib/appearance";

// Antes de pintar nada: la ultima apariencia conocida (sin destello de colores por defecto).
applyAppearance(cachedAppearance(), { persist: false });

const root = document.getElementById("root");
if (!root) throw new Error("Falta #root");
createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);

// PWA (movil por HTTPS): service worker para poder instalarla. Nunca en la app de escritorio.
if ("serviceWorker" in navigator && window.isSecureContext && location.protocol === "https:" && !("__TAURI_INTERNALS__" in window)) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch((error: unknown) => console.warn("Sin service worker", error));
  });
}
