import { expect, test } from 'vitest'
import { buildQuery } from '../src/shared/query.ts'

const build = (all: string, any = '', none = '', field: 'ti' | 'tiab' = 'tiab') => buildQuery({ all, any, none, field })

test('builds PubMed searches', () => {
  expect(build('exercise, insulin sensitivity')).toBe('exercise[tiab] AND "insulin sensitivity"[tiab]')
  expect(build('', 'gut microbiota, gut microbiome')).toBe('"gut microbiota"[tiab] OR "gut microbiome"[tiab]')
  expect(build('sleep', 'mice, rats', 'review', 'ti')).toBe('(sleep[ti] AND (mice[ti] OR rats[ti])) NOT (review[ti])')
  expect(build('', 'a, b', 'c')).toBe('(a[tiab] OR b[tiab]) NOT (c[tiab])')
  expect(build('', '', 'mice')).toBe('')
})
