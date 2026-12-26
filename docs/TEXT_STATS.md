# Explicit local text statistics

The new `text.stats` utility counts user-provided text locally. It is
a standalone pure utility, **not** an executable tool in the ordinary
AGENT registry, staged plan validator/runner, HTTP bridge or model.
No queue/schema/permissions were changed.

On an authorized local computer, obtain the fixed catalog contract:

```sh
python -m agent.text_stats --catalog
```

To analyze text, provide a single bounded UTF-8 JSON object on stdin:

```sh
printf '%s' '{"text":"Привет, мир!"}' | python -m agent.text_stats
```

The output contains the tool name, aggregate counts and explicit
`persisted:false` and `agent_execution_enabled:false` flags.
It contains neither the provided text nor its digest. There are no
filesystem path arguments, file discovery, network, external provider,
arbitrary commands, database access or persistent output. A path-like
string inside `text` is analyzed as ordinary text and never opened.
The utility itself does not store raw text; the operator remains
responsible for private stdin handling (avoid placing sensitive text in
shell history or transferring it through unapproved services).

## Exact contract

* Only `{"text": "<string>"}`, maximum 100 KiB raw request including
  JSON escapes and whitespace; text maximum 8192 Unicode code points and
  32768 UTF-8 bytes. Empty string is accepted.
* Strict UTF-8, no duplicate keys, extra/missing fields, non-string
  values, nonfinite constants, invalid/unpaired surrogates, oversized
  text or raw request. Fixed refusal messages do not echo private text or
  path-like arguments.
* Characters count Unicode code points, not user-perceived grapheme
  clusters (a combining mark or emoji sequence may count separately).
  UTF-8 counts encoded bytes; non-whitespace uses Unicode whitespace.
* Words count contiguous runs of Unicode letters/numbers with attached
  marks; punctuation, spaces, and emoji separate words. This is a simple
  deterministic metric, not linguistic tokenization: e.g. hyphenated
  words or languages without spaces may count differently than a human
  editor. No normalization is applied.
* Lines use Unicode line boundaries (CRLF counts as one boundary),
  empty input has zero lines, and a final line break does not create an
  extra line. Blank lines contain only whitespace or are empty.
  Longest line excludes the separator and counts Unicode code points.

This is a usable bounded offline increment. Any future integration as
an executable runtime tool must be explicitly designed and reviewed
against historical queue schemas, staged plan permissions, and privacy
requirements; this utility does not enable that integration.

## PWA: manual local WORK panel

Open **Работа → Локальные инструменты → Статистика текста**, enter or
paste text manually, and press **Посчитать**. This performs the same
aggregate calculations in the browser, with no server request, no model,
no automatic reading from chat/memory/files, no queue grant and no
application persistence. Edits invalidate previous results; clear/close,
navigation away, hidden document, logout and pagehide all remove the
text and rendered counts. Oversize or malformed text is refused and
cleared, never truncated and presented as a complete result.

The browser implementation uses compact generated Unicode 15.0 category
ranges pinned to Python 3.12's `unicodedata` (not the browser's Unicode
version). Tests independently compare every code point's word
classification and exact statistics for Cyrillic, emoji, combining
marks, CRLF, Unicode separators, whitespace, empty text and maximum input.
The textarea may normalize CRLF to LF before calculation; counts describe
the text actually present in the field. The pure analysis function
preserves the provided CRLF and agrees with the CLI.
The application disables native autocomplete/spellcheck hints, but the
browser/keyboard and clipboard remain controlled by the device; do not
paste sensitive text on a shared or untrusted device.
