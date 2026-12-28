# Deployment, compatible rollback and recovery

The personal alpha runs on an Amp Box with Neon and Auth0; see
[Box operations](box-operations.md) for deploying and debugging it with Amp.
Fly.io plus Neon was the original hosting direction in the [MVP TDD](../tdds/01-mvp.md).
These instructions require a separate authorized release action. Local readiness
results are in [MVP-023](work/MVP-023.md), with the [PRD matrix](release-readiness.md).
No provider tier, backup window, recovery objective or hosted compatibility is
asserted here. Custom backup/recovery drills remain deferred.

## Release prerequisites and evidence

Before exposing a release, record the exact immutable candidate/image digest,
previous compatible image digest, schema revision and the required CI results for
that candidate (`gate`, `integration`, `e2e`). Local passes do not satisfy hosted CI.
Inspect code/assets inventories, synthetic-data provenance and the final build
context; never build from a checkout containing personal financial working data.
Images must contain no browser storage, financial exports, fixtures, databases,
task worktrees, credentials, frontend test sources or runtime dependency caches.

The operator must collect these concrete provider/configuration facts without
placing secrets, admitted private email addresses or private financial data in Git:

| Gate | Required evidence/configuration | Current status |
| --- | --- | --- |
| Neon persistence | Selected project/region/tier; encrypted connection/TLS settings and pooling compatibility for asyncpg; migration-owner versus restricted runtime credentials; configured retention and earliest/latest recoverable points, recovery granularity, restore procedure/target and limitations from actual account configuration | Awaiting provider evidence; no windows invented |
| Recovery expectation | Explicitly accepted data-loss/recovery-time expectations derived from the configured provider capabilities, owner and escalation path; how to obtain the last confirmed recovery point and preserve the old database during restore | Awaiting provider evidence; no promised RPO/RTO |
| Fly.io runtime | Selected app/region, image digest, private secret injection, database connectivity, HTTPS origin, health-check mapping/timeouts, logging redaction and release/migration orchestration | Awaiting configuration; no app/resources created |
| Database diagnostics | Provider settings/log destinations excluding SQL statements, parameters and financial failing-row details; verify synthetic rejection evidence before release | Default local PostgreSQL diagnostics exposed synthetic rows; supplied Compose suppresses ordinary SQL-error payload logs. Hosted evidence pending |
| Browser OIDC | Exact issuer/client/callback and verified-email admission; operator-bound issuer/subject; actual discovery/signature/nonce/S256 PKCE/code flow, redirect and cookie behavior, key rotation, denial and sign-out/session expiry/recovery evidence with synthetic identity | Local signed fixtures only; real compatibility unverified |
| Hosted MCP | Separately authorized listener/public `/mcp` resource; exact audience/issuer/JWKS, uncached RFC7662 active introspection and confidential credentials; required scopes/claims; metadata/challenge/registration/consent/PKCE plus synthetic ChatGPT/Claude connection, revocation and outage checks | MVP-022 local scope merged; hosted gate outstanding |
| Credential recovery | Protected post-recovery-point revocation/access-change reconciliation source and responsible operator; ability to deny access while reconciling restored state | Required procedure/evidence pending; never retain raw tokens in a ledger |

