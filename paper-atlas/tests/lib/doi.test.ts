import { describe, expect, it } from 'vitest'
import { findDoi, parseDoi } from '../../src/lib/doi.ts'

describe('parseDoi', () => {
  it.each([
    ['10.1000/XYZ', '10.1000/xyz'],
    [' doi: 10.1000/xyz. ', '10.1000/xyz'],
    ['https://doi.org/10.1016/S0140-6736(05)12345-6', '10.1016/s0140-6736(05)12345-6'],
    ['http://dx.doi.org/10.1000%2Fabc?utm=1', '10.1000/abc'],
    ['10.1002/(SICI)1097-0142(19960501)77:9<1905::AID-CNCR2>3.0.CO;2-V', '10.1002/(sici)1097-0142(19960501)77:9<1905::aid-cncr2>3.0.co;2-v'],
  ])('%s', (input, doi) => expect(parseDoi(input)).toBe(doi))

  it.each(['', 'abc', '10.1000/', 'see 10.1000/xyz', 'https://example.org/10.1000/x'])('rejects %j', (input) =>
    expect(parseDoi(input)).toBeNull(),
  )
})

describe('findDoi', () => {
  it.each([
    ['Text (doi: 10.1016/s0140-6736(05)12345-6).', '10.1016/s0140-6736(05)12345-6'],
    ['(https://doi.org/10.1000/abc), and', '10.1000/abc'],
    ['https://doi.org/10.1038/s41586-\n020-2649-2 Nature', '10.1038/s41586-020-2649-2'],
    ['DOI 10.1016/j.\ncell.2020.01.001', '10.1016/j.cell.2020.01.001'],
    ['doi:10.1016/j.cell.\n2020.01.001', '10.1016/j.cell.2020.01.001'],
    ['doi:10.1000/abc123.\nThe authors', '10.1000/abc123'],
    ['doi:10.1000/abc123.\n2021 Elsevier', '10.1000/abc123'],
    ['doi: 10.1000/abc123\nAbstract', '10.1000/abc123'],
    ['<a>10.1000/abc</a>', '10.1000/abc'],
  ])('%j', (text, doi) => expect(findDoi(text)).toBe(doi))

  it('returns null without a DOI', () => expect(findDoi('version 10.5 of 3/4')).toBeNull())
})
