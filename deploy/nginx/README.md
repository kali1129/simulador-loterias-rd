# Nginx — simulador-loterias (VPS superkino-rd)

Template: `simulador-loterias.conf` → on server: `/etc/nginx/sites-available/simulador-loterias`

## server_name (installed)

- `simulador-loterias`
- Regex: hostnames starting with `simulador-loterias.` (e.g. tunnel FQDN `simulador-loterias.example.com`)

Requests to bare IP or unknown `Host` still hit `conf.d/security.conf` (`return 444`).

## Origin

- Upstream: `127.0.0.1:8000` (Docker Compose `api` service)
- Public edge on VPS: **HTTP port 80** (nginx)

## External tunnel (Cloudflare / Pinggy / etc.)

Do **not** commit tunnel tokens to this repo.

1. Point the tunnel **origin** to the VPS: `141.148.70.127:80` (HTTP), or run the tunnel agent on the VPS targeting `http://127.0.0.1:80`.
2. Ensure the tunnel sends a `Host` header matching `simulador-loterias` or `simulador-loterias.<your-suffix>`. If your public URL uses a different name, add that FQDN to `server_name` in the site config and reload nginx.
3. Open **ingress TCP 80** in Oracle Cloud security list / NSG if you need direct HTTP to the VPS (not required for outbound-only tunnel agents).
4. **UFW/iptables on VM:** legacy rules blocked public TCP 80 (`DROP dpt:80`). After reboot, run `sudo bash deploy/nginx/iptables-superkino-http.sh` if port 80 stops responding.

## DuckDNS

- Example: `http://simulador-loterias.duckdns.org/` (port 80 via nginx → API :8000)
- Without iptables fix, use `http://simulador-loterias.duckdns.org:8000/`

## Verify (on VPS)

```bash
curl -s -H "Host: simulador-loterias" http://127.0.0.1/api/health
```

## Reload (requires root; deploy used docker chroot on 2026-05-20)

```bash
sudo nginx -t && sudo systemctl reload nginx
```