Use the concrete [browser settings](../development.md#browser-identity-setup-manual-provider-configuration)
and [MCP contract](mcp-contract-proposal.md). Do not substitute local auto-approving
fixtures for real registration, change cookie protections, infer account access
from email or expose fixture providers. The existing tailnet demo route is outside
this work and must remain unchanged. MCP is a separate listener; no proxy/resource
configuration is implicitly authorized by the local implementation.

## Install and start after authorization

1. Build from the reviewed revision using the locked dependencies and Dockerfile:
   `docker build -t accanto:<reviewed-revision> .`. Record image digest and inventory.
   Do not bake runtime credentials into image layers, arguments or build context.
2. Connect a migration job using the database owner credential supplied by private
   secret management. Record current Alembic revision, candidate target and provider
   recovery-point/retention evidence. For a new empty database, use `alembic upgrade
   head`; for an existing database, use the same additive upgrade path. Do not
   reset, recreate, truncate or downgrade a populated database to repair startup.
   Serialize migrations and hold traffic if compatibility is uncertain. The current
   supported revision is `7m059`.
3. Create/configure a distinct runtime login through the provider's approved secret
   path. It must own no tables/schema, have no superuser/BYPASSRLS/role administration,
   and have no inherited privileged roles or ability to disable triggers. Apply the
   [runtime grant recipe](../api.md#local-setup-and-credentials), including audit
   SELECT/INSERT only, no TRUNCATE, and revocation of public schema CREATE. Review
   effective role memberships and reapply narrowly after additive migrations.
4. Inject runtime `DATABASE_URL` with verified provider TLS configuration, browser
   settings and CSRF secret. Never run the web/MCP process with migration ownership.
   Provision an already verified issuer/subject using the trusted bootstrap terminal;
   its one-time API-key output is a secret and must not enter release logs.
5. Start the image's supplied non-root Uvicorn command with access logging disabled.
   It serves the built SPA and authenticated API on8000. Configure trusted HTTPS
   routing without logging bodies, query strings, cookies or Authorization headers.
   Do not enable HTTP-client/SQL debug logging, request tracing/analytics or MCP
   argument/error capture. Secret-manager/audit operational records must exclude
   secret values; financial audit snapshots belong only in the protected database.
   Apply privacy controls to database diagnostics too: PostgreSQL defaults can
   retain statements and failing-row details even when application logs are safe.
   The local Compose command suppresses ordinary SQL error messages, statements,
   duration and parameter logging; safe application error codes remain. This
   intentionally sacrifices raw database-error diagnostics. Confirm actual provider
   controls/log sinks with synthetic failures; application redaction alone is
   insufficient. Do not assume a hosted tier supports these settings unchanged.
6. Probe `/healthz` (process liveness) and `/readyz` (DB reachable with exactly the
   supported Alembic revision). A503 must stop admission; liveness does not establish
   readiness. These probes do not verify runtime grants, OIDC/MCP availability or
   assets. Separately verify a deep link serves the SPA, missing assets/API remain404,
   private responses are no-store, and a synthetic sign-in/financial loop succeeds.
   No production financial fixture should populate an ordinary user's workspace.
7. Start/expose the separate MCP listener only after its separately approved provider
   configuration and interoperability gates pass. Keep financial tools bounded to
   the accepted four-tool contract. Plan/Review operations never move money.

## Compatible application rollback

Stop admission/writes first if data integrity is uncertain. Retain current image,
schema revision and diagnostic operation/error identifiers without payloads.
Select the recorded previous image only when its code can read the current schema
and safely preserve all newer rows, flags, categories, saved snapshots, nullable
session/MCP audit attribution, retry outcomes and revocation state. Demonstrate
compatibility against synthetic populated current-schema data before switching.
`5l020` only adds the nullable `plan_revision.updated_at` column and the triggers
that maintain it; application code from `5k019` ignores the column, so it can run on
a `5l020` database without a downgrade. `6a021` only adds the Transactions inbox
tables (`transaction_source`, `source_account_selection`, `staged_transaction`);
`5l020` code never reads them, and entries recorded from the inbox are ordinary
`actual_entry` rows that older code soft-deletes, so the new foreign key never
blocks it. Grant the runtime role access to the three new tables after upgrading.
`6b022` only adds the agent tables (`agent_settings`, `pending_change`,
`agent_conversation`, `agent_message`); `6a021` code never reads them. Grant the
runtime role access to these four tables after upgrading.
`6c023` adds `transaction_provider` and moves each Entity's newest connected YNAB
token into it, emptying `transaction_source.secret_ciphertext` (which keeps a `''`
default). `6b022` code still starts and serves everything except syncing, which
asks the person to reconnect the source. Grant the runtime role access to the new
table after upgrading.
`6d024` only adds `tag` and `entry_tag`; `6c023` code never reads them. Entries
are only soft-deleted, so the `entry_tag` foreign key never blocks older code, and
older code leaves an entry's tags unchanged when it edits that entry. Grant the
runtime role access to the two new tables after upgrading.
`6e025` only widens the `plan_fixed_cost_line` frequency check to add `weekly`,
`biweekly` and `quarterly`; stored lines and monthly amounts are unchanged and no
grants change. `6d024` code still reads such lines, but its UI shows them as
Monthly (and resends them as monthly when the draft is edited), its draft API
rejects them and copying a Plan with one fails, so roll back only before anyone
uses a new frequency. The downgrade fails once a
line uses one, because saved lines are immutable.
`6f026` only adds `spending_subcategory` and `entry_spending_subcategory`; `6e025`
code never reads them, and entries are only soft-deleted, so the link's foreign
key never blocks it. Older code keeps an entry's subcategory when it edits that
entry, but does not copy it to a new refund and does not clear it when it changes
an entry's category from guilt-free spending. The next edit under `6f026` clears
such a stale link. Grant the runtime role access to the two new tables after upgrading.
`6g027` drops the one-conversation-per-Entity constraint on `agent_conversation`
and adds `archived_at` ([TDD 08](../tdds/08-assistant-conversation-history.md)).
`6f026` code reads one conversation per Entity and ignores `archived_at`, so after
anyone starts a second conversation it shows an arbitrary one and its Clear deletes
only that one; roll back before relying on history. The downgrade keeps only each
User and Entity's latest conversation. No new table, so the grants are unchanged.
`6h028` renames the stored Agent modes (`propose` → `ask_first`, `record` →
`apply_directly`) and adds `read_only` ([TDD 03](../tdds/03-agent-access.md)).
`6g027` code treats any mode other than `propose` as `record`, so running it on
`6h028` data would let agents write directly in Ask first and Read only. Downgrade
to `6g027` before rolling the app back; the downgrade maps `apply_directly` back
to `record` and both other modes to `propose`. No grant changes.
`6i029` adds the `job_run` table ([TDD 11](../tdds/11-background-jobs.md));
`6h028` code never reads it. Grant the runtime role access to it after upgrading.
`6j030` adds `job_run.credential_kind` and `credential_uuid`, which the inbox
proposal run stores ([TDD 12](../tdds/12-inbox-batch-flow.md)); `6i029` code never
reads them. No new grants beyond `job_run`'s.
`6k031` adds the four routine tables ([TDD 13](../tdds/13-routines.md)): `routine`,
`routine_step`, `routine_occurrence` and `routine_occurrence_step`. `6j030` code
never reads them. Grant the runtime role access to them after upgrading.
`6l032` drops `income_estimate` and `income_estimate_line`, deleting saved income
estimates; their `audit_log` rows stay. Code since the Income Estimates removal
never reads them. Not additive: back up first if the rows matter. Its downgrade
recreates the tables empty. No grant changes.
`6n034` adds projection assumptions ([TDD 14](../tdds/14-projections.md)):
`investment.expected_return_percent`, `expected_contribution` and
`expected_contribution_frequency` (default `monthly`), and
`entity.default_return_percent` (default `6.00`), `fire_annual_spending` and
`fire_withdrawal_percent` (default `4.00`). Additive with defaults; `6m033` code
never reads them. No grant changes.
`6o035` adds fixed-rate loan terms ([TDD 15](../tdds/15-debt-payoff.md)):
nullable `debt_account.interest_rate_percent` and `monthly_payment`. Additive,
no backfill; `6n034` code never reads or writes them, so its inserts and edits
leave them null or unchanged. No grant changes.
`6p036` deletes waiting staged transactions whose latest source copy is
uncleared, with their proposals ([TDD 02](../tdds/02-transactions-inbox.md),
decision F6); recorded, conflict, skipped and removed items are kept. Not
additive: back up first if those proposals matter. No schema change, so `6o035`
code runs on it unchanged (it would stage uncleared transactions again). The
downgrade restores nothing; a later sync stages each once it clears. No grant
changes.
`6q037` adds the owner's inbox note: `staged_transaction.note` (default `''`)
and nullable `noted_at`. Additive with a default; `6p036` code never reads or
writes them, so its sync inserts store an empty note and its record leaves the
entry note as payee and memo. The downgrade drops the notes. No grant changes.
`6r038` adds inflation ([TDD 17](../tdds/17-inflation.md)): `entity.inflation_percent`
(default `3.00`) and `fixed_cost.rises_with_inflation` (default true). Additive with
defaults; `6q037` code never reads them. No grant changes.
`6s039` lets a debt opening's date move ([TDD 15](../tdds/15-debt-payoff.md)):
`protect_debt_opening` now refuses only amount changes and moves past later
observations or payments, as `6m033` did for investments. No schema change;
`6r038` code never moves an opening, so it behaves as before. No grant changes.
`6t040` adds Entry schedules ([TDD 18](../tdds/18-entry-schedules.md)): new
tables `entry_schedule` and `entry_schedule_occurrence`, a nullable
`staged_transaction.source_id` and its new `schedule_occurrence_id`. No backfill;
older code leaves scheduled inbox items out of its lists, so deploy the code
with the migration. Reapply the runtime grants so `accanto_app` can use the new
tables and their identity sequences. The `jobs` service stages due dates in the
inbox from the first tick after the deploy, never dates before a schedule was
created. The downgrade deletes scheduled inbox items.
`6u041` adds each investment's `tax_treatment` (`taxable` or `tax_advantaged`,
default `taxable`) and `liquidity` (`liquid` or `illiquid`, default `liquid`).
Additive with defaults, so every existing investment reads taxable and liquid
until the owner edits it; `6t040` code never reads or writes them. The downgrade
drops both. No new tables or sequences, so no grant changes.
`6v042` adds Spending estimates: a new table `plan_spending_estimate_line`, an
optional monthly estimate per Spending subcategory in each Plan revision. No
backfill; no Plan total reads it. `6u041` code ignores the table: a draft keeps
its estimates, but saving a version there leaves the new draft without them, so
deploy the code with the migration.
Reapply the runtime grants so `accanto_app` can use the new table and its identity
sequence:
`GRANT SELECT, INSERT, UPDATE, DELETE ON plan_spending_estimate_line TO accanto_app;`
`GRANT USAGE, SELECT ON SEQUENCE plan_spending_estimate_line_id_seq TO accanto_app;`
(or rerun the whole recipe). The downgrade drops the estimates.
`6w043` adds the index `actual_entry_entity_date` on current activity (Entity,
newest financial date first) for Activity pages. No row changes; `6v042` code
runs unchanged against it. No grant changes.
`6x044` adds Entity members ([TDD 19](../tdds/19-entity-members.md)): a new
`entity_member` table and a nullable `app_user.email`, filled at each browser
sign-in, no backfill (owners sign in once after the deploy before they can be
found by email). Reapply the runtime grants so `accanto_app`
can use the new table and its identity sequence:
`GRANT SELECT, INSERT, UPDATE, DELETE ON entity_member TO accanto_app;`
`GRANT USAGE, SELECT ON SEQUENCE entity_member_id_seq TO accanto_app;`
(or rerun the whole recipe). `6w043` code ignores the table, so an application
rollback only removes members' access. The downgrade drops every membership.
`6y045` adds Notifications ([TDD 20](../tdds/20-notifications.md)): new tables
`push_device`, `notification_preference` and `notification_send`. Additive, no
backfill; `6x044` code never reads them. Reapply the runtime grants so
`accanto_app` can use the new tables and the `push_device` identity sequence:
`GRANT SELECT, INSERT, UPDATE, DELETE ON push_device, notification_preference, notification_send TO accanto_app;`
`GRANT USAGE, SELECT ON SEQUENCE push_device_id_seq TO accanto_app;`
(or rerun the whole recipe). Without the `VAPID_PRIVATE_KEY` secret nothing is
sent and Settings hides Notifications. The downgrade drops the tables; Devices
then turn on again.
`6z046` adds Report bug ([TDD 21](../tdds/21-report-bug.md)):
`app_user.report_bug_enabled` (default false, set at each browser sign-in from
`REPORT_BUG_EMAILS`) and the `bug_report` table. Additive, no backfill; `6y045`
code never reads them. Reapply the runtime grants so `accanto_app` can use the
new table and its identity sequence:
`GRANT SELECT, INSERT, UPDATE, DELETE ON bug_report TO accanto_app;`
`GRANT USAGE, SELECT ON SEQUENCE bug_report_id_seq TO accanto_app;`
(or rerun the whole recipe). The downgrade drops the reports.

`7a047` adds Delete Entity ([TDD 22](../tdds/22-entity-deletion.md)): a nullable
`entity.deleted_at`, no backfill, no new tables or sequences, so no grant changes.
Deploy the code with the migration: `6z046` code ignores the column, so rolling
the application back would make deleted Entities reachable again (with members,
token and conversations already removed). The downgrade drops the column with the
same effect; never run it after an Entity was deleted.

`7b048` adds Spending alerts ([TDD 23](../tdds/23-spending-alerts.md)): new tables
`spending_alert` and `spending_alert_notice` and the
`notification_preference.spending_alerts` column (default on). Additive, no
backfill; `7a047` code never reads them. Reapply the runtime grants so
`accanto_app` can use the new tables and the `spending_alert` identity sequence:
`GRANT SELECT, INSERT, UPDATE, DELETE ON spending_alert, spending_alert_notice TO accanto_app;`
`GRANT USAGE, SELECT ON SEQUENCE spending_alert_id_seq TO accanto_app;`
(or rerun the whole recipe). The downgrade drops the alerts and their notices.

`7c049` adds per-user OpenRouter keys ([TDD 24](../tdds/24-per-user-model-keys.md)):
a new table `agent_model_key`. Additive, no backfill; `7b048` code never reads it,
and the code no longer reads `OPENROUTER_API_KEY`: from this release every User
needs their own or a provisioned key to use Vicino. Reapply the runtime
grants so `accanto_app` can use the new table and its identity sequence:
`GRANT SELECT, INSERT, UPDATE, DELETE ON agent_model_key TO accanto_app;`
`GRANT USAGE, SELECT ON SEQUENCE agent_model_key_id_seq TO accanto_app;`
(or rerun the whole recipe). Keys are encrypted with `SOURCE_SECRET_KEY`, so it
must be set before anyone saves one. Set the secret `OPENROUTER_MANAGEMENT_KEY`
to provision keys, provision each User who should keep Vicino
(`python -m accanto.agent_keys provision <email>`, $10 a month by default), then
remove the `OPENROUTER_API_KEY` secret and delete that key in OpenRouter. The
downgrade drops the keys and needs `OPENROUTER_API_KEY` back for older code;
provisioned keys must then be deleted in OpenRouter by hand.

`7d050` adds Request access ([TDD 25](../tdds/25-access-requests.md)): a new
`access_request` table. Additive, no backfill; `7c049` code never reads it.
Reapply the runtime grants so `accanto_app` can use it and its identity sequence:
`GRANT SELECT, INSERT, UPDATE, DELETE ON access_request TO accanto_app;`
`GRANT USAGE, SELECT ON SEQUENCE access_request_id_seq TO accanto_app;`
(or rerun the whole recipe). The downgrade drops the requests.

`7f052` adds the Money system ([TDD 27](../tdds/27-money-system.md)): new tables
`money_system_version` and `money_system_version_routine`, both rejecting UPDATE
and DELETE by trigger. Additive, no backfill; `7e051` code never reads them.
Versions are append-only, so grant only what the app needs:
`GRANT SELECT, INSERT ON money_system_version, money_system_version_routine TO accanto_app;`
`GRANT USAGE, SELECT ON SEQUENCE money_system_version_id_seq TO accanto_app;`
(rerunning the whole recipe also grants UPDATE and DELETE, which the triggers
still refuse). The downgrade drops every saved version.

`7g053` adds Reply charts: the `agent_message.charts` JSONB column (default
`[]`). Additive, no backfill, no new tables or sequences, so no grant changes.
`7f052` code lists its columns and never reads it, so rolling the application
back only stops showing stored charts. The downgrade drops the charts.

`7h054` adds hosted MCP OAuth: `oauth_client`, `oauth_authorization` and
`oauth_grant`, plus the nullable `audit_log.oauth_grant_uuid`. Additive, no
backfill; `7g053` code never reads them and its audit inserts leave the column
null. The new tables have identity sequences, so reapply the runtime grant
recipe. Rolling the application back stops `/oauth/*` and makes Connected app
tokens fail at `/mcp` (they resolve as unknown API keys); API keys keep working.
The downgrade drops every Connected app, and clients must connect again.

`7i055` adds Payee lookup: the `agent_settings.payee_lookup` Boolean (default
false). Additive, no backfill, no new tables or sequences, so no grant changes.
`7h054` code selects the settings row by its known keys and inserts without the
column, which takes its default, so rolling the application back only stops
lookups. The downgrade drops the setting.
`7l058` adds the Wish list ([TDD 31](../tdds/31-wish-list.md)): new tables
`wish_list_group` and `wish_list_item`. Additive, no backfill; `7k057` code never
reads them. Reapply the runtime grants so `accanto_app` can use the new tables and
their identity sequences:
`GRANT SELECT, INSERT, UPDATE, DELETE ON wish_list_group, wish_list_item TO accanto_app;`
`GRANT USAGE, SELECT ON SEQUENCE wish_list_group_id_seq, wish_list_item_id_seq TO accanto_app;`
(or rerun the whole recipe). The downgrade drops the wish list; goals it
promoted stay as ordinary goals.
`7m059` adds Wish list purchases and reflections: the column
`wish_list_item.purchased_on`, a looser state check every `7l058` row meets, and
the table `wish_list_reflection`. Additive, no backfill; `7l058` code ignores
both. Reapply the grants for the new table and its sequence:
`GRANT SELECT, INSERT, UPDATE, DELETE ON wish_list_reflection TO accanto_app;`
`GRANT USAGE, SELECT ON SEQUENCE wish_list_reflection_id_seq TO accanto_app;`
The downgrade deletes reflections and purchased items to restore the stricter
check; never run it on data that matters.
These are compatibility prerequisites, not
proof every older app is safe. An earlier image's `/readyz` either accepts any
revision or pins `5k019` and refuses `5l020`; neither answer is the compatibility
decision.

Do not run `alembic downgrade` for an application rollback. The initial downgrade
drops tables, and older session/audit or lifecycle implementations can destroy or
misinterpret history. If compatibility is unverified, keep writes stopped and use
a reviewed forward repair. A previous image's permissive `/readyz` must not be
used as the compatibility decision. Preserve request identities during uncertain
responses; do not tell clients to resubmit with new identities.

## Provider restoration and access reconciliation

When separately authorized, follow the configured provider's documented restore
procedure and actual available recovery points; preserve the original database
and point-in-time evidence. Do not invent provider windows or perform a custom
recovery drill under this local wave. Keep application/public access disabled
while validating the restored target. Confirm schema, immutable versions/lines,
stable UUIDs, audit, activity/deletion/funding relationships and retry outcomes
before selecting a compatible application revision. Restoration can lose changes
after its recovery point; a replay outcome lost with that data cannot safely be
assumed to have survived. Reconcile uncertain operations explicitly before retry.

A restored DB may resurrect revoked API keys, browser sessions or old ownership.
Reconcile post-point revocations/access changes from the protected operator source
before reopening access. If reliable reconciliation is unavailable, invalidate all
restored API keys and browser sessions using separately authorized operator actions,
reissue keys deliberately and require fresh sign-in; invalidate restored pending
OIDC login transactions too. Rotating only the CSRF secret does not revoke sessions
or API keys. Credential invalidation cannot repair restored ownership: independently
reconstruct and explicitly reauthorize current User-to-Entity access before allowing
any fresh sign-in/API/MCP use. If that authorization state cannot be established,
keep access closed even after invalidating credentials. Do not rewrite append-only
financial audit to simulate revocations.
Preserve and audit/document the authorized credential actions without raw secrets.

For MCP, verify current provider revocation/introspection and exact restored
issuer/subject/Entity ownership independently; uncached introspection cannot repair
restored local ownership changes. Provider outages fail closed, and revocation
after the last successful check can still race an in-flight commit. Reopen traffic
only after the operator accepts the restored recovery point, data reconciliation,
effective runtime grants and access checks. These are requirements awaiting provider
evidence, not an executed recovery claim.
