"""WO-AWIKI-CLOUD-3A. Offline planning and bounded synthetic pilot."""

import argparse
import json
import os
from pathlib import Path
import re
import sys
import sqlite3
from urllib.parse import urlsplit

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.lib import model_policy

STATE = Path(__file__).resolve().parents[2] / ".tmp" / "awiki-pilot"
ROLES = {
    "direct": [],
    "delegate": ["engineer"],
    "parallel": ["explorer", "test engineer"],
    "council": ["proponent", "challenger", "alternative architect"],
    "swarm": ["engineer", "documentation writer"],
}


def limit(value, ceiling):
    if not re.fullmatch(r"[1-9][0-9]{0,5}", value) or int(value) > ceiling:
        raise ValueError("invalid pilot limit")
    return int(value)


def doctor(env):
    report = {}
    for provider in ("APEXIE", "ALIBABA"):

        def setting(name):
            return env.get(provider + "_" + name, "").strip()

        errors = []
        if setting("ENABLED").lower() != "true":
            errors.append("disabled")
        try:
            url = urlsplit(setting("BASE_URL"))
            if (
                url.scheme != "https"
                or not url.hostname
                or url.username is not None
                or url.port not in (None, 443)
                or url.query
                or url.fragment
                or not re.fullmatch(r"[a-z0-9.-]+", url.hostname)
            ):
                errors.append("url")
        except ValueError:
            errors.append("url")
        models = [s.strip() for s in setting("MODELS").split(",") if s.strip()]
        if not models or len(set(models)) != len(models):
            errors.append("models")
        if setting("DEFAULT_MODEL") not in models:
            errors.append("default")
        limits = {}
        for field, maximum in [("MAX_RPM", 60), ("TIMEOUT_SECONDS", 120)]:
            try:
                limits[field] = limit(setting(field), maximum)
            except ValueError:
                errors.append(field)
        report[provider] = dict(
            count=len(models),
            errors=errors,
            limits=limits,
            dispatch=False,
            entitlement="unverified",
            origin="unverified",
        )
    return report


def plan(mode, env):
    if mode not in ROLES or env.get("SWARM_ALLOW_PAYG", "false").lower() != "false":
        raise ValueError("invalid mode or PAYG enabled")
    if env.get("SWARM_MAX_RETRIES", "0") != "0":
        raise ValueError("retries prohibited")
    concurrency = min(3, limit(env.get("SWARM_MAX_CONCURRENCY", "3"), 999999))
    tokens = limit(env.get("SWARM_MAX_OUTPUT_TOKENS", "512"), 1024)
    blocked = []
    if mode != "direct":
        blocked.extend(
            ["offline", "origin", "transport", "entitlement", "quota", "data approval"]
        )
        if env.get("SWARM_ENABLED", "").lower() != "true":
            blocked.append("disabled")
        if mode == "swarm":
            blocked.append("ownership")
        policy = model_policy.load_policy()
        if not model_policy.tier_allowed(policy, "free"):
            blocked.append("policy")
    return dict(
        requested=mode,
        effective="direct",
        roles=ROLES[mode],
        blocked=blocked,
        providers=doctor(env),
        concurrency=concurrency,
        output_tokens=tokens,
        requests=0,
        retries=0,
        payg=False,
        fallback=False,
    )


def verify(answer):
    """Exact synthetic 2+3 fixture. Reject extra fields and coercion."""
    return (
        type(answer) is dict and type(answer.get("sum")) is int and answer == {"sum": 5}
    )


class SafeParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "Blocked: invalid arguments or policy. Use --help.\n")


CASES = {
    "algorithm": (
        "delegate",
        [
            "Compute minimum batches to process 17 records in batches of 4.",
        ],
        [5],
    ),
    "tests": (
        "parallel",
        [
            "For an inclusive upper bound of 32, find first invalid positive integer.",
            "For inclusive lower bound 1, find largest invalid integer below it.",
        ],
        [33, 0],
    ),
    "implementation": (
        "swarm",
        [
            "Input validator accepts inclusive integers 1 to 32. Count valid inputs among 0,1,32,33.",
            "Count boundary tests for two distinct bounds with below, at and above each.",
        ],
        [2, 6],
    ),
    "design": ("council", [], []),
}


