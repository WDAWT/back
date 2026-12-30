"""The numbers of a chart, from what its owner really lifted."""

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from statistics import fmean
from typing import NamedTuple
from uuid import UUID

from src.domain.model.chart import (
    ChartForm,
    ChartSettings,
    Indicator,
    Period,
    Settled,
    Split,
    Step,
    settled,
)
from src.domain.model.exercise import Exercise, LoggedSet, Muscle
from src.domain.model.workout_log import LiftMethod

# More curves than this cannot be told apart.
MAX_CURVES = 6
WEEK = timedelta(days=7)


class Track(NamedTuple):
    """An exercise done with one method, in the workouts that have this name."""

    exercise_id: UUID
    method: LiftMethod
    workout_name: str


@dataclass(frozen=True)
class Trace:
    """That a member has done something, whenever it was."""

    track: Track
    first_on: date
    # Every workout that had this name.
    is_deleted: bool


@dataclass(frozen=True)
class Lift:
    """What one validated workout holds of an exercise with one method."""

    track: Track
    log_id: UUID
    done_on: date
    set_count: int
    # Added up.
    reps: int
    longest: LoggedSet
    # None when every set was done at bodyweight.
    heaviest: LoggedSet | None = None
    strongest: LoggedSet | None = None
    # How many sets have a weight, and their average weight compared with the estimated strength of
    # that day, all methods included.
    weighted_sets: int = 0
    intensity: float = 0


@dataclass(frozen=True)
class Point:
    # The first day of the week or of the month.
    day: date
    value: float
    # The set behind it, when there is only one.
    best: LoggedSet | None = None
    # In %, since the first point that is not 0.
    change: float | None = None


@dataclass(frozen=True)
class Curve:
    # Always the same for the same curve, so that it keeps its color.
    key: str
    # For each indicator, in order. Empty without any weight, for those that need one.
    points: tuple[tuple[Point, ...], ...]
    muscle: Muscle | None = None
    exercise: Exercise | None = None
    # None when it brings several together.
    method: LiftMethod | None = None
    # Whether the exercise was also done with other methods, which this curve leaves out.
    has_other_methods: bool = False
    workout_name: str | None = None


@dataclass(frozen=True)
class MuscleWeek:
    muscle: Muscle
    set_count: int
    # Each week of the period, without the one that has just started. None before the first one.
    usual: float | None
    # From the most sets to the least.
    exercises: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class Week:
    starts_on: date
    # Whether something was done before.
    has_earlier: bool
    # In the order to show them. A muscle of the period that rested that week has 0 set.
    muscles: tuple[MuscleWeek, ...]


@dataclass(frozen=True)
class ChartData:
    settled: Settled
    period: Period
    starts_on: date
    ends_on: date
    # What the owner did of the chosen exercises and muscles, to choose from. The names of the
    # workouts say whether these are deleted.
    methods: tuple[LiftMethod, ...]
    workouts: tuple[tuple[str, bool], ...]
    # Whether something matches the settings, even before the period.
    has_history: bool
    # What is missing from the count of the sets by muscle.
    without_muscle: tuple[Exercise, ...] = ()
    curves: tuple[Curve, ...] = ()
    hidden_curves: int = 0
    week: Week | None = None


@dataclass
class _Group:
    """The lifts of one curve."""

    key: str
    lifts: list[Lift] = field(default_factory=list)


