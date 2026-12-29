"""Send the JAR of a newly published GitHub release to CurseForge. Python 3.11+."""
import argparse
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import re
import secrets
import sys
import tomllib
from urllib.request import urlopen
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "site"))
import releases

CF_HOST = "minecraft.curseforge.com"
MAX_SIZE = 64 * 1024 * 1024
MOD = "evolution2_ukrainian"
DEPENDENCIES = {
    "ftblibrary": "ftb-library-forge",
    "ftbquests": "ftb-quests-forge",
}


class ValidationError(ValueError):
    """Messages safe for public workflow logs."""


def require(condition, message):
    if not condition:
        raise ValidationError(message)


def project_id():
    value = os.environ.get("CURSEFORGE_PROJECT_ID", "")
    require(value == "1915970", "CURSEFORGE_PROJECT_ID must match the Evolution 2 UA project (1915970)")
    return value


def release_target(raw, event, ref, sha):
    """Only the original publication of this exact stable Latest can trigger a write."""
    rec = event.get("release", {})
    require(event.get("action") == "published" and rec.get("draft") is False
            and rec.get("prerelease") is False and rec.get("id") == raw["id"]
            and rec.get("tag_name") == raw["tag_name"]
            and ref == "refs/tags/" + raw["tag_name"], "Not the current published release")
    require(re.fullmatch("[a-f0-9]{40}", sha), "Missing release commit")
    # The first file was submitted manually. Never re-upload it or an older version.
    require(tuple(map(int, raw["tag_name"][1:].split("."))) > (0, 3, 24),
            "Only releases newer than 0.3.24 can be submitted")
    target = raw["target_commitish"]
    if re.fullmatch("[a-f0-9]{40}", target):
        require(sha == target, "Release commit mismatch")


def verify_jar(release, data):
    require(0 < len(data) == release.size <= MAX_SIZE, "Unexpected JAR size")
    require(hashlib.sha256(data).hexdigest() == release.digest, "JAR checksum mismatch")
    with ZipFile(io.BytesIO(data)) as jar:
        name = "META-INF/neoforge.mods.toml"
        require(jar.namelist().count(name) == 1 and jar.getinfo(name).file_size <= 131072,
                "Missing or ambiguous NeoForge metadata")
        info = tomllib.loads(jar.read(name).decode("utf-8"))
        levels = set()
        for member in jar.infolist():
            if member.filename.startswith("ua/evolution2/ukrainian/") and member.filename.endswith(".class"):
                with jar.open(member) as stream:
                    header = stream.read(8)
                require(len(header) == 8 and header[:4] == b"\xca\xfe\xba\xbe", "Invalid Java class")
                levels.add(int.from_bytes(header[6:], "big") - 44)
        require(len(levels) == 1, "Missing or inconsistent Java version")
    mod, = info["mods"]
    require(mod["modId"] == MOD and mod["version"] == release.version, "Wrong mod or version")
    deps = info["dependencies"][MOD]
    required = {d["modId"]: d for d in deps if d["type"] == "required"}
    require(set(required) == {"minecraft", "neoforge", *DEPENDENCIES}
            and len(required) == sum(d["type"] == "required" for d in deps)
            and all(d["side"] == "CLIENT" for d in required.values()),
            "Review changed dependencies or environment before publishing")
    for name, version in (("minecraft", release.minecraft), ("neoforge", release.loader)):
        require(required[name]["versionRange"] == f"[{version}]", "Inconsistent " + name)
    return {name: required[name]["versionRange"] for name in DEPENDENCIES}, levels.pop()


def metadata(release, dependencies, java):
    require(release.changes and not release.warning, "Missing changes or release has a warning")
    changes = "\n".join("- " + line for line in release.changes)
    require(not re.search(r"https?://", changes, re.I), "Use plain changelog text without links")
    title = f"Evolution 2 UA {release.version} for FTB Evolution 2 {release.pack}"
    versions = ", ".join(f"{key} {value}" for key, value in dependencies.items())
    return {
        "displayName": title,
        "changelog": f"{title}\nMinecraft {release.minecraft}, NeoForge {release.loader} (client only)"
                     f"\nPack dependencies: {versions}\n\nЗміни\n{changes}",
        "changelogType": "text",
        "releaseType": "release",
        "isMarkedForManualRelease": False,
        "gameVersionNames": [release.minecraft, "NeoForge", "Client", f"Java {java}"],
        "relations": {"projects": [
            {"slug": slug, "type": "requiredDependency"} for slug in DEPENDENCIES.values()
        ]},
    }


def multipart(fields, filename, data):
    boundary = secrets.token_hex(24)
    head = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="metadata"\r\n'
        'Content-Type: application/json; charset=utf-8\r\n\r\n'
        f'{json.dumps(fields, ensure_ascii=False)}\r\n'
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        'Content-Type: application/java-archive\r\n\r\n'
    )
    return ("multipart/form-data; boundary=" + boundary,
            head.encode() + data + f"\r\n--{boundary}--\r\n".encode())


class ServiceError(RuntimeError):
    def __init__(self, host, status):
        super().__init__(f"{host} returned HTTP {status}")
        self.status = status


