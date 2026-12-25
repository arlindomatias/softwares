import type { ApiError } from '../lib/types.ts'
import { tr } from '../lib/language.ts'

const STATUS = {
  bad_request: 400,
  not_found: 404,
  duplicate: 409,
  doi_not_found: 404,
  network: 502,
  conflict: 409,
  internal: 500,
} as const

export class Fail extends Error {
  code: ApiError['error']
  articleId: number | undefined

  constructor(code: ApiError['error'], message: string, articleId?: number) {
    super(message)
    this.code = code
    this.articleId = articleId
  }

  get status() {
    return STATUS[this.code]
  }

  get body(): ApiError {
    return { error: this.code, message: this.message, articleId: this.articleId }
  }
}

export const bad = (message = tr('Invalid request.', 'Requisição inválida.')) => new Fail('bad_request', message)
