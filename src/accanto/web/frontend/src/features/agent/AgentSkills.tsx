import { type ReactNode, useState } from "react";
import {
  type AgentSkill,
  type SkillDraftRequest,
  type SkillFields,
  type SkillInput,
  agent,
} from "../../lib/agentStream";
import { ApiError, type BrowserSession, loadResource } from "../../lib/api";
import { Dialog, Field, Tip } from "../../ui";
import { type ScreenProps, useLoad } from "../workspace/shared";
import { Markdown } from "./Markdown";
import "./agent.css";

const BLANK: SkillInput = { name: "", description: "", instructions: "", enabled: true };

type Credentials = (signIn?: boolean) => Promise<BrowserSession>;

/**
 * The Entity's skills: named instructions Vicino loads when a request matches their
 * description. Agents may change them too, through the Agent mode; they never widen it.
 */
export function AgentSkills(p: ScreenProps & { credentials: Credentials; vicino: boolean }) {
  const path = agent.skillsPath(p.entity.id);
  const [attempt, setAttempt] = useState(0);
  const state = useLoad(
    () => loadResource<AgentSkill[]>(path, (list) => list.length === 0),
    [path, p.refresh, attempt],
  );
  const [editing, setEditing] = useState<{ skill?: AgentSkill; form: SkillInput } | null>(null);
  const [confirming, setConfirming] = useState<string | null>(null);
  const reload = () => setAttempt((x) => x + 1);
  const skills = state.kind === "ready" ? state.data : [];
  const toggle = (skill: AgentSkill) =>
    p.save(agent.editSkill(p.entity.id, skill, { ...skill, enabled: !skill.enabled }), reload);
  return (
    <div className="card" aria-labelledby="agent-skills-heading">
      <div className="setting">
        <div>
          <h3 className="skill-h" id="agent-skills-heading">
            Skills
          </h3>
          <small>
            Vicino loads a skill when your request matches it.
            <Tip label="About skills">
              Skills are instructions, like a step-by-step month-end close. They cannot change what
              Vicino may do or the Agent mode. Vicino and MCP clients can read them; a change they
              make waits for you to apply it.
            </Tip>
          </small>
        </div>
        <button
          type="button"
          className="btn"
          disabled={p.busy}
          onClick={() => setEditing({ form: BLANK })}
        >
          New skill
        </button>
      </div>
      {"error" in state && (
        <div className="setting" role="alert">
          <span className="err">Could not load skills. {state.error.message}</span>
          <button type="button" className="btn sm" onClick={reload}>
            Try again
          </button>
        </div>
      )}
      {state.kind === "empty" && (
        <div className="setting">
          <small>No skills yet.</small>
        </div>
      )}
      {skills.length > 0 && (
        <ul className="skill-list" aria-label="Skills">
          {skills.map((skill) => (
            <li key={skill.id} className="setting">
              <div>
                <span className="skill-name">
                  {skill.name}
                  {!skill.enabled && <span className="chip">Off</span>}
                </span>
                <small>{skill.description}</small>
              </div>
              <div className="set-actions">
                {confirming === skill.id ? (
                  <>
                    <button
                      type="button"
                      className="btn danger"
                      disabled={p.busy}
                      onClick={() =>
                        p.save(agent.deleteSkill(p.entity.id, skill), () => {
                          setConfirming(null);
                          reload();
                        })
                      }
                    >
                      Delete {skill.name}
                    </button>
                    <button type="button" className="btn" onClick={() => setConfirming(null)}>
                      Keep
                    </button>
                  </>
                ) : (
                  <>
                    <label className="skill-on">
                      <input
                        type="checkbox"
                        aria-label={`Use ${skill.name}`}
                        checked={skill.enabled}
                        disabled={p.busy}
                        onChange={() => toggle(skill)}
                      />
                      On
                    </label>
                    <button
                      type="button"
                      className="btn"
                      disabled={p.busy}
                      onClick={() => setEditing({ skill, form: { ...skill } })}
                    >
                      Edit
                    </button>
                    <button
                      type="button"
                      className="btn"
                      disabled={p.busy}
                      onClick={() => setConfirming(skill.id)}
                    >
                      Delete
                    </button>
                  </>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      {editing && (
        <SkillDialog
          title={editing.skill ? `Edit ${editing.skill.name}` : "New skill"}
          form={editing.form}
          busy={p.busy}
          helper={
            p.vicino
              ? (fields) => (
                  <SkillHelper
                    entityId={p.entity.id}
                    credentials={p.credentials}
                    form={fields}
                    editing={Boolean(editing.skill)}
                    onDraft={(draft) =>
                      setEditing((now) => now && { ...now, form: { ...now.form, ...draft } })
                    }
                  />
                )
              : undefined
          }
          onChange={(form) => setEditing({ ...editing, form })}
          onClose={() => setEditing(null)}
          onSave={() =>
            p.save(
              editing.skill
                ? agent.editSkill(p.entity.id, editing.skill, editing.form)
                : agent.createSkill(p.entity.id, editing.form),
              () => {
                setEditing(null);
                reload();
              },
            )
          }
        />
      )}
    </div>
  );
}

function SkillDialog(p: {
  title: string;
  form: SkillInput;
  busy: boolean;
  /** Drafting with Vicino, when it is on for this Entity. */
  helper?: (form: SkillInput) => ReactNode;
  onChange: (form: SkillInput) => void;
  onClose: () => void;
  onSave: () => void;
}) {
  const set = (change: Partial<SkillInput>) => p.onChange({ ...p.form, ...change });
  const ready = p.form.name.trim() && p.form.description.trim() && p.form.instructions.trim();
  return (
    <Dialog title={p.title} onClose={p.onClose} className="skill-dlg">
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (ready) p.onSave();
        }}
      >
        <div className="dlg-b skill-fields">
          {p.helper?.(p.form)}
          <Field label="Name">
            <input
              className="input"
              required
              maxLength={60}
              placeholder="Month-end close"
              value={p.form.name}
              onChange={(event) => set({ name: event.target.value })}
            />
          </Field>
          <Field label="When to use">
            <input
              className="input"
              required
              maxLength={300}
              placeholder="When I ask to close the month"
              value={p.form.description}
              onChange={(event) => set({ description: event.target.value })}
            />
          </Field>
          <Field label="Instructions (Markdown)">
            <textarea
              className="input"
              required
              rows={10}
              maxLength={20000}
              value={p.form.instructions}
              onChange={(event) => set({ instructions: event.target.value })}
            />
          </Field>
          {p.form.instructions.trim() && (
            <details className="agent-md-preview">
              <summary>Preview</summary>
              <Markdown text={p.form.instructions} />
            </details>
          )}
        </div>
        <div className="dlg-f">
          <label className="skill-on">
            <input
              type="checkbox"
              checked={p.form.enabled}
              onChange={(event) => set({ enabled: event.target.checked })}
            />
            On
          </label>
          <span className="spacer" />
          <button type="button" className="btn" onClick={p.onClose}>
            Cancel
          </button>
          <button type="submit" className="btn pri" disabled={p.busy || !ready}>
            Save skill
          </button>
        </div>
      </form>
    </Dialog>
  );
}

type Question = { question: string; why: string; options: string[] };

/**
 * Ask Vicino to draft or improve the skill: it may ask up to three short questions,
 * then fills the fields for the owner to review. Nothing is saved until they press Save.
 */
function SkillHelper(p: {
  entityId: string;
  credentials: Credentials;
  form: SkillInput;
  editing: boolean;
  onDraft: (draft: SkillFields) => void;
}) {
  const [request, setRequest] = useState("");
  const [answers, setAnswers] = useState<SkillDraftRequest["answers"]>([]);
  const [question, setQuestion] = useState<Question | null>(null);
  const [answer, setAnswer] = useState("");
  const [waiting, setWaiting] = useState(false);
  const [note, setNote] = useState("");
  const ask = async (next: SkillDraftRequest["answers"], draftNow = false) => {
    setWaiting(true);
    setNote("");
    try {
      const { name, description, instructions } = p.form;
      const reply = await agent.draftSkill(await p.credentials(), p.entityId, {
        request: request.trim(),
        current:
          name || description || instructions ? { name, description, instructions } : undefined,
        answers: next,
        draft_now: draftNow,
      });
      if ("question" in reply) {
        setAnswers(next);
        setQuestion(reply.question);
        setAnswer("");
      } else {
        p.onDraft(reply.draft);
        setAnswers([]);
        setQuestion(null);
        setRequest("");
        setNote("Filled in by Vicino. Review it, then save.");
      }
    } catch (error) {
      setNote(error instanceof ApiError ? error.message : "Vicino could not draft this skill.");
    } finally {
      setWaiting(false);
    }
  };
  const reply = (text: string) =>
    question && void ask([...answers, { question: question.question, answer: text }]);
  return (
    <fieldset className="skill-helper" aria-label="Draft with Vicino">
      {question ? (
        <div className="skill-question" aria-live="polite">
          <b>{question.question}</b>
          {question.why && <small className="note">{question.why}</small>}
          {question.options.length > 0 && (
            <div className="skill-options">
              {question.options.map((option) => (
                <button
                  key={option}
                  type="button"
                  className="btn sm"
                  disabled={waiting}
                  onClick={() => reply(option)}
                >
                  {option}
                </button>
              ))}
            </div>
          )}
          <div className="skill-ask">
            <input
              className="input"
              aria-label="Your answer"
              placeholder="Or your own words"
              maxLength={1000}
              value={answer}
              disabled={waiting}
              onChange={(event) => setAnswer(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") {
                  event.preventDefault();
                  if (answer.trim()) reply(answer.trim());
                }
              }}
            />
            <button
              type="button"
              className="btn sm"
              disabled={waiting || !answer.trim()}
              onClick={() => reply(answer.trim())}
            >
              Answer
            </button>
            <button
              type="button"
              className="btn quiet sm"
              disabled={waiting}
              onClick={() => void ask(answers, true)}
            >
              Draft now
            </button>
          </div>
        </div>
      ) : (
        <div className="skill-ask">
          <input
            className="input"
            aria-label="Ask Vicino"
            placeholder={
              p.editing ? "Ask Vicino to improve this skill" : "Ask Vicino to draft a skill"
            }
            maxLength={2000}
            value={request}
            disabled={waiting}
            onChange={(event) => setRequest(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                if (request.trim()) void ask([]);
              }
            }}
          />
          <button
            type="button"
            className="btn sm"
            disabled={waiting || !request.trim()}
            onClick={() => void ask([])}
          >
            Ask
          </button>
        </div>
      )}
      {waiting && <small className="note">Vicino is thinking…</small>}
      {note && !waiting && <output className="note">{note}</output>}
    </fieldset>
  );
}
