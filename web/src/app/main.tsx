import { QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import App from "@/app/app";
import {
  reloadOnMissingChunk,
  startServiceWorker,
  watchInstall,
} from "@/lib/pwa";
import { createQueryClient } from "@/lib/query";

import "@/index.css";

const container = document.getElementById("root");
if (!container) throw new Error("missing #root element");

watchInstall();
if (import.meta.env.PROD) {
  startServiceWorker();
  reloadOnMissingChunk();
}

createRoot(container).render(
  <StrictMode>
    <QueryClientProvider client={createQueryClient()}>
      <App />
    </QueryClientProvider>
  </StrictMode>,
);
