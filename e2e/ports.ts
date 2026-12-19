// Set E2E_API_PORT and E2E_WEB_PORT when the usual ports are taken by another project.
export const API_URL = `http://localhost:${process.env.E2E_API_PORT ?? 8000}`
export const WEB_URL = `http://localhost:${process.env.E2E_WEB_PORT ?? 5173}`
