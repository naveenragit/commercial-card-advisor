import express from "express";
import { spawn } from "node:child_process";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import {
  recommendationQueryStartMs,
} from "./local-demo-scheduling.mjs";

const host = "127.0.0.1";
const backendPort = 4199;
const frontendPort = 4178;
const frontendOrigin = `http://localhost:${frontendPort}`;
const logPrefix = "[Midmarket Cards Local]";
const scriptDirectory = dirname(fileURLToPath(import.meta.url));
const frontendDirectory = resolve(scriptDirectory, "..");
const sourceAccounts = JSON.parse(
  await readFile(resolve(frontendDirectory, "../data/accounts.json"), "utf8"),
);
const sourceProducts = JSON.parse(
  await readFile(resolve(frontendDirectory, "../data/products.json"), "utf8"),
);

function accountSummary(source) {
  const {
    schemaVersion: _schemaVersion,
    tenantId: _tenantId,
    subjectId: _subjectId,
    yearsInBusinessBand: _yearsInBusinessBand,
    requestedCardholderBand: _requestedCardholderBand,
    serviceNotes: _serviceNotes,
    sourceVersion: _sourceVersion,
    ...summary
  } = source;
  return summary;
}

function productDetail(source) {
  const {
    schemaVersion: _schemaVersion,
    sourceUrn: _sourceUrn,
    searchText: _searchText,
    ...product
  } = source;
  return product;
}

const accounts = sourceAccounts.map(accountSummary);
const accountsById = new Map(accounts.map((account) => [account.accountId, account]));
const productsById = new Map(
  sourceProducts.map((product) => [product.productId, productDetail(product)]),
);
const defaultAccountId = accounts[0].accountId;

function stripDemoQualifier(text) {
  return String(text ?? "").replace(/\bfictional\b\s*/gi, "").trim();
}

function formatSearchResult(productIds) {
  if (!productIds || productIds.length === 0) {
    return "No matching products were found in the catalog.";
  }
  const lines = [`Found ${productIds.length} product(s) in the catalog:`];
  for (const productId of productIds) {
    const product = productsById.get(productId);
    if (!product) continue;
    const category = String(product.category ?? "").replaceAll("_", " ").trim();
    const feature = Array.isArray(product.features) && product.features[0] ? product.features[0] : "";
    let line = `• ${product.name}`;
    if (category) line += ` — ${category}`;
    if (feature) line += `; ${feature}`;
    lines.push(line);
  }
  return stripDemoQualifier(lines.join("\n"));
}