TOPICS = {
    "architecture": "architect",
    "algorithm-comparison": "engineer",
    "test-generation": "test engineer",
    "diagnosis": "debugger",
    "api-design": "architect",
    "refactoring": "engineer",
    "pseudocode": "engineer",
    "outline": "documentation writer",
    "edge-cases": "explorer",
    "review": "security reviewer",
    "performance": "researcher",
}
SCENARIOS = {
    "offline": "A demo client retries a payment after connection loss. Avoid duplicate writes.",
    "pagination": "A list fetch returns after a newer filter query. Prevent stale results.",
    "accessibility": "A mobile dialog closes after keyboard submission. Restore focus.",
    "rounding": "Split 100 integer cents into three installments. Preserve the exact total.",
}
CASES.update({topic: ("delegate", [], []) for topic in TOPICS})


def assess(case):
    mode = CASES.get(case, ("direct",))[0]
    return dict(
        mode=mode,
        roles=[TOPICS[case]] if case in TOPICS else ROLES[mode],
        requests=len(ROLES[mode]),
        reason="bounded public fixture" if mode != "direct" else "local or unsupported",
    )


def admit(db, provider, hashes, now, cap=50):

    with sqlite3.connect(db) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS mission(p TEXT, digest TEXT, stamp REAL)"
        )
        count = conn.execute(
            "SELECT count(*) FROM mission WHERE p=?", (provider,)
        ).fetchone()[0]
        if count + len(hashes) > min(cap, {"APEXIE": 50, "ALIBABA": 10}[provider]):
            raise ValueError("mission cap")
        for digest in hashes:
            if conn.execute(
                "SELECT 1 FROM mission WHERE digest=? AND stamp>?", (digest, now - 300)
            ).fetchone():
                raise ValueError("duplicate")
            conn.execute("INSERT INTO mission VALUES (?,?,?)", (provider, digest, now))


def main():
    parser = SafeParser(allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor").add_argument(
        "--offline", required=True, action="store_true"
    )
    planner = commands.add_parser("plan")
    planner.add_argument("--mode", choices=ROLES, required=True)
    planner.add_argument("--dry-run", required=True, action="store_true")
    live = commands.add_parser("pilot", allow_abbrev=False)
    live.add_argument("--mode", choices=list(ROLES)[1:], required=True)
    live.add_argument("--provider", choices=["APEXIE", "ALIBABA"], required=True)
    live.add_argument("--approved-host", required=True)
    live.add_argument("--approved-models", nargs="+", required=True)
    live.add_argument("--synthetic", action="store_true", required=True)
    live.add_argument("--design", action="store_true")
    live.add_argument("--case", choices=CASES)
    assessment = commands.add_parser("assess")
    assessment.add_argument("--case", required=True)
    live.add_argument("--scenario", choices=SCENARIOS)
    args = parser.parse_args()
    if args.command == "assess":
        print(json.dumps(assess(args.case)))
        return
    if args.command == "pilot":
        try:
            report = pilot(
                os.environ,
                args.mode,
                args.provider,
                args.approved_host,
                args.approved_models,
                args.design,
                args.case,
                args.scenario,
            )
        except (ValueError, OSError, sqlite3.Error, model_policy.PolicyError):
            parser.error("blocked")
        print(json.dumps(report))
        sys.exit(0 if report.get("passed") or report.get("collected") else 1)
    try:
        result = (
            doctor(os.environ)
            if args.command == "doctor"
            else plan(args.mode, os.environ)
        )
    except (ValueError, model_policy.PolicyError):
        parser.error("blocked by pilot limits or model policy")
    print(json.dumps(result, sort_keys=True))


def reserve(db, provider, rpm, count, now):

    with sqlite3.connect(db) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("CREATE TABLE IF NOT EXISTS calls(provider TEXT, stamp REAL)")
        conn.execute("DELETE FROM calls WHERE stamp <= ?", (now - 60,))
        used = conn.execute(
            "SELECT count(*) FROM calls WHERE provider=?", (provider,)
        ).fetchone()[0]
        if used + count > rpm:
            raise ValueError("rate limit")
        conn.executemany("INSERT INTO calls VALUES (?,?)", [(provider, now)] * count)


