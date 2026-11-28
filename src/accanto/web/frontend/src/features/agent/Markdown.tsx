import { Lexer, type MarkedToken, type Token, type Tokens } from "marked";
import { type ReactNode, useMemo } from "react";

/**
 * Renders agent replies as GitHub-flavoured Markdown. Replies can carry text injected through
 * payees and notes, so `marked` only tokenizes and this file builds React elements from the
 * tokens: raw HTML shows as literal text, images never load (their alt text shows instead), and a
 * link is an anchor only for http, https or mailto, showing its destination host and opening in a
 * new tab without a referrer. Nothing loads until the owner clicks a link they can see (TDD 03).
 */
export function Markdown({ text }: { text: string }) {
  const tokens = useMemo(() => Lexer.lex(text, { gfm: true }), [text]);
  return <div className="md">{blocks(tokens)}</div>;
}

const ALIGN = { left: undefined, center: "md-center", right: "md-right" } as const;

// Tokens from marked are its built-in kinds; extensions, which add others, are not used.
const blocks = (tokens: Token[]) =>
  // biome-ignore lint/suspicious/noArrayIndexKey: Static rendered text.
  tokens.map((token, i) => <Block key={i} token={token as MarkedToken} />);

const inline = (tokens: Token[] = []) =>
  // biome-ignore lint/suspicious/noArrayIndexKey: Static rendered text.
  tokens.map((token, i) => <Inline key={i} token={token as MarkedToken} />);

function Block({ token }: { token: MarkedToken }): ReactNode {
  switch (token.type) {
    case "space":
    case "def":
    case "checkbox":
      return null;
    case "paragraph":
      return <p>{inline(token.tokens)}</p>;
    case "heading":
      return (
        <p>
          <strong>{inline(token.tokens)}</strong>
        </p>
      );
    case "list": {
      const items = token.items.map((item, j) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: Static rendered text.
        <li key={j}>
          {item.task && (item.checked ? "☑ " : "☐ ")}
          {item.loose ? blocks(item.tokens) : inline(item.tokens)}
        </li>
      ));
      return token.ordered ? (
        <ol start={token.start === "" || token.start === 1 ? undefined : token.start}>{items}</ol>
      ) : (
        <ul>{items}</ul>
      );
    }
    case "table":
      return (
        // A wide table scrolls sideways inside the reply instead of squeezing its columns.
        // biome-ignore lint/a11y/noNoninteractiveTabindex: Keyboard users scroll the table.
        <section className="md-table" aria-label="Table" tabIndex={0}>
          <table>
            <thead>
              <tr>
                {token.header.map((cell, j) => (
                  // biome-ignore lint/suspicious/noArrayIndexKey: Static rendered text.
                  <th key={j} className={ALIGN[cell.align ?? "left"]}>
                    {inline(cell.tokens)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {token.rows.map((row, r) => (
                // biome-ignore lint/suspicious/noArrayIndexKey: Static rendered text.
                <tr key={r}>
                  {row.map((cell, j) => (
                    // biome-ignore lint/suspicious/noArrayIndexKey: Static rendered text.
                    <td key={j} className={ALIGN[cell.align ?? "left"]}>
                      {inline(cell.tokens)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      );
    case "code":
      return (
        <pre>
          <code>{token.text}</code>
        </pre>
      );
    case "blockquote":
      return <blockquote>{blocks(token.tokens)}</blockquote>;
    case "hr":
      return <hr />;
    case "text":
      return <p>{token.tokens ? inline(token.tokens) : token.text}</p>;
    default:
      // Raw HTML and anything unknown show as the literal text the model wrote.
      return <p>{token.raw}</p>;
  }
}

function Inline({ token }: { token: MarkedToken }): ReactNode {
  switch (token.type) {
    case "text":
      return token.tokens ? inline(token.tokens) : token.text;
    case "escape":
      return token.text;
    case "checkbox":
      // The list item shows its own box.
      return null;
    case "strong":
      return <strong>{inline(token.tokens)}</strong>;
    case "em":
      return <em>{inline(token.tokens)}</em>;
    case "del":
      return <del>{inline(token.tokens)}</del>;
    case "codespan":
      return <code>{token.text}</code>;
    case "br":
      return <br />;
    case "link":
      return <SafeLink link={token} />;
    case "image":
      // Never loaded: a remote image could carry data out in its URL.
      return <span className="md-image">[image{token.text ? `: ${token.text}` : ""}]</span>;
    default:
      // Raw HTML tags and anything unknown show as the literal text the model wrote.
      return token.raw;
  }
}

/** The URL when it is absolute http, https or mailto; anything else is not a link. */
function safeHref(href: string): URL | null {
  try {
    const url = new URL(href);
    return ["http:", "https:", "mailto:"].includes(url.protocol) ? url : null;
  } catch {
    return null;
  }
}

function SafeLink({ link }: { link: Tokens.Link }) {
  const url = safeHref(link.href);
  const label = inline(link.tokens);
  if (!url) return <span>{label}</span>;
  const destination = url.protocol === "mailto:" ? url.pathname : url.host;
  return (
    <a
      href={url.href}
      title={url.href}
      target="_blank"
      rel="noopener noreferrer nofollow"
      referrerPolicy="no-referrer"
    >
      {label}
      {link.text !== link.href && link.text !== destination && (
        <span className="md-host"> ({destination})</span>
      )}
      <span aria-hidden="true"> ↗</span>
      <span className="sr-only"> (opens in a new tab)</span>
    </a>
  );
}