function formatRecommendationResult(items) {
  if (!items || items.length === 0) {
    return "No products matched the current needs.";
  }
  const lines = [`Ranked ${items.length} suitable product(s):`];
  items.forEach((item, index) => {
    const pct = Math.round((Number(item.totalScore) || 0) * 100);
    const reason = Array.isArray(item.reasons) && item.reasons[0] ? item.reasons[0] : "";
    let line = `${index + 1}. ${item.productName} — ${pct}% fit`;
    if (reason) line += `; ${reason}`;
    lines.push(line);
  });
  return stripDemoQualifier(lines.join("\n"));
}
const demoScenarios = {
  account_alder_grove: {
    callerText: "Why did we get a 75 dollar additional-card fee, and is there a better setup for our supplier and software purchases?",
    assistantText: "The posted fee covers three added employee cards at 25 dollars each. For future purchasing, Vantage Virtual Pay and Foundry Purchasing Control are the strongest control-focused options; Launchpad Software Rewards is a separate rewards-oriented alternative.",
    goals: ["controls", "procurement", "virtual_cards"],
    productIds: ["vantage_virtual_pay", "foundry_purchasing_control", "launchpad_software_rewards"],
    reasons: {
      vantage_virtual_pay: ["Supports single-use virtual cards and supplier controls.", "Fits the account's distributed procurement activity."],
      foundry_purchasing_control: ["Supports purchase-order matching and vendor controls.", "Additional employee cards have no annual fee."],
      launchpad_software_rewards: ["Rewards eligible cloud and software subscriptions.", "Its 3 percent foreign transaction fee remains a tradeoff."],
    },
    followUp: {
      callerText: "Software subscriptions are growing faster than supplier spend. Does that change the recommendation?",
      assistantText: "With software now the stated priority, Launchpad Software Rewards moves to the top of the set. Vantage Virtual Pay and Foundry Purchasing Control remain stronger when payment controls matter more than rewards.",
      goals: ["rewards", "controls"],
      productIds: ["launchpad_software_rewards", "vantage_virtual_pay", "foundry_purchasing_control"],
    },
  },
  account_blue_mesa: {
    callerText: "What is this 125 dollar cash-advance fee, and do we have a card that works better for fuel and vehicle repairs?",
    assistantText: "The fee is 5 percent of the 2,500 dollar field cash advance. Fleetway Commercial is the strongest match for conventional fuel and maintenance, while GreenRoute is oriented toward electric and alternative-fuel fleets.",
    goals: ["fleet", "rewards"],
    productIds: ["fleetway_commercial", "greenroute_fleet_rewards"],
    reasons: {
      fleetway_commercial: ["Rewards eligible fuel and maintenance purchases.", "Adds driver and odometer controls for field operations."],
      greenroute_fleet_rewards: ["Rewards EV charging and alternative fuel.", "Conventional fuel earns less than its electric-vehicle category."],
    },
    followUp: {
      callerText: "We plan to add electric delivery vans next quarter. How does that affect the fit?",
      assistantText: "That new fleet plan moves GreenRoute Fleet Rewards to the top because its strongest categories are EV charging and alternative fuel. Fleetway Commercial remains the broader fit for the conventional fuel and maintenance already visible on the account.",
      goals: ["fleet", "rewards"],
      productIds: ["greenroute_fleet_rewards", "fleetway_commercial"],
    },
  },
  account_lantern_peak: {
    callerText: "Why was there an 85 dollar and 20 cent foreign transaction fee on our London flight? Please remove it.",
    assistantText: "I credited the 85 dollar and 20 cent foreign transaction fee. By the way, a travel card with no foreign transaction fee can avoid this fee on future eligible purchases. Horizon Business Travel is the strongest travel fit, and Table and Vine is a dining-focused alternative that also has no foreign transaction fee.",
    feeCredit: { feeId: "fee_lantern_foreign", feeType: "foreign_transaction" },
    goals: ["travel", "dining", "rewards"],
    productIds: ["horizon_business_travel", "table_vine_dining_rewards", "meridian_platinum_travel"],
    reasons: {
      horizon_business_travel: ["Has no foreign transaction fee and rewards eligible airfare and hotels.", "Also earns miles on eligible dining and ground transit."],
      table_vine_dining_rewards: ["Has no foreign transaction fee and earns accelerated dining rewards.", "Dining rewards are capped each account year."],
      meridian_platinum_travel: ["Has no foreign transaction fee and premium travel benefits.", "Its 550 dollar annual fee is a material tradeoff."],
    },
    followUp: {
      callerText: "Client dining is becoming more important than premium lounge benefits. Would you change the order?",
      assistantText: "Yes. Table and Vine Dining Rewards moves to the top for the new dining priority and still documents no foreign transaction fee. Horizon Business Travel remains the broader travel fit, while Meridian retains the highest annual-fee tradeoff.",
      goals: ["dining", "travel", "rewards"],
      productIds: ["table_vine_dining_rewards", "horizon_business_travel", "meridian_platinum_travel"],
    },
  },
  account_harborline: {
    callerText: "Can you explain the 35 dollar returned-payment fee and suggest something for our medical supply purchasing across locations?",
    assistantText: "The funding-account debit was returned, so the documented 35 dollar fee posted. Harbor Healthcare Purchasing is the strongest category match, while Vantage Virtual Pay adds single-use supplier cards.",
    goals: ["procurement", "controls", "virtual_cards"],
    productIds: ["harbor_healthcare_purchasing", "vantage_virtual_pay", "atlas_multi_entity_control"],
    reasons: {
      harbor_healthcare_purchasing: ["Designed for healthcare purchasing and delegated controls.", "Supports multi-location policy templates."],
      vantage_virtual_pay: ["Adds single-use virtual cards for suppliers.", "Its 1.5 percent foreign transaction fee remains a tradeoff."],
      atlas_multi_entity_control: ["Supports consolidated controls and reporting.", "It does not earn points or cashback."],
    },
    followUp: {
      callerText: "Single-use cards for new medical suppliers are our biggest control need. Does that change the ranking?",
      assistantText: "That control requirement moves Vantage Virtual Pay to the top for its single-use supplier cards. Harbor Healthcare Purchasing remains the stronger healthcare-category fit, and Atlas remains an alternative for consolidated entity controls.",
      goals: ["virtual_cards", "controls", "procurement"],
      productIds: ["vantage_virtual_pay", "harbor_healthcare_purchasing", "atlas_multi_entity_control"],
    },
  },
  account_red_fern: {
    callerText: "Why did we get both an annual fee and a late fee, and is there a card that better fits our seasonal inventory purchases?",
    assistantText: "The 195 dollar annual program fee posted on the anniversary, and the 40 dollar late fee followed a payment posted two days after the due date. Essential No-Fee Business removes the annual fee; Forge Inventory Plus is the stronger inventory-focused alternative but carries its own annual fee.",
    goals: ["working_capital", "rewards"],
    productIds: ["essential_no_fee_business", "forge_inventory_plus", "working_capital_flex"],
    reasons: {
      essential_no_fee_business: ["Has no annual or additional-card fee.", "Its base rewards do not specifically accelerate inventory purchases."],
      forge_inventory_plus: ["Rewards eligible inventory purchases paid by the due date.", "Its 225 dollar annual fee is a material tradeoff."],
      working_capital_flex: ["Offers payment flexibility and an introductory purchase APR period.", "It does not earn rewards and still charges an annual fee."],
    },
    followUp: {
      callerText: "Inventory rewards matter more than avoiding every annual fee during our busy season. What changes?",
      assistantText: "With inventory rewards now the priority, Forge Inventory Plus moves to the top despite its annual fee. Essential No-Fee Business remains the lower-fee alternative, and Working Capital Flex remains focused on payment flexibility rather than rewards.",
      goals: ["rewards", "working_capital"],
      productIds: ["forge_inventory_plus", "essential_no_fee_business", "working_capital_flex"],
    },
  },
};

