import { expect, it, vi } from 'vitest'
import { setup } from './helpers.ts'

it('quits only when the program allows it', async () => {
  const { send } = setup()
  expect((await send('GET', '/app')).json).toEqual({ name: 'paper-atlas', canQuit: false })
  expect((await send('POST', '/quit')).status).toBe(404)

  const quit = vi.fn()
  const portable = setup({ quit })
  expect((await portable.send('GET', '/app')).json.canQuit).toBe(true)
  expect((await portable.send('POST', '/quit')).status).toBe(204)
  await vi.waitFor(() => expect(quit).toHaveBeenCalledOnce())
})

it('answers in English unless the client asks for Portuguese', async () => {
  const { app } = setup()
  const message = async (language?: string) => {
    const response = await app.request('/api/articles/9', { headers: language ? { 'Accept-Language': language } : {} })
    return (await response.json()).message
  }
  expect(await message()).toBe('Article not found.')
  expect(await Promise.all([message('pt'), message('en')])).toEqual(['Artigo não encontrado.', 'Article not found.'])
})
