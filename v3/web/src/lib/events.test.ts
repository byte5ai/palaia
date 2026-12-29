import { act, renderHook, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { REOPEN_MS, useEventStream } from './events'
import { FakeEventSource } from './testEventSource'

describe('useEventStream', () => {
  it('reflects an immediate health snapshot and marks the connection open', async () => {
    const { result } = renderHook(() => useEventStream(FakeEventSource as unknown as typeof EventSource))
    const source = FakeEventSource.instances.at(-1)!

    act(() => {
      source.emit('open')
      source.emit('health', { data: { status: 'ok' }, ts: Date.now() / 1000 })
    })

    await waitFor(() => expect(result.current.connection).toBe('open'))
    expect(result.current.health).toEqual({ status: 'ok' })
  })

  it('increments the vault-change count on each memory.entry.* event — the badge that must update without reload', async () => {
    const { result } = renderHook(() => useEventStream(FakeEventSource as unknown as typeof EventSource))
    const source = FakeEventSource.instances.at(-1)!

    act(() => {
      source.emit('memory.entry.created', {
        event: 'memory.entry.created',
        vault: 'work',
        permalink: 'note',
        data: { path: 'note.md' },
      })
    })
    await waitFor(() => expect(result.current.vaultChangeCount).toBe(1))

    act(() => {
      source.emit('memory.entry.updated', {
        event: 'memory.entry.updated',
        vault: 'work',
        permalink: 'a',
        data: { path: 'a.md' },
      })
    })
    await waitFor(() => expect(result.current.vaultChangeCount).toBe(2))
    expect(result.current.lastVaultChange).toMatchObject({
      event: 'memory.entry.updated',
      vault: 'work',
      permalink: 'a',
      data: { path: 'a.md' },
    })
  })

  it('keeps a bounded, newest-first history of memory.entry.* events for the activity feed', async () => {
    const { result } = renderHook(() => useEventStream(FakeEventSource as unknown as typeof EventSource))
    const source = FakeEventSource.instances.at(-1)!

    act(() => {
      source.emit('memory.entry.created', {
        event: 'memory.entry.created',
        vault: 'work',
        permalink: 'note',
        data: { path: 'note.md' },
      })
    })
    await waitFor(() => expect(result.current.recentChanges).toHaveLength(1))

    act(() => {
      source.emit('memory.entry.deleted', {
        event: 'memory.entry.deleted',
        vault: 'work',
        permalink: 'a',
        data: { path: 'a.md' },
      })
    })
    await waitFor(() => expect(result.current.recentChanges).toHaveLength(2))
    expect(result.current.recentChanges[0]).toMatchObject({
      event: 'memory.entry.deleted',
      data: { path: 'a.md' },
    })
    expect(result.current.recentChanges[1]).toMatchObject({
      event: 'memory.entry.created',
      data: { path: 'note.md' },
    })
  })

  it('increments agentActivityCount on session.* and message.* events (SPEC-405: no polling loop)', async () => {
    const { result } = renderHook(() => useEventStream(FakeEventSource as unknown as typeof EventSource))
    const source = FakeEventSource.instances.at(-1)!

    expect(result.current.agentActivityCount).toBe(0)

    act(() => {
      source.emit('session.registered', { event: 'session.registered', data: { handle: 'abc' } })
    })
    await waitFor(() => expect(result.current.agentActivityCount).toBe(1))

    act(() => {
      source.emit('message.sent', { event: 'message.sent', data: { id: 'm1' } })
    })
    await waitFor(() => expect(result.current.agentActivityCount).toBe(2))

    act(() => {
      source.emit('session.stale', { event: 'session.stale', data: { handle: 'abc' } })
    })
    await waitFor(() => expect(result.current.agentActivityCount).toBe(3))
  })

  it('counts the palaia agent runs that ended, not those that start (issue 1288)', async () => {
    const { result } = renderHook(() => useEventStream(FakeEventSource as unknown as typeof EventSource))
    const source = FakeEventSource.instances.at(-1)!

    act(() => {
      source.emit('agent.run.started', { event: 'agent.run.started', data: { agent: 'a' } })
      source.emit('agent.run.failed', { event: 'agent.run.failed', data: { agent: 'a' } })
      source.emit('agent.run.finished', { event: 'agent.run.finished', data: { agent: 'a' } })
    })
    await waitFor(() => expect(result.current.agentRunCount).toBe(2))
  })

  it('reports reconnecting after a drop that follows a successful connection', async () => {
    const { result } = renderHook(() => useEventStream(FakeEventSource as unknown as typeof EventSource))
    const source = FakeEventSource.instances.at(-1)!

    act(() => {
      source.emit('open')
    })
    await waitFor(() => expect(result.current.connection).toBe('open'))

    act(() => {
      source.emit('error')
    })
    await waitFor(() => expect(result.current.connection).toBe('reconnecting'))
  })

  it("says palaia can't be reached when the very first attempt fails, not 'connecting' forever", async () => {
    const { result } = renderHook(() => useEventStream(FakeEventSource as unknown as typeof EventSource))
    const source = FakeEventSource.instances.at(-1)!
    expect(result.current.connection).toBe('connecting')

    act(() => {
      source.emit('error')
    })
    await waitFor(() => expect(result.current.connection).toBe('reconnecting'))
  })

  it('opens a new stream once the browser gave up on the old one (a 502 while palaia restarts)', () => {
    vi.useFakeTimers()
    try {
      const { result } = renderHook(() => useEventStream(FakeEventSource as unknown as typeof EventSource))
      const first = FakeEventSource.instances.at(-1)!
      act(() => {
        first.readyState = 2
        first.emit('error')
      })
      expect(result.current.connection).toBe('reconnecting')
      act(() => {
        vi.advanceTimersByTime(REOPEN_MS)
      })
      const second = FakeEventSource.instances.at(-1)!
      expect(second).not.toBe(first)
      expect(result.current.connection).toBe('reconnecting')
      act(() => second.emit('open'))
      expect(result.current.connection).toBe('open')
    } finally {
      vi.useRealTimers()
    }
  })

  it('closes the underlying source on unmount', () => {
    const { unmount } = renderHook(() =>
      useEventStream(FakeEventSource as unknown as typeof EventSource),
    )
    const source = FakeEventSource.instances.at(-1)!

    unmount()

    expect(source.closed).toBe(true)
  })
})
