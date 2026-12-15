import json
import os
import random
import re
import time
import urllib.parse
from datetime import datetime
import requests

try:
    import winsound
except ImportError:
    winsound = None

# =========================================================================
# CONFIGURATION
# =========================================================================
ACCOUNTS = [
    {
        "name": "sofiamarie41",
        "social_account_id": 0,  # Leave 0 to auto-detect, or set explicit IG account ID
        "pr_cookie": "door=new; token=eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpZCI6NjU1OTU3LCJyb2xlIjoidXNlciIsInR2IjoxLCJpYXQiOjE3OTcxNzQ1MzksImV4cCI6MTc5Nzc3OTMzOX0.s8GpGSBfX8LInQ1XedWq4UEQTNuOnJ2C1Aw67LKSoK4",
        "ig_cookie": "datr=X7Mea8foWl0IoZB5mlu12OMp; ig_did=4359947D-6A07-4510-AA80-C18F1D939A1D; mid=ax6zXwALAAHf6YG2MtaEGBm1VBSJ; dpr=1.25; csrftoken=yaERRRH3wC7nLniJ4kdurQwA3lGg5R2A; ds_user_id=47263894421; sessionid=47263894421%3AMMChCkMt9SMu1v%3A4%3AAYnUAiDJLgVhVSz0ZviLtzOnu1bUh7gqWMVZwxv4gg; ps_l=1; ps_n=1; wd=982x730; rur=KND%2C47263894421%2C1798384745%3A01ffda55066daa7b4abfbce2a6739929cd6a652ba10b06ae4a2a39f0a931f6273a70900d",
    },

    # Add more accounts below to enable automatic round-robin rotation:
    {
        "name": "basheer6852",
        "social_account_id": 0,
        "pr_cookie": "door=new; token=eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpZCI6Njg0NjczLCJyb2xlIjoidXNlciIsInR2IjoxLCJpYXQiOjE3OTczMjExNjUsImV4cCI6MTc5NzkyNTk2NX0.PIXDIa9TozD3xBStErAdOa0dTQimixmXLKDyaA9RPtc",
        "ig_cookie": "mid=aqEVRQALAAG0U34mNrpJo_zpyRZu; datr=SRWhas_bPpoGwr98wVFh4NLC; ig_did=3F1D32F6-9068-484A-A4ED-9ACFB1CF6129; ps_l=1; ps_n=1; dpr=1.25; ig_nrcb=1; csrftoken=LrLB2pZjb7pSNN1BCiLI1d5MXw8ESxMI; ds_user_id=13320554943; sessionid=13320554943%3AuhoGwV1A7p0SAx%3A10%3AAYlpnBdQt4L5epp8Vn-ZsIXWlSnhLY3otLCd_WM5qQ; wd=824x730; rur=KND%2C13320554943%2C1798531665%3A01fff076415856080b5a0fde504e2604755edc8a850dd00a45015d4b927e405a070f1364",
    },

    # Add more accounts below to enable automatic round-robin rotation:
    # {
    #     "name": "account_2",
    #     "social_account_id": 0,
    #     "pr_cookie": "PASTE_PR_SOCIAL_COOKIE_2",
    #     "ig_cookie": "PASTE_INSTAGRAM_COOKIE_2",
    # },
]

MIN_REWARD = 0.0024                  # Claims Instagram Follow tasks >= $0.0024
MAX_FOLLOWS_PER_HOUR = 12            # Rolling 60-minute follow cap per account
ENABLE_BEEP = True                   # Audio beep on claim & completion (Windows)

# Timing & Randomized Jitter
POLL_INTERVAL_SEC = 0.15             # 150ms poll interval (auto-backs off on rate limits)
PRE_FOLLOW_JITTER_SEC = (1.0, 2.6)   # Random delay after claiming task, before IG follow
POST_SUBMIT_COOLDOWN_SEC = 4.5       # Base cooldown after /api-check
POST_TASK_JITTER_SEC = (1.5, 4.0)    # Extra random cooldown after completing a task
TASK_COOLDOWN_SEC = 30.0
FIRST_FOLLOWS_HOLD_SEC = 150.0       # Rest 2.5m when PR.Social returns IG_FIRST_FOLLOWS
API_CHECK_RETRY_DELAY_SEC = 3.0      # Wait before single retry if first /api-check fails

# Rate-limit & persistence settings
RATELIMIT_WARN_REMAINING = 50
RATELIMIT_CRIT_REMAINING = 15
RATELIMIT_SLOW_BACKOFF_SEC = 2.5
COMPLETED_TTL_SEC = 24 * 60 * 60
STATE_FILE = "insta_done_store.json"

# PR.Social endpoints
AVAILABLE_API_URL = "https://pr.social/api/tasks/available?platform=instagram&sort=reward&limit=50"
CABINET_LIST_P1_URL = "https://pr.social/api/cabinet/tasks/list?sort=reward&p=1&net=instagram&next=1"
CABINET_LIST_P2_URL = "https://pr.social/api/cabinet/tasks/list?sort=reward&p=2&net=instagram&next=1"

