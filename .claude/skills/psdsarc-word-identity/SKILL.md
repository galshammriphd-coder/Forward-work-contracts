---
name: psdsarc-word-identity
description: تطبيق الهوية البصرية لمركز الأمير سلطان للدراسات والبحوث الدفاعية (PSDSARC) على ملفات Word - الشعار الرسمي والألوان والخط والغلاف والترويسة والتذييل والجداول ودعم العربية RTL. Use whenever someone asks for a Word file (report, study, official letter, memo, minutes, policy, proposal) for the center, says "بهوية المركز" or "هوية مركز الأمير سلطان" or "PSDSARC", or wants an existing .docx restyled in the center's identity, even if they never say "visual identity".
---

# هوية ملفات Word لمركز الأمير سلطان للدراسات والبحوث الدفاعية

The script holds the whole identity, so the job is to turn the user's material into clean structured content and let the script lay it out. Do not restyle by hand: hand-set fonts and colours are what make a center's documents drift apart.

## Choose the path

| Request | Do |
|---|---|
| New document | Write `content.json`, then `build` |
| Existing .docx to restyle | `rebrand` |
| A blank template for staff to type in | Give the files in `assets/templates/` |

```bash
pip install python-docx pillow pypdf      # only if missing
python3 scripts/psdsarc_docx.py build content.json out.docx
python3 scripts/psdsarc_docx.py rebrand in.docx out.docx --title "…" --classification "…"
```

- `content.json` format: read `references/content-format.md`. Working samples are in `examples/`.
- Colours, type sizes, logo rules: read `references/identity.md` when the user asks about the identity or wants something the script does not cover.

## Pick the kind

- `report`: study, report, policy, proposal. Cover, contents, then body.
- `letter`: official correspondence. No cover and no running title.
- `memo`: internal memo, minutes, short brief. Header table, then body.

`lang` is `ar` by default. `en` mirrors the whole layout.

## Content rules

1. **Never invent official details.** Reference number, date, classification, signatory, recipient and figures come from the user. If one is missing, leave the field out, or use a bracketed blank such as `[رقم الخطاب]` when the document needs a visible place for it, and list the blanks when you deliver.
2. **Classification is the user's decision.** The center works on defense topics, so a guessed label can cause real harm. Ask for it, or leave it out and say so. Do not write "غير سري" by default.
3. Keep the user's wording in official text. Fix typing errors only, and mention any change of meaning you suggest.
4. Data goes in a `table` block, never in a picture of a table.
5. Use `callout` for the one point the reader must not miss, and `figures` only for numbers the user gave.

## Check before delivering

```bash
soffice --headless --convert-to pdf out.docx && pdftoppm -r 70 -png out.pdf page
```

Look at every page: the logo is complete and undistorted, the cover text does not reach the artwork, no heading is stranded at the bottom of a page, no table is cut badly, and Latin words sit correctly inside Arabic lines. If the cover text runs into the artwork, shorten the title and move the rest to `subtitle`.

After `rebrand`, also compare with the original. Text is guaranteed unchanged, but titles typed as plain bold text do not become headings. If the script notes this, offer to assign heading styles.

Deliver the .docx. Tell the user which fields were left blank.
