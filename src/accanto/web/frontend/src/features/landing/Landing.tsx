import { type FormEvent, useId, useState } from "react";
import { ApiError, fetchJson } from "../../lib/api";
import { Mark, tint } from "../../ui";
import "./landing.css";

// The signed-out landing page (TDD 25). Every number on it is an invented example.

const dot = (kind: string) => <i className="ld-dot" style={tint(kind)} />;

const asks: [string, string][] = [
  ["Where did our money go this month?", "Dining ran $180 over plan. Everything else is on track."],
  ["Sort this week's transactions.", "Done. 23 proposed, 2 need you."],
  ["When could we stop working?", "June 2049. Saving $200 more a month makes it 2047."],
];

const versus: [string, string][] = [
  ["You sort every transaction", "Your agent sorts them; you approve"],
  ["Answers hide in reports", "Ask in plain words"],
  ["A closed app", "Connect Claude, ChatGPT or any MCP client"],
];

// Derived from the synthetic captures in docs/screenshots by scripts/render_landing_shots.sh.
const screens = [
  {
    key: "home",
    name: "Home",
    title: "See what needs you",
    caption: "Routines that are due, spending past its plan and what's left to spend freely.",
  },
  {
    key: "inbox",
    name: "Inbox",
    title: "Approve, don't sort",
    caption: "Bank transactions wait in the inbox. Accept the agent's proposals with one key.",
  },
  {
    key: "review",
    name: "Review",
    title: "Close the month with confidence",
    caption: "Compare each month with the Plan you chose and record what's still to come.",
  },
] as const;

/** The real app, in the visitor's light or dark theme. */
function Tour() {
  const [shown, setShown] = useState<(typeof screens)[number]["key"]>("home");
  const screen = screens.find((s) => s.key === shown) ?? screens[0];
  return (
    <section className="ld-sec" aria-labelledby="ld-tour">
      <div className="ld-tour-head">
        <h2 className="ld-h2" id="ld-tour">
          See it in action
        </h2>
        {/* biome-ignore lint/a11y/useSemanticElements: The kit's segmented control is a button group. */}
        <div className="seg-control" role="group" aria-label="Screen">
          {screens.map((s) => (
            <button
              key={s.key}
              type="button"
              aria-pressed={s.key === shown}
              onClick={() => setShown(s.key)}
            >
              {s.name}
            </button>
          ))}
        </div>
      </div>
      <figure className="card ld-shot">
        <picture>
          <source
            media="(prefers-color-scheme: dark)"
            srcSet={`/screenshots/${screen.key}-dark.webp`}
          />
          <img
            src={`/screenshots/${screen.key}-light.webp`}
            alt={`Accanto's ${screen.name} screen with example data`}
            width={1600}
            height={1000}
            loading="lazy"
          />
        </picture>
        <figcaption>
          <b>{screen.title}.</b> {screen.caption}
        </figcaption>
      </figure>
    </section>
  );
}

/** Closed beta: anyone may leave an email. The answer never says whether it was already listed. */
function RequestForm({ autoFocus }: { autoFocus?: boolean }) {
  const id = useId();
  const [state, setState] = useState<"idle" | "sending" | "sent">("idle");
  const [error, setError] = useState("");
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setState("sending");
    setError("");
    try {
      await fetchJson("/api/access-requests", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: form.get("email"), website: form.get("website") ?? "" }),
      });
      setState("sent");
    } catch (failure) {
      setState("idle");
      setError(
        failure instanceof ApiError && failure.kind === "validation"
          ? "Enter a valid email."
          : failure instanceof ApiError
            ? failure.message
            : "Could not send. Try again.",
      );
    }
  }
  if (state === "sent")
    return (
      <output className="ld-sent">
        <b>You're on the list.</b> We'll be in touch when a spot opens.
      </output>
    );
  return (
    <form className="ld-form" onSubmit={(e) => void submit(e)}>
      <label className="sr-only" htmlFor={`${id}-email`}>
        Email
      </label>
      <input
        id={`${id}-email`}
        name="email"
        className="input"
        type="email"
        required
        maxLength={320}
        autoComplete="email"
        placeholder="you@example.com"
        // biome-ignore lint/a11y/noAutofocus: Only after a refused sign-in, where the form is the next step.
        autoFocus={autoFocus}
      />
      {/* Hidden from people; a bot that fills it in is answered but not stored. */}
      <input name="website" className="ld-trap" tabIndex={-1} autoComplete="off" aria-hidden />
      <button type="submit" className="btn pri" disabled={state === "sending"}>
        Request access
      </button>
      {error && (
        <p className="err" role="alert">
          {error}
        </p>
      )}
    </form>
  );
}

