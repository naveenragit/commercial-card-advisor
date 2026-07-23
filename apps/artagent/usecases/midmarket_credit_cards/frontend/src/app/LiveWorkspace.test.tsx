import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { workspaceFixture } from "../fixtures";
import { queryKeys } from "../lib/query-client";
import type { ProjectionContract } from "../types/domain";
import { LiveWorkspace } from "./LiveWorkspace";

const mocks = vi.hoisted(() => ({
  account: vi.fn(),
  companies: vi.fn(),
  consent: vi.fn(),
  createSession: vi.fn(),
  events: [] as ProjectionContract[],
  initiatePhoneCall: vi.fn(),
  prewarmVoiceLive: vi.fn(),
  product: vi.fn(),
  recommendation: vi.fn(),
  referral: vi.fn(),
  referralReceipt: vi.fn(),
  refreshSession: vi.fn(),
  resetSession: vi.fn(),
  session: vi.fn(),
  terminatePhoneCall: vi.fn(),
}));

vi.mock("../lib/api", () => ({
  api: {
    account: mocks.account,
    companies: mocks.companies,
    consent: mocks.consent,
    createSession: mocks.createSession,
    initiatePhoneCall: mocks.initiatePhoneCall,
    prewarmVoiceLive: mocks.prewarmVoiceLive,
    product: mocks.product,
    recommendation: mocks.recommendation,
    referral: mocks.referral,
    referralReceipt: mocks.referralReceipt,
    refreshSession: mocks.refreshSession,
    resetSession: mocks.resetSession,
    session: mocks.session,
    terminatePhoneCall: mocks.terminatePhoneCall,
  },
}));

vi.mock("../hooks/useProjectionSession", () => ({
  useProjectionSession: (session: unknown) => ({
    cursor: null,
    events: session ? mocks.events : [],
    state: session ? "connected" : "closed",
  }),
}));

const sessionId = "11111111-1111-4111-8111-111111111111";
const companies = [
  {
    accountId: "account-alder",
    companyId: "company-alder",
    companyName: "Alder Grove Components (Synthetic)",
    customerName: "Maya Chen",
    customerRole: "Corporate Controller",
    synthetic: true,
  },
  {
    accountId: "account-lantern",
    companyId: "company-lantern",
    companyName: "Lantern Peak Consulting (Synthetic)",
    customerName: "Priya Shah",
    customerRole: "Managing Partner",
    synthetic: true,
  },
] as const;

const accountReferenceEvent: ProjectionContract = {
  schemaVersion: 1,
  version: 1,
  eventId: "event-account-reference",
  sessionId,
  agentInstanceId: "agent-test",
  turnId: "turn-test",
  sequence: 2,
  timestamp: 1_782_907_201,
  type: "STATE_DELTA",
  payload: {
    delta: [{
      op: "replace",
      path: "/account",
      value: { resourceId: "account-lantern", resourceVersion: 1 },
    }],
  },
};

const runStartedEvent: ProjectionContract = {
  schemaVersion: 1,
  version: 1,
  eventId: "event-run-started",
  sessionId,
  agentInstanceId: "agent-test",
  turnId: null,
  sequence: 1,
  timestamp: 1_782_907_200,
  type: "RUN_STARTED",
  payload: { threadId: sessionId, runId: "agent-test" },
};

const transcriptEvents: ProjectionContract[] = [
  {
    ...runStartedEvent,
    eventId: "event-message-start",
    turnId: "turn-test",
    sequence: 3,
    type: "TEXT_MESSAGE_START",
    payload: { messageId: "message-test", role: "assistant" },
  },
  {
    ...runStartedEvent,
    eventId: "event-message-content",
    turnId: "turn-test",
    sequence: 4,
    type: "TEXT_MESSAGE_CONTENT",
    payload: { messageId: "message-test", delta: "I found the matched account." },
  },
  {
    ...runStartedEvent,
    eventId: "event-message-end",
    turnId: "turn-test",
    sequence: 5,
    type: "TEXT_MESSAGE_END",
    payload: { messageId: "message-test" },
  },
];

function renderLiveWorkspace() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const view = render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <LiveWorkspace />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { ...view, queryClient };
}

