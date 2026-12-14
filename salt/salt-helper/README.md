# salt-helper

Small Flask API that runs on the salt master (formerly key-accept-server).

`config.yaml` (next to the script; copy `config_TEMPLATE.yaml`):

```yaml
accept_key_password: <password for /accept_key>
logs_password: <different password for /logs; the endpoint is disabled if unset>
minion_cache_dir: /var/cache/salt/master/minions  # optional
```

## POST /accept_key
JSON body `{"password": <accept_key_password>, "minion_id": "tc2-1234"}`. Accepts the minion's salt key.

## GET /logs/<salt-id>
Returns the journal logs a camera uploaded to the salt master (the
`upload-logs-2-days/2-weeks/2-months` commands in saltops run `salt-call cp.push`),
as plain text. Send `Authorization: Bearer <logs_password>`.

It always returns the most recently uploaded log file (2 days, 2 weeks or 2 months).
The `X-Log-File` and `X-Log-Uploaded` (unix time) response headers say which file was returned.
Responds 404 if the camera has no uploaded logs.

Example: `curl -H "Authorization: Bearer $PW" "http://salt:8000/logs/tc2-1234"`

## Service
The port is set by `--bind` in the service file, not in the config.
`salt-helper.service` runs it with gunicorn on 127.0.0.1:5000 from `/opt/ops-tools/salt/salt-helper`.
Install with `cp salt-helper.service /etc/systemd/system/ && systemctl daemon-reload && systemctl restart salt-helper`.
