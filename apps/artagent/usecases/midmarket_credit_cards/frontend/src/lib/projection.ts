export type ResourceName = "account" | "recommendation" | "referral";

export type ResourceReference = Readonly<{
  resourceId: string;
  resourceVersion: number;
}>;

export type ProjectionReferences = Readonly<
  Partial<Record<ResourceName, ResourceReference>>
>;

export type ProjectedMessage = Readonly<{
  messageId: string;
  role: "assistant" | "user";
  text: string;
  complete: boolean;
}>;

export type ToolActivityEntry = Readonly<{
  toolCallId: string;
  label: string;
  status: "started" | "completed";
  result: string | null;
}>;

export type TimelineMessageItem = Readonly<{
  kind: "message";
  id: string;
  role: "assistant" | "user";
  text: string;
  complete: boolean;
}>;

export type TimelineToolItem = Readonly<{
  kind: "tool";
  id: string;
  toolName: string;
  label: string;
  status: "started" | "completed";
  args: string;
  result: string | null;
}>;

export type TimelineItem = TimelineMessageItem | TimelineToolItem;

export type ConversationTimeline = Readonly<{
  items: TimelineItem[];
  activeAgent: string;
}>;

export type ActivityProjection = Readonly<{
  messages: ProjectedMessage[];
  activeAgent: string;
  activity: string[];
  toolActivity: ToolActivityEntry[];
}>;

const TOOL_LABELS: Readonly<Record<string, string>> = {
  midmarket_card_account_get: "Account information lookup",
  midmarket_card_fee_credit: "Fee credit",
  midmarket_card_products_search: "Product information search",
  midmarket_card_recommendations_create: "Recommendation ranking",
  midmarket_card_products_compare: "Product comparison",
  midmarket_card_referral_create: "Follow-up request",
  handoff_to_agent: "Specialist handoff",
};

export function applyResourceReference(
  current: ProjectionReferences,
  resource: ResourceName,
  incoming: ResourceReference,
): ProjectionReferences {
  const observed = current[resource];
  if (observed && incoming.resourceVersion <= observed.resourceVersion) {
    return current;
  }
  return { ...current, [resource]: incoming };
}

export function acceptsResourceVersion(
  references: ProjectionReferences,
  resource: ResourceName,
  responseVersion: number,
): boolean {
  return responseVersion >= (references[resource]?.resourceVersion ?? 0);
}

type EventLike = Readonly<{
  type: string;
  payload: Record<string, unknown>;
}>;

export function projectActivity(events: readonly EventLike[]): ActivityProjection {
  const messages = new Map<string, ProjectedMessage>();
  const activity: string[] = [];
  const toolLabels = new Map<string, string>();
  const toolEntries = new Map<string, {
    toolCallId: string;
    label: string;
    status: "started" | "completed";
    result: string | null;
  }>();
  let activeAgent = "Midmarket Card Representative";

  for (const event of events) {
    const messageId = typeof event.payload.messageId === "string"
      ? event.payload.messageId
      : null;
    if (event.type === "TEXT_MESSAGE_START" && messageId) {
      const role = event.payload.role === "user" ? "user" : "assistant";
      messages.set(messageId, { messageId, role, text: "", complete: false });
    } else if (event.type === "TEXT_MESSAGE_CONTENT" && messageId) {
      const current = messages.get(messageId);
      if (current && typeof event.payload.delta === "string") {
        messages.set(messageId, { ...current, text: current.text + event.payload.delta });
      }
    } else if (event.type === "TEXT_MESSAGE_END" && messageId) {
      const current = messages.get(messageId);
      if (current) {
        messages.set(messageId, { ...current, complete: true });
      }
    } else if (event.type === "TOOL_CALL_START") {
      const toolName = event.payload.toolCallName;
      const toolCallId = event.payload.toolCallId;
      if (typeof toolName === "string" && typeof toolCallId === "string") {
        const label = TOOL_LABELS[toolName] ?? "Run agent action";
        toolLabels.set(toolCallId, label);
        activity.push(`${label} · started`);
        toolEntries.set(toolCallId, { toolCallId, label, status: "started", result: null });
      }
    } else if (event.type === "TOOL_CALL_RESULT") {
      const toolCallId = event.payload.toolCallId;
      const content = event.payload.content;
      if (typeof toolCallId === "string" && typeof content === "string") {
        const current = toolEntries.get(toolCallId);
        if (current) {
          toolEntries.set(toolCallId, { ...current, result: content });
        }
      }
    } else if (event.type === "TOOL_CALL_END") {
      const toolCallId = event.payload.toolCallId;
      if (typeof toolCallId === "string") {
        activity.push(`${toolLabels.get(toolCallId) ?? "Agent action"} · completed`);
        const current = toolEntries.get(toolCallId);
        if (current) {
          toolEntries.set(toolCallId, { ...current, status: "completed" });
        }
      }
    } else if (event.type === "CUSTOM" && event.payload.name === "agent_handoff") {
      const value = event.payload.value;
      if (typeof value === "object" && value !== null && !Array.isArray(value)) {
        const projectedAgent = (value as Record<string, unknown>).activeAgent;
        if (typeof projectedAgent === "string") {
          activeAgent = projectedAgent;
        }
      }
    }
  }

  return {
    messages: [...messages.values()],
    activeAgent,
    activity,
    toolActivity: [...toolEntries.values()],
  };
}

