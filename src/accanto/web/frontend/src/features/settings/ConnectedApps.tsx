import { useState } from "react";
import { type BrowserSession, fetchJson, loadResource } from "../../lib/api";
import { fmtDate } from "../../lib/format";
import { parseTimestamp } from "../../lib/timestamp";
import { Wait } from "../../ui";
import { useLoad } from "../workspace/shared";

interface Connection {
  id: string;
  /** The name the app gave itself when it registered. */
  client_name: string;
  created_at: string;
  /** When it stops working unless the app uses it again. */
  expires_at: string;
}

function day(value: string) {
  const ms = parseTimestamp(value);
  return ms === null ? value : fmtDate(new Date(ms).toLocaleDateString("en-CA"));
}

/** MCP clients connected with OAuth (Claude, ChatGPT and others); disconnect ends their access. */
export function ConnectedApps({
  credentials,
  disabled,
}: { credentials: () => Promise<BrowserSession>; disabled: boolean }) {
  const [attempt, setAttempt] = useState(0);
  const [confirming, setConfirming] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const state = useLoad(
    () => loadResource<Connection[]>("/api/oauth/connections", () => false),
    [attempt],
    { share: "connected-apps" },
  );
  async function disconnect(app: Connection) {
    setBusy(true);
    setMessage("");
    try {
      const session = await credentials();
      await fetchJson(`/api/oauth/connections/${app.id}`, {
        method: "DELETE",
        headers: { "X-CSRF-Token": session.csrf_token },
      });
      setMessage(`${app.client_name} disconnected.`);
      setConfirming(null);
      setAttempt((x) => x + 1);
    } catch {
      setMessage("Disconnecting was not confirmed. Reload the list before trying again.");
    } finally {
      setBusy(false);
    }
  }
  const locked = busy || disabled;
  return (
    <section aria-labelledby="connected-apps-heading">
      <h2 className="h2" id="connected-apps-heading">
        Connected apps <span>AI apps you allowed to use Accanto</span>
      </h2>
      {"error" in state && (
        <div className="banner bad" role="alert">
          <span>Could not load connected apps. {state.error.message}</span>
          <button type="button" className="btn sm" onClick={() => setAttempt((x) => x + 1)}>
            Try loading again
          </button>
        </div>
      )}
      <div className="card">
        {message && (
          <div className="setting">
            <output>{message}</output>
          </div>
        )}
        {state.kind === "loading" && (
          <Wait>
            <output className="setting" aria-label="Loading connected apps">
              <span className="sk set-sk" />
            </output>
          </Wait>
        )}
        {state.kind === "ready" &&
          state.data.map((app) => (
            <div className="setting" key={app.id}>
              <div>
                {app.client_name}
                <small>
                  Connected {day(app.created_at)}; ends {day(app.expires_at)} unless used
                </small>
              </div>
              {confirming === app.id ? (
                <span className="set-actions">
                  <span className="bad">Disconnect {app.client_name}?</span>
                  <button
                    type="button"
                    className="btn sm danger"
                    disabled={locked}
                    onClick={() => void disconnect(app)}
                  >
                    Disconnect
                  </button>
                  <button
                    type="button"
                    className="btn sm"
                    disabled={locked}
                    onClick={() => setConfirming(null)}
                  >
                    Cancel
                  </button>
                </span>
              ) : (
                <button
                  type="button"
                  className="btn sm quiet danger"
                  aria-label={`Disconnect ${app.client_name}`}
                  disabled={locked}
                  onClick={() => setConfirming(app.id)}
                >
                  Disconnect
                </button>
              )}
            </div>
          ))}
        {state.kind === "ready" && state.data.length === 0 && (
          <div className="setting">
            <span className="muted">
              No apps connected. Add Accanto as a connector in Claude, ChatGPT or another MCP client
              with the address <code>{window.location.origin}/mcp</code>.
            </span>
          </div>
        )}
      </div>
    </section>
  );
}