/** The hero preview: a question, the agent's answer and the change it drafted. */
function Chat() {
  return (
    <figure className="card ld-preview" aria-label="Example: asking the assistant">
      <div className="ld-me">Can we afford a $2,000 trip in March?</div>
      <div className="ld-bot">
        <span className="ld-who">
          <Mark /> Accanto
        </span>
        <p>
          Yes. You have <b>$962</b> left this month and save <b>$1,000</b> a month. Putting{" "}
          <b>$500</b> a month toward the trip still keeps every goal on track.
        </p>
        <div className="ld-pend">
          <span className="note">Pending change</span>
          <span>
            {dot("save")} New saving goal: <b>March trip, $500/mo</b>
          </span>
          {/* A picture of the buttons, not controls: nothing here can be applied. */}
          <span className="ld-acts" aria-hidden>
            <span className="btn sm pri">Apply</span>
            <span className="btn sm quiet">Dismiss</span>
          </span>
        </div>
      </div>
    </figure>
  );
}

export function Landing({
  signInHref,
  refused,
  notice,
}: {
  signInHref: string;
  /** Auth0 signed this person in, but their email is not on the list. */
  refused?: boolean;
  /** Any other reason the session ended, such as an expired sign-in. */
  notice?: string;
}) {
  return (
    <div className="ld">
      <button
        type="button"
        className="btn skip"
        onClick={() => document.getElementById("main")?.focus()}
      >
        Skip to content
      </button>
      <header className="ld-top">
        <span className="logo">
          <Mark />
          accanto
        </span>
        <a className="btn quiet" href={signInHref}>
          Sign in
        </a>
      </header>
      <main id="main" className="ld-wrap" tabIndex={-1}>
        <section className="ld-hero">
          <div>
            <span className="chip ld-beta">{refused ? "Not in the beta yet" : "Closed beta"}</span>
            {refused ? (
              <>
                <h1 className="h1">That email isn't on the list yet.</h1>
                <p className="sub">Leave it here and we'll be in touch when a spot opens.</p>
              </>
            ) : (
              <>
                <h1 className="h1">Budgeting, done for you. Decided by you.</h1>
                <p className="sub">
                  An AI agent sorts your transactions, answers your questions and drafts your plan.
                  You approve every change.
                </p>
              </>
            )}
            {notice && (
              <p className="err ld-notice" role="alert">
                {notice}
              </p>
            )}
            <div className="ld-cta">
              <RequestForm autoFocus={refused} />
              <span className="note">
                {refused ? "Signed in with the wrong email? " : "Already in? "}
                <a href={signInHref}>{refused ? "Use another email" : "Sign in"}</a>
              </span>
            </div>
          </div>
          <Chat />
        </section>

        <Tour />

        <section className="ld-sec" aria-labelledby="ld-ask">
          <h2 className="ld-h2" id="ld-ask">
            Ask it anything
          </h2>
          <div className="ld-feats">
            {asks.map(([question, answer]) => (
              <article className="card ld-feat" key={question}>
                <div className="ld-me sm">{question}</div>
                <p className="ld-ans">
                  <Mark /> {answer}
                </p>
              </article>
            ))}
          </div>
        </section>

        <section className="ld-sec" aria-labelledby="ld-vs">
          <h2 className="ld-h2" id="ld-vs">
            Why not another budgeting app?
          </h2>
          <table className="card ld-table">
            <thead>
              <tr>
                <th scope="col">Other budgeting apps</th>
                <th scope="col">Accanto</th>
              </tr>
            </thead>
            <tbody>
              {versus.map(([them, us]) => (
                <tr key={us}>
                  <td>{them}</td>
                  <td>{us}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </main>
      <section className="ld-end" aria-labelledby="ld-end">
        <h2 className="h1" id="ld-end">
          Plan thoughtfully. Live richly.
        </h2>
        <p className="sub">Accanto is in closed beta. Leave your email to join.</p>
        <RequestForm />
      </section>
    </div>
  );
}
