# Client Demo Runbook

This POC uses synthetic companies and fictional products only. The browser is a silent operator
console: it starts and observes the call, while every spoken response is heard from the phone
speaker. The console never opens the browser microphone or plays call audio. It receives retained
display events over native SSE; no CopilotKit runtime is involved.

## Fast Local Test

Use the local contract mock before building or deploying Azure images:

```powershell
Set-Location apps/artagent/usecases/midmarket_credit_cards/frontend
npx --yes node@24 'C:\Program Files\nodejs\node_modules\npm\bin\npm-cli.js' run demo:local
```

Open <http://localhost:4178>, start a session, enter any valid E.164 number such as
`+15550100123`, and select **Call phone**. No phone call is placed and no Azure service is used.
The account selected before the session is the account projected when the simulated call connects.
The mock deliberately returns `404` for the first expired projection capability, verifies the
browser refreshes it, then streams the simulated caller transcript, agent responses, tool actions,
account data, two recommendation revisions, and handoff through the production-built frontend
proxy. Each recommendation query starts at least 400 ms after assistant speech begins, and query
starts remain at least three seconds apart. Select **End call** to verify the completed lifecycle
and use the browser developer console plus terminal for `[Midmarket Cards Demo]` and
`[Midmarket Cards Local]` logs. Press Ctrl+C when finished.

This local loop validates browser/proxy contracts and UI behavior. A deployed test remains
necessary for ACS dialing, public callback and media WebSocket connectivity, Azure Speech,
Azure OpenAI, Redis, and hearing real audio from the phone speaker.

The selector contains five synthetic callers. Each simulated call uses that caller's posted fee,
purchase pattern, active conversation, and deterministic fictional product set. Lantern Peak's
script credits its foreign-transaction fee within the session. The second
caller turn changes one priority so the live top match visibly updates.

| Caller | Opening question | Grounded product direction |
| --- | --- | --- |
| Maya Chen, Alder Grove | Ask about the `75.00 USD` additional-card fee and supplier/software purchases. | Vantage Virtual Pay and Foundry Purchasing Control for controls; Launchpad for software rewards. |
| Daniel Ortiz, Blue Mesa | Ask about the `125.00 USD` cash-advance fee and fuel/repair spend. | Fleetway Commercial; GreenRoute when EV or alternative-fuel spend matters. |
| Priya Shah, Lantern Peak | Ask why the `85.20 USD` London-flight foreign fee posted and explicitly request its removal. | The session credits the fee, then Horizon Business Travel and Table & Vine demonstrate future no-foreign-fee options. |
| Elena Brooks, Harborline | Ask about the `35.00 USD` returned-payment fee and multi-location medical purchasing. | Harbor Healthcare Purchasing plus Vantage Virtual Pay for single-use supplier cards. |
| Marcus Reed, Red Fern | Ask about the `195.00 USD` annual fee, `40.00 USD` late fee, and seasonal inventory. | Essential No-Fee removes the annual fee for future use; Forge Inventory and Working Capital Flex better address inventory or payment flexibility with fee tradeoffs. |

The representative credits an assessed fee only after an explicit caller request and a successful
`midmarket_card_fee_credit` result. The credit exists only in the synthetic session and is cleared
by **Reset demo**. Product terms still affect only future eligible activity.

## Preflight

1. Open the deployed Commercial Card Advisor:
   <https://cards-artcards-b0x876h2.ashymushroom-ab6d3eb6.northcentralus.azurecontainerapps.io>
2. Confirm the header shows `Projection connected`.
3. Start the session. Confirm the company rail says `Waiting for caller` before the call begins.
4. Enter the presenter's phone in E.164 format, for example `+15550100123`.
5. Place the phone on speaker and keep the browser visible to the client.
6. Confirm the account and recommendation panels show waiting states before agent tools run.

Do not open the backend URL directly. Do not enable recording. The POC uses a fixed synthetic
presenter identity because tenant permissions prevented EasyAuth provisioning. This is an explicit
POC limitation, not the production authentication design. The phone call uses Speech Cascade and
one owner-bound, retained, attach-only SSE projection for the console.

