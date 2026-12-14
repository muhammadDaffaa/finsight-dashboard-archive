# Backend user service
Install: `install -m 600 backend/systemd/finsight-backend.service ~/.config/systemd/user/`
Reload: `systemctl --user daemon-reload` (never restart the frontend unit).
Start: `systemctl --user enable --now finsight-backend.service`
Stop: `systemctl --user stop finsight-backend.service`
Logs: `journalctl _SYSTEMD_USER_UNIT=finsight-backend.service -f` (metadata only; this host has no separate user journal).
Probe: `curl -fsS http://127.0.0.1:8000/api/health` (do not print transaction datasets).
Version: `curl -i http://127.0.0.1:8000/api/version`; reuse its ETag with `If-None-Match`.
Config: ignored local account/category YAML is required; anonymous examples are not a real registry.
Bind: browser CC widgets exist; port 8000 binds 0.0.0.0 with exact frontend-only CORS origins.
The existing frontend reads vault files directly / uses same-origin CC URLs without a proxy; it is NOT rewired here.
Refresh: stat/discovery <=1 Hz, save debounce 300ms, last-good stale fallback; 503 only before first valid parse.
Linger: `loginctl show-user raspi -p Linger`; inspect only, do not change automatically.
Rollback: `systemctl --user disable --now finsight-backend.service` restores the previous no-backend-service state; code baseline is `cb8ff68` (use a separate worktree); never touch frontend/vault.
Tests: use `--basetemp="$(mktemp -d /tmp/finsight-pytest-XXXXXX)" -p no:cacheprovider`; never execute vault scripts.
