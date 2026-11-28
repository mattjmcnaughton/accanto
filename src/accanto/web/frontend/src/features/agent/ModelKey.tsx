import { useState } from "react";
import { type BrowserSession, loadResource } from "../../lib/api";
import { browserCall } from "../../lib/inbox";
import { Tip } from "../../ui";
import { useLoad } from "../workspace/shared";

export interface ModelKeyView {
  source: "own" | "provisioned" | null;
  hint: string | null;
  limit_usd: string | null;
  limit_reset: "daily" | "weekly" | "monthly" | null;
}

export type ModelKeyUsage =
  | {
      source: "key";
      usd_today: number;
      usd_week: number;
      usd_month: number;
      usd_total: number;
      limit_usd: number | null;
      remaining_usd: number | null;
      limit_reset: string | null;
    }
  | { source: null };

const PATH = "/api/agent-key";
const usd = (value: number) =>
  value.toLocaleString("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2 });
const PERIOD: Record<string, string> = { daily: "a day", weekly: "a week", monthly: "a month" };

/**
 * The signed-in person's OpenRouter key for Vicino (TDD 24), for every Entity they use.
 * The key is posted once, stored encrypted and never shown again; only its last four
 * characters come back. Vicino and MCP clients cannot read or change it.
 */
export function ModelKey(p: {
  credentials: (signIn?: boolean) => Promise<BrowserSession>;
  disabled?: boolean;
}) {
  const [attempt, setAttempt] = useState(0);
  const state = useLoad(() => loadResource<ModelKeyView>(PATH, () => false), [attempt]);
  const usage = useLoad(() => loadResource<ModelKeyUsage>(`${PATH}/usage`, () => false), [attempt]);
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ text: string; bad?: boolean }>();
  const current = state.kind === "ready" ? state.data : null;

  async function change(method: "PUT" | "DELETE", done: string) {
    setBusy(true);
    setMessage(undefined);
    try {
      await browserCall(p.credentials, PATH, method, method === "PUT" ? { key } : undefined);
      setKey("");
      setMessage({ text: done });
      setAttempt((x) => x + 1);
    } catch (issue) {
      setMessage({
        text: issue instanceof Error ? issue.message : "That did not work. Try again.",
        bad: true,
      });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby="model-key-heading">
      <h2 className="h2" id="model-key-heading">
        Agent model key
      </h2>
      {"error" in state && (
        <div className="banner bad" role="alert">
          <span>Could not load your model key. {state.error.message}</span>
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
            void change("PUT", "Key saved. Your messages to Vicino now use it.");
          }}
        >
          <fieldset className="set-fields" disabled={p.disabled || busy}>
            <div className="setting">
              <div>
                <span id="model-key-status">Who pays for your messages to Vicino</span>
                <small>
                  {current.source === "own" && <>Your OpenRouter key ending {current.hint}.</>}
                  {current.source === "provisioned" && (
                    <>
                      A key provided for you ending {current.hint}, up to ${current.limit_usd}
                      {current.limit_reset ? ` ${PERIOD[current.limit_reset]}` : " in total"}.
                    </>
                  )}
                  {current.source === null &&
                    "No key yet. Add your OpenRouter key, or ask for one, to use Vicino."}
                  <Tip label="About model keys">
                    Applies to your messages and the proposal runs you start, in every Entity you
                    use. Every key reaches only zero-data-retention endpoints. Your OpenRouter
                    account&apos;s own settings apply to what you send.
                  </Tip>
                </small>
              </div>
              <ModelKeySpend usage={usage.kind === "ready" ? usage.data : null} />
            </div>
            {current.source !== "provisioned" && (
              <div className="setting">
                <div>
                  <label htmlFor="model-key">OpenRouter key</label>
                  <small id="model-key-help">
                    {current.source === "own"
                      ? "Saved. Paste a new one to replace it."
                      : "Create one at openrouter.ai under Keys. A spend limit on it is a good idea."}
                    <Tip label="How the key is kept">
                      Checked with OpenRouter, stored encrypted and used only for your messages to
                      Vicino. It is never shown again or given to an agent.
                    </Tip>
                  </small>
                </div>
                <input
                  id="model-key"
                  className="input"
                  type="password"
                  autoComplete="off"
                  spellCheck={false}
                  required
                  minLength={20}
                  maxLength={400}
                  aria-describedby="model-key-help"
                  placeholder={current.source === "own" ? "•••••••• saved" : "sk-or-…"}
                  value={key}
                  onChange={(event) => setKey(event.target.value)}
                />
              </div>
            )}
            {(current.source !== "provisioned" || message) && (
              <div className="setting">
                <div>
                  {message && (
                    <small
                      role={message.bad ? "alert" : "status"}
                      className={message.bad ? "bad-text" : undefined}
                    >
                      {message.text}
                    </small>
                  )}
                </div>
                <div className="set-actions">
                  {current.source === "own" && (
                    <button
                      type="button"
                      className="btn quiet"
                      onClick={() =>
                        void change("DELETE", "Key removed. Add a key to use Vicino again.")
                      }
                    >
                      Remove key
                    </button>
                  )}
                  {current.source !== "provisioned" && (
                    <button type="submit" className="btn pri">
                      {busy ? "Checking key…" : "Save key"}
                    </button>
                  )}
                </div>
              </div>
            )}
          </fieldset>
        </form>
      )}
    </section>
  );
}

function ModelKeySpend({ usage }: { usage: ModelKeyUsage | null }) {
  if (!usage) return <div />;
  if (usage.source === "key")
    return (
      <dl className="model-key-spend" aria-label="Spend on your key">
        <div>
          <dt>Today</dt>
          <dd>{usd(usage.usd_today)}</dd>
        </div>
        <div>
          <dt>This month</dt>
          <dd>{usd(usage.usd_month)}</dd>
        </div>
        {usage.remaining_usd !== null && usage.limit_usd !== null && (
          <div>
            <dt>Left</dt>
            <dd>
              {usd(usage.remaining_usd)} of {usd(usage.limit_usd)}
            </dd>
          </div>
        )}
      </dl>
    );
  return <div />;
}
