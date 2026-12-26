# Frozen #131 offline installer corrections

This intentionally pinned helper is for the original candidate #131 only,
not the new development branch image. It is not a deployment command.
Existing test projects already on a VPS must not be overwritten or rerun;
the script's create-only guards remain unchanged. Review [the checkpoint](../../docs/CHECKPOINT_2026-12-27_0129.md).

Owner-reported runtime issues on Docker 29.10.2: `CPUCfsQuota` is case-sensitive;
production containers may omit `State.Health`. The latter maps missing/null
Health to `none`, but malformed Health with no `Status` errors, and the
synthetic stage must still be healthy. Original exact compose and smoke
unchanged. No network, public ports, production data mount, remote model or
live deploy. The revised installer is not re-run on the target.

The script must be executed only after independent verification and explicit
approval for a fresh isolated stage. Existing #131 is already tested according
to the owner; do not run it again merely to test these two corrections.
