import { type DragEvent, useState } from "react";
import {
  decimalToCents,
  fmtDate,
  formatMoney,
  inputMoney,
  money,
  parseMoney,
} from "../../lib/format";
import { savings } from "../../lib/savings";
import {
  type ItemBody,
  type WishList as WishListData,
  type WishListGroup,
  type WishListItem,
  type WishListReflection,
  wishList as api,
} from "../../lib/wishList";
import { Dialog, Empty, Field, Head, Icon, Meter, Skeleton, Tip } from "../../ui";
import { type ScreenProps, useLoad } from "../workspace/shared";
import "./wishList.css";

type View = "overall" | "groups";
type Open =
  | { kind: "item"; item?: WishListItem; groupId: string | null }
  | { kind: "group"; group?: WishListGroup }
  | { kind: "promote"; item: WishListItem }
  | { kind: "purchase"; item: WishListItem }
  | { kind: "reflect"; item: WishListItem; reflection?: WishListReflection }
  | null;

const cents = (value: string) => decimalToCents(value) ?? 0;

/**
 * The Wish list (TDD 31): things the owner wants but has not committed money to, ranked once
 * across the list. A group shows the same order filtered to its items; moving an item inside a
 * group trades overall places with the group item it passes. Promotion makes a saving goal.
 * Marking an item bought moves it to Purchased, where the owner keeps free-form reflections.
 */
