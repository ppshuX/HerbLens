/* Minimal, dependency-free Markdown rendering for Quality.

   Retrieval excerpts and AI diagnosis fields are Markdown authored by the knowledge base or the
   analysis model, but the UI rendered them through plain `{{ }}` interpolation, so markers such as
   `##`, `>`, `-` and `**` leaked into the page as literal characters. Rendering them here fixes
   that cause instead of stripping individual markers.

   Safety: source text is HTML-escaped before any tag is emitted and only the tags below are ever
   generated, so model output cannot inject markup. Backslash-escaped markers follow the usual
   Markdown rule and render as the literal character (`\*` shows a star, not a backslash). */
const HTML_ESCAPES: Record<string, string> = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;",
};

function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (ch) => HTML_ESCAPES[ch]);
}

/** Inline Markdown: backslash escapes, code spans, bold and emphasis. Takes raw source text. */
export function renderInline(text: string): string {
  const literals: string[] = [];
  let out = escapeHtml(text ?? "").replace(/\\([\\`*_{}\[\]()#+.!|>~-])/g, (_m, ch: string) => {
    // Park escaped characters so the emphasis pass cannot reinterpret them.
    literals.push(ch);
    return `\u0000${literals.length - 1}\u0000`;
  });
  out = out
    .replace(/`([^`\n]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/__([^_]+)__/g, "<strong>$1</strong>")
    .replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g, "$1<em>$2</em>");
  return out.replace(/\u0000(\d+)\u0000/g, (_m, i: string) => literals[Number(i)]);
}

interface ListBlock {
  ordered: boolean;
  items: string[];
}

/** Block Markdown: headings, quotes, lists and paragraphs. Single newlines are kept as <br>. */
export function renderMarkdown(text: string): string {
  const lines = (text ?? "").replace(/\r\n/g, "\n").split("\n");
  const html: string[] = [];
  let paragraph: string[] = [];
  let list: ListBlock | null = null;
  let quote: string[] = [];

  const flushParagraph = () => {
    if (!paragraph.length) return;
    html.push(`<p>${paragraph.map(renderInline).join("<br>")}</p>`);
    paragraph = [];
  };
  const flushList = () => {
    if (!list) return;
    const tag = list.ordered ? "ol" : "ul";
    html.push(`<${tag}>${list.items.map((item) => `<li>${renderInline(item)}</li>`).join("")}</${tag}>`);
    list = null;
  };
  const flushQuote = () => {
    if (!quote.length) return;
    html.push(`<blockquote>${quote.map(renderInline).join("<br>")}</blockquote>`);
    quote = [];
  };
  const flushAll = () => {
    flushParagraph();
    flushList();
    flushQuote();
  };

  for (const raw of lines) {
    const line = raw.replace(/\s+$/, "");
    const heading = /^(#{1,6})\s+(.*)$/.exec(line);
    const unordered = /^\s*[-*•]\s+(.*)$/.exec(line);
    const ordered = /^\s*\d+[.)]\s+(.*)$/.exec(line);
    const quoted = /^\s*>\s?(.*)$/.exec(line);
    if (heading) {
      flushAll();
      html.push(`<div class="md-h md-h--${heading[1].length}">${renderInline(heading[2])}</div>`);
    } else if (unordered || ordered) {
      flushParagraph();
      flushQuote();
      const isOrdered = Boolean(ordered);
      if (!list || list.ordered !== isOrdered) {
        flushList();
        list = { ordered: isOrdered, items: [] };
      }
      list.items.push((unordered ?? ordered)![1]);
    } else if (quoted) {
      flushParagraph();
      flushList();
      quote.push(quoted[1]);
    } else if (!line.trim()) {
      flushAll();
    } else {
      flushList();
      flushQuote();
      paragraph.push(line);
    }
  }
  flushAll();
  return html.join("");
}
