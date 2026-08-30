/// <reference types="vite/client" />

// Typed access to the env vars this app reads (Vite exposes VITE_-prefixed keys).
interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