# Instagram GraphQL & Route config
IG_GRAPHQL_URL = "https://www.instagram.com/api/graphql"
IG_BULK_ROUTE_URL = "https://www.instagram.com/ajax/bulk-route-definitions/"
IG_APP_ID = "936619743392459"
IG_ASBD_ID = "359341"
IG_FOLLOW_DOC_ID = "26508036048874888"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/158.0.0.0 Safari/537.36"
)

DONE_STATUS_RE = re.compile(
    r"^(submitted|review|under_review|pending|completed|done|approved|rejected|cancelled|canceled|in_progress)$",
    re.I,
)


def log(msg: str, account: str = "") -> None:
    ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
    prefix = f"[{account}] " if account else ""
    print(f"[{ts}] [PR IG Bot] {prefix}{msg}", flush=True)


def beep(freq: int = 880, duration_ms: int = 120) -> None:
    if not ENABLE_BEEP or winsound is None:
        return
    try:
        winsound.Beep(freq, duration_ms)
    except Exception:
        pass


# =========================================================================
# PERSISTENT 24H STORE & HOURLY CAP TRACKER (Scoped per account)
# =========================================================================
class DoneStore:
    def __init__(self, path: str):
        self.path = path
        self.data = {"task_ids": {}, "urls": {}, "hourly_follows": {}}
        self.load()

    def load(self) -> None:
        if os.path.exists(self.path):
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                    if isinstance(loaded, dict):
                        self.data["task_ids"] = loaded.get("task_ids", {})
                        self.data["urls"] = loaded.get("urls", {})
                        self.data["hourly_follows"] = loaded.get("hourly_follows", {})
            except Exception:
                pass
        self.prune()

    def save(self) -> None:
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2)
        except Exception as e:
            log(f"Warning: could not save state file: {e}")

    def prune(self) -> None:
        now = time.time()
        changed = False
        for bucket in ("task_ids", "urls"):
            expired = [k for k, v in self.data[bucket].items() if now - float(v) > COMPLETED_TTL_SEC]
            for k in expired:
                del self.data[bucket][k]
                changed = True

        for acc, ts_list in list(self.data["hourly_follows"].items()):
            fresh = [float(t) for t in ts_list if now - float(t) < 3600.0]
            if len(fresh) != len(ts_list):
                self.data["hourly_follows"][acc] = fresh
                changed = True

        if changed:
            self.save()

    @staticmethod
    def canonical_ig_keys(raw: str) -> list[str]:
        if not raw:
            return []
        raw = str(raw).strip()
        if not raw:
            return []
        keys = []
        m = re.search(r"instagram\.com/([A-Za-z0-9._]+)(?:/|\?|$)", raw, re.I) or re.match(
            r"^@?([A-Za-z0-9._]+)$", raw
        )
        if m and m.group(1) and not re.match(r"^(p|reel|reels|stories|explore|accounts)$", m.group(1), re.I):
            keys.append(f"ig_user:{m.group(1).lower()}")
        no_query = raw.split("#")[0].split("?")[0].rstrip("/").lower()
        if no_query:
            keys.append(f"url:{no_query}")
        return list(dict.fromkeys(keys))

    def is_done(
        self, account_name: str, task_id: str = "", order_id: str = "", target_url: str = "", username: str = ""
    ) -> bool:
        for cid in (str(task_id or "").strip(), str(order_id or "").strip()):
            if cid and f"{account_name}:{cid}" in self.data["task_ids"]:
                return True
        for k in self.canonical_ig_keys(target_url) + self.canonical_ig_keys(username):
            if f"{account_name}:{k}" in self.data["urls"]:
                return True
        return False

    def record_task(
        self, account_name: str, task_id: str = "", order_id: str = "", target_url: str = "", username: str = ""
    ) -> None:
        now = time.time()
        for cid in (str(task_id or "").strip(), str(order_id or "").strip()):
            if cid:
                self.data["task_ids"][f"{account_name}:{cid}"] = now
        for k in self.canonical_ig_keys(target_url) + self.canonical_ig_keys(username):
            self.data["urls"][f"{account_name}:{k}"] = now
        self.save()

    def record_follow_event(self, account_name: str) -> None:
        now = time.time()
        arr = [float(t) for t in self.data["hourly_follows"].get(account_name, []) if now - float(t) < 3600.0]
        arr.append(now)
        self.data["hourly_follows"][account_name] = arr
        self.save()

    def hourly_count(self, account_name: str) -> int:
        now = time.time()
        arr = [float(t) for t in self.data["hourly_follows"].get(account_name, []) if now - float(t) < 3600.0]
        self.data["hourly_follows"][account_name] = arr
        return len(arr)

    def seconds_until_slot_free(self, account_name: str, max_per_hour: int) -> float:
        now = time.time()
        arr = sorted(float(t) for t in self.data["hourly_follows"].get(account_name, []) if now - float(t) < 3600.0)
        if len(arr) < max_per_hour:
            return 0.0
        oldest_relevant = arr[len(arr) - max_per_hour]
        return max(0.0, (oldest_relevant + 3600.0) - now)


