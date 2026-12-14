import yaml
from flask import Flask, request, jsonify
import subprocess
import re
import gzip
import hmac
import os

app = Flask(__name__)

# Load configuration
with open("config.yaml", "r") as config_file:
    config = yaml.safe_load(config_file)

ACCEPT_KEY_PASSWORD = config["accept_key_password"]
# Separate password so log access can be granted without key-accepting rights.
LOGS_PASSWORD = config.get("logs_password")
# Where `salt-call cp.push` on the master stores files pushed by minions.
MINION_CACHE_DIR = config.get("minion_cache_dir", "/var/cache/salt/master/minions")
LOG_FILES = [
    "journalctl-logs-last-2-days.log.gz",
    "journalctl-logs-last-2-weeks.log.gz",
    "journalctl-logs-last-2-months.log.gz",
]


def check_key_status(minion_id):
    result = subprocess.run(
        ["sudo", "salt-key", "--list=all", "--out=json"], capture_output=True, text=True
    )
    if result.returncode == 0:
        keys = eval(result.stdout)
        if minion_id in keys["minions"]:
            return "accepted"
        elif minion_id in keys["minions_pre"]:
            return "unaccepted"
        else:
            return "not_found"
    return "error"


def accept_key(minion_id):
    result = subprocess.run(
        ["sudo", "salt-key", "--accept", minion_id, "-y"],
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


@app.route("/accept_key", methods=["POST"])
def accept_salt_key():
    data = request.get_json()
    if data is None:
        return jsonify({"status": "error", "message": "Invalid request"}), 400
    password = data.get("password")
    minion_id = data.get("minion_id")

    if password != ACCEPT_KEY_PASSWORD:
        return jsonify({"status": "error", "message": "Unauthorized"}), 401

    if not minion_id:
        return jsonify({"status": "error", "message": "Minion ID is required"}), 400

    if not re.match(r"^tc2-\d{4}$", minion_id):
        return (
            jsonify(
                {
                    "status": "error",
                    "message": "Minion ID must be in the format tc2-1234",
                }
            ),
            400,
        )

    key_status = check_key_status(minion_id)

    if key_status == "accepted":
        return jsonify(
            {
                "status": "success",
                "message": f"Key for minion {minion_id} is already accepted",
            }
        )
    elif key_status == "unaccepted":
        if accept_key(minion_id):
            return jsonify(
                {"status": "success", "message": f"Key for minion {minion_id} accepted"}
            )
        else:
            return jsonify({"status": "error", "message": "Failed to accept key"}), 500
    elif key_status == "not_found":
        return jsonify({"status": "error", "message": "Minion ID not found"}), 404
    else:
        return (
            jsonify({"status": "error", "message": "Failed to check key status"}),
            500,
        )


def find_log_file(minion_id):
    """Path of the most recently uploaded log file, or None if there is none."""
    files_dir = os.path.join(MINION_CACHE_DIR, minion_id, "files", "tmp")
    candidates = [os.path.join(files_dir, name) for name in LOG_FILES]
    candidates = [c for c in candidates if os.path.isfile(c)]
    if not candidates:
        return None
    return max(candidates, key=os.path.getmtime)


@app.route("/logs/<minion_id>", methods=["GET"])
def get_logs(minion_id):
    """Returns the most recent journal logs a minion uploaded with cp.push, as
    plain text.

    Auth: "Authorization: Bearer <logs_password>" header.
    """
    auth = request.headers.get("Authorization", "")
    token = auth[7:] if auth.startswith("Bearer ") else ""
    if not LOGS_PASSWORD or not hmac.compare_digest(
        token.encode(), str(LOGS_PASSWORD).encode()
    ):
        return jsonify({"status": "error", "message": "Unauthorized"}), 401

    if not re.match(r"^tc2-\d{4}$", minion_id):
        return (
            jsonify(
                {
                    "status": "error",
                    "message": "Minion ID must be in the format tc2-1234",
                }
            ),
            400,
        )

    path = find_log_file(minion_id)
    if path is None:
        return jsonify({"status": "error", "message": "No logs found"}), 404

    try:
        with gzip.open(path, "rt", errors="replace") as f:
            logs = f.read()
    except (OSError, EOFError):
        return jsonify({"status": "error", "message": "Failed to read logs"}), 500

    response = app.response_class(logs, mimetype="text/plain")
    response.headers["X-Log-File"] = os.path.basename(path)
    response.headers["X-Log-Uploaded"] = str(int(os.path.getmtime(path)))
    return response

