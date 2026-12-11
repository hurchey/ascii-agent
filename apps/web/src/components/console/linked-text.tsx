import type { ReactNode } from "react";
import { TextLink } from "@/components/ascii/text-link";

// Only http(s) URLs become links, since results can quote untrusted web pages.
const LINK =
  /\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s<>()[\]]*[^\s<>()[\].,;:!?'"])/g;

export function LinkedText({ text }: { text: string }) {
  const parts: ReactNode[] = [];
  let last = 0;
  for (const match of text.matchAll(LINK)) {
    const [whole, label, markdownUrl, bareUrl] = match;
    const href = markdownUrl ?? bareUrl;
    parts.push(
      text.slice(last, match.index),
      <TextLink key={match.index} href={href} target="_blank" rel="noreferrer">
        {label ?? href}
      </TextLink>,
    );
    last = match.index + whole.length;
  }
  parts.push(text.slice(last));
  return parts;
}
