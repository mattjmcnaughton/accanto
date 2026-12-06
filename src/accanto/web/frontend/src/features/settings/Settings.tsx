import { useEffect, useRef, useState } from "react";
import { type BrowserSession, loadResource } from "../../lib/api";
import { Head, Tip, Wait } from "../../ui";
import { type ScreenProps, useLoad } from "../workspace/shared";
import "./settings.css";
import { AgentSettings } from "../agent/AgentSettings";
import { ModelKey } from "../agent/ModelKey";
import { BugReports } from "../bugReport/BugReports";
import { ApiKeys } from "./ApiKeys";
import { ConnectedApps } from "./ConnectedApps";
import { DeleteEntity } from "./DeleteEntity";
import { EntityMembers } from "./Members";
import { Notifications } from "./Notifications";
import { TransactionProviderSettings } from "./TransactionProviderSettings";

interface EntitySettings {
  id: string;
  name: string;
  time_zone: string;
  /** Projection assumption: an annual percent, 6.00 for a new Entity. */
  default_return_percent: string;
  revision: number;
  today?: string;
}
const PERCENT = /^-?\d{1,2}(\.\d{1,2})?$/;
export interface SettingsProps extends ScreenProps {
  credentials: (signIn?: boolean) => Promise<BrowserSession>;
  userId: string;
  saved: () => void;
  openInbox?: () => void;
  /** Report bug (TDD 21) is on for this User. */
  reportBug?: boolean;
  /** A section heading's id to scroll to once the settings load, then `arrived`. */
  at?: string;
  arrived?: () => void;
}
// Suggestions only; the server remains the time zone validator.
const zones =
  (Intl as { supportedValuesOf?: (key: string) => string[] }).supportedValuesOf?.("timeZone") ?? [];

