"""Group observations into steps and steps into workflows.

Baseline rules (all deliberately simple, all worth improving):
- A new step starts when the screen identity changes: URL pattern, else window title, else top text.
- Steps shorter than min_step_s are merged into the previous one.
- A workflow starts at a message-app step (mail, Teams, ...) once the current workflow already left the
  message app, if the app differs from the current trigger's app or there was a gap (private/idle time).
- Descriptions are templates, unless a VLM described the step's key frame (step.details).
  A small local LLM could write better sentences and link trigger and outcome.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from .extract import Observation
from .settings import Settings

_BROWSER_SUFFIX = re.compile(r"\s*[-–—|]\s*(Google Chrome|Microsoft Edge|Mozilla Firefox|Firefox|Safari|Chromium)\s*$", re.I)
_KNOWN_HOSTS = {
    "github.com": "GitHub",
    "teams.microsoft.com": "Microsoft Teams",
    "outlook.office.com": "Outlook",
    "outlook.live.com": "Outlook",
}
_KNOWN_PROCESSES = {
    "ms-teams": "Microsoft Teams", "teams": "Microsoft Teams",
    "outlook": "Outlook", "excel": "Excel", "winword": "Word", "explorer": "File Explorer",
}
GAP_S = 30.0


@dataclass
class Step:
    t_start: float
    t_end: float
    application: str
    screen: str
    url: str | None
    window_title: str | None
    key: str
    entities: list[dict] = field(default_factory=list)
    details: dict = field(default_factory=dict)  # from Extractor.key_frame: screen, description, application

    @property
    def duration(self) -> float:
        return self.t_end - self.t_start


def _clean_title(title: str | None) -> str | None:
    return _BROWSER_SUFFIX.sub("", title).strip() if title else None


def application_name(obs: Observation) -> str:
    if obs.url:
        host = urlsplit(obs.url).netloc.lower().removeprefix("www.")
        if host in _KNOWN_HOSTS:
            return _KNOWN_HOSTS[host]
        if "mail" in host or "outlook" in host:
            return "Webmail"
        return host
    if obs.process:
        stem = obs.process.lower().removesuffix(".exe")
        for frag, name in _KNOWN_PROCESSES.items():
            if frag in stem:
                return name
        return obs.process.removesuffix(".exe")
    return "Unknown"


def screen_identity(obs: Observation) -> tuple[str, str]:
    """(key used to detect a screen change, human-readable screen name)."""
    title = _clean_title(obs.window_title)
    if obs.url:
        parts = urlsplit(obs.url)
        path = re.sub(r"/\d+(?=/|$)", "/{id}", parts.path.rstrip("/")) or "/"
        if parts.fragment:  # single-page apps route via the fragment (#inbox, #compose)
            path += "#" + parts.fragment.lstrip("!/").split("/")[0]
        return f"url:{parts.netloc}{path}", title or f"{parts.netloc}{path}"
    if title:
        return f"title:{title}", title
    snippet = obs.top_text[:60] or "unknown screen"
    return f"text:{snippet}", snippet


class Structurer:
    def __init__(self, settings: Settings):
        self.s = settings
        self.steps: list[Step] = []
        self.current: Step | None = None

    # -------------------------------------------------------------- steps

    def add(self, obs: Observation) -> Step | None:
        """Feed one non-private observation. Returns the step that just closed, if any."""
        key, screen = screen_identity(obs)
        if self.current and self.current.key == key:
            self.current.t_end = obs.t
            self.current.url = self.current.url or obs.url
            return None
        closed = self.close()
        self.current = Step(t_start=obs.t, t_end=obs.t, application=application_name(obs), screen=screen,
                            url=obs.url, window_title=obs.window_title, key=key)
        return closed

    def close(self) -> Step | None:
        """Close the current step (on screen change, private frame or Stop)."""
        step, self.current = self.current, None
        if step is None:
            return None
        if self.steps and step.duration < self.s.min_step_s and self.steps[-1].key != step.key:
            # too short to be a real step: count its time towards the previous one
            self.steps[-1].t_end = max(self.steps[-1].t_end, step.t_end)
            return None
        if self.steps and self.steps[-1].key == step.key and step.t_start - self.steps[-1].t_end < GAP_S:
            self.steps[-1].t_end = step.t_end
            self.steps[-1].entities.extend(step.entities)
            self.steps[-1].details.update(step.details)
            return self.steps[-1]
        self.steps.append(step)
        return step

    # -------------------------------------------------------------- workflows

    def _channel(self, step: Step) -> str | None:
        name = step.application.lower()
        for frag, channel in self.s.message_apps.items():
            if frag in name:
                return channel
        return None

    def workflows(self) -> list[dict]:
        groups: list[list[Step]] = []
        for step in self.steps:
            channel = self._channel(step)
            if groups and channel:
                current = groups[-1]
                trigger_app = current[0].application if self._channel(current[0]) else None
                left_message_app = any(self._channel(s) is None for s in current)
                gap = step.t_start - current[-1].t_end >= GAP_S
                if left_message_app and (step.application != trigger_app or gap):
                    groups.append([step])
                    continue
            if not groups:
                groups.append([])
            groups[-1].append(step)
        return [self._workflow(g) for g in groups if g]

    def _workflow(self, steps: list[Step]) -> dict:
        first = steps[0]
        channel = self._channel(first)
        work_apps = [s.application for s in steps if self._channel(s) is None]
        main_app = max(set(work_apps), key=work_apps.count) if work_apps else first.application
        trigger = None
        if channel:
            trigger = {"type": channel, "subject": first.screen[:300], "t": round(first.t_start, 1)}
        out_steps = []
        prev_app = None
        for order, s in enumerate(steps, start=1):
            if order == 1 and channel:
                action = "read"
            elif self._channel(s) and order == len(steps):
                action = "reply"
            elif s.application == prev_app:
                action = "navigate"
            else:
                action = "open"
            prev_app = s.application
            application = s.application
            if application == "Unknown" and s.details.get("application"):
                application = s.details["application"]
            screen = s.details.get("screen") or s.screen
            description = s.details.get("description") or f"{action.capitalize()} in {application}: {screen}"
            step = {
                "order": order,
                "t_start": round(s.t_start, 1),
                "t_end": round(max(s.t_end, s.t_start), 1),
                "application": application[:100],
                "screen": screen[:200],
                "action": action,
                "description": description[:500],
            }
            if s.window_title:
                step["window_title"] = s.window_title[:300]
            if s.url:
                step["url"] = s.url[:2000]
            if s.entities:
                unique = {(e["type"], e["value"]): e for e in s.entities}
                step["entities"] = [{"type": t[:50], "value": v[:200]} for t, v in unique][:20]
            out_steps.append(step)
        name = (f"{first.application} request handled in {main_app}" if channel else f"Work in {main_app}")
        return {"name": name[:200], "trigger": trigger, "steps": out_steps}
