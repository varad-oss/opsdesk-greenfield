/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string
  /** "true" serves API calls from the MSW fixtures instead of the backend. */
  readonly VITE_MOCKS?: string
}