# =========================================================================
# INSTAGRAM GRAPHQL FOLLOW CLIENT
# =========================================================================
class InstagramClient:
    def __init__(self, cookie_str: str, account_name: str):
        self.account_name = account_name
        self.cookie_str = cookie_str.strip()
        self.session: requests.Session | None = None
        self.reset_session()

    def reset_session(self) -> None:
        if self.session is not None:
            try:
                self.session.close()
            except Exception:
                pass
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": USER_AGENT,
                "Accept-Language": "en-US,en;q=0.9",
                "Cookie": self.cookie_str,
            }
        )

    def _safe_request(self, method: str, url: str, **kwargs) -> requests.Response:
        try:
            return self.session.request(method, url, **kwargs)
        except (requests.exceptions.SSLError, requests.exceptions.ConnectionError):
            self.reset_session()
            return self.session.request(method, url, **kwargs)

    @staticmethod
    def extract_username(target_url: str, target_username: str) -> str:
        if target_username:
            clean = str(target_username).lstrip("@").strip()
            if clean and "/" not in clean:
                return clean
        if target_url:
            m = re.search(r"instagram\.com/([A-Za-z0-9._]+)(?:/|\?|$)", str(target_url), re.I)
            if m and m.group(1) and not re.match(r"^(p|reel|reels|stories|explore|accounts)$", m.group(1), re.I):
                return m.group(1)
        return ""

    @staticmethod
    def _pick(html: str, patterns: list[str]) -> str:
        for pat in patterns:
            m = re.search(pat, html)
            if m and m.group(1):
                return m.group(1)
        return ""

    def _resolve_user_id_via_bulk_route(
        self, username: str, profile_url: str, csrf_token: str, fb_dtsg: str, lsd: str, rev: str, routing_ns: str
    ) -> str:
        try:
            route_key = f"/{username}/"
            payload = {
                "route_urls[0]": route_key,
                "routing_namespace": routing_ns or "igx_www$a$87a091182d5bd65bcb043a2888004e09",
                "__d": "www",
                "__user": "0",
                "__a": "1",
                "__comet_req": "7",
                "__rev": rev,
                "fb_dtsg": fb_dtsg,
                "lsd": lsd or "",
            }
            res = self._safe_request(
                "POST",
                IG_BULK_ROUTE_URL,
                headers={
                    "Accept": "*/*",
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Origin": "https://www.instagram.com",
                    "Referer": profile_url,
                    "sec-fetch-dest": "empty",
                    "sec-fetch-mode": "cors",
                    "sec-fetch-site": "same-origin",
                    "x-asbd-id": IG_ASBD_ID,
                    "x-csrftoken": csrf_token or "",
                    "x-fb-lsd": lsd or "",
                    "x-ig-d": "www",
                },
                data=payload,
                timeout=12,
            )
            if res.status_code != 200:
                return ""

            clean_text = re.sub(r"^for\s*\(;;\);", "", res.text)
            data = json.loads(clean_text) or {}
            payloads = (data.get("payload") or {}).get("payloads") or {}
            entry = (
                payloads.get(route_key)
                or (next(iter(payloads.values()), None) if isinstance(payloads, dict) else None)
                or {}
            )
            exports = (entry.get("result") or {}).get("exports") or {}
            uid = (
                ((exports.get("rootView") or {}).get("props") or {}).get("id")
                or ((exports.get("hostableView") or {}).get("props") or {}).get("id")
                or ""
            )
            if not uid:
                m = re.search(r'"profile_id":"(\d+)"|"props":\{"id":"(\d+)"', clean_text)
                if m:
                    uid = m.group(1) or m.group(2) or ""
            return str(uid).strip()
        except Exception:
            return ""

    def _resolve_user_id_via_web_profile_info(self, username: str, profile_url: str, csrf_token: str) -> tuple[str, bool]:
        urls = [
            f"https://www.instagram.com/api/v1/users/web_profile_info/?username={urllib.parse.quote(username)}",
            f"https://i.instagram.com/api/v1/users/web_profile_info/?username={urllib.parse.quote(username)}",
        ]
        for url in urls:
            try:
                res = self._safe_request(
                    "GET",
                    url,
                    headers={
                        "Accept": "*/*",
                        "Origin": "https://www.instagram.com",
                        "Referer": profile_url,
                        "sec-fetch-dest": "empty",
                        "sec-fetch-mode": "cors",
                        "sec-fetch-site": "same-site" if "i.instagram.com" in url else "same-origin",
                        "x-ig-app-id": IG_APP_ID,
                        "x-asbd-id": IG_ASBD_ID,
                        "x-csrftoken": csrf_token or "",
                        "x-requested-with": "XMLHttpRequest",
                    },
                    timeout=10,
                )
                if res.status_code == 200:
                    user_obj = ((res.json() or {}).get("data") or {}).get("user") or {}
                    uid = str(user_obj.get("id") or "").strip()
                    if uid:
                        return uid, bool(user_obj.get("followed_by_viewer"))
            except Exception:
                pass
        return "", False

    def follow_user(self, target_url: str, target_username: str = "") -> tuple[bool, str, bool]:
        """Returns (success, status_or_reason, is_action_blocked)."""
        username = self.extract_username(target_url, target_username)
        if not username:
            return False, "Could not extract Instagram username", False

        profile_url = f"https://www.instagram.com/{urllib.parse.quote(username)}/"
        log(f"IG API: fetching profile @{username}...", self.account_name)

        try:
            res = self._safe_request(
                "GET",
                profile_url,
                headers={
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "sec-fetch-dest": "document",
                    "sec-fetch-mode": "navigate",
                    "sec-fetch-site": "none",
                },
                timeout=15,
            )
            if res.status_code != 200:
                return False, f"Profile GET HTTP {res.status_code}", res.status_code in (401, 403, 429)

            html = res.text
            csrf_token = self._pick(html, [r'"csrf_token":"([^"]+)"', r'\\"csrf_token\\":\\"([^\\"]+)\\"'])
            if not csrf_token:
                m_ck = re.search(r"csrftoken=([^;\s]+)", self.session.headers.get("Cookie", ""), re.I)
                if m_ck:
                    csrf_token = m_ck.group(1)

            fb_dtsg = self._pick(
                html,
                [
                    r'"DTSGInitialData",\[\],\{"token":"([^"]+)"',
                    r'"DTSGInitData",\[\],\{"token":"([^"]+)"',
                    r'"fb_dtsg":"([^"]+)"',
                    r'name="fb_dtsg"\s+value="([^"]+)"',
                ],
            )
            lsd = self._pick(
                html,
                [
                    r'"LSD",\[\],\{"token":"([^"]+)"',
                    r'"lsd":"([^"]+)"',
                    r'name="lsd"\s+value="([^"]+)"',
                ],
            )
            rev = self._pick(html, [r'"__spin_r":(\d+)', r'"rev":(\d+)']) or "1058812918"
            routing_ns = self._pick(html, [r'"routing_namespace":"([^"]+)"'])

            # 1) HTML extraction
            target_user_id = self._pick(
                html,
                [
                    r'\\?"profile_id\\?":\\?"(\d+)\\?"',
                    r'profilePage_(\d+)',
                    r'\\?"props\\?":\{\\?"id\\?":\\?"(\d+)\\?"',
                    r'\\?"target_id\\?":\\?"(\d+)\\?"',
                    rf'\\?"id\\?":\\?"(\d+)\\?",\\?"username\\?":\\?"{re.escape(username)}\\?"',
                ],
            )

            # 2) Fallback: /ajax/bulk-route-definitions/
            if not target_user_id and fb_dtsg:
                target_user_id = self._resolve_user_id_via_bulk_route(
                    username, profile_url, csrf_token, fb_dtsg, lsd, rev, routing_ns
                )

            # 3) Fallback: web_profile_info
            if not target_user_id:
                target_user_id, already = self._resolve_user_id_via_web_profile_info(username, profile_url, csrf_token)
                if target_user_id and already:
                    log(f"IG API: already following @{username} ({target_user_id})", self.account_name)
                    return True, "already_following", False

            if not (target_user_id and csrf_token and fb_dtsg):
                expired = not (csrf_token and fb_dtsg)
                return (
                    False,
                    f"Missing IG tokens (uid={bool(target_user_id)}, csrf={bool(csrf_token)}, dtsg={bool(fb_dtsg)})",
                    expired,
                )

            variables = json.dumps(
                {
                    "target_user_id": str(target_user_id),
                    "container_module": "profile",
                    "nav_chain": "PolarisProfilePostsTabRoot:profilePage:1:via_cold_start",
                },
                separators=(",", ":"),
            )

            payload = {
                "__d": "www",
                "__user": "0",
                "__a": "1",
                "__comet_req": "7",
                "__rev": rev,
                "fb_dtsg": fb_dtsg,
                "lsd": lsd or "",
                "fb_api_caller_class": "RelayModern",
                "fb_api_req_friendly_name": "usePolarisFollowMutation",
                "server_timestamps": "true",
                "variables": variables,
                "doc_id": IG_FOLLOW_DOC_ID,
            }

            log(f"IG API: firing usePolarisFollowMutation for @{username} ({target_user_id})...", self.account_name)
            follow_res = self._safe_request(
                "POST",
                IG_GRAPHQL_URL,
                headers={
                    "Accept": "*/*",
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Origin": "https://www.instagram.com",
                    "Referer": profile_url,
                    "sec-fetch-dest": "empty",
                    "sec-fetch-mode": "cors",
                    "sec-fetch-site": "same-origin",
                    "x-asbd-id": IG_ASBD_ID,
                    "x-csrftoken": csrf_token,
                    "x-fb-friendly-name": "usePolarisFollowMutation",
                    "x-fb-lsd": lsd or "",
                    "x-ig-app-id": IG_APP_ID,
                },
                data=payload,
                timeout=15,
            )

            if follow_res.status_code != 200:
                return False, f"GraphQL HTTP {follow_res.status_code}", follow_res.status_code in (401, 403, 429)

            clean_text = re.sub(r"^for\s*\(;;\);", "", follow_res.text)
            data = json.loads(clean_text) or {}
            status = ((data.get("data") or {}).get("xdt_create_friendship") or {}).get("friendship_status") or {}

            if status.get("following") is True or status.get("outgoing_request") is True:
                log(
                    f"IG API: follow SUCCESS for @{username} "
                    f"(following={status.get('following')}, requested={status.get('outgoing_request')})",
                    self.account_name,
                )
                return True, "followed", False

            blocked = bool(
                re.search(
                    r"feedback_required|checkpoint_required|challenge_required|wait a few minutes|restrict",
                    clean_text,
                    re.I,
                )
            )
            return False, f"Unexpected GraphQL response: {clean_text[:180]}", blocked
        except Exception as e:
            return False, str(e), False