function scenarioFor(accountId) {
  return demoScenarios[accountId] ?? demoScenarios[defaultAccountId];
}

function recommendationNeeds(account, turn, turnId) {
  const spendCategories = [...new Set(
    account.recentTransactions
      .filter((transaction) => transaction.transactionType === "purchase")
      .map((transaction) => transaction.category),
  )];
  const hasCrossBorderActivity = account.recentTransactions.some(
    (transaction) => transaction.originalCurrency,
  );
  return {
    schemaVersion: 1,
    version: 1,
    primaryGoals: turn.goals,
    spendCategories,
    internationalTravel: turn.goals.includes("travel") ? hasCrossBorderActivity : null,
    crossBorderSpend: hasCrossBorderActivity,
    feeSensitivity: "high",
    evidence: [{ turnId, statement: turn.callerText }],
  };
}

function createRecommendation(session, turn, turnId, needs) {
  const scenario = scenarioFor(session.accountId);
  const resourceVersion = session.recommendationVersion + 1;
  const recommendation = {
    recommendationId: `recommendation_${session.accountId}_${resourceVersion}`,
    sessionId: session.sessionId,
    accountId: session.accountId,
    catalogVersion: "2.0.0",
    createdAt: new Date().toISOString(),
    status: "complete",
    items: turn.productIds.map((productId, index) => {
      const product = productsById.get(productId);
      return {
        productId,
        productName: product.name,
        productSummary: product.summary,
        totalScore: 0.91 - index * 0.08,
        scoreBreakdown: { retrieval: 0.92 - index * 0.06, preferenceFit: 0.9 - index * 0.05, capabilityCoverage: 0.9, costFit: 0.8 - index * 0.08, operationalFit: 0.9 },
        matchedNeeds: turn.goals,
        matchedProfileSignals: needs.spendCategories.map(
          (category) => `recent transaction category: ${category}`,
        ),
        searchEvidence: [`catalog category: ${product.category}`, `documented feature: ${product.features[0]}`],
        reasons: scenario.reasons[productId],
        tradeoff: product.tradeoffs[0],
        unmetNeeds: [],
        confidence: index === 0 ? "high" : "medium",
        termsVersion: product.termsVersion,
        termsAsOf: product.effectiveFrom.slice(0, 10),
      };
    }),
  };
  session.recommendationVersion = resourceVersion;
  session.recommendations.set(recommendation.recommendationId, recommendation);
  session.currentRecommendationId = recommendation.recommendationId;
  session.currentTurn = { ...turn, turnId };
  return { recommendation, resourceVersion };
}

