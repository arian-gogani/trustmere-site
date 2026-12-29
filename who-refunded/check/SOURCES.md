# Sources: who made this refund?

Read on 28 December 2026. Quotes are from Stripe's own pages unless a line says otherwise. Where something could not be proven it says so.

The public case this check is built around: Theofanis Kasimis of Audax, HuffPost Greece, 16 December 2026, reprinted at https://www.audax.gr/synentefkseis-mme/ai-agent-epistrofi-3000-evro-kasimis-huffpost/ and summarised at https://vibegraveyard.ai/story/greek-seminar-ai-agent-stripe-refunds/. Thirty participants, 100 euros each, about 3,000 euros. Kasimis is the only named source. No logs were published. The demo in this folder is invented data in that shape, not a copy of their Stripe account.

## What Stripe lets an owner prove

### 1. Event `request.id`, and when it is empty

- "`request.id` (string, nullable) ID of the API request that caused the event. If null, the event was automatic (e.g., Stripe’s automatic subscription handling). Request logs are available in the dashboard, but currently not in the API."
  https://docs.stripe.com/api/events/object
- For a cancelled subscription: "If the event’s `request.id` property is set, your own API request canceled the subscription. If `request.id` is `null`, Stripe canceled the subscription automatically based on your subscription settings."
  https://docs.stripe.com/billing/subscriptions/build-subscriptions
- List events: "List events, going back up to 30 days." Retrieve an event: "if it was created in the last 30 days."
  https://docs.stripe.com/api/events/retrieve
- **Export or look:** the Events API and CLI export events, including `request.id`, for 30 days. The request log behind that id is looked at in the Dashboard.
- **What it proves:** a set id means an API request caused the event. An empty id means Stripe calls the event automatic. It does not name a person or a key.
- **What it does not prove:** Stripe's event page does not say that a Dashboard refund always has an empty `request.id`. Dashboard changes are logged as requests (see below). If `request.id` is empty and you have no request log, this tool says **can not be told**.

### 2. Request logs: key, IP, user agent, how long they are kept

- "To find out who changed an object, such as who voided an invoice or created a refund, open the object in the Inspector, go to its Logs tab, and select the request that made the change. If a team member made the change in the Dashboard, the request details show `Dashboard` as the `Source`, and the `User` field identifies that team member. For most requests that your integration makes, the details show the `API key` that made the request, but not the person or system that used it. To find out which system made the change, check which of your systems use that API key."
  https://docs.stripe.com/workbench/overview
- Logs can be filtered by "IP address that created the request" and "Source (direct API requests or Dashboard)".
  Same page.
- On the Errors tab, "The Source specifies the user agent used for requests resulting in this error."
  Same page. Workbench documents user agent there. The refund paragraph above names Source, User, and API key, not user agent. This tool still reads a user agent if the owner copied one.
- Dashboard logs include Dashboard clicks: "When you call an API by modifying your Stripe resources in the Dashboard." Also CLI and your app.
  https://docs.stripe.com/development/dashboard/request-logs
- Request ids: "You can also find request identifiers in the URLs of individual request logs in your Dashboard."
  https://docs.stripe.com/api/request_ids
- How long: "The Dashboard allows users to view GET request logs from the past 31 days and non-GET request logs (including POST) from the past 15 months." A refund create is a POST.
  https://support.stripe.com/questions/stripe-request-log-retention-period
  This is Stripe Help, not the docs.stripe.com reference. The Workbench page itself does not state the retention period.
- **Export or look:** Stripe says request logs are "currently not in the API". The owner looks in Workbench and can copy what they see. No Stripe page I opened documents a CSV export of request logs.
- **What it proves:** Dashboard + User names the team member. An API request names the key, not the human or the program.
- **What it does not prove:** which laptop, which agent, or which employee used that key.

### 3. Security history

- "Stripe logs the account activity of team members during the past 180 days. To review account activity information, go to Security history in the Dashboard. To programmatically pull security events, use the Activity Logs API."
  https://docs.stripe.com/get-started/account/teams
- Organisation: "You can also export your entire security history as a CSV file."
  https://docs.stripe.com/get-started/account/orgs/team
- "Users can export historical information from the logs."
  https://docs.stripe.com/security
- Activity Logs API: "Stripe retains activity logs for 6 months". Tracked API key actions include `api_key_created`, `api_key_deleted`, `api_key_updated`, `api_key_viewed`. Connect: `application_authorized` / `application_deauthorized`. Data export: `data_export_requested`.
  https://docs.stripe.com/activity-logs
- **Export or look:** look in the Dashboard for 180 days. Organisation security history can be exported as CSV. Activity Logs API for 6 months. The teams page does not say a single-account owner can download the same CSV; the security page says users can export historical information from the logs.
- **What it proves:** who signed in, who created or viewed a key, who authorised a Connect app, that an export was requested.
- **What it does not prove:** which refund a given login made. Security history is not a refund-by-refund ledger. The Activity Logs action list I read does not include "refund created".

### 4. Agent keys and their approval events

- "You can tag a secret key as belonging to an AI agent... Agent-tagged keys authenticate and enforce permissions like other secret keys. However, agent-tagged keys are automatically subject to approval rules... Stripe provides a set of default rules, covering elevated-risk actions such as payouts and refunds."
  https://docs.stripe.com/keys
- Default rules for agent-tagged keys include "Refund is created".
  https://docs.stripe.com/account/approvals
- "Approval events appear in Security history... Approval request created, approved or denied." Also: "You can also view API requests where approval was required from Logs in Workbench."
  Same approvals page.