beforeEach(() => {
  sessionStorage.clear();
  mocks.events = [];
  vi.clearAllMocks();
  mocks.companies.mockResolvedValue(companies);
  mocks.createSession.mockImplementation(async (accountId: string) => ({
    sessionId,
    accountId,
    scenario: "midmarket_credit_cards",
    orchestrationMode: "voice_live",
    expiresAt: 1_782_910_800,
    voiceWebsocketUrl: `/api/v1/browser/conversation?session_id=${sessionId}`,
    agUiAgentId: "midmarket-cards",
    capabilities: { voice: "voice-test", projection: "projection-test" },
  }));
  mocks.account.mockResolvedValue({
    ...workspaceFixture.account,
    accountId: "account-lantern",
    companyId: "company-lantern",
    companyName: "Lantern Peak Consulting (Synthetic)",
  });
  mocks.prewarmVoiceLive.mockResolvedValue({ sessionId, ready: true });
  mocks.initiatePhoneCall.mockResolvedValue({
    call_id: "call-test",
    status: "initiating",
    target_number: "+12065550100",
    message: "Call initiated",
    streaming_mode: "voice_live",
    initiated_at: null,
    details: null,
  });
  mocks.resetSession.mockResolvedValue({ sessionId, reset: true });
});

describe("live commercial card demo controls", () => {
  it("pre-warms realtime on session load and checks readiness before dialing", async () => {
    const user = userEvent.setup();
    renderLiveWorkspace();

    await screen.findByRole("option", { name: /Alder Grove Components/ });
    await user.click(screen.getByRole("button", { name: "Start session" }));
    await waitFor(() => expect(mocks.prewarmVoiceLive).toHaveBeenCalledWith(sessionId));

    await user.type(screen.getByRole("textbox", { name: "Phone number (US)" }), "2065550100");
    await user.click(screen.getByRole("button", { name: "Call phone" }));

    await waitFor(() => expect(mocks.prewarmVoiceLive).toHaveBeenCalledTimes(2));
    expect(mocks.initiatePhoneCall).toHaveBeenCalledWith(sessionId, "+12065550100");
    expect(mocks.prewarmVoiceLive.mock.invocationCallOrder[1])
      .toBeLessThan(mocks.initiatePhoneCall.mock.invocationCallOrder[0]);
  });

  it("uses the selected account and waits for call connection before loading it", async () => {
    const user = userEvent.setup();
    mocks.events = [accountReferenceEvent];
    renderLiveWorkspace();

    await screen.findByRole("option", { name: /Lantern Peak Consulting/ });
    const selector = await screen.findByRole("combobox", { name: "Demo account" });
    await user.selectOptions(selector, "account-lantern");
    await user.click(screen.getByRole("button", { name: "Start session" }));

    await waitFor(() => {
      expect(mocks.createSession).toHaveBeenCalledWith(
        "account-lantern",
        "voice_live",
      );
    });
    expect(screen.getByText("Waiting for call")).toBeInTheDocument();
    expect(mocks.account).not.toHaveBeenCalled();

    mocks.events = [runStartedEvent, accountReferenceEvent];
    await user.type(screen.getByRole("textbox", { name: "Phone number (US)" }), "2065550100");

    await waitFor(() => expect(mocks.account).toHaveBeenCalledWith(sessionId));
    expect(await screen.findByText("Lantern Peak Consulting (Synthetic)")).toBeInTheDocument();
  });

  it("resets the transcript, browser session, and session-scoped query data", async () => {
    const user = userEvent.setup();
    mocks.events = [runStartedEvent, accountReferenceEvent, ...transcriptEvents];
    const { queryClient } = renderLiveWorkspace();

    await screen.findByRole("option", { name: /Lantern Peak Consulting/ });
    await user.selectOptions(
      await screen.findByRole("combobox", { name: "Demo account" }),
      "account-lantern",
    );
    await user.click(screen.getByRole("button", { name: "Start session" }));
    expect(await screen.findByText("I found the matched account.")).toBeInTheDocument();
    await waitFor(() => expect(mocks.account).toHaveBeenCalled());
    expect(
      queryClient.getQueriesData({ queryKey: queryKeys.account(sessionId) })[0]?.[1],
    ).toBeDefined();

    await user.click(screen.getByRole("button", { name: "Reset demo" }));

    expect(await screen.findByRole("heading", { name: "Start a commercial card session" }))
      .toBeInTheDocument();
    expect(mocks.resetSession).toHaveBeenCalledWith(sessionId);
    expect(screen.queryByText("I found the matched account.")).not.toBeInTheDocument();
    expect(sessionStorage.getItem("midmarket-cards.session-id")).toBeNull();
    expect(queryClient.getQueriesData({ queryKey: queryKeys.account(sessionId) })).toHaveLength(0);
    expect(screen.getByRole("combobox", { name: "Demo account" })).toHaveValue(
      "account-lantern",
    );
  });
});