import { describe, expect, it } from "vitest";
import { renderInline, renderMarkdown } from "../markdown";

describe("markdown", () => {
  it("renders emphasis and code instead of showing raw markers", () => {
    expect(renderInline("**不是新增诊断标准**")).toBe("<strong>不是新增诊断标准</strong>");
    expect(renderInline("见 `kn-piman` 条目")).toBe("见 <code>kn-piman</code> 条目");
    expect(renderInline("轻度 *倾向*")).toBe("轻度 <em>倾向</em>");
  });

  it("treats backslash-escaped markers as literal characters", () => {
    expect(renderInline("\\*\\*xxx")).toBe("**xxx");
    expect(renderInline("\\*\\*加粗\\*\\*")).toBe("**加粗**");
  });

  it("escapes HTML so model output cannot inject markup", () => {
    expect(renderInline('<img src=x onerror="alert(1)">')).toBe("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;");
    expect(renderMarkdown("<script>alert(1)</script>")).toBe("<p>&lt;script&gt;alert(1)&lt;/script&gt;</p>");
  });

  it("renders headings, quotes, lists and keeps line breaks", () => {
    expect(renderMarkdown("## 一、定义")).toBe('<div class="md-h md-h--2">一、定义</div>');
    expect(renderMarkdown("> **性质说明**")).toBe("<blockquote><strong>性质说明</strong></blockquote>");
    expect(renderMarkdown("> 第一行\n> 第二行")).toBe("<blockquote>第一行<br>第二行</blockquote>");
    expect(renderMarkdown("- 甲\n- 乙")).toBe("<ul><li>甲</li><li>乙</li></ul>");
    expect(renderMarkdown("1. 甲\n2. 乙")).toBe("<ol><li>甲</li><li>乙</li></ol>");
    expect(renderMarkdown("第一行\n第二行")).toBe("<p>第一行<br>第二行</p>");
  });

  it("keeps plain text and empty input unchanged", () => {
    expect(renderInline("没有标记")).toBe("没有标记");
    expect(renderMarkdown("")).toBe("");
  });
});