export function WishList(p: ScreenProps & { openSavings: () => void }) {
  const [reload, setReload] = useState(0);
  const deps = [p.entity.id, p.refresh, reload];
  const state = useLoad(() => api.read(p.entity.id), deps, { share: "wish-list" });
  const accounts = useLoad(() => savings.list(p.entity.id), deps, { share: "savings" });
  const [view, setView] = useState<View>("overall");
  const [open, setOpen] = useState<Open>(null);
  const [dragId, setDragId] = useState<string | null>(null);
  if (p.concealed) return null;
  if (state.kind === "loading") return <Skeleton />;
  const data: WishListData | null = state.kind === "ready" ? state.data : null;
  const groups = data?.groups ?? [];
  const items = data?.items ?? [];
  const groupName = (id: string | null) => groups.find((g) => g.uuid === id)?.name ?? "Ungrouped";
  const activeAccounts =
    accounts.kind === "ready" ? accounts.data.filter((account) => account.active) : [];

  const rank = (item: WishListItem, to: { overall_rank: number } | { group_rank: number }) =>
    p.save(api.rank(p.entity.id, item, to), () => undefined);

  function row(
    item: WishListItem,
    position: number,
    count: number,
    move: (item: WishListItem, to: number) => void,
    detail: string,
  ) {
    const onDrop = (e: DragEvent) => {
      e.preventDefault();
      const dragged = items.find((i) => i.uuid === dragId);
      setDragId(null);
      if (dragged && dragged.uuid !== item.uuid) move(dragged, position);
    };
    return (
      <li
        key={item.uuid}
        className={`row wl-row${dragId === item.uuid ? " dragging" : ""}`}
        draggable={!p.busy}
        onDragStart={() => setDragId(item.uuid)}
        onDragEnd={() => setDragId(null)}
        onDragOver={(e) => dragId && e.preventDefault()}
        onDrop={onDrop}
      >
        <span className="wl-grip" aria-hidden="true" title="Drag to rank">
          ⋮⋮
        </span>
        <span className="wl-rank">{position}</span>
        <span className="t">
          <b>{item.name}</b>
          <small>
            {detail}
            {item.note ? ` · ${item.note}` : ""}
          </small>
        </span>
        <span className="a">{formatMoney(item.cost)}</span>
        <span className="wl-move">
          <button
            type="button"
            className="icon-btn wl-up"
            aria-label={`Move ${item.name} up`}
            disabled={p.busy || position === 1}
            onClick={() => move(item, position - 1)}
          >
            <Icon name="down" />
          </button>
          <button
            type="button"
            className="icon-btn"
            aria-label={`Move ${item.name} down`}
            disabled={p.busy || position === count}
            onClick={() => move(item, position + 1)}
          >
            <Icon name="down" />
          </button>
        </span>
        <button
          type="button"
          className="btn sm quiet"
          disabled={p.busy}
          onClick={() => setOpen({ kind: "purchase", item })}
        >
          Bought it<span className="sr-only"> {item.name}</span>
        </button>
        <button
          type="button"
          className="btn sm"
          disabled={p.busy}
          onClick={() => setOpen({ kind: "promote", item })}
        >
          Promote<span className="sr-only"> {item.name}</span>
        </button>
        <button
          type="button"
          className="btn sm quiet"
          disabled={p.busy}
          onClick={() => setOpen({ kind: "item", item, groupId: item.wish_list_group_id })}
        >
          Edit<span className="sr-only"> {item.name}</span>
        </button>
      </li>
    );
  }

  function overall() {
    return (
      <section aria-label="Overall rank">
        <div className="h2">
          <h2>Overall rank</h2>
          <span>Drag or use the arrows. Groups follow this order.</span>
        </div>
        <ol className="card wl-list">
          {items.map((item) =>
            row(
              item,
              item.overall_rank ?? 0,
              items.length,
              (moved, to) => rank(moved, { overall_rank: to }),
              groupName(item.wish_list_group_id),
            ),
          )}
        </ol>
      </section>
    );
  }

  function byGroup() {
    const sections: { group: WishListGroup | null; id: string | null; name: string }[] = [
      ...groups.map((g) => ({ group: g, id: g.uuid, name: g.name })),
      { group: null, id: null, name: "Ungrouped" },
    ];
    return sections.map(({ group, id, name }) => {
      const members = items.filter((i) => i.wish_list_group_id === id);
      if (!members.length && id === null) return null;
      const sum = members.reduce((total, i) => total + cents(i.cost), 0);
      return (
        <section key={id ?? "ungrouped"} aria-label={name}>
          <div className="h2">
            <h2>{name}</h2>
            <span>
              {members.length} {members.length === 1 ? "item" : "items"} · {money(sum)}
            </span>
            <span className="wl-group-actions">
              {group && (
                <button
                  type="button"
                  className="btn sm quiet"
                  disabled={p.busy}
                  onClick={() => setOpen({ kind: "group", group })}
                >
                  Edit<span className="sr-only"> group {name}</span>
                </button>
              )}
              <button
                type="button"
                className="btn sm"
                disabled={p.busy}
                onClick={() => setOpen({ kind: "item", groupId: id })}
              >
                Add to {name}
              </button>
            </span>
          </div>
          {members.length ? (
            <ol className="card wl-list">
              {members.map((item) =>
                row(
                  item,
                  item.group_rank ?? 0,
                  members.length,
                  (moved, to) => rank(moved, { group_rank: to }),
                  `#${item.overall_rank} overall`,
                ),
              )}
            </ol>
          ) : (
            <p className="card pad note">No items yet.</p>
          )}
        </section>
      );
    });
  }

  return (
    <section className="screen wl" aria-label="Wish list">
      <Head
        title="Wish list"
        sub="Things you want but haven't committed to. Promote one to start saving for it."
        tip="Nothing here is money: the wish list never enters a Plan, Review or total."
      >
        {/* biome-ignore lint/a11y/useSemanticElements: The kit's segmented control is a button group. */}
        <div className="seg-control" role="group" aria-label="Rank by">
          <button
            type="button"
            aria-pressed={view === "overall"}
            onClick={() => setView("overall")}
          >
            Overall
          </button>
          <button type="button" aria-pressed={view === "groups"} onClick={() => setView("groups")}>
            By group
          </button>
        </div>
        <button
          type="button"
          className="btn"
          disabled={p.busy || !data}
          onClick={() => setOpen({ kind: "group" })}
        >
          New group
        </button>
        <button
          type="button"
          className="btn pri"
          disabled={p.busy || !data}
          onClick={() => setOpen({ kind: "item", groupId: null })}
        >
          <Icon name="plus" />
          Add item
        </button>
      </Head>

      {"error" in state && (
        <div className="banner bad" role="alert">
          <span>Could not load your wish list. {state.error.message}</span>
          <button type="button" className="btn sm" onClick={() => setReload((n) => n + 1)}>
            Try loading again
          </button>
        </div>
      )}

      {data && (data.items.length > 0 || data.promoted.length > 0 || data.purchased.length > 0) && (
        <div className="card pad wl-summary">
          <div>
            <span className="cap">Wish list total</span>
            <div className="fig">{formatMoney(data.total)}</div>
          </div>
          <div>
            <span className="cap">Open items</span>
            <div className="fig">{items.length}</div>
          </div>
          <div>
            <span className="cap">Groups</span>
            <div className="fig">{groups.length}</div>
          </div>
          <p className="note wl-not-money">
            Estimates only, counted nowhere else
            <Tip label="About the wish list total">
              The total adds up the costs you entered. It is not saved money and does not reduce
              what your Plan can allocate.
            </Tip>
          </p>
        </div>
      )}

      {data && items.length === 0 && (
        <Empty
          title={
            data.promoted.length || data.purchased.length
              ? "Nothing left to rank"
              : "Nothing on your wish list"
          }
          action={
            <button
              type="button"
              className="btn pri"
              disabled={p.busy}
              onClick={() => setOpen({ kind: "item", groupId: null })}
            >
              Add an item
            </button>
          }
        >
          Add things you want and what they cost, then rank them.
        </Empty>
      )}
      {items.length > 0 && (view === "overall" ? overall() : byGroup())}

      {data && data.promoted.length > 0 && (
        <section aria-label="Promoted to savings">
          <div className="h2">
            <h2>Promoted to savings</h2>
            <span>Now saving goals. Their progress comes from Savings.</span>
          </div>
          <div className="grid2 wl-promoted-grid">
            {data.promoted.map((item) => {
              const goal = item.saving_goal;
              const target = goal?.target ? cents(goal.target) : 0;
              return (
                <div key={item.uuid} className="card pad wl-promoted">
                  <div className="wl-promoted-top">
                    <b>{goal?.name ?? item.name}</b>
                    <span className={goal?.completed ? "chip" : "chip good"}>
                      {goal?.completed ? "Goal completed" : "Saving goal"}
                    </span>
                  </div>
                  {goal && (
                    <>
                      <div className="fig wl-fig">
                        {formatMoney(goal.remaining_saved)}{" "}
                        <small>{goal.target ? `of ${formatMoney(goal.target)}` : ""}</small>
                      </div>
                      <div className="wl-meter">
                        <Meter value={cents(goal.remaining_saved)} max={target} kind="save" />
                      </div>
                      <span className="cap">
                        In {goal.saving_account_name}
                        {goal.target_date ? ` · by ${fmtDate(goal.target_date)}` : ""}
                      </span>
                    </>
                  )}
                  <div className="actions">
                    <button type="button" className="btn sm" onClick={p.openSavings}>
                      Open in Savings
                    </button>
                    <button
                      type="button"
                      className="btn sm quiet"
                      disabled={p.busy}
                      onClick={() => setOpen({ kind: "purchase", item })}
                    >
                      Bought it<span className="sr-only"> {item.name}</span>
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {data && data.purchased.length > 0 && (
        <section aria-label="Purchased">
          <div className="h2">
            <h2>Purchased</h2>
            <span>Was it worth it? Add a reflection whenever you like.</span>
          </div>
          <div className="wl-purchased">
            {data.purchased.map((item) => (
              <article key={item.uuid} className="card pad wl-bought" aria-label={item.name}>
                <div className="wl-promoted-top">
                  <span className="t">
                    <b>{item.name}</b>
                    <small className="cap">
                      Bought {fmtDate(item.purchased_on ?? "")} ·{" "}
                      {item.saving_goal
                        ? `saved for in ${item.saving_goal.saving_account_name}`
                        : groupName(item.wish_list_group_id)}
                    </small>
                  </span>
                  <span className="a">{formatMoney(item.saving_goal?.target ?? item.cost)}</span>
                </div>
                {item.reflections.length > 0 ? (
                  <ul className="wl-reflections">
                    {item.reflections.map((r) => (
                      <li key={r.uuid}>
                        <p>{r.body}</p>
                        <span className="cap">
                          {fmtDate(r.created_at.slice(0, 10))}
                          <button
                            type="button"
                            className="btn sm quiet"
                            disabled={p.busy}
                            onClick={() => setOpen({ kind: "reflect", item, reflection: r })}
                          >
                            Edit<span className="sr-only"> reflection</span>
                          </button>
                        </span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="note">No reflections yet.</p>
                )}
                <div className="actions">
                  <button
                    type="button"
                    className="btn sm"
                    disabled={p.busy}
                    onClick={() => setOpen({ kind: "reflect", item })}
                  >
                    Add reflection<span className="sr-only"> on {item.name}</span>
                  </button>
                  <button
                    type="button"
                    className="btn sm quiet"
                    disabled={p.busy}
                    onClick={() => setOpen({ kind: "purchase", item })}
                  >
                    Edit purchase<span className="sr-only"> of {item.name}</span>
                  </button>
                </div>
              </article>
            ))}
          </div>
        </section>
      )}

      {open?.kind === "item" && (
        <ItemDialog
          p={p}
          groups={groups}
          item={open.item}
          groupId={open.groupId}
          close={() => setOpen(null)}
        />
      )}
      {open?.kind === "group" && (
        <GroupDialog p={p} group={open.group} close={() => setOpen(null)} />
      )}
      {open?.kind === "promote" && (
        <PromoteDialog
          p={p}
          item={open.item}
          accounts={activeAccounts}
          loading={accounts.kind === "loading"}
          openSavings={p.openSavings}
          close={() => setOpen(null)}
        />
      )}
      {open?.kind === "purchase" && (
        <PurchaseDialog p={p} item={open.item} close={() => setOpen(null)} />
      )}
      {open?.kind === "reflect" && (
        <ReflectionDialog
          p={p}
          item={open.item}
          reflection={open.reflection}
          close={() => setOpen(null)}
        />
      )}
    </section>
  );
}

function ItemDialog({
  p,
  groups,
  item,
  groupId,
  close,
}: {
  p: ScreenProps;
  groups: WishListGroup[];
  item?: WishListItem;
  groupId: string | null;
  close: () => void;
}) {
  const [name, setName] = useState(item?.name ?? "");
  const [cost, setCost] = useState(item ? inputMoney(cents(item.cost)) : "");
  const [group, setGroup] = useState(groupId ?? "");
  const [note, setNote] = useState(item?.note ?? "");
  const parsed = parseMoney(cost);
  const ready = name.trim() && parsed !== null && parsed > 0;
  const body = (): ItemBody => ({
    name: name.trim(),
    cost: inputMoney(parsed ?? 0),
    wish_list_group_id: group || null,
    note: note.trim() || null,
  });
  return (
    <Dialog title={item ? `Edit ${item.name}` : "Add to wish list"} onClose={close}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (!ready) return;
          p.save(
            item ? api.editItem(p.entity.id, item, body()) : api.createItem(p.entity.id, body()),
            close,
          );
        }}
      >
        <fieldset className="dlg-b" disabled={p.busy}>
          <Field label="What do you want?">
            <input
              className="input"
              value={name}
              maxLength={120}
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
          <Field label="Cost" hint="An estimate. You can change it until you promote the item.">
            <input
              className="input"
              inputMode="decimal"
              value={cost}
              aria-invalid={cost !== "" && !(parsed && parsed > 0)}
              onChange={(e) => setCost(e.target.value)}
              placeholder="0.00"
            />
          </Field>
          <Field label="Group">
            <select className="input" value={group} onChange={(e) => setGroup(e.target.value)}>
              <option value="">Ungrouped</option>
              {groups.map((g) => (
                <option key={g.uuid} value={g.uuid}>
                  {g.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Note or link" hint="Optional">
            <input
              className="input"
              value={note}
              maxLength={500}
              onChange={(e) => setNote(e.target.value)}
            />
          </Field>
          {!item && <p className="note">New items join the bottom of the overall rank.</p>}
        </fieldset>
        <div className="dlg-f">
          {item && (
            <button
              type="button"
              className="btn quiet danger wl-left"
              disabled={p.busy}
              onClick={() => p.save(api.removeItem(p.entity.id, item), close)}
            >
              Remove from wish list
            </button>
          )}
          <button type="button" className="btn" onClick={close}>
            Cancel
          </button>
          <button type="submit" className="btn pri" disabled={p.busy || !ready}>
            {item ? "Save item" : "Add item"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}

function GroupDialog({
  p,
  group,
  close,
}: {
  p: ScreenProps;
  group?: WishListGroup;
  close: () => void;
}) {
  const [name, setName] = useState(group?.name ?? "");
  return (
    <Dialog title={group ? `Edit ${group.name}` : "New group"} onClose={close}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (!name.trim()) return;
          p.save(
            group
              ? api.renameGroup(p.entity.id, group, name.trim())
              : api.createGroup(p.entity.id, name.trim()),
            close,
          );
        }}
      >
        <fieldset className="dlg-b" disabled={p.busy}>
          <Field label="Name" hint="Such as Watches or Kitchen. Each item can be in one group.">
            <input
              className="input"
              value={name}
              maxLength={120}
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
          {group && (
            <p className="note">Deleting the group keeps its items, Ungrouped, in their places.</p>
          )}
        </fieldset>
        <div className="dlg-f">
          {group && (
            <button
              type="button"
              className="btn quiet danger wl-left"
              disabled={p.busy}
              onClick={() => p.save(api.deleteGroup(p.entity.id, group), close)}
            >
              Delete group
            </button>
          )}
          <button type="button" className="btn" onClick={close}>
            Cancel
          </button>
          <button type="submit" className="btn pri" disabled={p.busy || !name.trim()}>
            {group ? "Save group" : "Add group"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}

function PromoteDialog({
  p,
  item,
  accounts,
  loading,
  openSavings,
  close,
}: {
  p: ScreenProps;
  item: WishListItem;
  accounts: { uuid: string; name: string }[];
  loading: boolean;
  openSavings: () => void;
  close: () => void;
}) {
  const [name, setName] = useState(item.name);
  const [target, setTarget] = useState(inputMoney(cents(item.cost)));
  const [account, setAccount] = useState("");
  const [date, setDate] = useState("");
  const chosen = account || accounts[0]?.uuid || "";
  const parsed = parseMoney(target);
  const ready = name.trim() && parsed !== null && parsed > 0 && chosen;
  return (
    <Dialog title={`Promote ${item.name}`} onClose={close}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (!ready) return;
          p.save(
            api.promote(p.entity.id, item, {
              saving_account_id: chosen,
              name: name.trim(),
              target: inputMoney(parsed ?? 0),
              target_date: date || null,
            }),
            close,
          );
        }}
      >
        <fieldset className="dlg-b" disabled={p.busy}>
          <p className="note">
            Creates a saving goal with a target. It starts with $0 saved: fund it in a Plan or by
            moving saved money.
          </p>
          {!loading && !accounts.length ? (
            <div className="banner">
              <span>Add a savings account first; the goal needs one to live in.</span>
              <button type="button" className="btn sm" onClick={openSavings}>
                Open Savings
              </button>
            </div>
          ) : (
            <>
              <Field label="Goal name">
                <input
                  className="input"
                  value={name}
                  maxLength={120}
                  onChange={(e) => setName(e.target.value)}
                />
              </Field>
              <div className="two">
                <Field label="Saving target" hint={`From the cost, ${formatMoney(item.cost)}`}>
                  <input
                    className="input"
                    inputMode="decimal"
                    value={target}
                    onChange={(e) => setTarget(e.target.value)}
                  />
                </Field>
                <Field label="Target date" hint="Optional">
                  <input
                    className="input"
                    type="date"
                    value={date}
                    onChange={(e) => setDate(e.target.value)}
                  />
                </Field>
              </div>
              <Field label="Savings account">
                <select
                  className="input"
                  value={chosen}
                  onChange={(e) => setAccount(e.target.value)}
                >
                  {accounts.map((a) => (
                    <option key={a.uuid} value={a.uuid}>
                      {a.name}
                    </option>
                  ))}
                </select>
              </Field>
              <p className="note">It leaves the ranking and moves to Promoted to savings.</p>
            </>
          )}
        </fieldset>
        <div className="dlg-f">
          <button type="button" className="btn" onClick={close}>
            Cancel
          </button>
          <button type="submit" className="btn pri" disabled={p.busy || !ready}>
            Promote to saving goal
          </button>
        </div>
      </form>
    </Dialog>
  );
}

function PurchaseDialog({
  p,
  item,
  close,
}: {
  p: ScreenProps;
  item: WishListItem;
  close: () => void;
}) {
  const today = p.entity.today;
  const [date, setDate] = useState(item.purchased_on ?? today);
  const ready = date !== "" && date <= today;
  const bought = item.purchased_on !== null;
  return (
    <Dialog
      title={bought ? `Edit purchase of ${item.name}` : `Bought ${item.name}?`}
      onClose={close}
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (ready) p.save(api.purchase(p.entity.id, item, date), close);
        }}
      >
        <fieldset className="dlg-b" disabled={p.busy}>
          <Field label="Purchase date" hint="Today or earlier">
            <input
              className="input"
              type="date"
              value={date}
              max={today}
              aria-invalid={!ready}
              onChange={(e) => setDate(e.target.value)}
            />
          </Field>
          <p className="note">
            {bought
              ? item.reflections.length
                ? "Delete its reflections before undoing the purchase."
                : item.saving_goal
                  ? "Undoing moves it back to Promoted to savings."
                  : "Undoing puts it back at the bottom of the overall rank."
              : "It leaves the ranking and moves to Purchased. This records no spending: the money moves wherever you actually paid from."}
          </p>
        </fieldset>
        <div className="dlg-f">
          {bought && (
            <button
              type="button"
              className="btn quiet danger wl-left"
              disabled={p.busy || item.reflections.length > 0}
              onClick={() => p.save(api.purchase(p.entity.id, item, null), close)}
            >
              Undo purchase
            </button>
          )}
          <button type="button" className="btn" onClick={close}>
            Cancel
          </button>
          <button type="submit" className="btn pri" disabled={p.busy || !ready}>
            {bought ? "Save date" : "Mark bought"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}

function ReflectionDialog({
  p,
  item,
  reflection,
  close,
}: {
  p: ScreenProps;
  item: WishListItem;
  reflection?: WishListReflection;
  close: () => void;
}) {
  const [body, setBody] = useState(reflection?.body ?? "");
  const ready = body.trim() !== "";
  return (
    <Dialog title={`Reflection on ${item.name}`} onClose={close}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (!ready) return;
          p.save(
            reflection
              ? api.editReflection(p.entity.id, reflection, body.trim())
              : api.addReflection(p.entity.id, item, body.trim()),
            close,
          );
        }}
      >
        <fieldset className="dlg-b" disabled={p.busy}>
          <Field label="Your reflection" hint="Was it worth it? How do you use it?">
            <textarea
              rows={5}
              maxLength={4000}
              value={body}
              onChange={(e) => setBody(e.target.value)}
            />
          </Field>
        </fieldset>
        <div className="dlg-f">
          {reflection && (
            <button
              type="button"
              className="btn quiet danger wl-left"
              disabled={p.busy}
              onClick={() => p.save(api.deleteReflection(p.entity.id, reflection), close)}
            >
              Delete reflection
            </button>
          )}
          <button type="button" className="btn" onClick={close}>
            Cancel
          </button>
          <button type="submit" className="btn pri" disabled={p.busy || !ready}>
            {reflection ? "Save reflection" : "Add reflection"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
