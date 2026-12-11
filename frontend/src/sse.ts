export type SSEEvent = { event: string; data: unknown }

/** Parses a text/event-stream body. EventSource can't be used: the endpoint is POST with a Bearer header. */
export async function* parseSSE(body: ReadableStream<Uint8Array>): AsyncGenerator<SSEEvent> {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  const flush = (block: string): SSEEvent | null => {
    let event = 'message'
    const data: string[] = []
    for (const line of block.split('\n')) {
      if (line.startsWith('event:')) event = line.slice(6).trim()
      else if (line.startsWith('data:')) data.push(line.slice(5).trimStart())
    }
    if (data.length === 0) return null
    const raw = data.join('\n')
    try {
      return { event, data: JSON.parse(raw) }
    } catch {
      return { event, data: raw }
    }
  }
  for (;;) {
    const { done, value } = await reader.read()
    buffer += decoder.decode(value, { stream: !done }).replace(/\r\n/g, '\n')
    let idx: number
    while ((idx = buffer.indexOf('\n\n')) !== -1) {
      const ev = flush(buffer.slice(0, idx))
      buffer = buffer.slice(idx + 2)
      if (ev) yield ev
    }
    if (done) break
  }
  if (buffer.trim()) {
    const ev = flush(buffer)
    if (ev) yield ev
  }
}