# =========================================================================
# PER-ACCOUNT WORKER
# =========================================================================
class AccountWorker:
    def __init__(self, cfg: dict, store: DoneStore):
        self.name = str(cfg.get("name") or "default").strip()
        self.detected_account_id = int(cfg.get("social_account_id") or 0)
        self.pr_cookie = str(cfg.get("pr_cookie") or "").strip()
        self.ig_cookie = str(cfg.get("ig_cookie") or "").strip()
        self.store = store

        self.session: requests.Session | None = None
        self.reset_session()
        self.ig = InstagramClient(self.ig_cookie, self.name)

        self.pause_until = 0.0
        self.last_check_time = 0.0
        self.next_eligible_time = 0.0
        self.last_debug_log = 0.0
        self.is_net_paused = False
        self.hourly_blocked_actions: set[str] = set()
        self.tried_task_ids: dict[str, float] = {}

    def reset_session(self) -> None:
        if self.session is not None:
            try:
                self.session.close()
            except Exception:
                pass
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": USER_AGENT,
                "Accept": "application/json",
                "Accept-Language": "en-US,en;q=0.9",
                "Origin": "https://pr.social",
                "Referer": "https://pr.social/tasks",
                "Cookie": self.pr_cookie,
            }
        )

    def _safe_request(self, method: str, url: str, **kwargs) -> requests.Response:
        try:
            return self.session.request(method, url, **kwargs)
        except (requests.exceptions.SSLError, requests.exceptions.ConnectionError):
            self.reset_session()
            return self.session.request(method, url, **kwargs)

    def is_valid(self) -> bool:
        return bool(
            self.pr_cookie
            and self.ig_cookie
            and "PASTE_" not in self.pr_cookie
            and "PASTE_" not in self.ig_cookie
        )

    def available_in_seconds(self) -> float:
        now = time.time()
        wait_pause = max(0.0, self.pause_until - now)
        wait_cooldown = max(0.0, self.next_eligible_time - now)
        wait_hourly = self.store.seconds_until_slot_free(self.name, MAX_FOLLOWS_PER_HOUR)
        return max(wait_pause, wait_cooldown, wait_hourly)

    def _update_rate_limit(self, res: requests.Response) -> None:
        if res.status_code == 429:
            self.pause_until = max(self.pause_until, time.time() + 5.0)
            log("HTTP 429 rate limited — pausing 5s", self.name)
            return

        rem_hdr = res.headers.get("x-ratelimit-remaining")
        if not rem_hdr:
            return
        try:
            remaining = int(rem_hdr)
        except ValueError:
            return

        now = time.time()
        if remaining <= RATELIMIT_CRIT_REMAINING:
            reset_sec = float(res.headers.get("x-ratelimit-reset") or 0)
            wait = min(max(reset_sec - now, 2.0), 15.0) if reset_sec > 0 else 5.0
            self.pause_until = max(self.pause_until, now + wait)
            log(f"Rate limit critical (remaining={remaining}) — pausing {wait:.1f}s", self.name)
        elif remaining < RATELIMIT_WARN_REMAINING:
            self.pause_until = max(self.pause_until, now + RATELIMIT_SLOW_BACKOFF_SEC)

    def _update_meta(self, data: dict) -> None:
        if not isinstance(data, dict):
            return

        if not self.detected_account_id:
            user_obj = data.get("user") if isinstance(data.get("user"), dict) else {}
            candidate_lists = [
                data.get("accounts"),
                data.get("social_accounts"),
                data.get("my_accounts"),
                user_obj.get("social_accounts"),
                user_obj.get("accounts"),
            ]
            for accs in candidate_lists:
                if not isinstance(accs, list):
                    continue
                for a in accs:
                    if not isinstance(a, dict):
                        continue
                    plat = str(a.get("platform") or a.get("net") or a.get("network") or "").lower()
                    if plat == "instagram":
                        aid = int(a.get("id") or a.get("social_account_id") or 0)
                        if aid > 0:
                            self.detected_account_id = aid
                            log(f"Auto-detected Instagram social_account_id: {aid}", self.name)
                            break
                if self.detected_account_id:
                    break

        net_paused = data.get("net_paused")
        if isinstance(net_paused, list):
            self.is_net_paused = any(
                (isinstance(x, str) and x.lower() == "instagram")
                or (
                    isinstance(x, dict)
                    and str(x.get("platform") or x.get("net") or "").lower() == "instagram"
                    and bool(x.get("paused", True))
                )
                for x in net_paused
            )

        hourly = data.get("hourly")
        if isinstance(hourly, list):
            blocked = set()
            for item in hourly:
                if not isinstance(item, dict):
                    continue
                plat = str(item.get("platform") or item.get("net") or "").lower()
                act = str(item.get("action") or "").lower().strip()
                if plat != "instagram" or not act:
                    continue
                exhausted = (
                    bool(item.get("blocked") or item.get("paused") or item.get("limited"))
                    or (item.get("remaining") is not None and float(item["remaining"]) <= 0)
                    or (
                        float(item.get("limit") or 0) > 0
                        and float(item.get("used") or item.get("count") or 0) >= float(item["limit"])
                    )
                )
                if exhausted:
                    blocked.add(act)
            self.hourly_blocked_actions = blocked

    @staticmethod
    def _is_already_handled(row: dict) -> bool:
        if any(row.get(f) for f in ("completed", "is_completed", "already_done", "already_completed", "in_progress")):
            return True
        for f in ("my_status", "user_status", "completion_status", "task_status"):
            val = row.get(f)
            if val and DONE_STATUS_RE.match(str(val).strip()):
                return True
        return False

    def cancel_task(self, task_id: str) -> None:
        url = f"https://pr.social/api/tasks/{task_id}/cancel"
        try:
            res = self._safe_request("POST", url, json={}, timeout=10)
            log(f"Auto-cancelled task #{task_id} (HTTP {res.status_code})", self.name)
        except Exception as e:
            log(f"Auto-cancel error for #{task_id}: {e}", self.name)

    def fetch_tasks(self) -> list[dict]:
        merged: list[dict] = []
        seen_ids: set[str] = set()

        for base_url in (AVAILABLE_API_URL, CABINET_LIST_P1_URL, CABINET_LIST_P2_URL):
            sep = "&" if "?" in base_url else "?"
            url = f"{base_url}{sep}_t={int(time.time() * 1000)}"
            try:
                res = self._safe_request("GET", url, timeout=15)
                self._update_rate_limit(res)
                if res.status_code in (401, 403):
                    log(f"Auth error HTTP {res.status_code} — pausing account for 30m", self.name)
                    self.pause_until = time.time() + 1800
                    return []
                if res.status_code != 200:
                    continue
                data = res.json()
                self._update_meta(data)
                rows = (
                    data.get("tasks")
                    or (data.get("list") or {}).get("rows")
                    or data.get("rows")
                    or data.get("data")
                    or []
                )
                if isinstance(rows, list):
                    for r in rows:
                        if not isinstance(r, dict):
                            continue
                        tid = str(r.get("id") or r.get("task_id") or "").strip()
                        if tid and tid not in seen_ids:
                            seen_ids.add(tid)
                            merged.append(r)
                if base_url == AVAILABLE_API_URL:
                    break
            except Exception as e:
                if time.time() - self.last_debug_log > 5:
                    self.last_debug_log = time.time()
                    log(f"Fetch error: {e}", self.name)

        merged.sort(
            key=lambda x: float(x.get("worker_reward") or x.get("reward") or x.get("cost_per_task") or 0),
            reverse=True,
        )
        return merged

    def poll_and_execute(self) -> bool:
        now = time.time()
        for tid in [k for k, ts in self.tried_task_ids.items() if now - ts > TASK_COOLDOWN_SEC]:
            del self.tried_task_ids[tid]

        rows = self.fetch_tasks()
        if not rows:
            if now - self.last_debug_log > 5:
                self.last_debug_log = now
                used = self.store.hourly_count(self.name)
                log(f"Polled Instagram ({used}/{MAX_FOLLOWS_PER_HOUR}/hr) — 0 tasks returned", self.name)
            return False

        if self.is_net_paused:
            if now - self.last_debug_log > 5:
                self.last_debug_log = now
                log("Instagram network paused by PR.Social (net_paused)", self.name)
            self.pause_until = max(self.pause_until, now + 5.0)
            return False

        matching = []
        skip_reasons = {"low_reward": 0, "done_store": 0, "cooldown": 0, "server_handled": 0, "other": 0}

        for row in rows:
            if self._is_already_handled(row):
                skip_reasons["server_handled"] += 1
                continue
            plat = str(row.get("platform") or row.get("net") or "instagram").lower()
            act = str(row.get("action") or "").lower().strip()
            if plat != "instagram" or act != "follow" or act in self.hourly_blocked_actions:
                skip_reasons["other"] += 1
                continue
            reward = float(row.get("worker_reward") or row.get("reward") or row.get("cost_per_task") or 0)
            if reward < MIN_REWARD:
                skip_reasons["low_reward"] += 1
                continue
            tid = str(row.get("id") or row.get("task_id") or "").strip()
            oid = str(row.get("order_id") or "").strip()
            url = str(row.get("target_url") or row.get("url") or row.get("link") or row.get("target") or "").strip()
            uname = str(row.get("target_username") or "").strip()

            if tid in self.tried_task_ids:
                skip_reasons["cooldown"] += 1
                continue
            if self.store.is_done(self.name, tid, oid, url, uname):
                skip_reasons["done_store"] += 1
                continue

            matching.append(row)

        if not matching:
            if now - self.last_debug_log > 5:
                self.last_debug_log = now
                used = self.store.hourly_count(self.name)
                details = ", ".join(f"{k}={v}" for k, v in skip_reasons.items() if v > 0)
                log(
                    f"Polled {len(rows)} Instagram task(s) ({used}/{MAX_FOLLOWS_PER_HOUR}/hr), "
                    f"0 eligible ({details})",
                    self.name,
                )
            return False

        for task in matching:
            if self.process_task(task):
                return True
            if self.available_in_seconds() > 0:
                return False
        return False

    def _call_api_check(self, task_id: str) -> tuple[bool, dict, int, str]:
        check_url = f"https://pr.social/api/tasks/{task_id}/api-check"
        res = self._safe_request("POST", check_url, json={}, timeout=15)
        raw_text = res.text
        try:
            data = res.json()
        except Exception:
            data = {}
        ok = bool(res.ok and isinstance(data, dict) and data.get("ok"))
        return ok, data if isinstance(data, dict) else {}, res.status_code, raw_text

    def process_task(self, task: dict) -> bool:
        task_id = str(task.get("id") or task.get("task_id") or "").strip()
        order_id = str(task.get("order_id") or "").strip()
        row_url = str(task.get("target_url") or task.get("url") or task.get("link") or task.get("target") or "").strip()
        reward = float(task.get("worker_reward") or task.get("reward") or task.get("cost_per_task") or 0)

        self.tried_task_ids[task_id] = time.time()
        acc_id = int(task.get("social_account_id") or self.detected_account_id or 0)
        payload = {"social_account_id": acc_id} if acc_id > 0 else {}
        start_url = f"https://pr.social/api/tasks/{task_id}/start"

        log(f"Starting IG Follow #{task_id} (${reward:.4f}, acc={acc_id or 'auto'})...", self.name)
        try:
            start_res = self._safe_request("POST", start_url, json=payload, timeout=12)
            start_json = start_res.json()
        except Exception as e:
            log(f"Start error on #{task_id}: {e}", self.name)
            return False

        if not (start_res.ok and isinstance(start_json, dict) and start_json.get("ok")):
            code = str((start_json or {}).get("code") or start_res.status_code)
            msg = str((start_json or {}).get("error") or (start_json or {}).get("message") or "")
            log(f"Task #{task_id} skipped ({code}: {msg})", self.name)

            if re.search(r"ALREADY|COMPLETED|DUPLICATE", f"{code} {msg}", re.I):
                self.store.record_task(self.name, task_id=task_id, order_id=order_id, target_url=row_url)
            elif re.search(r"IG_FIRST_FOLLOWS|follows are being checked", f"{code} {msg}", re.I):
                log(
                    f"Initial follows check hold ({code}) — resting account for {int(FIRST_FOLLOWS_HOLD_SEC)}s",
                    self.name,
                )
                self.pause_until = time.time() + FIRST_FOLLOWS_HOLD_SEC
            elif re.search(r"TASK_IN_PROGRESS|ACTIVE_TASK|already have.*active task", f"{code} {msg}", re.I):
                active_id = str(
                    (start_json or {}).get("active_task_id")
                    or ((start_json or {}).get("active_task") or {}).get("id")
                    or ""
                ).strip()
                if active_id:
                    log(f"Found stuck active task #{active_id} — auto-cancelling...", self.name)
                    self.cancel_task(active_id)
                else:
                    log("Active task already in progress on PR.Social — pausing account for 15s", self.name)
                    self.pause_until = time.time() + 15.0
            elif re.search(r"account_limit|account_paused|account_not_confirmed|platform_not_allowed", f"{code} {msg}", re.I):
                log(f"PR.Social account limit/pause ({code}) — resting account for 30m", self.name)
                self.pause_until = time.time() + 1800
            elif re.search(r"COOLDOWN|please wait \d+s", f"{code} {msg}", re.I):
                m_wait = re.search(r"(\d+)\s*s", msg, re.I)
                wait_sec = float(m_wait.group(1)) + 0.5 if m_wait else 5.5
                self.tried_task_ids.pop(task_id, None)  # Keep task eligible right after cooldown
                self.pause_until = max(self.pause_until, time.time() + wait_sec)
                log(f"PR.Social cooldown ({wait_sec:.1f}s) — waiting before retrying #{task_id}", self.name)
            elif re.search(r"pace|flood", f"{code} {msg}", re.I):
                log(f"PR.Social pacing limit ({code}) — resting account for 45s", self.name)
                self.pause_until = time.time() + 45
            return False

        started_at = time.time()
        beep(880, 90)
        t_obj = start_json.get("task") or {}
        comp_obj = start_json.get("completion") or {}
        target_url = str(t_obj.get("target_url") or row_url).strip()
        target_username = str(t_obj.get("target_username") or "").lstrip("@").strip()
        submit_after_sec = float(start_json.get("submit_after_sec") or 5.0)
        real_order_id = str(comp_obj.get("order_id") or order_id).strip()

        pre_jitter = random.uniform(*PRE_FOLLOW_JITTER_SEC)
        log(
            f"Claimed #{task_id} (@{target_username or target_url}) — waiting {pre_jitter:.2f}s jitter before follow...",
            self.name,
        )
        time.sleep(pre_jitter)

        ok, reason, is_blocked = self.ig.follow_user(target_url, target_username)
        if not ok:
            log(f"IG follow FAILED for #{task_id}: {reason}", self.name)
            self.cancel_task(task_id)
            if is_blocked:
                log("Instagram action/session block detected — resting account for 30m", self.name)
                self.pause_until = time.time() + 1800
            return False

        if reason == "followed":
            self.store.record_follow_event(self.name)

        used_hr = self.store.hourly_count(self.name)

        # Respect PR.Social's submit_after_sec
        remaining_wait = (started_at + submit_after_sec + 0.25) - time.time()
        if remaining_wait > 0:
            log(f"Waiting {remaining_wait:.1f}s before calling /api-check...", self.name)
            time.sleep(remaining_wait)

        log(f"Calling /api/tasks/{task_id}/api-check...", self.name)
        try:
            chk_ok, chk_json, chk_status, chk_raw = self._call_api_check(task_id)
            if not chk_ok:
                log(
                    f"api-check attempt 1 failed ({chk_status}): {chk_raw[:160]} — "
                    f"retrying in {API_CHECK_RETRY_DELAY_SEC:.0f}s...",
                    self.name,
                )
                time.sleep(API_CHECK_RETRY_DELAY_SEC)
                chk_ok, chk_json, chk_status, chk_raw = self._call_api_check(task_id)

            if chk_ok:
                self.store.record_task(
                    self.name,
                    task_id=task_id,
                    order_id=real_order_id,
                    target_url=target_url,
                    username=target_username,
                )
                post_jitter = POST_SUBMIT_COOLDOWN_SEC + random.uniform(*POST_TASK_JITTER_SEC)
                self.last_check_time = time.time()
                self.next_eligible_time = self.last_check_time + post_jitter
                beep(1100, 120)
                log(
                    f"SUCCESS #{task_id} completed! ({chk_json.get('code') or 'ok'}) | "
                    f"Hourly: {used_hr}/{MAX_FOLLOWS_PER_HOUR} | Next delay: {post_jitter:.1f}s",
                    self.name,
                )
                return True

            log(f"api-check failed after retry ({chk_status}): {chk_raw[:200]}", self.name)
        except Exception as e:
            log(f"api-check error on #{task_id}: {e}", self.name)

        return False


