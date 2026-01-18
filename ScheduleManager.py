from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional, List
import itertools

@dataclass
class Task:
    id: str
    name: str
    #initial duration on the schedule
    ideal_duration: timedelta
    #% of original the user wants to shrink by when selecting to squeeze
    priority: float  # 0 to 1
    min_duration: timedelta
    location: str
    multitaskable: bool = False
    true_duration: timedelta = field(init=False)
    concurrent_tasks: List[str] = field(default_factory=list)

    #required start and end
    req_start_time: Optional[datetime] = None
    req_end_time: Optional[datetime] = None

    #Window Fields
    window_start: Optional[datetime] = None
    window_end: Optional[datetime] = None

    #actual start time
    scheduled_start: Optional[datetime] = None
    is_active: bool = True  # To handle "dropping" tasks if they don't fit

    #Task splitting fields
    is_splittable: bool = False
    min_session_duration: timedelta = timedelta(minutes=15)

    def __post_init__(self):
        self.true_duration = self.ideal_duration

    @property
    def can_shrink(self) -> bool:
        return self.true_duration > self.min_duration

    def is_within_window(self, start_time: datetime, duration: timedelta) -> bool:
        """Checks if the proposed execution fits in the allowed window."""
        end_time = start_time + duration
        if self.window_start and start_time < self.window_start:
            return False
        if self.window_end and end_time > self.window_end:
            return False
        return True


@dataclass
class Link:
    origin_loc: str
    dest_loc: str
    base_commute: timedelta
    passive_tasks: List[str] = field(default_factory=list)

    #Will later implement a proper map API for calculating commute. For now just use the base value.
    @property
    def total_duration(self) -> timedelta:
        return self.base_commute


class LinkManager:
    """Handles the retrieval of links between locations."""

    def __init__(self):
        #To be replaced by API
        self.defaults = {
            ("Home", "Gym"): timedelta(minutes=15),
            ("Gym", "Uni"): timedelta(minutes=20),
            ("Uni", "Home"): timedelta(minutes=25)
        }

    def get_link(self, origin: str, dest: str) -> Link:
        if origin == dest or origin == "Remote" or dest == "Remote":
            return Link(origin, dest, timedelta(0))

            # 2. Check prototype routes (both directions)
        route = self.defaults.get((origin, dest)) or self.defaults.get((dest, origin))

        # 3. API-READY DEFAULT:
        # If unknown, assume 12 minutes. Later, this is where maps_api.query() goes.
        travel_time = route if route else timedelta(minutes=12)

        return Link(origin, dest, travel_time)


# ScheduleManager.py

class Schedule:
    def __init__(self):
        self.lm = LinkManager()

    def run_optimization(self, tasks, active_task_delay, selected_task_id, day_start):
        if not tasks: return []

        # 1. Sort: Keep Fixed Anchors in place, sort others by priority
        sorted_tasks = sorted(tasks, key=lambda x: (x.req_start_time or datetime.max, -x.priority))

        current_time = day_start
        current_loc = "Home"
        ripple = timedelta(0)
        results = []

        for t in sorted_tasks:
            # Reset conflict state
            t.is_conflict = False

            # Apply travel time
            transit = self.lm.get_link(current_loc, t.location)

            if t.req_start_time:
                t.scheduled_start = t.req_start_time
            else:
                t.scheduled_start = current_time + transit.total_duration + ripple

            if t.id == selected_task_id:
                ripple += active_task_delay
                t.true_duration = t.ideal_duration + active_task_delay
            else:
                t.true_duration = t.ideal_duration

            # Check for window violations (Spatial Conflict)
            if t.window_end and (t.scheduled_start + t.true_duration) > t.window_end:
                t.is_conflict = True

            results.append(t)
            current_time = t.scheduled_start + t.true_duration
            current_loc = t.location if t.location != "Remote" else current_loc

        # 2. Check for "Crushing" (Overlaps)
        for i in range(len(results) - 1):
            if (results[i].scheduled_start + results[i].true_duration) > results[i + 1].scheduled_start:
                results[i].is_conflict = True

        return results

    def apply_local_squeeze(self, tasks, conflict_task_id):
        """
        Identifies tasks before a conflict and shrinks them
        based on priority until the overlap is resolved.
        """
        # Find index of the problematic task
        idx = next((i for i, t in enumerate(tasks) if t.id == conflict_task_id), None)
        if idx is None or idx == 0:
            return tasks

        # Target tasks immediately preceding the conflict that aren't fixed anchors
        candidates = [t for t in tasks[max(0, idx - 2):idx] if not t.req_start_time]

        if not candidates:
            return tasks

        # We aim to resolve a standard 15-30m overlap per click
        shave_secs = 20 * 60

        # Priority-Weighted Squeeze:
        # Lower priority tasks (0.1) shrink much more than high priority (0.9)
        total_weight = sum((1.1 - t.priority) for t in candidates)

        for t in candidates:
            weight = (1.1 - t.priority) / total_weight
            # Ensure we never shrink below the min_duration defined in the sidebar
            max_shrinkable = (t.ideal_duration - t.min_duration).total_seconds()
            reduction = min(max_shrinkable, shave_secs * weight)

            # Apply the reduction to the actual task data
            t.ideal_duration -= timedelta(seconds=reduction)
            t.true_duration = t.ideal_duration

        return tasks

    def apply_split(self, tasks: List[Task], task_id: str) -> List[Task]:
        """Splits a task into two sessions."""
        new_list = []
        for t in tasks:
            if t.id == task_id and t.is_splittable:
                # Part 1: Minimum session
                t.ideal_duration = t.min_session_duration
                new_list.append(t)
                # Part 2: Remainder
                remainder = Task(
                    id=f"{t.id}_part2", name=f"{t.name} (Part 2)",
                    ideal_duration=t.ideal_duration - t.min_session_duration,
                    priority=t.priority, min_duration=t.min_session_duration,
                    location=t.location, is_splittable=False
                )
                new_list.append(remainder)
            else:
                new_list.append(t)
        return new_list