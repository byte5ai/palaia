# Resolved: Loop Note

Entry note is `loop-note.md`. Its block `^loop` embeds that same block: the
first embed resolves (the block is not on the chain, only the whole note
is), and inside the inlined line the same embed finds the block on the
chain and stops there with the `⟦cycle: …⟧` marker plus an `embed-cycle`
warning. The chain lists note titles (`AMBIGUITIES.md` #3): the whole note,
then its block twice.

---

- [loop] Points at itself: - [loop] Points at itself: ⟦cycle: Loop Note → Loop Note → Loop Note⟧ ^loop ^loop

---

Warnings emitted during resolution: `embed-cycle` (chain: `Loop Note → Loop Note → Loop Note`).
