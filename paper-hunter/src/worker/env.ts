export interface Env {
  DB: D1Database
  /** Signs sessions and encrypts the NCBI key. */
  APP_SECRET: string
  OWNER_EMAIL: string
  GOOGLE_CLIENT_ID: string
  GOOGLE_CLIENT_SECRET: string
  /** Local development only. Ignored outside localhost. */
  DEV_LOGIN?: string
}
