import { setLanguageReader, tr, type Language } from '../lib/language.ts'

const KEY = 'paper-atlas-language'

export const LANGUAGES: [Language, string][] = [['en', 'English'], ['pt', 'Português']]
export const language: Language = localStorage.getItem(KEY) === 'pt' ? 'pt' : 'en'
export const LOCALE = language === 'pt' ? 'pt-BR' : 'en-GB'

setLanguageReader(() => language)
document.documentElement.lang = language === 'pt' ? 'pt-BR' : 'en'

/** Labels are read once at load, so a change reloads the page. The URL keeps the current view. */
export function setLanguage(next: Language) {
  localStorage.setItem(KEY, next)
  location.reload()
}

export { tr }