const sessions = new Map();
const streams = new Map();

function sessionResponse(session) {
  return {
    sessionId: session.sessionId,
    accountId: session.accountId,
    scenario: "midmarket_credit_cards",
    orchestrationMode: "speech_cascade",
    expiresAt: Math.floor(Date.now() / 1000) + 3_600,
    voiceWebsocketUrl:
      `/api/v1/browser/conversation?session_id=${session.sessionId}&capability=voice-local`,
    agUiAgentId: "midmarket-cards",
    capabilities: {
      voice: "voice-local",
      projection: session.projectionCapability,
    },
  };
}

function restoreSession(sessionId, accountId = defaultAccountId) {
  const observed = sessions.get(sessionId);
  if (observed) return observed;
  const restored = {
    sessionId,
    accountId,
    projectionCapability: `projection-local-expired-${sessionId}`,
    events: [],
    recommendationVersion: 0,
    recommendations: new Map(),
    currentRecommendationId: null,
    currentTurn: null,
    creditedFeeId: null,
    lastRecommendationQueryStartedAtMs: null,
    timers: new Set(),
  };
  sessions.set(sessionId, restored);
  return restored;
}

function projectionEvent(session, type, payload, turnId = "turn-local") {
  return {
    schemaVersion: 1,
    version: 1,
    eventId: randomUUID(),
    sessionId: session.sessionId,
    agentInstanceId: "agent-local",
    turnId,
    sequence: session.events.length + 1,
    timestamp: Math.floor(Date.now() / 1000),
    type,
    payload,
  };
}

function publish(session, type, payload, turnId) {
  const event = projectionEvent(session, type, payload, turnId);
  session.events.push(event);
  const frame = `id: ${event.sequence}-0\nevent: projection_event\ndata: ${JSON.stringify(event)}\n\n`;
  for (const response of streams.get(session.sessionId) ?? []) {
    response.write(frame);
  }
  console.info(`${logPrefix} projection event emitted type=${type}`);
}

function schedule(session, delayMs, callback) {
  const timer = setTimeout(() => {
    session.timers.delete(timer);
    callback();
  }, delayMs);
  session.timers.add(timer);
}

function schedulePublish(session, delayMs, type, payload, turnId) {
  schedule(session, delayMs, () => publish(session, type, payload, turnId));
}

