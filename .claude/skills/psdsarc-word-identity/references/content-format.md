# صيغة ملف المحتوى content.json

## Top level

| Key | Use |
|---|---|
| `kind` | `report`, `letter`, `memo` |
| `lang` | `ar` (default) or `en` |
| `title` | Required for report and memo. In a letter it becomes the subject line |
| `subtitle`, `author`, `version` | Report cover |
| `ref`, `date`, `classification` | Any kind. In a letter the classification shows in the footer only |
| `recipient` | Letter: a string or a list of lines |
| `attachments` | Letter |
| `to`, `from` | Memo |
| `toc` | Report: `false` removes the contents page |
| `blocks` | The body, in order |

Empty fields are left out of the document.

## Blocks

A plain string is a paragraph. `**نص**` makes bold text inside any text.

| `type` | Keys |
|---|---|
| `h1`, `h2`, `h3` | `text` |
| `p` | `text` |
| `bullets`, `numbered` | `items`: strings, or `{"text": "…"}` for a second-level item. Numbering restarts in each block |
| `table` | `header`, `rows`; optional `caption`, `widths` (relative), `total: true` (last row is a total), `source` |
| `callout` | `text` (string or list); optional `title` |
| `figures` | `items`: 2 to 4 of `{"value", "label"}`; optional `source` |
| `image` | `path` (relative to the JSON file), `alt`; optional `caption`, `width_cm`, `source` |
| `signature` | `closing`, `title`, `name` |
| `pagebreak` | |

Every table row needs as many cells as the header. Columns that hold only numbers are centred automatically.
