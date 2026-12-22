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