function runRecommendationQuery(session, account, turn, turnId, assistantMessageId) {
  const needs = recommendationNeeds(account, turn, turnId);
  const searchToolCallId = `search-tool-${turnId}`;
  const recommendationToolCallId = `recommendation-tool-${turnId}`;
  const { recommendation, resourceVersion } = createRecommendation(
    session,
    turn,
    turnId,
    needs,
  );

  publish(session, "TOOL_CALL_START", {
    toolCallId: searchToolCallId,
    toolCallName: "midmarket_card_products_search",
  }, turnId);
  schedulePublish(session, 50, "TOOL_CALL_ARGS", {
    toolCallId: searchToolCallId,
    delta: JSON.stringify(needs),
  }, turnId);
  schedulePublish(session, 150, "TOOL_CALL_END", { toolCallId: searchToolCallId }, turnId);
  schedulePublish(session, 200, "TOOL_CALL_RESULT", {
    messageId: `search-result-${turnId}`,
    toolCallId: searchToolCallId,
    content: formatSearchResult(turn.productIds),
  }, turnId);
  schedulePublish(session, 250, "TOOL_CALL_START", {
    toolCallId: recommendationToolCallId,
    toolCallName: "midmarket_card_recommendations_create",
  }, turnId);
  schedulePublish(session, 350, "TOOL_CALL_END", {
    toolCallId: recommendationToolCallId,
  }, turnId);
  schedulePublish(session, 400, "TOOL_CALL_RESULT", {
    messageId: `recommendation-result-${turnId}`,
    toolCallId: recommendationToolCallId,
    content: formatRecommendationResult(recommendation.items),
  }, turnId);
  schedulePublish(session, 450, "STATE_DELTA", { delta: [{
    op: "replace",
    path: "/recommendation",
    value: { resourceId: recommendation.recommendationId, resourceVersion },
  }] }, turnId);
  if (resourceVersion === 1) {
    schedulePublish(session, 500, "CUSTOM", {
      name: "agent_handoff",
      value: { version: 1, activeAgent: "MidmarketCardProductAdvisor" },
    }, turnId);
  }
  schedulePublish(session, 550, "TEXT_MESSAGE_CONTENT", {
    messageId: assistantMessageId,
    delta: turn.feeCredit
      ? turn.assistantText
      : `${turn.assistantText} These alternatives apply only to future eligible activity and do not reverse the posted fee.`,
  }, turnId);
  schedulePublish(session, 700, "TEXT_MESSAGE_END", {
    messageId: assistantMessageId,
  }, turnId);
}

function startAssistantResponse(session, account, turn, turnId, assistantMessageId, index) {
  publish(session, "TEXT_MESSAGE_START", {
    messageId: assistantMessageId,
    role: "assistant",
  }, turnId);
  schedulePublish(session, 20, "TEXT_MESSAGE_CONTENT", {
    messageId: assistantMessageId,
    delta: index === 0
      ? "I’m reviewing the posted activity and current card terms. "
      : "I’m updating the product fit with that new priority. ",
  }, turnId);

  if (index === 0 && turn.feeCredit) {
    const toolCallId = `fee-credit-${turnId}`;
    schedulePublish(session, 80, "TOOL_CALL_START", {
      toolCallId,
      toolCallName: "midmarket_card_fee_credit",
    }, turnId);
    schedulePublish(session, 130, "TOOL_CALL_ARGS", {
      toolCallId,
      delta: JSON.stringify({ feeId: turn.feeCredit.feeId }),
    }, turnId);
    schedulePublish(session, 230, "TOOL_CALL_END", { toolCallId }, turnId);
    schedule(session, 280, () => {
      session.creditedFeeId = turn.feeCredit.feeId;
      publish(session, "TOOL_CALL_RESULT", {
        messageId: `fee-credit-result-${turnId}`,
        toolCallId,
        content: "{\"status\":\"credited\"}",
      }, turnId);
      publish(session, "STATE_DELTA", { delta: [{
        op: "replace",
        path: "/account",
        value: { resourceId: account.accountId, resourceVersion: 2 },
      }] }, turnId);
    });
  }

  const assistantStartedAtMs = Date.now();
  const queryStartedAtMs = recommendationQueryStartMs({
    assistantStartedAtMs,
    previousQueryStartedAtMs: session.lastRecommendationQueryStartedAtMs,
  });
  schedule(session, queryStartedAtMs - assistantStartedAtMs, () => {
    session.lastRecommendationQueryStartedAtMs = Date.now();
    runRecommendationQuery(session, account, turn, turnId, assistantMessageId);
  });
}

