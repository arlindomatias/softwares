export type Language = 'en' | 'pt'

let read: () => Language = () => 'en'

/** The client reads its saved choice. The server reads the language of the current request. */
export function setLanguageReader(reader: () => Language) {
  read = reader
}

/** Text for the user. English is the default. */
export const tr = (en: string, pt: string): string => (read() === 'pt' ? pt : en)
