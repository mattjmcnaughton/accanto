import { type ReactNode, useState } from "react";
import {
  AGENT_MODES,
  type AgentMode,
  type AgentSettings as Settings,
  agent,
} from "../../lib/agentStream";
import { type BrowserSession, loadResource } from "../../lib/api";
import { Tip } from "../../ui";
import { type ScreenProps, useLoad } from "../workspace/shared";
import { AgentSkills } from "./AgentSkills";
import { Markdown } from "./Markdown";

/** What turning Vicino on sends to the model, shown wherever the owner can turn it on. */
export function Disclosure({ id, settings }: { id: string; settings: Settings }) {
  return (
    <small id={id}>
      {settings.provider}. Your messages use your own model key.
      <Tip label="What the model receives">
        Each message sends your message, any images you attach, and what the Vicino&apos;s tools
        read from this Entity, including notes, payees and names. API keys, source tokens, audit
        history and other Entities are never sent. Conversations are kept for{" "}
        {settings.retention_days} days after the last message or until you clear them; images are
        never stored.
      </Tip>
    </small>
  );
}

/**
 * Opt-in, Agent mode and AGENT.md for one Entity. Only a browser session can change these;
 * the agent and MCP clients cannot reach them (PRD AG-05, AG-07).
 */
export function AgentSettings({
  children,
  ...p
}: ScreenProps & {
  children?: ReactNode;
  credentials: (signIn?: boolean) => Promise<BrowserSession>;
}) {
  const path = agent.settingsPath(p.entity.id);
  const [attempt, setAttempt] = useState(0);
  const [form, setForm] = useState<Settings | null>(null);
  const state = useLoad(
    () => loadResource<Settings>(path, () => false),
    [path, p.refresh, attempt],
  );
  const current = form ?? (state.kind === "ready" ? state.data : null);
  const change = (next: Partial<Settings>) => {
    if (!current) return;
    setForm({ ...current, ...next });
    p.dirty(true);
  };
  return (
    <section className="agent-section" aria-labelledby="agent-settings-heading">
      <h2 className="h2" id="agent-settings-heading">
        Agent
      </h2>
      {"error" in state && (
        <div className="banner bad" role="alert">
          <span>Could not load agent settings. {state.error.message}</span>
          <button type="button" className="btn sm" onClick={() => setAttempt((x) => x + 1)}>
            Try loading again
          </button>
        </div>
      )}
      {current && (
        <form
          className="card"
          onSubmit={(event) => {
            event.preventDefault();
            p.save<Settings>(
              {
                method: "PUT",
                path,
                body: {
                  enabled: current.enabled,
                  mode: current.mode,
                  instructions: current.instructions,
                  payee_lookup: current.payee_lookup,
                  expected_revision: current.revision,
                },
              },
              () => {
                setForm(null);
                p.dirty(false);
                setAttempt((x) => x + 1);
              },
            );
          }}
        >
          <fieldset className="set-fields" disabled={p.busy}>
            <div className="setting">
              <div>
                <label htmlFor="agent-enabled">Use Vicino for this Entity</label>
                <Disclosure id="agent-disclosure" settings={current} />
              </div>
              <input
                id="agent-enabled"
                type="checkbox"
                aria-describedby="agent-disclosure"
                checked={current.enabled}
                onChange={(event) => change({ enabled: event.target.checked })}
              />
            </div>
            <div className="setting">
              <div>
                <label htmlFor="agent-payee-lookup">Look up unfamiliar merchants</label>
                <small id="agent-payee-lookup-help">
                  When the inbox proposal run is unsure about a purchase, search the web for the
                  merchant&apos;s name.
                  <Tip label="What the search receives">
                    Only a merchant name cleaned from the payee, such as “Blue Heron” from “SQ *BLUE
                    HERON 0412”, is searched, through Exa on your own model key (about $0.01 a
                    search). Amounts, dates, accounts, notes, AGENT.md and payments to people,
                    transfers and inflows are never searched. The search provider keeps the names
                    under its own retention policy. At most 5 searches per 25 items; you still
                    review every proposal.
                  </Tip>
                </small>
              </div>
              <input
                id="agent-payee-lookup"
                type="checkbox"
                aria-describedby="agent-payee-lookup-help"
                checked={current.payee_lookup}
                onChange={(event) => change({ payee_lookup: event.target.checked })}
              />
            </div>
            <fieldset className="setting">
              <div>
                <legend>Agent mode</legend>
                <small>
                  Vicino and MCP clients
                  <Tip label="About agent mode">
                    Applies to Vicino and to MCP clients using your API keys. Deleting a savings
                    movement or a balance observation always waits for you.
                  </Tip>
                </small>
              </div>
              <div>
                {(
                  Object.entries(AGENT_MODES) as Array<[AgentMode, { label: string; help: string }]>
                ).map(([mode, { label, help }]) => (
                  <label key={mode} className="agent-radio">
                    <input
                      type="radio"
                      name="agent-mode"
                      value={mode}
                      checked={current.mode === mode}
                      onChange={() => change({ mode })}
                    />
                    <span>
                      <b>{label}</b> <small>{help}</small>
                    </span>
                  </label>
                ))}
              </div>
            </fieldset>
            <div className="setting">
              <div>
                <label htmlFor="agent-md">Instructions</label>
                <small id="agent-md-help">
                  Standing instructions for Vicino and MCP clients.
                  <Tip label="About instructions">
                    Such as “Sample Warehouse Club is groceries unless over $300”. They cannot
                    change what it may do, the mode, or the Entity. MCP clients can read them. To
                    write them by answering questions, choose Interview me for instructions in a new
                    conversation with Vicino.
                  </Tip>
                </small>
              </div>
              <div className="agent-md-edit">
                <textarea
                  id="agent-md"
                  className="input"
                  rows={10}
                  maxLength={20000}
                  aria-describedby="agent-md-help"
                  value={current.instructions}
                  onChange={(event) => change({ instructions: event.target.value })}
                />
                {current.instructions?.trim() && (
                  <details className="agent-md-preview">
                    <summary>Preview</summary>
                    <Markdown text={current.instructions} />
                  </details>
                )}
              </div>
            </div>
            <div className="setting">
              <div />
              <div className="set-actions">
                <button type="submit" className="btn pri">
                  Save agent settings
                </button>
              </div>
            </div>
          </fieldset>
        </form>
      )}
      {children}
      <AgentSkills {...p} vicino={state.kind === "ready" && state.data.enabled} />
    </section>
  );
}
