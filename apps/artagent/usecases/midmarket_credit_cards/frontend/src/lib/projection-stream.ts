import { projectionContractSchema, type ProjectionContract } from "../types/domain";
import { getCsrfToken, type LiveSession } from "./api";

const demoLogPrefix = "[Midmarket Cards Demo]";

export type ProjectionConnectionState = "connecting" | "connected" | "reconnecting" | "closed";

export type ProjectionStreamOptions = Readonly<{
  session: LiveSession;
  cursor: string | null;
  onEvent: (event: ProjectionContract, cursor: string | null) => void;
  onSnapshotRequired: (cursor: string | null) => Promise<void>;
  refreshSession?: () => Promise<LiveSession>;
  onState: (state: ProjectionConnectionState) => void;
  fetcher?: typeof fetch;
}>;

type ParsedSse = Readonly<{ event: string; data: string; id: string | null }>;

export function parseSseBlock(block: string): ParsedSse | null {
  let event = "message";
  let id: string | null = null;
  const data: string[] = [];
  for (const line of block.replaceAll("\r", "").split("\n")) {
    if (line.startsWith(":")) {
      continue;
    }
    const separator = line.indexOf(":");
    const field = separator < 0 ? line : line.slice(0, separator);
    const value = separator < 0 ? "" : line.slice(separator + 1).replace(/^ /, "");
    if (field === "event") event = value;
    else if (field === "id") id = value;
    else if (field === "data") data.push(value);
  }
  return data.length === 0 ? null : { event, data: data.join("\n"), id };
}

export function shouldRefreshProjectionCapability(status: number): boolean {
  return status === 401 || status === 403 || status === 404;
}

export class ProjectionStream {
  private readonly options: ProjectionStreamOptions;
  private session: LiveSession;
  private controller: AbortController | null = null;
  private cursor: string | null;
  private readonly eventIds = new Set<string>();
  private stopped = false;

  constructor(options: ProjectionStreamOptions) {
    this.options = options;
    this.session = options.session;
    this.cursor = options.cursor;
  }

  start(): void {
    if (this.controller || this.stopped) return;
    console.info(`${demoLogPrefix} projection stream starting cursorPresent=${this.cursor !== null}`);
    this.controller = new AbortController();
    void this.connect(this.controller.signal);
  }

  stop(): void {
    this.stopped = true;
    this.controller?.abort();
    this.controller = null;
    this.options.onState("closed");
    console.info(`${demoLogPrefix} projection stream stopped`);
  }

  private async connect(signal: AbortSignal): Promise<void> {
    let attempt = 0;
    const fetcher = this.options.fetcher ?? fetch;
    while (!signal.aborted && !this.stopped) {
      this.options.onState(attempt === 0 ? "connecting" : "reconnecting");
      console.info(`${demoLogPrefix} projection attach attempt=${attempt + 1}`);
      try {
        const response = await fetcher(
          "/api/backend/api/v1/usecases/midmarket-credit-cards/ag-ui/attach",
          {
            method: "POST",
            credentials: "same-origin",
            headers: {
              Accept: "text/event-stream",
              "Content-Type": "application/json",
              "X-CSRF-Token": await getCsrfToken(),
            },
            body: JSON.stringify({
              capability: this.session.capabilities.projection,
              cursor: this.cursor,
            }),
            signal,
          },
        );
        console.info(
          `${demoLogPrefix} projection attach response status=${response.status} stream=${Boolean(response.body)}`,
        );
        if (shouldRefreshProjectionCapability(response.status) && this.options.refreshSession) {
          console.info(
            `${demoLogPrefix} projection capability refresh requested status=${response.status}`,
          );
          this.session = await this.options.refreshSession();
          continue;
        }
        if (!response.ok || !response.body) throw new Error("Projection unavailable");
        attempt = 0;
        this.options.onState("connected");
        console.info(`${demoLogPrefix} projection connected`);
        await this.consume(response.body, signal);
        if (!signal.aborted && !this.stopped) {
          console.warn(`${demoLogPrefix} projection stream ended; reconnecting`);
        }
      } catch (error) {
        if (signal.aborted || this.stopped) return;
        attempt += 1;
        console.warn(
          `${demoLogPrefix} projection unavailable error=${error instanceof Error ? error.name : "UnknownError"} nextAttempt=${attempt + 1}`,
        );
        const baseDelay = Math.min(5_000, 250 * (2 ** Math.min(attempt, 4)));
        const delay = Math.round(baseDelay * (0.8 + Math.random() * 0.4));
        await new Promise<void>((resolve) => setTimeout(resolve, delay));
      }
    }
  }

  private async consume(body: ReadableStream<Uint8Array>, signal: AbortSignal): Promise<void> {
    const reader = body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (!signal.aborted) {
      const { done, value } = await reader.read();
      if (done) return;
      buffer += decoder.decode(value, { stream: true }).replaceAll("\r\n", "\n");
      let boundary = buffer.indexOf("\n\n");
      while (boundary >= 0) {
        const parsed = parseSseBlock(buffer.slice(0, boundary));
        buffer = buffer.slice(boundary + 2);
        if (parsed?.event === "projection_event") {
          let event: ProjectionContract;
          try {
            event = projectionContractSchema.parse(JSON.parse(parsed.data));
          } catch (error) {
            // A single malformed event must never kill the live stream. Advance
            // the cursor past it so reconnects don't replay the same bad frame,
            // log for diagnosis, and keep consuming subsequent events.
            this.cursor = parsed.id ?? this.cursor;
            console.warn(
              `${demoLogPrefix} projection event skipped (invalid) error=${error instanceof Error ? error.name : "UnknownError"}`,
            );
            boundary = buffer.indexOf("\n\n");
            continue;
          }
          this.cursor = parsed.id;
          if (!this.eventIds.has(event.eventId)) {
            this.eventIds.add(event.eventId);
            if (this.eventIds.size > 1_000) {
              this.eventIds.delete(this.eventIds.values().next().value ?? "");
            }
            this.options.onEvent(event, this.cursor);
            console.info(`${demoLogPrefix} projection event received type=${event.type}`);
          }
        } else if (parsed?.event === "projection_snapshot_required") {
          const value = JSON.parse(parsed.data) as { cursor?: unknown };
          this.cursor = typeof value.cursor === "string" ? value.cursor : null;
          await this.options.onSnapshotRequired(this.cursor);
          console.info(`${demoLogPrefix} projection snapshot refreshed`);
        }
        boundary = buffer.indexOf("\n\n");
      }
    }
  }
}