function simulateCall(session) {
  const account = accountsById.get(session.accountId);
  const scenario = scenarioFor(session.accountId);
  const turns = [scenario, scenario.followUp];
  let turnStartsAtMs = 250;
  session.lastRecommendationQueryStartedAtMs = null;

  schedulePublish(
    session,
    100,
    "RUN_STARTED",
    { threadId: session.sessionId, runId: "agent-local" },
    null,
  );

  turns.forEach((turn, index) => {
    const turnId = `turn-local-${index + 1}`;
    const callerMessageId = `caller-local-${index + 1}`;
    const assistantMessageId = `assistant-local-${index + 1}`;
    const userEndsAtMs = turnStartsAtMs + 400;
    const assistantStartedAtMs = userEndsAtMs + (index === 0 ? 650 : 200);

    schedulePublish(session, turnStartsAtMs, "TEXT_MESSAGE_START", {
      messageId: callerMessageId,
      role: "user",
    }, turnId);
    schedulePublish(session, turnStartsAtMs + 100, "TEXT_MESSAGE_CONTENT", {
      messageId: callerMessageId,
      delta: turn.callerText,
    }, turnId);
    schedulePublish(session, userEndsAtMs, "TEXT_MESSAGE_END", {
      messageId: callerMessageId,
    }, turnId);

    if (index === 0) {
      schedulePublish(session, userEndsAtMs + 50, "TOOL_CALL_START", {
        toolCallId: "account-tool-local",
        toolCallName: "midmarket_card_account_get",
      }, turnId);
      schedulePublish(session, userEndsAtMs + 300, "TOOL_CALL_END", {
        toolCallId: "account-tool-local",
      }, turnId);
      schedulePublish(session, userEndsAtMs + 350, "TOOL_CALL_RESULT", {
        messageId: "account-result-local",
        toolCallId: "account-tool-local",
        content: "{\"accountLoaded\":true}",
      }, turnId);
      schedulePublish(session, userEndsAtMs + 400, "STATE_DELTA", { delta: [{
        op: "replace",
        path: "/account",
        value: { resourceId: account.accountId, resourceVersion: 1 },
      }] }, turnId);
    }

    schedule(
      session,
      assistantStartedAtMs,
      () => startAssistantResponse(
        session,
        account,
        turn,
        turnId,
        assistantMessageId,
        index,
      ),
    );

    turnStartsAtMs = assistantStartedAtMs + 1_800;
  });
}

const app = express();
app.use(express.json({ limit: "64kb" }));
const apiRoot = "/api/v1/usecases/midmarket-credit-cards";

app.get(`${apiRoot}/demo-companies`, (_request, response) => {
  response.json(accounts.map((account) => ({
    accountId: account.accountId,
    companyId: account.companyId,
    companyName: account.companyName,
    customerName: account.customer.fullName,
    customerRole: account.customer.role,
    synthetic: true,
  })));
});

app.post(`${apiRoot}/sessions`, (request, response) => {
  if (!accountsById.has(request.body.accountId)) {
    response.status(404).json({ message: "Synthetic account not found" });
    return;
  }
  const session = restoreSession(randomUUID(), request.body.accountId);
  console.info(`${logPrefix} session created mode=speech_cascade`);
  response.status(201).json(sessionResponse(session));
});

app.delete(`${apiRoot}/sessions/:sessionId`, (request, response) => {
  const { sessionId } = request.params;
  const session = sessions.get(sessionId);
  if (!session) {
    response.status(404).json({ message: "Session not found" });
    return;
  }
  for (const timer of session.timers) clearTimeout(timer);
  session.timers.clear();
  for (const stream of streams.get(sessionId) ?? []) stream.end();
  streams.delete(sessionId);
  sessions.delete(sessionId);
  console.info(`${logPrefix} session reset and retained conversation cleared`);
  response.json({ sessionId, reset: true });
});

app.post(`${apiRoot}/sessions/:sessionId/capabilities`, (request, response) => {
  const session = restoreSession(request.params.sessionId);
  session.projectionCapability = `projection-local-live-${session.sessionId}`;
  console.info(`${logPrefix} projection capability refreshed`);
  response.json(sessionResponse(session));
});