# =========================================================================
# MULTI-ACCOUNT ROTATOR LOOP
# =========================================================================
class MultiAccountInstaBot:
    def __init__(self):
        self.store = DoneStore(STATE_FILE)
        self.workers = [w for w in (AccountWorker(c, self.store) for c in ACCOUNTS) if w.is_valid()]
        self.rr_index = 0
        self.last_wait_log = 0.0

    def run(self) -> None:
        if not self.workers:
            log("ERROR: No valid accounts configured in ACCOUNTS. Paste your cookies first.")
            return

        names = ", ".join(w.name for w in self.workers)
        log(
            f"Started with {len(self.workers)} account(s) [{names}] | "
            f"Min reward: >= ${MIN_REWARD} | Cap: {MAX_FOLLOWS_PER_HOUR}/hr/account | "
            f"Jitter: {PRE_FOLLOW_JITTER_SEC[0]}-{PRE_FOLLOW_JITTER_SEC[1]}s (Ctrl+C to stop)"
        )

        while True:
            try:
                self.store.prune()
                n = len(self.workers)
                selected = None

                for offset in range(n):
                    idx = (self.rr_index + offset) % n
                    candidate = self.workers[idx]
                    if candidate.available_in_seconds() <= 0:
                        selected = candidate
                        self.rr_index = (idx + 1) % n
                        break

                if selected is None:
                    min_wait = min(w.available_in_seconds() for w in self.workers)
                    now = time.time()
                    if now - self.last_wait_log > 15:
                        self.last_wait_log = now
                        status_parts = [
                            f"{w.name}: {self.store.hourly_count(w.name)}/{MAX_FOLLOWS_PER_HOUR}/hr "
                            f"(wait {int(w.available_in_seconds())}s)"
                            for w in self.workers
                        ]
                        log("All accounts resting/capped — " + " | ".join(status_parts))
                    time.sleep(min(max(min_wait, 0.25), 2.0))
                    continue

                selected.poll_and_execute()
                time.sleep(POLL_INTERVAL_SEC)

            except KeyboardInterrupt:
                log("Stopped by user.")
                break
            except Exception as e:
                log(f"Loop error: {e}")
                time.sleep(1.0)


if __name__ == "__main__":
    MultiAccountInstaBot().run()