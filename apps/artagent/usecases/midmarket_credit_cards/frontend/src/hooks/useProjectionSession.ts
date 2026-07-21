import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import type { ProjectionContract } from "../types/domain";
import { api, type LiveSession } from "../lib/api";
import { ProjectionStream, type ProjectionConnectionState } from "../lib/projection-stream";
import {
  applyResourceReference,
  projectResourceReferences,
  type ProjectionReferences,
} from "../lib/projection";
import { projectionInvalidationKeys } from "../lib/query-client";

const demoLogPrefix = "[Midmarket Cards Demo]";

export function useProjectionSession(session: LiveSession | null) {
  const queryClient = useQueryClient();
  const [events, setEvents] = useState<ProjectionContract[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [state, setState] = useState<ProjectionConnectionState>("closed");

  useEffect(() => {
    if (!session) {
      setEvents([]);
      setCursor(null);
      setState("closed");
      return;
    }
    console.info(
      `${demoLogPrefix} projection session initializing mode=${session.orchestrationMode}`,
    );
    let active = true;
    let stream: ProjectionStream | null = null;
    let observedReferences: ProjectionReferences = {};

    const replaceSnapshot = async (): Promise<string | null> => {
      const snapshot = await api.session(session.sessionId);
      if (!active) return snapshot.cursor;
      setEvents(snapshot.events);
      setCursor(snapshot.cursor);
      observedReferences = projectResourceReferences(snapshot.events);
      console.info(
        `${demoLogPrefix} projection snapshot loaded events=${snapshot.events.length} cursorPresent=${snapshot.cursor !== null}`,
      );
      return snapshot.cursor;
    };

    void replaceSnapshot().then((snapshotCursor) => {
      if (!active) return;
      stream = new ProjectionStream({
        session,
        cursor: snapshotCursor,
        refreshSession: () => api.refreshSession(session.sessionId),
        onState: setState,
        onSnapshotRequired: async () => {
          await replaceSnapshot();
        },
        onEvent: (event, nextCursor) => {
          setCursor(nextCursor);
          setEvents((current) => {
            if (current.some((item) => item.eventId === event.eventId)) return current;
            return [...current.slice(-499), event];
          });

          const incomingReferences = projectResourceReferences([event]);
          for (const resource of ["account", "recommendation", "referral"] as const) {
            const incoming = incomingReferences[resource];
            if (incoming) {
              observedReferences = applyResourceReference(
                observedReferences,
                resource,
                incoming,
              );
            }
          }
          for (const queryKey of projectionInvalidationKeys(
            session.sessionId,
            event,
            observedReferences,
          )) {
            void queryClient.invalidateQueries({ queryKey, exact: true });
          }
        },
      });
      stream.start();
    }).catch((error: unknown) => {
      console.error(
        `${demoLogPrefix} projection initialization failed error=${error instanceof Error ? error.name : "UnknownError"}`,
      );
      setState("reconnecting");
    });

    return () => {
      active = false;
      stream?.stop();
    };
  }, [queryClient, session]);

  return { cursor, events, state };
}