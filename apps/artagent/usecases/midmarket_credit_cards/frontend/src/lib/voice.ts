export const MAX_BUFFERED_AUDIO_BYTES = 256 * 1024;
export const BROWSER_PCM_SAMPLE_RATE = 24_000;

export function pcm16ToFloat32(bytes: Uint8Array): Float32Array {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const output = new Float32Array(Math.floor(bytes.byteLength / 2));
  for (let index = 0; index < output.length; index += 1) {
    output[index] = view.getInt16(index * 2, true) / 32768;
  }
  return output;
}

export function encodePcm16(input: Float32Array): ArrayBuffer {
  const output = new ArrayBuffer(input.length * 2);
  const view = new DataView(output);
  for (let index = 0; index < input.length; index += 1) {
    const sample = Math.max(-1, Math.min(1, input[index] ?? 0));
    view.setInt16(index * 2, sample < 0 ? sample * 32768 : sample * 32767, true);
  }
  return output;
}

export function canSendAudio(socket: Pick<WebSocket, "readyState" | "bufferedAmount">): boolean {
  return socket.readyState === WebSocket.OPEN && socket.bufferedAmount <= MAX_BUFFERED_AUDIO_BYTES;
}

export function voiceProxyUrl(voicePath: string, capability: string): string {
  const target = new URL(voicePath, window.location.origin);
  target.pathname = `/ws/backend${target.pathname}`;
  target.searchParams.set("capability", capability);
  target.protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return target.toString();
}

export function resamplePcm(
  input: Float32Array,
  sourceRate: number,
  targetRate = BROWSER_PCM_SAMPLE_RATE,
): Float32Array {
  if (sourceRate === targetRate) return input;
  const ratio = sourceRate / targetRate;
  const output = new Float32Array(Math.max(1, Math.floor(input.length / ratio)));
  for (let index = 0; index < output.length; index += 1) {
    const start = Math.floor(index * ratio);
    const end = Math.min(input.length, Math.floor((index + 1) * ratio));
    let sum = 0;
    for (let sourceIndex = start; sourceIndex < end; sourceIndex += 1) {
      sum += input[sourceIndex] ?? 0;
    }
    output[index] = sum / Math.max(1, end - start);
  }
  return output;
}