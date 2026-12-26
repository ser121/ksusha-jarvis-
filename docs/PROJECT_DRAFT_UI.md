# WORK — explicit local project draft

The default starter mode prepares only the two-field JSON accepted by the source-only `projects/workspace.py` operator CLI. The explicit business mode can also prepare a fixed static ZIP locally, as described below. Neither mode provides a runtime tool, workspace grant, AI generation, file manager, publication or deployment.

The owner enters the title (1–120 Unicode codepoints) and description (1–800) manually. Both are one line: the validator rejects control codepoints, C1 controls, lone UTF-16 surrogates, U+2028/U+2029 and whitespace-only input using the CLI's Python whitespace semantics. Valid strings, including meaningful spaces, Cyrillic and emoji, are preserved. The exact two-field JSON plus final LF is bounded to 16 KiB UTF-8. Review renders values through `textContent` and places the exact JSON in a selectable read-only field; no HTML interpretation, code execution or network call.

Only an explicit review permits an explicit download of `k01-project-draft.json`. It is plaintext and unencrypted. A file saved by the owner is outside app cleanup. If browser download support is absent or fails, the same reviewed JSON remains selectable for manual copy; the app never writes the clipboard or chooses an external destination. No implicit workspace creation or grant: an operator may later inspect and explicitly pass this reviewed JSON to the separately controlled create-only CLI.

Changing either field invalidates the review and releases any object URL, including programmatic stale edits checked at download. Closing the panel, leaving WORK, hiding the page or ending the owner session clears both fields, the preview, reviewed JSON and object URL. Any remaining download URL has a bounded 30-second lifetime. No draft is retained by K-01 in localStorage, sessionStorage, CacheStorage, backend, AGENT queue, or history. Browser/OS behavior around user-saved files or manually copied content is outside this guard.

Actual Chromium synthetic tests at 390×844, 320×568 and 844×390 captured an explicit 168-byte UTF-8 download containing Cyrillic, emoji, quotes and literal HTML-like text. The exact bytes passed the CLI's `draft_from_stdin` and actual create-only command in a dedicated temporary mode-0700 directory; generated draft values matched and HTML escaped the text. Tests also verified invalid/stale input, manual-copy fallback, URL release, view/hidden cleanup, no project HTTP request and no external network. Physical iPhone/Safari download behavior is not verified. No personal project material, production server, paid provider or external publication was used.

## Structured service-business mode

The same WORK panel also prepares the exact `business-v1` draft
accepted by the updated source-only CLI. The legacy two-field mode
remains the default. Selecting the other template clears the prior
draft and review. For a service page, enter the bounded title (100),
description (180), about (180), contact placeholder (100) and one to
three service cards (name 80, description 160 Unicode codepoints).
Reducing service count clears removed input entirely; no inactive
field is exported. Each chosen field uses the same strict single-line
text validation and UTF-8 request limit.

The explicit local review shows the title, description, each service
card, about text and an explicitly unavailable contact channel.
Everything is assigned through textContent; there is no iframe,
user-provided HTML execution, arbitrary URL or browser-side publication.
This in-panel review remains a structured text preview; a separate
local ZIP step now generates the actual static page for a recipient.
Changing a field invalidates the entire reviewed JSON and download
URL; review again before explicit `k01-business-draft.json` download or
manual copying. Switching mode, clear, close, leaving WORK, hiding or
ending the owner session also clears the corresponding inputs and
preview. No draft is retained by K-01 or sent to its API or external
provider. The separate operator CLI may later consume the reviewed file
to create a new project; the browser form neither edits an existing
workspace project nor triggers autonomous work.

Actual Chromium synthetic browser runs at 390×844, 320×568 and 844×390
verified both legacy and business modes: exact selected service cards,
single-field change requiring fresh review, 405-byte UTF-8 actual
business JSON download consumed without conversion by the create-only
CLI, escaped literal HTML text in the generated page, no horizontal
panel overflow, stale programmatic field rejection, manual-copy
fallback, shrinking service count and view/hidden/logout cleanup.
All HTTP requests remained on the synthetic local K-01 origin, with
no project HTTP request and no new storage keys. Physical Safari/iPhone
download behavior remains unverified. No real client data, production
VPS, paid provider, permission or publishing action occurred.

## Explicit browser-only ZIP handoff (business-v1)

After reviewing a valid business draft, select **Подготовить ZIP сайта**.
The browser reconstructs the fixed escaped business-v1 HTML, CSS, README
and canonical draft JSON; local WebCrypto SHA-256 binds the exact asset
bytes in a format-1 manifest. The five stored ZIP members use fixed
flat names, metadata and a constant safe project ID,
`k01-business-site`. No external scripts, resources, arbitrary markup,
file/path input, network, server write or workspace grant. A second
explicit **Скачать ZIP** click requests a local plaintext
`k01-business-site.zip` download with displayed size, archive SHA-256
and manifest SHA-256. A digest is not a signature, publication
permission or evidence of receipt by a third party. Inspect the
draft/placeholder claims before any separately approved transfer.
The two distinct actions keep async digest preparation separate from
the user-initiated download. If WebCrypto/Blob/download support is
unavailable, reviewed JSON remains selectable for the offline CLI.

Any changed field, service count, mode, fresh review, clear, close,
navigation, hiding or session termination discards the prepared
archive and hashes, cancels publication of stale async results and
releases object URLs (at most 30 seconds if otherwise unchanged).
The UI revalidates the full exact current draft at preparation and
download, including programmatic stale edits. User-saved files remain
outside the app; the browser does not overwrite or automatically
transfer them. Re-exporting after a manual field edit is a fresh
format-1 draft, not the source-only CLI's format-2 revision chain;
the prior downloaded archive remains independent. The fixed
filename may be renamed by the owner/OS when separately saving
different versions. Legacy JSON download remains unchanged.

Synthetic 390×844 mobile Chromium test through authenticated WORK:
two selected service cards, explicit review/prepare/download of
5,416-byte original ZIP, one-field edit to service 2, fresh review
and 5,462-byte new ZIP. Both were independently compared byte-for-byte
with actual local Python CLI create/export using identical drafts and
fixed project ID in distinct private synthetic directories. Checked
ZIP CRC, names, private mode metadata, archive/manifest digests,
exact asset hashes and lengths; original downloaded bytes unchanged.
The second verified archive's index.html and styles.css rendered in a
separate synthetic 390×844 Chromium recipient context, with exactly
two local requests and no page errors, active script/form/image or
horizontal page overflow. Stale input and hidden lifecycle refused
and cleared the local package. No project API request, real client,
provider, external publication or physical iPhone test occurred.
The in-app text review is not an embedded visual site preview.
On physical Safari the ZIP download, Files app extraction, local HTML
display and recipient transfer still require separate device acceptance.
