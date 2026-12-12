type ServerEvent = { event: string; data: string };

function parseEvent(block: string): ServerEvent | undefined {
  const data: string[] = [];
  let event = "message";

  for (const line of block.split(/\r\n|\n|\r/)) {
    const separator = line.indexOf(":");
    const field = separator === -1 ? line : line.slice(0, separator);
    const value = separator === -1 ? "" : line.slice(separator + 1).replace(/^ /, "");
    if (field === "event") event = value;
    if (field === "data") data.push(value);
  }

  return data.length ? { event, data: data.join("\n") } : undefined;
}

export async function* readEvents(body: ReadableStream<Uint8Array>, signal: AbortSignal) {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  const abort = () => void reader.cancel().catch(() => undefined);
  signal.addEventListener("abort", abort, { once: true });
  let buffer = "";

  try {
    while (true) {
      signal.throwIfAborted();
      const { done, value } = await reader.read();
      signal.throwIfAborted();
      if (done) return;
      buffer += decoder.decode(value, { stream: true });

      // CRLF needs to be treated as one newline, including across chunks.
      for (let boundary = /\r\n\r\n|\n\n|\r\r(?!\n)/.exec(buffer); boundary;) {
        const block = buffer.slice(0, boundary.index);
        buffer = buffer.slice(boundary.index + boundary[0].length);
        const event = parseEvent(block);
        if (event) yield event;
        boundary = /\r\n\r\n|\n\n|\r\r(?!\n)/.exec(buffer);
      }
    }
  } finally {
    signal.removeEventListener("abort", abort);
    void reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}