def discover(db, provider, base, key, models, limits):
    """Cache public inventory membership only. Admission is separate."""
    import time

    now = time.time()
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS inventory(base TEXT PRIMARY KEY, stamp REAL, ids TEXT)"
        )
        row = conn.execute(
            "SELECT stamp,ids FROM inventory WHERE base=?", (base,)
        ).fetchone()
        if row and 0 <= now - row[0] < 900:
            ids = json.loads(row[1])
        else:
            admit(db, provider, ["inventory:" + provider], now, limits["REQUEST_CAP"])
            reserve(db, provider, limits["MAX_RPM"], 1, now)
            try:
                with request_json(
                    base + "/models", key, None, limits["TIMEOUT_SECONDS"]
                ) as reply:
                    if reply.status != 200:
                        raise ValueError("inventory blocked")
                    ids = [
                        item["id"]
                        for item in json.loads(reply.read(1000000))["data"]
                        if re.fullmatch(r"[a-zA-Z0-9._:/-]{1,128}", item["id"])
                    ]
            except Exception:
                raise ValueError("inventory unavailable") from None
            conn.execute(
                "INSERT OR REPLACE INTO inventory VALUES (?,?,?)",
                (base, now, json.dumps(ids)),
            )
        if not set(models).issubset(ids):
            raise ValueError("unlisted model")


