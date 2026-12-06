import { useEffect, useState } from "react";
import { ApiError, fetchJson, readSession } from "../../lib/api";
import { Icon, Mark } from "../../ui";
import { useTheme } from "../workspace/shared";
import "./connect.css";

/** What the server says about the pending request; everything else stays server-side. */
export interface ConsentDetails {
  /** Chosen by the app itself when it registered: never proof of who it is. */
  client_name: string;
  redirect_host: string;
  loopback: boolean;
  account_email: string | null;
}

type State =
  | { kind: "loading" }
  | { kind: "signedout" }
  | { kind: "ready"; details: ConsentDetails; csrf: string }
  | { kind: "sending"; details: ConsentDetails; csrf: string; approve: boolean }
  | { kind: "leaving"; details: ConsentDetails; approve: boolean }
  | { kind: "problem"; title: string; message: string; retry?: boolean };

/** Errors /oauth/authorize sends here instead of to an app it could not verify. */
const LINK_ERRORS: Record<string, string> = {
  invalid_client: "Accanto doesn't know the app that sent you here.",
  invalid_redirect_uri: "The app asked to return somewhere it didn't register.",
  invalid_request: "The connection request was malformed.",
  unsupported_response_type: "The app asked for a kind of sign-in Accanto doesn't offer.",
  invalid_target: "The app asked for access to something other than Accanto's MCP server.",
  invalid_scope: "The app asked for permissions Accanto doesn't offer.",
  unavailable: "Connecting apps isn't available right now.",
};

function problem(error: unknown): State {
  if (error instanceof ApiError && error.code === "authorization_not_found")
    return {
      kind: "problem",
      title: "This request has expired",
      message:
        "Connection requests last ten minutes and work once. Start connecting again from the app.",
    };
  if (error instanceof ApiError && error.code === "identity_not_admitted")
    return {
      kind: "problem",
      title: "This account can't connect apps",
      message: "Its email isn't on Accanto's list. Sign in with an invited account.",
    };
  if (error instanceof ApiError && error.code === "too_many_connections")
    return { kind: "problem", title: "Too many apps connected", message: error.message };
  return {
    kind: "problem",
    title: "Something went wrong",
    message: "Accanto couldn't confirm this request. Nothing was connected.",
    retry: true,
  };
}

const CAN = [
  "Read your Entities' Plans, activity, Reviews, savings and inbox",
  "Make or draft changes, as each Entity's Agent mode allows",
];
const CANNOT = "See or change API keys, sign-in, transaction sources or Agent mode";

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <div className="signin cn">
      <button
        type="button"
        className="btn skip"
        onClick={() => document.getElementById("main")?.focus()}
      >
        Skip to content
      </button>
      <header className="signin-top">
        <span className="logo">
          <Mark />
          accanto
        </span>
      </header>
      <main id="main" className="signin-main" tabIndex={-1}>
        {children}
      </main>
      <footer className="signin-foot">Plan thoughtfully. Live richly.</footer>
    </div>
  );
}

/** Two tiles joined by a line: the app on the left, Accanto on the right. */
function Pair({ name }: { name: string }) {
  const initial = Array.from(name.trim())[0]?.toUpperCase() || "?";
  return (
    <div className="cn-pair" aria-hidden>
      <span className="cn-tile cn-app">{initial}</span>
      <span className="cn-link" />
      <span className="cn-tile cn-us">
        <Mark />
      </span>
    </div>
  );
}

