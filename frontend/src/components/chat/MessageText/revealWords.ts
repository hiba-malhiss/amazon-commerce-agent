// A rehype plugin: wraps each word of the rendered markdown in a span whose animation starts a
// little after the previous word's, so a reply appears word by word with its formatting intact.

// The few hast (HTML syntax tree) shapes this touches
interface TextNode {
  type: "text";
  value: string;
}
interface ElementNode {
  type: "element";
  tagName: string;
  properties: Record<string, unknown>;
  children: Node[];
}
type Node = TextNode | ElementNode | { type: string; children?: Node[] };

const WORD_STEP_MS = 30;
const MAX_TOTAL_MS = 1500; // a long reply reveals faster, never slower than this

export function revealWords() {
  return (tree: Node) => {
    const words: ElementNode[] = [];
    wrapWords(tree, words);

    const step = Math.min(WORD_STEP_MS, MAX_TOTAL_MS / Math.max(words.length, 1));
    words.forEach((word, i) => {
      word.properties.style = `animation-delay: ${Math.round(i * step)}ms`;
    });
  };
}

function wrapWords(node: Node, words: ElementNode[]) {
  if (!("children" in node) || !node.children) return;

  const children: Node[] = [];
  for (const child of node.children) {
    if (child.type !== "text") {
      wrapWords(child, words);
      children.push(child);
      continue;
    }
    // Keep whitespace as plain text, wrap everything between it
    for (const part of (child as TextNode).value.split(/(\s+)/)) {
      if (part === "") continue;
      if (/^\s+$/.test(part)) {
        children.push({ type: "text", value: part });
        continue;
      }
      const word: ElementNode = {
        type: "element",
        tagName: "span",
        properties: { className: ["reveal-word"] },
        children: [{ type: "text", value: part }],
      };
      words.push(word);
      children.push(word);
    }
  }
  node.children = children;
}
