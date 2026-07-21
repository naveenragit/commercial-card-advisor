import { useEffect, useRef, useState } from "react";

import type { LiveSession } from "../lib/api";
import {
  canSendAudio,
  encodePcm16,
  pcm16ToFloat32,
  resamplePcm,
  voiceProxyUrl,
} from "../lib/voice";

type VoiceState = "disconnected" | "connecting" | "connected" | "error";
const MAX_PLAYBACK_SOURCES = 128;

function decodeBase64(value: string): Uint8Array {
  const decoded = atob(value);
  const bytes = new Uint8Array(decoded.length);
  for (let index = 0; index < decoded.length; index += 1) {
    bytes[index] = decoded.charCodeAt(index);
  }
  return bytes;
}

export function useVoiceSession(session: LiveSession | null) {
  const [state, setState] = useState<VoiceState>("disconnected");
  const [muted, setMuted] = useState(false);
  const socketRef = useRef<WebSocket | null>(null);
  const contextRef = useRef<AudioContext | null>(null);
  const mediaRef = useRef<MediaStream | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const playbackSources = useRef(new Set<AudioBufferSourceNode>());
  const playbackAt = useRef(0);
  const mutedRef = useRef(false);
  const connectingRef = useRef(false);
  const connectionAttemptRef = useRef(0);

  const clearPlayback = () => {
    for (const source of playbackSources.current) {
      try { source.stop(); } catch { /* source already ended */ }
    }
    playbackSources.current.clear();
    playbackAt.current = 0;
  };

  const disconnect = () => {
    connectionAttemptRef.current += 1;
    connectingRef.current = false;
    processorRef.current?.disconnect();
    processorRef.current = null;
    mediaRef.current?.getTracks().forEach((track) => track.stop());
    mediaRef.current = null;
    const socket = socketRef.current;
    socketRef.current = null;
    if (socket && socket.readyState < WebSocket.CLOSING) socket.close(1000, "Call ended");
    clearPlayback();
    void contextRef.current?.close();
    contextRef.current = null;
    setState("disconnected");
  };

  useEffect(() => disconnect, [session?.sessionId]);

  const playAudio = (data: string, sampleRate: number) => {
    const context = contextRef.current;
    if (!context || playbackSources.current.size >= MAX_PLAYBACK_SOURCES) {
      clearPlayback();
      return;
    }
    const samples = pcm16ToFloat32(decodeBase64(data));
    const buffer = context.createBuffer(1, samples.length, sampleRate);
    buffer.copyToChannel(new Float32Array(samples), 0);
    const source = context.createBufferSource();
    source.buffer = buffer;
    source.connect(context.destination);
    playbackSources.current.add(source);
    source.onended = () => playbackSources.current.delete(source);
    const startsAt = Math.max(context.currentTime, playbackAt.current);
    source.start(startsAt);
    playbackAt.current = startsAt + buffer.duration;
  };

  const connect = async (refreshedSession?: LiveSession) => {
    const targetSession = refreshedSession ?? session;
    if (
      !targetSession
      || connectingRef.current
      || socketRef.current?.readyState === WebSocket.CONNECTING
      || socketRef.current?.readyState === WebSocket.OPEN
    ) return;
    disconnect();
    const attempt = connectionAttemptRef.current + 1;
    connectionAttemptRef.current = attempt;
    connectingRef.current = true;
    setState("connecting");
    try {
      const media = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
      });
      if (attempt !== connectionAttemptRef.current) {
        media.getTracks().forEach((track) => track.stop());
        return;
      }
      const context = new AudioContext();
      await context.resume();
      contextRef.current = context;
      mediaRef.current = media;
      const socket = new WebSocket(
        voiceProxyUrl(targetSession.voiceWebsocketUrl, targetSession.capabilities.voice),
      );
      socket.binaryType = "arraybuffer";
      socketRef.current = socket;
      socket.onmessage = (message) => {
        if (typeof message.data !== "string") return;
        try {
          const payload = JSON.parse(message.data) as Record<string, unknown>;
          if (
            payload.type === "audio_data"
            && typeof payload.data === "string"
            && typeof payload.sample_rate === "number"
          ) {
            playAudio(payload.data, payload.sample_rate);
          } else if (payload.kind === "StopAudio" || payload.type === "stop_audio") {
            clearPlayback();
          }
        } catch {
          // Projection is authoritative for display text; ignore unknown voice envelopes.
        }
      };
      socket.onerror = () => setState("error");
      socket.onclose = () => {
        if (socketRef.current === socket) {
          socketRef.current = null;
          connectingRef.current = false;
          setState("disconnected");
        }
      };
      socket.onopen = () => {
        const source = context.createMediaStreamSource(media);
        const processor = context.createScriptProcessor(2048, 1, 1);
        processorRef.current = processor;
        processor.onaudioprocess = (event) => {
          if (mutedRef.current) return;
          if (!canSendAudio(socket)) {
            if (socket.bufferedAmount > 512 * 1024) socket.close(1008, "Audio backpressure");
            return;
          }
          const samples = resamplePcm(
            event.inputBuffer.getChannelData(0),
            context.sampleRate,
          );
          socket.send(encodePcm16(samples));
        };
        source.connect(processor);
        processor.connect(context.destination);
        connectingRef.current = false;
        setState("connected");
      };
    } catch {
      if (attempt === connectionAttemptRef.current) {
        disconnect();
        setState("error");
      }
    }
  };

  const toggleMuted = () => {
    mutedRef.current = !mutedRef.current;
    setMuted(mutedRef.current);
  };

  const sendText = (text: string): boolean => {
    const socket = socketRef.current;
    if (!socket || socket.readyState !== WebSocket.OPEN || !text.trim()) return false;
    socket.send(text.trim());
    return true;
  };

  return { connect, disconnect, muted, sendText, state, toggleMuted };
}