/**
 * Build a single chronological conversation timeline that interleaves caller and
 * agent messages with the tool calls the agent made and their responses, in the
 * order the events were observed. This is what the operator console renders in the
 * live conversation window so tool activity appears inline with the dialogue.
 */
export function projectTimeline(events: readonly EventLike[]): ConversationTimeline {
  const order: string[] = [];
  const seen = new Set<string>();
  const messages = new Map<string, { role: "assistant" | "user"; text: string; complete: boolean }>();
  const tools = new Map<string, { toolName: string; label: string; status: "started" | "completed"; args: string; result: string | null }>();
  let activeAgent = "Midmarket Card Representative";

  const remember = (key: string): void => {
    if (!seen.has(key)) {
      seen.add(key);
      order.push(key);
    }
  };

  for (const event of events) {
    const payload = event.payload;
    const messageId = typeof payload.messageId === "string" ? payload.messageId : null;
    const toolCallId = typeof payload.toolCallId === "string" ? payload.toolCallId : null;

    if (event.type === "TEXT_MESSAGE_START" && messageId) {
      remember(`m:${messageId}`);
      messages.set(messageId, {
        role: payload.role === "user" ? "user" : "assistant",
        text: "",
        complete: false,
      });
    } else if (event.type === "TEXT_MESSAGE_CONTENT" && messageId) {
      const current = messages.get(messageId);
      if (current && typeof payload.delta === "string") {
        messages.set(messageId, { ...current, text: current.text + payload.delta });
      }
    } else if (event.type === "TEXT_MESSAGE_END" && messageId) {
      const current = messages.get(messageId);
      if (current) messages.set(messageId, { ...current, complete: true });
    } else if (event.type === "TOOL_CALL_START" && toolCallId) {
      remember(`t:${toolCallId}`);
      const toolName = typeof payload.toolCallName === "string" ? payload.toolCallName : "";
      tools.set(toolCallId, {
        toolName,
        label: TOOL_LABELS[toolName] ?? "Run agent action",
        status: "started",
        args: "",
        result: null,
      });
    } else if (event.type === "TOOL_CALL_ARGS" && toolCallId) {
      const current = tools.get(toolCallId);
      if (current && typeof payload.delta === "string") {
        tools.set(toolCallId, { ...current, args: current.args + payload.delta });
      }
    } else if (event.type === "TOOL_CALL_RESULT" && toolCallId) {
      const current = tools.get(toolCallId);
      if (current && typeof payload.content === "string") {
        tools.set(toolCallId, { ...current, result: payload.content });
      }
    } else if (event.type === "TOOL_CALL_END" && toolCallId) {
      const current = tools.get(toolCallId);
      if (current) tools.set(toolCallId, { ...current, status: "completed" });
    } else if (event.type === "CUSTOM" && payload.name === "agent_handoff") {
      const value = payload.value;
      if (typeof value === "object" && value !== null && !Array.isArray(value)) {
        const projectedAgent = (value as Record<string, unknown>).activeAgent;
        if (typeof projectedAgent === "string") activeAgent = projectedAgent;
      }
    }
  }

  const items: TimelineItem[] = [];
  for (const key of order) {
    if (key.startsWith("m:")) {
      const id = key.slice(2);
      const message = messages.get(id);
      if (message) {
        items.push({ kind: "message", id, role: message.role, text: message.text, complete: message.complete });
      }
    } else {
      const id = key.slice(2);
      const tool = tools.get(id);
      if (tool) {
        items.push({
          kind: "tool",
          id,
          toolName: tool.toolName,
          label: tool.label,
          status: tool.status,
          args: tool.args,
          result: tool.result,
        });
      }
    }
  }

  return { items, activeAgent };
}

export function projectResourceReferences(events: readonly EventLike[]): ProjectionReferences {
  let references: ProjectionReferences = {};
  for (const event of events) {
    if (event.type !== "STATE_DELTA" || !Array.isArray(event.payload.delta)) continue;
    for (const operation of event.payload.delta) {
      if (!operation || typeof operation !== "object" || Array.isArray(operation)) continue;
      const patch = operation as Record<string, unknown>;
      const resource = typeof patch.path === "string" ? patch.path.slice(1) : "";
      const value = patch.value;
      if (
        (resource === "account" || resource === "recommendation" || resource === "referral")
        && value && typeof value === "object" && !Array.isArray(value)
      ) {
        const reference = value as Record<string, unknown>;
        if (typeof reference.resourceId === "string" && Number.isInteger(reference.resourceVersion)) {
          references = applyResourceReference(references, resource, {
            resourceId: reference.resourceId,
            resourceVersion: Number(reference.resourceVersion),
          });
        }
      }
    }
  }
  return references;
}