## Main Phone Demo

1. Select **Call phone**. Point out `Dialing phone` in the header.
2. Answer the phone and enable speaker. The console changes to `Phone connected` when ACS media
   attaches, and the randomly bound synthetic caller and account appear after account retrieval.
3. Use the opening question from the caller table that matches the loaded account. For Priya, say:
   "Why was I charged 85 dollars and 20 cents on our London flight? Please remove that fee."
4. Point out the caller transcript and agent response appearing on the page while the same agent
   response is heard from the phone.
5. In **Agent actions**, point out account retrieval, product search, and recommendation ranking.
   The timeline shows bounded action names and statuses, never unrestricted raw tool arguments or
   backend responses.
6. In **Account snapshot**, point out Priya's Legacy Platinum Business card, the linked 2,840 USD
   London flight, the 3 percent fee basis, and the fee status changing from `posted` to `credited`.
   Current balance drops and available credit rises by 85.20 USD after the credit tool completes.
7. Hear the representative confirm the credit and say: "By the way, a fictional travel card with
   no foreign transaction fee can avoid this fee on future eligible purchases."
8. Expect a handoff to the product advisor. **Horizon Business Travel** should lead and **Table &
   Vine Dining Rewards** should appear as a dining alternative. Show each annual-fee or rewards
   limitation; do not imply guaranteed savings or product approval.
9. Add a follow-up priority. For Priya, say: "Client dining is becoming more important than premium
   lounge benefits." Point out the live fit changing to **Table & Vine Dining Rewards** only after
   the agent starts its response and the guarded recommendation refresh completes.
10. Select **End call**, or hang up on the phone. Confirm the console changes to `Call ended` and
   retains the completed transcript and action history.

## Fleet Variation

1. Start new randomized sessions until **Blue Mesa Field Services (Synthetic)** is assigned.
2. Say: "We need driver controls, fuel reporting, and maintenance
   categories."
3. Expect **Fleetway Commercial** to lead; travel products must not lead.
4. Show the evidence for fuel and maintenance needs and the outside-category rewards limitation.

## Referral Variation

1. Complete a recommendation with one to three fictional products.
2. Open **Request follow-up** in the browser.
3. Read and check: "I agree to a non-binding follow-up about the selected fictional demo
   products."
4. Confirm once and show the safe referral receipt.

The referral is non-binding. It does not submit an application, make a credit decision, change an
account, or approve a product. Consent expires after 15 minutes and is consumed once.

## What To Point Out

- **Phone audio:** all caller and agent audio stays on the phone speaker.
- **Live conversation:** finalized caller text, greeting, and complete agent responses.
- **Active agent:** the visible label changes when the orchestrator performs a handoff.
- **Agent actions:** readable start/completion events for account, search, comparison,
  recommendation, and referral tools.
- **Fetched data:** authenticated, display-safe account/product/recommendation summaries fetched
  from versioned resource references.
- **POC boundary:** the page uses one fixed synthetic presenter identity, the backend still binds
   each session to that owner, and SSE cannot execute models or tools.

## Recovery

If the call does not connect within 30 seconds, end it from the console or phone, verify
`Projection connected`, and start a new session before retrying. If projection reconnects, wait
for it to return to `connected`; replay must not execute a model, tool, or referral write.

If a release gate fails, disable new sessions at the backend:

```powershell
$ResourceGroup = azd env get-value AZURE_RESOURCE_GROUP
$BackendApp = azd env get-value BACKEND_CONTAINER_APP_NAME
az containerapp update --resource-group $ResourceGroup --name $BackendApp `
   --set-env-vars MIDMARKET_CARDS_EXPOSED=false
```

Restore a known-good commit, redeploy both services, and complete the real-call validation before
re-enabling sessions with `azd provision`:

```powershell
azd deploy
azd provision
```

## Demo Evidence

Record the environment, commit, dataset/catalog/model versions, frontend/backend revisions, and
correlation IDs. Capture pass/fail for phone initiation, greeting, caller transcript, agent
response, tool activity, handoff, account data, recommendation data, hang-up, and retained replay.
Use payload-free traces only.
