/**
 * A paragraph with the checked quote marked. The offsets come from the citation checker and
 * point into the snapshot text; they are cut to this paragraph. Output is React text nodes
 * around a `<mark>` only: page text is never parsed as HTML (AC-P6.4).
 */
export function QuoteHighlight({
  text,
  paragraphStart,
  quoteStart,
  quoteEnd,
}: {
  text: string;
  paragraphStart: number;
  quoteStart: number | null | undefined;
  quoteEnd: number | null | undefined;
}) {
  if (quoteStart == null || quoteEnd == null) return <>{text}</>;
  const from = Math.max(0, quoteStart - paragraphStart);
  const to = Math.min(text.length, quoteEnd - paragraphStart);
  if (to <= from) return <>{text}</>;
  return (
    <>
      {text.slice(0, from)}
      <mark data-testid="quote-mark" className="bg-yellow-200 px-0.5 text-black">
        {text.slice(from, to)}
      </mark>
      {text.slice(to)}
    </>
  );
}