- "When an agent-tagged API key attempts an action that triggers an approval rule, Stripe returns an `approval_required` error and automatically submits an approval request for review."
  Same page.
- Stripe MCP: "Starting January 11, 2027, Stripe MCP will no longer accept full-access secret keys or non-agent restricted API keys." Refund create is marked Human confirmation when an agent acts with the owner's user credentials.
  https://docs.stripe.com/mcp
- **Export or look:** approval events are looked at in Security history and in Workbench logs. Approval request webhooks exist (`v2.core.approval_request.approved` and the rest). This tool reads a copied JSON of those events. I did not find a CSV export named for approvals.
- **What it proves:** if the key was tagged as an agent key and a default or custom refund rule was on, a refund should have waited for a reviewer. An approved event names that a reviewer said yes.
- **What it does not prove:** that a key used by an agent was tagged. An ordinary key given to an agent looks like any other program key. Default rules can be changed or deleted. The published Greek story does not say which kind of key was used.

### 5. OAuth apps and Connect

- Refund object: "`application` ... ID of the Connect application that created the refund. This can differ from the application on the associated Charge or PaymentIntent. A null value does not necessarily mean the refund was created without a Connect application."
  https://docs.stripe.com/api/refunds/object
- Added 2026-11-18: "Historical refunds created before this release also return null because application attribution wasn’t previously recorded."
  https://docs.stripe.com/changelog/endive/2026-11-18/adds-application-property-to-refund-object-for-connect
- Connect OAuth: the connected account authorises an application; Activity Logs record `application_authorized`.
  https://docs.stripe.com/connect/oauth-reference and https://docs.stripe.com/activity-logs
- MCP OAuth is a different door: "OAuth: Use OAuth when a client accesses Stripe on behalf of your Stripe user account." Sessions appear under OAuth sessions. Refresh tokens expire after 14 days.
  https://docs.stripe.com/mcp
- **Export or look:** `application` is on the refund from the API, so it can be exported with the refund list. Older refunds return null.
- **What it proves:** which Connect application created the refund, when the field is filled.
- **What it does not prove:** which person at that application clicked. A null `application` does not prove that no app was involved.

### 6. Restricted keys

- "A RAK starts with `rk_live_` or `rk_test_`. Unlike a secret key that can do anything... a RAK can do only what you give it permission to do." "RAKs are the recommended type of key for API keys you give to AI agents."
  https://docs.stripe.com/keys/restricted-api-keys
- "Use one restricted key per service or use case."
  Same page.
- **Export or look:** the key list is looked at in the Dashboard. Request logs can be opened per key.
- **What it proves:** what that key was allowed to do. If only one service holds the key, the owner can often tell which service it was. Stripe still "does not [show] the person or system that used it."
- **What it does not prove:** that a restricted key was not copied. Restricted is a permission limit, not a name tag.

### 7. Dashboard refunds

- "You can issue refunds by using the Refunds API or the Dashboard." Dashboard steps include choosing a reason. Bulk refunds are full refunds only.
  https://docs.stripe.com/refunds
- Workbench: Dashboard Source and User, as quoted above.
  https://docs.stripe.com/workbench/overview
- **Export or look:** the refund itself can be exported (API, CLI, Dashboard reports). Who clicked is on the request log, looked at in Workbench.
- **What it proves:** a named team member issued it in the Dashboard, when the log still exists and names User.
- **What it does not prove:** that the named user was at the keyboard, if someone else was signed in as them.

### 8. Metadata and reason

- Refund `metadata`: "Set of key-value pairs that you can attach to an object." `reason` is user-provided (`duplicate`, `fraudulent`, or `requested_by_customer`) or Stripe's `expired_uncaptured_charge`.
  https://docs.stripe.com/api/refunds/object
- Metadata can be changed later: "This request only accepts `metadata` as an argument."
  https://docs.stripe.com/api/refunds/update
- Balance reports can export refund metadata as CSV.
  https://docs.stripe.com/reports/balance
- **Export or look:** export with the refund.
- **What it proves:** what the writer of the refund chose to record, if they recorded it. `requested_by_customer` is a label they set, not a message from the customer.
- **What it does not prove:** who wrote the metadata. Anyone with the key can write it. It can be edited after the refund.

### 9. Refund list itself

- "Returns a list of all refunds you created."
  https://docs.stripe.com/api/refunds/list
- Dashboard: "You can filter your transactions or export them."
  https://docs.stripe.com/dashboard/basics
- **Export or look:** yes, API, CLI, Dashboard reports.
- **What it proves:** that the money went back, when, how much.
- **What it does not prove:** who made it. The refund object has no user field and no key field.

## What can not be told at all

- Which human or which agent used a key, unless that key is used by only one system and the owner already knows which.
- That a key was stolen, from an IP or a country. Stripe shows the IP. A strange IP is **look at this**, not proof.
- Country of the request: Workbench documents IP, not a country field.
- Who made a refund after request logs have aged out (15 months for POST, per Stripe Help) and events older than 30 days are gone from the Events API.
- Who made a refund created by a Connect app before 18 November 2026, from `application` alone (that field was not recorded).
- That metadata or `reason` is true.
- Anything about the Greek seminar account itself: no logs were published.

## Look at this, never proof

The tool marks four patterns a bystander wants first: refunds that came in a burst, refunds without a customer request noted, the first refund by that key in the file, refunds outside working hours. A request IP that is not on the owner's usual list is marked the same way. None of these name who made the refund.
