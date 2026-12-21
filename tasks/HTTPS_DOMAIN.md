# HTTPS for breakpoint.onchainroamers.tech

Run this only AFTER the round 6 public deploy (tasks/PUBLIC_DEPLOY_ROUND6.md) is finished and reported.

Goal: https://breakpoint.onchainroamers.tech serves the public site (nginx -> :3100) with a valid certificate. Nothing else changes.

Facts:
- Server root@216.126.225.120. The domain's A record already points here (DNS-only, no Cloudflare proxy). Keep it that way: Cloudflare's proxy cuts requests at 100 s and a dig can run longer.
- nginx already proxies to :3100. http://breakpoint.onchainroamers.tech returns 200 today.

Steps:
1. Back up the nginx site config you will touch (copy to /opt/stats-workspace/.e2e/nginx-before-https/).
2. Make sure that server block has `server_name breakpoint.onchainroamers.tech;` (keep any existing names / the IP default working).
3. Install certbot + nginx plugin if missing (apt). Run:
   `certbot --nginx -d breakpoint.onchainroamers.tech --redirect --agree-tos --register-unsafely-without-email -n`
4. `nginx -t`, then `systemctl reload nginx` (reload, not restart).
5. Make sure the https server block keeps long proxy timeouts (proxy_read_timeout / proxy_send_timeout at least 300s) and any streaming settings the http block had (e.g. proxy_buffering off). Copy them over if certbot didn't.
6. Confirm auto-renew: `systemctl list-timers | grep certbot` (or `certbot renew --dry-run`).

Do NOT touch: tmux sessions (public, research, sniff, ui, breakpoint*), app code, .env files, ports 3100/8600/8700/8710/8711/8500.

Checks (from outside, e.g. your Mac):
- https://breakpoint.onchainroamers.tech returns 200, valid cert.
- http://breakpoint.onchainroamers.tech redirects to https.
- Run one real dig on the https site and confirm it finishes (no cut-off).

Rollback: restore the backed-up config, `nginx -t`, `systemctl reload nginx`.

Report in breakpoint-ops as the next numbered message: what changed, the check results, cert expiry date.
