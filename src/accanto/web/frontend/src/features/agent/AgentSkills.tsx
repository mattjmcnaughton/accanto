import { useState } from "react";
import { type AgentSkill, type SkillInput, agent } from "../../lib/agentStream";
import { loadResource } from "../../lib/api";
import { Dialog, Field, Tip } from "../../ui";
import { type ScreenProps, useLoad } from "../workspace/shared";
import { Markdown } from "./Markdown";
import "./agent.css";

const BLANK: SkillInput = { name: "", description: "", instructions: "", enabled: true };

/**
 * The Entity's skills: named instructions Vicino loads when a request matches their
 * description. Only a browser session changes them; they never widen the Agent mode.
 */
export function AgentSkills(p: ScreenProps) {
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
              Vicino may do or the Agent mode. MCP clients can read them.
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
