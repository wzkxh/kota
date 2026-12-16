# Handoff Notes for Future Sessions (Read When Resuming)

1. **Expect drift between today's files and the next version:** The user explicitly noted the language, `LANGUAGE.md`, `characters_76_text.txt`, and `ops.xlsx` are still in active development. Always inspect the **latest** files uploaded or linked in that future turn rather than assuming today's snapshot is still current.
2. **Respect the user's spec-style preferences:**
   * Do **not** introduce formal BNF/EBNF grammars unless asked.
   * Keep the TOC structured with clean bullet/dash hierarchy rather than rigid `1.1.1` numbering unless requested.
   * Preserve honest status markers (`NYI`, `NIY`, experimental, unimplemented/unchecked edge cases) instead of smoothing them over.
   * Keep core language rules, runtime/I/O/formatting details, diagnostics, and reference tables cleanly separated instead of piling everything into "Expressions" or "Functions".
3. **Watch for intentional divergences across the three files:** Today's `LANGUAGE.md`, `characters_76_text.txt`, and `ops.xlsx` already show evolving ideas side by side (for example, `~~` vs. `===`, I/O operator spellings, `::` vs. `*` prime test, `NYI`/`NIY` block expressions and rest/spread syntax, and `#(...)`/`#{...}` containers). When resuming, first check which of those have been adopted, renamed, or dropped in the updated files before reorganizing prose.
4. **Honoring user corrections & working style:** Maintain high technical rigor, candidly compare/reconcile changes, avoid fluff or unsolicited rewrites before alignment, and follow any explicit instructions or corrections the user states in the conversation.