export function ConnectView({
  state,
  signInHref,
  answer,
  retry,
}: {
  state: State;
  signInHref: string;
  answer: (approve: boolean) => void;
  retry: () => void;
}) {
  if (state.kind === "loading")
    return (
      <Shell>
        <div className="card signin-card cn-card">
          <output className="note">Checking the connection request…</output>
        </div>
      </Shell>
    );
  if (state.kind === "signedout")
    return (
      <Shell>
        <div className="card signin-card cn-card">
          <span className="chip">Connect an app</span>
          <h1 className="h1">Sign in to continue</h1>
          <p className="sub">
            An app wants to use Accanto on your behalf. Sign in, then choose whether to allow it.
          </p>
          <a className="btn pri" href={signInHref}>
            Sign in
          </a>
        </div>
      </Shell>
    );
  if (state.kind === "problem")
    return (
      <Shell>
        <div className="card signin-card cn-card">
          <span className="chip bad">Not connected</span>
          <h1 className="h1">{state.title}</h1>
          <p className="sub">{state.message}</p>
          {state.retry && (
            <button type="button" className="btn" onClick={retry}>
              Try again
            </button>
          )}
        </div>
      </Shell>
    );
  const { details } = state;
  const busy = state.kind !== "ready";
  const destination = details.loopback ? "the app on this device" : details.redirect_host;
  if (state.kind === "leaving")
    return (
      <Shell>
        <div className="card signin-card cn-card">
          <Pair name={details.client_name} />
          <h1 className="h1">{state.approve ? "Connected" : "Not connected"}</h1>
          <output className="sub">Returning you to {destination}…</output>
        </div>
      </Shell>
    );
  return (
    <Shell>
      <section className="card signin-card cn-card" aria-labelledby="cn-title">
        <Pair name={details.client_name} />
        <span className="chip">Connect an app</span>
        <h1 className="h1" id="cn-title">
          Allow <span className="cn-name">{details.client_name}</span> to use Accanto?
        </h1>
        <p className="sub">
          It will work with your finances through Accanto's agent tools
          {details.account_email ? (
            <>
              {" "}
              as <b>{details.account_email}</b>
            </>
          ) : null}
          .
        </p>
        <ul className="cn-list" aria-label="This app can">
          {CAN.map((item) => (
            <li key={item}>
              <span className="cn-yes">
                <Icon name="check" />
              </span>
              {item}
            </li>
          ))}
          <li className="cn-not">
            <span className="cn-no">
              <Icon name="x" />
            </span>
            <span>
              <span className="sr-only">It can't </span>
              {CANNOT}
            </span>
          </li>
        </ul>
        <p className="cn-trust">
          You'll return to <b>{destination}</b>. Only allow an app you just started connecting
          yourself: the name above comes from the app. What it reads is sent to its AI provider.
        </p>
        <div className="cn-actions">
          <button type="button" className="btn pri" disabled={busy} onClick={() => answer(true)}>
            {state.kind === "sending" && state.approve ? "Allowing…" : "Allow"}
          </button>
          <button type="button" className="btn quiet" disabled={busy} onClick={() => answer(false)}>
            Cancel
          </button>
        </div>
        <p className="note">Disconnect it anytime in Settings, under Connected apps.</p>
      </section>
    </Shell>
  );
}

/** /connect: the OAuth consent page for an MCP client (services/oauth.py). */
export function Connect({ leave = (url: string) => window.location.assign(url) }) {
  useTheme();
  const linkError = new URLSearchParams(window.location.search).get("error");
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<State>(() =>
    linkError
      ? {
          kind: "problem",
          title: "This connection link isn't valid",
          message: `${LINK_ERRORS[linkError] ?? LINK_ERRORS.invalid_request} Nothing was connected; start again from the app.`,
        }
      : { kind: "loading" },
  );
  // biome-ignore lint/correctness/useExhaustiveDependencies: Try again starts a fresh read.
  useEffect(() => {
    if (linkError) return;
    let active = true;
    setState({ kind: "loading" });
    Promise.all([readSession(), fetchJson<ConsentDetails>("/api/oauth/consent")])
      .then(([session, details]) => {
        if (active) setState({ kind: "ready", details, csrf: session.csrf_token });
      })
      .catch((error) => {
        if (!active) return;
        setState(
          error instanceof ApiError && error.kind === "unauthenticated"
            ? { kind: "signedout" }
            : problem(error),
        );
      });
    return () => {
      active = false;
    };
  }, [attempt]);
  async function answer(approve: boolean) {
    if (state.kind !== "ready") return;
    const { details, csrf } = state;
    setState({ kind: "sending", details, csrf, approve });
    try {
      const { redirect_to } = await fetchJson<{ redirect_to: string }>("/api/oauth/consent", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({ approve }),
      });
      setState({ kind: "leaving", details, approve });
      leave(redirect_to);
    } catch (error) {
      setState(problem(error));
    }
  }
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const signInHref = `/api/auth/login?next=connect${zone ? `&tz=${encodeURIComponent(zone)}` : ""}`;
  return (
    <ConnectView
      state={state}
      signInHref={signInHref}
      answer={(approve) => void answer(approve)}
      retry={() => setAttempt((x) => x + 1)}
    />
  );
}
