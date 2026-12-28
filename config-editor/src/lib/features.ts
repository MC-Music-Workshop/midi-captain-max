// Features that are on main but not released yet.
//
// The Assistant (#230) shows in `tauri dev` and in alpha and beta builds, where
// vite.config.js sets VITE_MCM_ASSISTANT=1. Other builds leave it out; to include
// it, set the variable yourself (`VITE_MCM_ASSISTANT=1 npm run tauri build`).
export const ASSISTANT_ENABLED: boolean =
  import.meta.env.DEV || import.meta.env.VITE_MCM_ASSISTANT === '1';
