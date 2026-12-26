# Explicit Russian reminder draft (mobile WORK)

In the existing authenticated **Работа → Напоминания K-01** panel,
once its normal reminder list is available, a user can manually enter a
command and press **Разобрать команду**.

Supported deterministic forms (case-insensitive command keywords;
one-line input, numeric interval/time and single ASCII spaces):

* `напомни через 15 минут: проверить отчёт`
* `напомни через 1 час: проверить отчёт`
* `напомни завтра в 09:00: проверить отчёт`

Relative commands accept positive integer minutes (1–1440) or hours
(1–24), using forms `минуту`, `минуты`, `минут`, `час`, `часа`,
`часов`. The duration is elapsed time, not a calendar offset,
rounded **up** to the next whole minute when necessary because the
existing datetime-local field has minute precision. Tomorrow means
the next calendar date in the device's local timezone and exact HH:MM
in 24-hour notation, with no silent rollover. Missing, unknown,
ambiguous or invalid input is refused. Command length is at most 320
Unicode code points, reminder text at most 240, with no multiline
command, control characters or unpaired surrogates.

The parser is entirely local and deterministic, not natural-language
AI, voice recognition or a tool call. It does not read chat, memory or
files. It only fills the existing manual reminder text and date fields
and displays the local date/time and exact UTC value. It makes no new
network request or timer and does not enqueue or schedule anything.
The user must separately press **Проверить время** and **Подтвердить**
using the existing authenticated confirmation flow. Edit either the
command or manual draft fields to revoke pending confirmation; command
edits remove the previously generated draft. Navigation away, hide,
pagehide and logout clear the panel. No parser text is persisted by the
app; only an explicitly confirmed existing reminder POST sends the
reviewed text and UTC value.

Local gaps and repeated clock minutes during UTC offset changes are
refused instead of silently choosing an offset. Before sending, the
existing create confirmation revalidates the current local field,
future time, timezone conversion and exact draft against the pending
confirmation. If the device timezone or due time changed, review again.
The prior valid manual reminder workflow remains available.

This is only the existing in-app reminder queue. The parser does not
enable a service, new agent permissions, push notifications, Siri,
external communications, or permanent delivery. Existing list refresh
behavior is unchanged. Tests use synthetic fixtures only.