app.get(`${apiRoot}/sessions/:sessionId`, (request, response) => {
  const session = restoreSession(request.params.sessionId);
  response.json({
    sessionId: session.sessionId,
    accountId: session.accountId,
    scenario: "midmarket_credit_cards",
    orchestrationMode: "speech_cascade",
    expiresAt: Math.floor(Date.now() / 1000) + 3_600,
    cursor: session.events.length > 0 ? `${session.events.length}-0` : null,
    gap: false,
    events: session.events,
  });
});

app.post(`${apiRoot}/ag-ui/attach`, (request, response) => {
  const session = [...sessions.values()].find(
    (candidate) => candidate.projectionCapability === request.body.capability,
  );
  if (!session || !request.body.capability.startsWith("projection-local-live-")) {
    console.info(`${logPrefix} projection attach rejected status=404 reason=expired_capability`);
    response.status(404).json({ message: "Projection capability not found" });
    return;
  }

  response.status(200);
  response.setHeader("Content-Type", "text/event-stream");
  response.setHeader("Cache-Control", "no-store");
  response.setHeader("Connection", "keep-alive");
  response.flushHeaders();
  response.write(": local projection connected\n\n");

  const cursorSequence = Number.parseInt(String(request.body.cursor ?? "0"), 10) || 0;
  for (const event of session.events.filter((candidate) => candidate.sequence > cursorSequence)) {
    response.write(
      `id: ${event.sequence}-0\nevent: projection_event\ndata: ${JSON.stringify(event)}\n\n`,
    );
  }

  const clients = streams.get(session.sessionId) ?? new Set();
  clients.add(response);
  streams.set(session.sessionId, clients);
  const heartbeat = setInterval(() => response.write(": heartbeat\n\n"), 500);
  heartbeat.unref();
  response.on("close", () => {
    clearInterval(heartbeat);
    clients.delete(response);
  });
  console.info(`${logPrefix} projection stream connected`);
});

app.get(`${apiRoot}/sessions/:sessionId/account-summary`, (request, response) => {
  const session = restoreSession(request.params.sessionId);
  const account = structuredClone(accountsById.get(session.accountId));
  if (session.creditedFeeId) {
    const fee = account.feeAssessments.find((item) => item.feeId === session.creditedFeeId);
    if (fee && fee.status !== "credited") {
      fee.status = "credited";
      const amount = Number(fee.amount.amount);
      account.aggregateCurrentBalance.amount = (
        Number(account.aggregateCurrentBalance.amount) - amount
      ).toFixed(2);
      account.aggregateAvailableCredit.amount = (
        Number(account.aggregateAvailableCredit.amount) + amount
      ).toFixed(2);
    }
  }
  response.json(account);
});

app.get(`${apiRoot}/recommendations/:recommendationId`, (request, response) => {
  const session = restoreSession(String(request.query.sessionId));
  const recommendation = session.recommendations.get(request.params.recommendationId);
  if (!recommendation) {
    response.status(404).json({ message: "Recommendation not found" });
    return;
  }
  response.json(recommendation);
});

app.get(`${apiRoot}/products/:productId`, (request, response) => {
  const product = productsById.get(request.params.productId);
  if (!product) {
    response.status(404).json({ message: "Product not found" });
    return;
  }
  response.json(product);
});

app.post(`${apiRoot}/consent-events`, (request, response) => {
  const now = new Date();
  const session = restoreSession(request.body.sessionId);
  response.status(201).json({
    consentEventId: "consent-local",
    sessionId: request.body.sessionId,
    accountId: session.accountId,
    recommendationId: request.body.recommendationId,
    productIds: request.body.productIds,
    actor: "customer",
    channel: "ui",
    consentText: "I agree to a non-binding follow-up about the selected demo products.",
    disclosureVersions: ["poc-disclosure-1.0.0"],
    consentedAt: now.toISOString(),
    expiresAt: new Date(now.getTime() + 15 * 60_000).toISOString(),
  });
});

