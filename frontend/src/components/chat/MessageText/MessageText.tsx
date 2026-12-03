import { Typography } from "antd";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import "./MessageText.css";
import { revealWords } from "./revealWords";

interface Props {
  text: string;
  markdown: boolean;
  reveal?: boolean; // show the text word by word (a reply that just arrived)
}

export function MessageText({ text, markdown, reveal = false }: Props) {
  if (!markdown) {
    return <Typography.Paragraph className="bubble__text">{text}</Typography.Paragraph>;
  }
  return (
    <div className="bubble__md">
      <Markdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={reveal ? [revealWords] : []}
        components={{
          a: ({ href, children }) => (
            <a href={href} target="_blank" rel="noopener noreferrer">
              {children}
            </a>
          ),
        }}
      >
        {text}
      </Markdown>
    </div>
  );
}