export function Settings(p: SettingsProps) {
  const [attempt, setAttempt] = useState(0);
  const [form, setForm] = useState<EntitySettings | null>(null);
  const path = `/api/entities/${p.entity.id}/settings`;
  const state = useLoad(
    () => loadResource<EntitySettings>(path, () => false),
    [path, p.refresh, attempt],
    { share: "entity-settings" },
  );
  const current = form || (state.kind === "ready" ? state.data : null);
  const { at, arrived } = p;
  const screenRef = useRef<HTMLElement>(null);
  // Sections above the target load on their own and push it down, so it stays pinned while
  // the screen settles.
  // biome-ignore lint/correctness/useExhaustiveDependencies: Only a new target scrolls again.
  useEffect(() => {
    if (!at) return;
    const pin = () => document.getElementById(at)?.scrollIntoView({ block: "start" });
    pin();
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(pin);
    if (screenRef.current) observer?.observe(screenRef.current);
    const settled = window.setTimeout(() => {
      observer?.disconnect();
      arrived?.();
    }, 1500);
    return () => {
      observer?.disconnect();
      window.clearTimeout(settled);
    };
  }, [at]);
  if (p.concealed) return null;
  return (
    <section ref={screenRef} className="screen set-screen" aria-label="Settings">
      <Head title="Settings" />
      {state.kind === "loading" && !current && (
        <Wait>
          <output className="card pad sk-card" aria-label="Loading settings">
            <div className="sk set-sk" />
            <div className="sk set-sk" />
          </output>
        </Wait>
      )}
      {"error" in state && (
        <div className="banner bad" role="alert">
          <span>Could not load settings. {state.error.message}</span>
          <button type="button" className="btn sm" onClick={() => setAttempt((x) => x + 1)}>
            Try loading again
          </button>
        </div>
      )}
      {current && (
        <section aria-labelledby="entity-settings-heading">
          <h2 className="h2" id="entity-settings-heading">
            Workspace
          </h2>
          <form
            className="card"
            onKeyDown={(event) => {
              // Ctrl/⌘+S is the same explicit save, scoped to this form only.
              if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
                event.preventDefault();
                if (!p.busy) event.currentTarget.requestSubmit();
              }
            }}
            onSubmit={(event) => {
              event.preventDefault();
              p.save<EntitySettings>(
                {
                  method: "PUT",
                  path,
                  body: {
                    name: current.name,
                    time_zone: current.time_zone,
                    default_return_percent: current.default_return_percent.trim(),
                    expected_revision: current.revision,
                  },
                },
                (result) => {
                  setForm(result);
                  p.saved();
                },
              );
            }}
          >
            <fieldset className="set-fields" disabled={p.busy}>
              <div className="setting">
                <div>
                  <label htmlFor="entity-name">Entity name</label>
                </div>
                <input
                  id="entity-name"
                  className="input"
                  required
                  maxLength={120}
                  value={current.name}
                  onChange={(event) => {
                    setForm({ ...current, name: event.target.value });
                    p.dirty(true);
                  }}
                />
              </div>
              <div className="setting">
                <div>
                  <label htmlFor="entity-time-zone">Time zone</label>
                  <small id="time-zone-help">IANA name, such as UTC.</small>
                </div>
                <input
                  id="entity-time-zone"
                  className="input"
                  required
                  list="time-zone-options"
                  spellCheck={false}
                  autoComplete="off"
                  value={current.time_zone}
                  onChange={(event) => {
                    setForm({ ...current, time_zone: event.target.value });
                    p.dirty(true);
                  }}
                  placeholder="America/Los_Angeles"
                  aria-describedby="time-zone-help"
                />
                <datalist id="time-zone-options">
                  {zones.map((zone) => (
                    <option key={zone} value={zone} />
                  ))}
                </datalist>
              </div>
              <div className="setting">
                <div>
                  <label htmlFor="entity-default-return">Default expected return (% a year)</label>
                  <small id="default-return-help">
                    For investments without their own.
                    <Tip label="About the default return">
                      6 is a cautious figure for a diversified stock and bond portfolio.
                    </Tip>
                  </small>
                </div>
                <input
                  id="entity-default-return"
                  className="input set-percent"
                  required
                  inputMode="decimal"
                  aria-describedby="default-return-help"
                  aria-invalid={!PERCENT.test(current.default_return_percent.trim())}
                  value={current.default_return_percent}
                  onChange={(event) => {
                    setForm({ ...current, default_return_percent: event.target.value });
                    p.dirty(true);
                  }}
                />
              </div>
              <div className="setting">
                <div aria-hidden="true">
                  <small>
                    <kbd className="kbd">Ctrl</kbd>
                    {" + "}
                    <kbd className="kbd">S</kbd> saves
                  </small>
                </div>
                <div className="set-actions">
                  <button
                    type="button"
                    className="btn quiet"
                    onClick={() => {
                      if (p.guard()) {
                        setForm(null);
                        p.dirty(false);
                        setAttempt((x) => x + 1);
                      }
                    }}
                  >
                    Reload current settings
                  </button>
                  <button type="submit" className="btn pri" aria-keyshortcuts="Control+S Meta+S">
                    Save settings
                  </button>
                </div>
              </div>
            </fieldset>
          </form>
        </section>
      )}
      <EntityMembers entityId={p.entity.id} credentials={p.credentials} disabled={p.busy} />
      <Notifications {...p} />
      <AgentSettings {...p}>
        <ModelKey credentials={p.credentials} disabled={p.busy} />
      </AgentSettings>
      {p.entity.role === "member" ? (
        <section aria-labelledby="provider-member-heading">
          <h2 className="h2" id="provider-member-heading">
            Transactions
          </h2>
          <div className="card">
            <div className="setting">
              <small>
                Only this Entity's owner sets up where transactions come from. You can still sync
                and record them in the Transactions inbox.
              </small>
            </div>
          </div>
        </section>
      ) : (
        <TransactionProviderSettings {...p} />
      )}
      <ApiKeys credentials={p.credentials} disabled={p.busy} />
      <ConnectedApps credentials={() => p.credentials()} disabled={p.busy} />
      {p.reportBug && <BugReports credentials={() => p.credentials()} disabled={p.busy} />}
      {p.entity.role !== "member" && (
        <DeleteEntity
          entityId={p.entity.id}
          name={state.kind === "ready" ? state.data.name : p.entity.name}
          credentials={p.credentials}
          disabled={p.busy}
        />
      )}
    </section>
  );
}