app.post(`${apiRoot}/referrals`, (request, response) => {
  const now = new Date();
  const session = restoreSession(request.body.sessionId);
  const account = accountsById.get(session.accountId);
  response.status(201).json({
    referralId: "referral-local",
    companyId: account.companyId,
    accountId: account.accountId,
    sessionId: request.body.sessionId,
    recommendationId: request.body.recommendationId,
    selectedProductIds: request.body.selectedProductIds,
    customerGoals: request.body.customerGoals,
    consentEventId: request.body.consentEventId,
    consentChannel: "ui",
    disclosureVersions: request.body.disclosureVersions,
    preferredFollowUpChannel: request.body.preferredFollowUpChannel,
    status: "requested",
    createdAt: now.toISOString(),
    expiresAt: new Date(now.getTime() + 30 * 24 * 60 * 60_000).toISOString(),
  });
});

app.get(`${apiRoot}/referrals/:referralId`, (request, response) => {
  const now = new Date();
  const session = restoreSession(String(request.query.sessionId));
  const account = accountsById.get(session.accountId);
  const recommendation = session.recommendations.get(session.currentRecommendationId);
  const currentTurn = session.currentTurn ?? scenarioFor(session.accountId);
  if (!recommendation) {
    response.status(409).json({ message: "Recommendation is not ready" });
    return;
  }
  response.json({
    referralId: request.params.referralId,
    companyId: account.companyId,
    accountId: session.accountId,
    sessionId: session.sessionId,
    recommendationId: recommendation.recommendationId,
    selectedProductIds: [recommendation.items[0].productId],
    customerGoals: currentTurn.goals,
    consentEventId: "consent-local",
    consentChannel: "ui",
    disclosureVersions: ["poc-disclosure-1.0.0"],
    preferredFollowUpChannel: "secure_message",
    status: "requested",
    createdAt: now.toISOString(),
    expiresAt: new Date(now.getTime() + 30 * 24 * 60 * 60_000).toISOString(),
  });
});

app.post("/api/v1/calls/initiate", (request, response) => {
  const sessionId = request.body.context?.browser_session_id;
  const session = sessions.get(sessionId);
  if (!session) {
    response.status(404).json({ message: "Session not found" });
    return;
  }
  const account = accountsById.get(session.accountId);
  if (!account) {
    response.status(404).json({ message: "Synthetic account not found" });
    return;
  }
  console.info(
    `${logPrefix} simulated phone match completed account=${account.accountId}; no real call was placed`,
  );
  simulateCall(session);
  response.status(202).json({
    call_id: "call-local",
    status: "initiated",
    target_number: request.body.target_number,
    message: "Local phone simulation accepted; no real call was placed",
    streaming_mode: "media",
    initiated_at: new Date().toISOString(),
    details: { simulated: true },
  });
});

app.post("/api/v1/calls/terminate", (request, response) => {
  const session = sessions.get(request.body.session_id);
  if (session) {
    for (const timer of session.timers) clearTimeout(timer);
    session.timers.clear();
    publish(session, "RUN_FINISHED", {}, null);
  }
  console.info(`${logPrefix} simulated phone call ended`);
  response.json({
    call_id: request.body.call_id,
    status: "terminated",
    message: "Local phone simulation ended",
  });
});

const backendServer = app.listen(backendPort, host, () => {
  console.info(`${logPrefix} mock backend listening on http://${host}:${backendPort}`);
  const frontend = spawn(process.execPath, ["dist-server/index.js"], {
    cwd: frontendDirectory,
    env: {
      ...process.env,
      PORT: String(frontendPort),
      BACKEND_ORIGIN: `http://${host}:${backendPort}`,
      FRONTEND_ORIGIN: frontendOrigin,
      MIDMARKET_CARDS_CAPABILITY_SIGNING_KEY:
        "local-demo-signing-key-at-least-32-bytes",
      MIDMARKET_CARDS_POC_IDENTITY_ENABLED: "true",
    },
    stdio: "inherit",
  });

  console.info(`${logPrefix} open ${frontendOrigin}`);
  console.info(`${logPrefix} enter any valid E.164 number; calls are simulated locally`);

  const shutdown = () => {
    frontend.kill();
    backendServer.close();
  };
  process.once("SIGINT", shutdown);
  process.once("SIGTERM", shutdown);
  frontend.once("exit", (code) => {
    backendServer.close();
    process.exitCode = code ?? 0;
  });
});
