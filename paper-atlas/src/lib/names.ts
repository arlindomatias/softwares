/** Splits `King Jr.` into surname and generational suffix. Júnior, Filho and Neto stay in the surname. */
export function splitSuffix(last: string): { family: string; suffix: string } {
  const match = /^(.*?\S),?\s+(Jr\.?|Sr\.?|II|III|IV)$/.exec(last)
  return match ? { family: match[1], suffix: match[2] } : { family: last, suffix: '' }
}