def request(host, path, body=None, content_type="application/json"):
    # Fixed origins only. No automatic redirects, upload retries or response bodies in logs.
    headers = {"Accept": "application/json", "User-Agent": "Evolution2-UA-publisher"}
    if host == CF_HOST:
        token = os.environ.get("CURSEFORGE_API_TOKEN")
        require(token, "Missing CURSEFORGE_API_TOKEN")
        headers["X-Api-Token"] = token
    else:
        require(host == "api.github.com", "Unexpected API host")
        headers["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
        path = f"/repos/{releases.REPO}" + path
    if body is not None:
        headers["Content-Type"] = content_type
    conn = http.client.HTTPSConnection(host, timeout=45)
    try:
        conn.request("POST" if body is not None else "GET", path, body, headers)
        resp = conn.getresponse()
        if not 200 <= resp.status < 300:
            raise ServiceError(host, resp.status)
        return json.loads(resp.read(8 * 1024 * 1024))
    finally:
        conn.close()


def version_ids(names):
    # The same version string also occurs in the plugin and Bedrock catalogues.
    groups = {t["id"]: t["slug"] for t in request(CF_HOST, "/api/game/version-types")}
    catalogue = request(CF_HOST, "/api/game/versions")
    ids = []
    for name in names:
        rows = [v for v in catalogue if v["name"].casefold() == name.casefold()]
        if re.fullmatch(releases.VERSION, name):
            series = "minecraft-" + name.rsplit(".", 1)[0].replace(".", "-")
            rows = [v for v in rows if groups.get(v["gameVersionTypeID"]) == series]
        if name == "NeoForge":
            rows = [v for v in rows if groups.get(v["gameVersionTypeID"]) == "modloader"]
        require(len(rows) == 1 and type(rows[0]["id"]) is int and rows[0]["id"] > 0,
                f"Missing or ambiguous CurseForge version: {name}")
        ids.append(rows[0]["id"])
    require(len(set(ids)) == len(names), "Overlapping version IDs")
    return ids


def previous(sha, context):
    page = 1
    while True:
        rows = request("api.github.com", f"/commits/{sha}/statuses?per_page=100&page={page}")
        require(isinstance(rows, list), "Invalid publication status response")
        for row in rows:  # GitHub returns newest first.
            if row["context"] == context:
                return row["state"]
        if len(rows) < 100:
            return None
        page += 1


def record(sha, context, state, description):
    payload = {"context": context, "state": state, "description": description}
    result = request("api.github.com", f"/statuses/{sha}", json.dumps(payload).encode())
    require(result["context"] == context and result["state"] == state, "Cannot record upload state")


def publish(sha, project, release, fields, data):
    # Per-tag Actions concurrency serializes this check and the persistent status write.
    context = f"curseforge/v{release.version}"
    state = previous(sha, context)
    if state == "success":
        print("Already submitted to CurseForge. Skipping duplicate.")
        return
    require(state in (None, "failure"), "Unconfirmed upload. Check the CurseForge Files tab before retrying")
    ids = version_ids(fields["gameVersionNames"])
    upload = {**fields, "gameVersions": ids}
    del upload["gameVersionNames"]
    content_type, body = multipart(upload, f"evolution2-ua-{release.version}.jar", data)
    record(sha, context, "pending", f"Submitting {release.digest[:12]} to project {project}")
    try:
        response = request(CF_HOST, f"/api/projects/{project}/upload-file", body, content_type)
        file_id = response["id"]
        require(type(file_id) is int and file_id > 0, "No valid CurseForge file ID")
    except ServiceError as err:
        if err.status in (400, 401, 403, 404, 413, 415, 422):
            record(sha, context, "failure", f"Upload rejected (HTTP {err.status})")
        raise
    # If the connection or the runner stops mid-request, pending deliberately blocks a second POST.
    result = f"CurseForge accepted file {file_id} for project {project} (moderation separate)"
    print(result)
    record(sha, context, "success", result)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["preview", "check", "publish"])
    mode = parser.parse_args().mode
    raw = releases.api("/latest")
    release = releases.parse(raw)
    require(not release.warning, "Release has a warning")
    automatic = os.environ.get("GITHUB_EVENT_NAME") == "release"
    if automatic:
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
        sha = os.environ["GITHUB_SHA"]
        require(os.environ.get("GITHUB_REPOSITORY") == releases.REPO, "Wrong repository")
        release_target(raw, event, os.environ["GITHUB_REF"], sha)
    require(0 < release.size <= MAX_SIZE, "Invalid release asset size")
    with urlopen(release.jar, timeout=45) as response:
        data = response.read(release.size + 1)
    fields = metadata(release, *verify_jar(release, data))
    print(fields["displayName"], "SHA-256", release.digest)
    if mode == "check":
        names = fields["gameVersionNames"]
        print("CurseForge version catalogue accessible. No upload.", dict(zip(names, version_ids(names))))
        return
    if mode == "preview":
        print("Validated, no upload.", fields["gameVersionNames"], list(DEPENDENCIES.values()))
        if os.environ.get("CURSEFORGE_PROJECT_ID"):
            print("Target project:", project_id())
        else:
            print("::warning::CURSEFORGE_PROJECT_ID is not configured. Automatic upload is disabled.")
        if automatic:
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
                print(f"digest={release.digest}", file=output)
        return
    require(automatic, "Manual runs never publish")
    require(os.environ.get("EXPECTED_SHA256") == release.digest, "Asset changed since verification")
    publish(sha, project_id(), release, fields, data)


if __name__ == "__main__":
    try:
        main()
    except (ValidationError, ServiceError) as err:
        print(f"::error::{err}")
        sys.exit(1)
    except Exception as err:
        sys.exit(f"Release verification or submission failed ({type(err).__name__}). Check for a pending upload.")