class Drawing:
    """A chart on the training of its owner, as it is today."""

    def __init__(
        self,
        settings: ChartSettings,
        exercises: Mapping[UUID, Exercise],
        traces: Iterable[Trace],
        *,
        today: date,
        page_period: Period,
        week: date | None = None,
    ) -> None:
        self._settings = settings
        # Those of the owner, which contain every exercise of the traces and of the settings.
        self._exercises = exercises
        self._today = today
        self._settled = settled(settings)
        self._period = settings.period or page_period
        self._picked = [trace for trace in traces if self._picks(trace.track.exercise_id)]
        chosen = [trace for trace in self._picked if self._keeps(trace.track)]
        self._tracks = {trace.track for trace in chosen}
        self._first_on = min((trace.first_on for trace in chosen), default=None)
        self._starts_on = self._start()
        this_week = monday_of(today)
        self._week = min(monday_of(week or today), this_week)

    @property
    def needs_since(self) -> date:
        """The first day of the lifts to give to `draw`."""
        if self._settled.form is ChartForm.WEEK:
            return min(self._starts_on, self._week)
        return self._starts_on

    def draw(self, lifts: Iterable[Lift]) -> ChartData:
        """From the oldest lift to the newest."""
        since = self.needs_since
        mine = [lift for lift in lifts if lift.done_on >= since and lift.track in self._tracks]
        by_muscle = self._settled.split is Split.MUSCLE and not self._settings.exercise_ids
        week, curves, hidden = None, [], 0
        if self._settled.form is ChartForm.WEEK:
            week = self._draw_week(mine)
        elif not self._settings.needs_choice:
            groups = self._groups(mine)
            curves = [self._curve(group) for group in groups[:MAX_CURVES]]
            hidden = max(len(groups) - MAX_CURVES, 0)
        return ChartData(
            settled=self._settled,
            period=self._period,
            starts_on=self._starts_on,
            ends_on=self._today,
            methods=self._methods,
            workouts=self._workouts,
            has_history=self._first_on is not None,
            without_muscle=self._without_muscle(mine) if week or by_muscle else (),
            curves=tuple(curves),
            hidden_curves=hidden,
            week=week,
        )

    @property
    def _methods(self) -> tuple[LiftMethod, ...]:
        done = {trace.track.method for trace in self._picked}
        return tuple(method for method in LiftMethod if method in done)

    @property
    def _workouts(self) -> tuple[tuple[str, bool], ...]:
        deleted: dict[str, bool] = {}
        for trace in self._picked:
            name = trace.track.workout_name
            deleted[name] = deleted.get(name, True) and trace.is_deleted
        return tuple(sorted(deleted.items(), key=lambda each: (each[0].lower(), each[0])))

    def _picks(self, exercise_id: UUID) -> bool:
        exercise_ids, muscles = self._settings.exercise_ids, self._settings.muscles
        if not exercise_ids and not muscles:
            return True
        return exercise_id in exercise_ids or self._exercises[exercise_id].muscle in muscles

    def _keeps(self, track: Track) -> bool:
        methods, workouts = self._settings.methods, self._settings.workouts
        return (not methods or track.method in methods) and (
            not workouts or track.workout_name in workouts
        )

    def _start(self) -> date:
        by_month = self._settled.form is not ChartForm.WEEK and self._settled.by is Step.MONTH
        return start_of(self._period, self._today, self._first_on, by_month=by_month)

    def _without_muscle(self, lifts: Iterable[Lift]) -> tuple[Exercise, ...]:
        found = {self._exercises[lift.track.exercise_id] for lift in lifts}
        bare = (each for each in found if each.muscle is None)
        return tuple(sorted(bare, key=lambda each: each.name.lower()))

    # Curves

    def _groups(self, lifts: Iterable[Lift]) -> list[_Group]:
        """In the order to show them, which gives its color to a new curve."""
        found: dict[str, _Group] = {}
        for lift in lifts:
            for key in self._keys(lift.track):
                found.setdefault(key, _Group(key)).lifts.append(lift)
        return sorted(found.values(), key=self._rank)

    def _keys(self, track: Track) -> list[str]:
        """Those of the curves that a lift belongs to."""
        exercise_ids, muscles = self._settings.exercise_ids, self._settings.muscles
        match self._settled.split:
            case Split.METHOD:
                return [f"{track.exercise_id}:{track.method}"]
            case Split.EXERCISE:
                return [f"{track.exercise_id}"]
            case Split.WORKOUT:
                return [f"workout:{track.workout_name}"]
            case Split.ALL:
                return ["all"]
            case Split.MUSCLE:
                muscle = self._exercises[track.exercise_id].muscle
                is_shown = muscle is not None and (not muscles or muscle in muscles)
                keys = [f"muscle:{muscle}"] if is_shown else []
                # An exercise chosen next to some muscles has its own curve too, and so has one
                # without any muscle.
                if track.exercise_id in exercise_ids and (muscles or not is_shown):
                    keys.append(f"{track.exercise_id}")
                return keys

    def _rank(self, group: _Group) -> tuple[int, int, int, str]:
        track, chosen = group.lifts[0].track, self._settings.exercise_ids
        most_done = -len(group.lifts)
        if group.key.startswith("muscle:"):
            return -1, list(Muscle).index(Muscle(group.key.removeprefix("muscle:"))), 0, group.key
        if self._settled.split in {Split.WORKOUT, Split.ALL}:
            return 0, 0, most_done, group.key
        place = chosen.index(track.exercise_id) if track.exercise_id in chosen else len(chosen)
        method = 0
        if self._settled.split is Split.METHOD:
            method = list(LiftMethod).index(track.method)
        name = self._exercises[track.exercise_id].name.lower()
        return place, method, most_done, f"{name}:{group.key}"

    def _curve(self, group: _Group) -> Curve:
        track, split = group.lifts[0].track, self._settled.split
        methods = {lift.track.method for lift in group.lifts}
        method = track.method if split is Split.METHOD else None
        alone = group.lifts
        if method is None and not self._settings.mixes:
            method = _heaviest_method(group.lifts)
            alone = [lift for lift in group.lifts if lift.track.method is method]
        is_exercise = group.key.startswith(str(track.exercise_id))
        return Curve(
            key=group.key,
            points=tuple(
                self._points(indicator, group.lifts if indicator.mixes else alone)
                for indicator in self._settings.indicators
            ),
            muscle=self._exercises[track.exercise_id].muscle
            if group.key.startswith("muscle:")
            else None,
            exercise=self._exercises[track.exercise_id] if is_exercise else None,
            method=method,
            has_other_methods=method is not None and len(methods) > 1,
            workout_name=track.workout_name if split is Split.WORKOUT else None,
        )

    def _points(self, indicator: Indicator, lifts: Iterable[Lift]) -> tuple[Point, ...]:
        by = self._settled.by
        days = defaultdict[date, list[Lift]](list)
        for lift in lifts:
            days[_first_day(lift.done_on, by)].append(lift)
        points = {
            day: Point(day, *measured)
            for day, done in days.items()
            if (measured := _measure(indicator, done)) is not None
        }
        # Only what adds up: a week without a heavy set does not make its weight 0.
        if self._settled.form is ChartForm.LINE and by is not Step.SESSION and indicator.mixes:
            points = self._finished(points, by, fill=indicator is not Indicator.INTENSITY)
        return with_changes([points[day] for day in sorted(points)])

    def _finished(self, points: dict[date, Point], by: Step, *, fill: bool) -> dict[date, Point]:
        """Without the week that has just started, which would look like a fall. A week off is a 0,
        and not a gap.
        """
        is_older = self._first_on is not None and self._first_on < self._starts_on
        day = self._starts_on if is_older else min(points, default=self._starts_on)
        finished, now = {}, _first_day(self._today, by)
        while day < now:
            if day in points:
                finished[day] = points[day]
            elif fill:
                finished[day] = Point(day, 0)
            day = _next(day, by)
        # Better a point too low than an empty chart.
        return finished or points

    # The week, muscle by muscle

    def _draw_week(self, lifts: Sequence[Lift]) -> Week:
        this_week = monday_of(self._today)
        first = this_week if self._first_on is None else monday_of(self._first_on)
        counted_from = max(first, self._starts_on)
        weeks = max((this_week - counted_from) // WEEK, 0)
        near = defaultdict[Muscle, list[Lift]](list)
        for lift in lifts:
            muscle = self._exercises[lift.track.exercise_id].muscle
            if muscle is not None:
                near[muscle].append(lift)

        def row(muscle: Muscle) -> MuscleWeek:
            sets: Counter[str] = Counter()
            usual = 0
            for lift in near[muscle]:
                if self._week <= lift.done_on < self._week + WEEK:
                    sets[self._exercises[lift.track.exercise_id].name] += lift.set_count
                if counted_from <= lift.done_on < this_week:
                    usual += lift.set_count
            return MuscleWeek(
                muscle,
                sets.total(),
                usual / weeks if weeks else None,
                tuple(sorted(sets.items(), key=lambda each: (-each[1], each[0].lower()))),
            )

        shown = set(near) | set(self._settings.muscles)
        return Week(
            starts_on=self._week,
            has_earlier=first < self._week,
            muscles=tuple(row(muscle) for muscle in Muscle if muscle in shown),
        )


def monday_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


def start_of(period: Period, today: date, first_on: date | None, *, by_month: bool) -> date:
    """Always on a Monday, or on the first day of a month, so that the first point is whole.

    `first_on` is the first day with something to show, where a chart of everything starts.
    """
    if period.weeks is None and first_on is not None:
        start = first_on
    else:
        start = monday_of(today) - ((period.weeks or 4) - 1) * WEEK
    return start.replace(day=1) if by_month else monday_of(start)


def estimated_strength(each: LoggedSet) -> float:
    """What could be lifted once, by the formula of Epley.

    It compares two sets of the same exercise, never two exercises. 0 at bodyweight.
    """
    weight = float(each.weight_kg or 0)
    return weight if each.reps == 1 else weight * (30 + each.reps) / 30


def _first_day(day: date, by: Step) -> date:
    match by:
        case Step.SESSION:
            return day
        case Step.WEEK:
            return monday_of(day)
        case Step.MONTH:
            return day.replace(day=1)


def _next(day: date, by: Step) -> date:
    return day + WEEK if by is Step.WEEK else (day + timedelta(days=31)).replace(day=1)


def _measure(indicator: Indicator, lifts: Sequence[Lift]) -> tuple[float, LoggedSet | None] | None:
    """None when it needs a weight and there is none."""
    match indicator:
        case Indicator.HEAVIEST_WEIGHT:
            heaviest = max((x.heaviest for x in lifts if x.heaviest), key=_rank, default=None)
            return None if heaviest is None else (float(heaviest.weight_kg or 0), heaviest)
        case Indicator.ESTIMATED_STRENGTH:
            strongest = max(
                (x.strongest for x in lifts if x.strongest), key=estimated_strength, default=None
            )
            return None if strongest is None else (estimated_strength(strongest), strongest)
        case Indicator.INTENSITY:
            count = sum(lift.weighted_sets for lift in lifts)
            total = sum(lift.intensity * lift.weighted_sets for lift in lifts)
            return (100 * total / count, None) if count else None
        case Indicator.VOLUME:
            return sum(lift.set_count for lift in lifts), None
        case Indicator.BEST_SET_REPS:
            longest = max(
                (lift.longest for lift in lifts), key=lambda x: (x.reps, x.weight_kg or 0)
            )
            return longest.reps, longest
        case Indicator.TOTAL_REPS:
            return sum(lift.reps for lift in lifts), None
        case Indicator.WORKOUTS:
            return len({lift.log_id for lift in lifts}), None


def _heaviest_method(lifts: Iterable[Lift]) -> LiftMethod:
    """The one that a curve follows when it stands for a whole exercise.

    60 kg as a top set, then 42 kg as classic sets, is not a loss of strength.
    """
    done = defaultdict[LiftMethod, list[Lift]](list)
    for lift in lifts:
        done[lift.track.method].append(lift)

    def load(method: LiftMethod) -> tuple[float, float]:
        strengths = [estimated_strength(x.strongest) for x in done[method] if x.strongest]
        # The methods always done at bodyweight come last, then go by their repetitions.
        return fmean(strengths or [0]), fmean(lift.longest.reps for lift in done[method])

    # The first of the two methods if they are equal.
    return max((method for method in LiftMethod if method in done), key=load)


def with_changes[Each: Point](points: Sequence[Each]) -> tuple[Each, ...]:
    """From the oldest to the newest, each with its change since the first one that is not 0."""
    first = next((point.value for point in points if point.value), None)
    if first is None:
        return tuple(points)
    changed, started = [], False
    for point in points:
        started = started or bool(point.value)
        change = (point.value / first - 1) * 100 if started else None
        changed.append(replace(point, change=change))
    return tuple(changed)


def _rank(each: LoggedSet) -> tuple[object, int]:
    return each.rank
