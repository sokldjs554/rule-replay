"""A bounded Sendbird Chat v3 exchange for fresh, synthetic private groups."""

import http.client
import json
import re
from collections.abc import Callable
from secrets import token_hex

TAG = "rule_replay_r10"
MAX_BYTES = 256 * 1024
Call = Callable[..., dict]


class DeliveryError(Exception):
    """Only sanitized reasons may cross the local console boundary."""


def require(ok: bool):
    if not ok:
        raise DeliveryError("mismatch")


class Platform:
    def __init__(self, app_id: str, token: str):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,57}", app_id) or not re.fullmatch(
            r"[!-~]{1,512}", token
        ):
            raise ValueError("Application ID와 API 토큰 형식을 확인하세요.")
        self.host = f"api-{app_id}.sendbird.com"
        self._token = token

    def __call__(self, method: str, path: str, body: dict | None = None) -> dict:
        # Fixed TLS authority, no redirects, proxy discovery, URL credentials or retries.
        conn = http.client.HTTPSConnection(self.host, timeout=10)
        try:
            conn.request(
                method,
                "/v3" + path,
                body=None if body is None else json.dumps(body, ensure_ascii=False).encode(),
                headers={
                    "Content-Type": "application/json; charset=utf-8",
                    "Api-Token": self._token,
                },
            )
            response = conn.getresponse()
            if response.status not in (200, 201):
                raise DeliveryError(
                    {401: "auth", 403: "auth", 429: "limit"}.get(response.status, "http")
                )
            raw = response.read(MAX_BYTES + 1)
            require(len(raw) <= MAX_BYTES)
            result = json.loads(raw)
            require(isinstance(result, dict) and not result.get("error"))
            return result
        except (OSError, http.client.HTTPException, ValueError, RecursionError):
            raise DeliveryError("transport") from None
        finally:
            conn.close()


class Room:
    """No caller-supplied user IDs, destinations, or customer channel lookup."""

    def __init__(self, call: Call):
        self.call = call
        self.tag = "rr84_" + token_hex(12)
        self.users = (self.tag + "_buyer", self.tag + "_agent")
        self.path = "/group_channels/" + self.tag
        self.ready = False

    def members(self) -> dict[str, str]:
        group = self.call("GET", self.path + "?show_member=true")
        members = group.get("members")
        require(
            group.get("channel_url") == self.tag
            and group.get("custom_type") == TAG
            and all(group.get(key) is False for key in ("is_public", "is_super", "is_ephemeral"))
            and group.get("member_count") == 2
            and isinstance(members, list)
            and len(members) == 2
            and all(isinstance(m, dict) for m in members)
        )
        states = {m.get("user_id"): m.get("state") for m in members}
        require(set(states) == set(self.users))
        return states

    def prepare(self):
        if self.ready:
            return
        for user, name in zip(self.users, ("RR Buyer", "RR Agent"), strict=True):
            obj = self.call(
                "POST",
                "/users",
                dict(user_id=user, nickname=name, profile_url="", issue_access_token=True),
            )
            require(obj.get("user_id") == user and obj.get("is_created") is True)
        channel = self.call(
            "POST",
            "/group_channels",
            dict(
                user_ids=list(self.users),
                channel_url=self.tag,
                name="Rule Replay · R10",
                custom_type=TAG,
                is_public=False,
                is_distinct=False,
                is_super=False,
                is_ephemeral=False,
            ),
        )
        require(channel.get("channel_url") == self.tag)
        for user, state in self.members().items():
            if state == "invited":
                self.call("PUT", self.path + "/accept", {"user_id": user})
            else:
                require(state == "joined")
        self.ready = True

    def exchange(self, agent: bool, text: str, turn: str) -> int:
        require(self.ready and all(s == "joined" for s in self.members().values()))
        user = self.users[int(agent)]
        role = "agent" if agent else "buyer"
        key = turn + "_" + role
        path = self.path + "/messages"
        posted = self.call(
            "POST",
            path,
            dict(
                message_type="MESG",
                user_id=user,
                message=text,
                custom_type=TAG,
                data=key,
                dedup_id=key,
                send_push=False,
            ),
        )
        number = posted.get("message_id")
        require(type(number) is int and number > 0)
        saved = self.call("GET", path + f"/{number}")
        sender = saved.get("user")
        require(
            type(saved.get("message_id")) is int
            and saved["message_id"] == number
            and saved.get("channel_url") == self.tag
            and saved.get("type") == "MESG"
            and isinstance(sender, dict)
            and sender.get("user_id") == user
            and saved.get("custom_type") == TAG
            and saved.get("data") == key
            and saved.get("message") == text
        )
        return number