def request_json(url, key, body, timeout):
    import urllib.request as http

    class NoRedirect(http.HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None

    request = http.Request(
        url,
        json.dumps(body).encode() if body else None,
        {
            "Authorization": "Bearer " + os.environ[key],
            "Content-Type": "application/json",
            "User-Agent": "AWiki-Cloud-Readiness/1.0",
        },
    )
    return http.build_opener(NoRedirect).open(request, timeout=timeout)


def consult(url, key, job, tokens, timeout):
    import time
    from urllib.error import HTTPError

    model, role, question, expected = job
    event = dict(model=model, role=role, verified=False, status=None)
    start = time.monotonic()
    try:
        prompt = f"As {role}, {question} Return only the integer. No explanation."
        if expected is None:
            prompt = f"As {role}, {question} Plain text only, at most 45 words."
        body = dict(
            model=model,
            messages=[dict(role="user", content=prompt)],
            max_tokens=tokens,
            stream=False,
        )
        if len(prompt.encode()) > 1500:
            raise ValueError("input size")
        with request_json(url, key, body, timeout) as response:
            event["status"] = response.status
            data = json.loads(response.read(262144))
        choice = data["choices"][0]
        event["finish"] = (
            choice.get("finish_reason")
            if choice.get("finish_reason") in ("stop", "length")
            else "other"
        )
        event["verified"] = (
            event["status"] == 200
            and data["model"] == model
            and choice["finish_reason"] == "stop"
            and choice["message"]["content"].strip() == str(expected)
        )
        if expected is None:
            text = choice["message"]["content"].strip()
            if (
                event["status"] == 200
                and data["model"] == model
                and choice["finish_reason"] == "stop"
                and 0 < len(text) <= 600
                and text.isprintable()
                and not re.search(
                    r"(?i)https?://|ignore previous|system prompt|execute|password|secret|token|sk-|[A-Za-z0-9_/-]{32,}",
                    text,
                )
            ):
                event["untrusted_proposal"] = text
        for field in ("prompt_tokens", "completion_tokens"):
            value = (data.get("usage") or {}).get(field)
            if type(value) is int:
                event[field] = value
    except HTTPError as error:
        event["status"] = error.code
    except Exception as error:
        event["error"] = type(error).__name__
    event["ms"] = round(1000 * (time.monotonic() - start))
    return event


def pilot(env, mode, provider, host, models, design=False, case=None, scenario=None):
    from contextlib import closing
    import time
    from concurrent.futures import ThreadPoolExecutor

    cfg = plan(mode, env)
    info = cfg["providers"][provider]
    base = env.get(provider + "_BASE_URL", "").rstrip("/")
    allowed = [m.strip() for m in env.get(provider + "_MODELS", "").split(",")]
    if (
        mode == "direct"
        or info["errors"]
        or {"disabled", "policy"} & set(cfg["blocked"])
        or urlsplit(base).hostname != host
        or len(set(models)) != len(cfg["roles"])
        or len(models) != len(cfg["roles"])
        or any(m not in allowed for m in models)
    ):
        raise ValueError("pilot denied")
    key = {"APEXIE": "APEXIE_API_KEY", "ALIBABA": "ALIBABA_TOKEN_PLAN_API_KEY"}[
        provider
    ]
    if provider == "APEXIE" and any(
        not re.search(
            r"^(?:[a-z0-9.-]+/)?(?:deepseek[-.a-z0-9]*|glm[-.a-z0-9]*flash)$", m.lower()
        )
        for m in models
    ):
        raise ValueError("family denied")
    if case and (mode != assess(case)["mode"] or (design and case != "design")):
        raise ValueError("case mismatch")
    design = design or case == "design"
    if design and mode != "council":
        raise ValueError("design requires council")
    tasks = [
        ("count even integers from 1 to 10 inclusive.", 5),
        ("sum odd integers from 1 to 10 inclusive.", 25),
    ]
    if mode == "council":
        tasks = [
            (
                "find minimum workers for 12 independent two-second jobs within "
                "eight seconds, one job per worker at a time, zero overhead.",
                3,
            )
        ] * 3
    if design:
        brief = (
            "Synthetic scheduler: twelve independent two-second jobs must finish in "
            "eight seconds with one job per worker at a time. Zero overhead. "
        )
        tasks = [
            (brief + instruction, None)
            for instruction in (
                "Propose the minimum configuration and justify it.",
                "Name one reason a zero-slack schedule can miss a deadline. One sentence, no calculations.",
                "Offer a more resilient alternative and quantify the tradeoff.",
            )
        ]
    if case and not design:
        _, questions, expected = CASES[case]
        tasks = list(zip(questions, expected))
    if case in TOPICS:
        if scenario not in SCENARIOS:
            raise ValueError("expected sanitized scenario")
        design = True
        cfg["roles"] = [TOPICS[case]]
        tasks = [
            (
                f"Synthetic {case}: {SCENARIOS[scenario]} Give one recommendation and one check.",
                None,
            )
        ]
    elif scenario:
        raise ValueError("unsupported scope")
    jobs = [(m, role, *task) for m, role, task in zip(models, cfg["roles"], tasks)]
    limits = info["limits"]
    state = STATE
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Dedicated SQLite transaction stays exclusive across the entire dispatch.
    with closing(sqlite3.connect(state / "dispatch.db", timeout=5)) as lock:
        lock.execute("BEGIN EXCLUSIVE")
        import hashlib

        db = state / "calls.db"
        hashes = [
            hashlib.sha256(json.dumps([provider, job]).encode()).hexdigest()
            for job in jobs
        ]
        circuit = state / (provider + ".cooldown")
        if circuit.exists() and time.time() - circuit.stat().st_mtime < 60:
            raise ValueError("cooldown")
        if not host:
            raise ValueError("missing host")
        pin = env.get(provider + "_APPROVED_HOST")
        if pin != host or not re.fullmatch(
            r"https://[a-zA-Z0-9.-]+(/[a-zA-Z0-9._-]+)*", base
        ):
            raise ValueError("require independent Cloud domain binding")
        inclusion = (
            "APEXIE_INCLUDED_MODELS"
            if provider == "APEXIE"
            else "ALIBABA_PREPAID_MODELS"
        )
        entitled = {
            item.strip() for item in env.get(inclusion, "").split(",") if item.strip()
        }
        if not set(models).issubset(entitled):
            raise ValueError("missing approved plan membership")
        cap = limit(
            env.get(provider + "_REQUEST_CAP", ""), 50 if provider == "APEXIE" else 10
        )
        limits["REQUEST_CAP"] = cap
        admit(db, provider, hashes, time.time(), cap)
        try:
            discover(db, provider, base, key, models, limits)
        except (ValueError, OSError, sqlite3.Error):
            circuit.touch()
            raise ValueError("discovery blocked") from None
        with ThreadPoolExecutor(cfg["concurrency"]) as pool:
            events = []
            for offset in range(0, len(jobs), cfg["concurrency"]):
                batch = jobs[offset : offset + cfg["concurrency"]]
                reserve(
                    state / "calls.db",
                    provider,
                    limits["MAX_RPM"],
                    len(batch),
                    time.time(),
                )
                events.extend(
                    pool.map(
                        lambda job: consult(
                            base + "/chat/completions",
                            key,
                            job,
                            cfg["output_tokens"],
                            limits["TIMEOUT_SECONDS"],
                        ),
                        batch,
                    )
                )
                if any(
                    e.get("status", 200) != 200
                    or not (
                        e.get("untrusted_proposal") if design else e.get("verified")
                    )
                    for e in events
                ):
                    circuit.touch()
                    break
    for event in events:
        event["task"] = case or mode
    if design:
        return dict(
            provider=provider,
            mode=mode,
            events=events,
            review_required=True,
            collected=all("untrusted_proposal" in e for e in events),
        )
    return dict(
        provider=provider,
        mode=mode,
        events=events,
        passed=all(e["verified"] for e in events),
    )


if __name__ == "__main__":
    main()
