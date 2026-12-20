"""Coaching engine — orchestrates LLM calls for generating coaching insights."""

import asyncio
import json
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from mycoach.clock import current_clock
from mycoach.coaching.context import (
    find_matching_planned_session,
    get_active_routine,
    get_activities_for_week,
    get_activity_with_details,
    get_availability_for_week,
    get_body_summary,
    get_default_availability,
    get_gym_details_for_week,
    get_gym_performance_history,
    get_health_trends,
    get_health_trends_averaged,
    get_last_week_all_activities,
    get_last_week_cardio_performance,
    get_mesocycle_context,
    get_open_this_week,
    get_recent_activities,
    get_similar_activities,
    get_sport_profiles,
    get_today_health,
    get_today_planned_sessions,
    get_week_completion,
)
from mycoach.coaching.email_schemas import (
    CardioPlanV5,
    CardioSessionV5,
    DailyBriefingEmail,
    PostWorkoutEmail,
    WeeklyRecapEmail,
)
from mycoach.coaching.exceptions import (
    InsufficientHealthData,
    NoAvailabilityConfigured,
    PipelineSkip,
)
from mycoach.coaching.life_context import life_context_for, recovery_signals
from mycoach.coaching.llm_client import LLMClient, LLMResponse, get_llm_client
from mycoach.coaching.prompt_builder import (
    Operation,
    bundled_version,
    cardio_plan_variables,
    daily_briefing_variables,
    gym_adjustment_variables,
    post_workout_variables,
    weekly_recap_variables,
)
from mycoach.coaching.prompt_store import PromptStore, ServedPrompt, get_prompt_store
from mycoach.coaching.recovery_data import load_recovery_flags, missing_recovery_data
from mycoach.coaching.response_parser import (
    GymAdjustmentExercise,
    GymAdjustmentResponse,
    parse_response,
)
from mycoach.coaching.resting_hr import RestingHrSummary, load_resting_hr_summary
from mycoach.coaching.sleep_regularity import (
    SleepRegularitySummary,
    load_sleep_regularity_summary,
)
from mycoach.coaching.steps import load_steps_summary
from mycoach.coaching.strength_minutes import StrengthMinutesSummary, load_strength_minutes
from mycoach.coaching.strict_schema import ResponseSchema, response_schema
from mycoach.coaching.vitals_check import VitalsCheck, load_vitals_check
from mycoach.coaching.vo2max import Vo2maxSummary, load_vo2max_summary
from mycoach.coaching.week_completion import WeekCompletion
from mycoach.coaching.zone2 import Zone2Summary, load_zone2_summary
from mycoach.config import get_settings
from mycoach.models.availability import WeeklyAvailability
from mycoach.models.coaching import CoachingInsight, InsightType
from mycoach.models.plan import PlannedSession, SessionIntent, Track, WeeklyPlan
from mycoach.models.routine import planned_sets
from mycoach.observability.scores import Score, ScoreSink, score_sink_for, score_timestamp
from mycoach.observability.trace_ids import trace_id, weekly_plan_seed
from mycoach.observability.tracing import (
    GenerationStart,
    RunSpec,
    Tracer,
    daily_briefing_run,
    get_tracer,
    post_workout_run,
    weekly_plan_run,
    weekly_recap_run,
)
from mycoach.plan_linking import link_activity_to_planned_session

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


@dataclass
class Generation(Generic[T]):
    """Outcome of one coaching generation (or of a single attempt within it).

    ``parsed`` is ``None`` when the generation failed; ``error`` then says why
    and ``exception`` is what was raised (a typed provider error, or the parse
    error), kept so callers can tell failures apart.
    ``response`` is the last LLM response received, if any. ``retried`` and
    ``truncated`` say whether a second attempt was made and whether any
    attempt's response hit the token limit.
    """

    response: LLMResponse | None
    parsed: T | None
    error: str | None
    exception: BaseException | None = None
    retried: bool = False
    truncated: bool = False


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _truncated(response: LLMResponse | None) -> bool:
    return response is not None and response.stop_reason == "max_tokens"


ModelTier = Literal["daily", "weekly"]


@dataclass(frozen=True)
class OperationSpec(Generic[T]):
    """How production calls the LLM for one operation.

    The response model it parses, the model tier, the token budget, and
    whether a failed generation falls back to a default (a gym slot keeps the
    routine), which is scored as ``fallback_used``. Shared with the evals
    harness, so an experiment calls the LLM exactly as production does.

    ``coach_notes`` marks an operation on the structured-output contract
    (prompt v5): its ``response_model`` holds Coach notes
    (``coaching/email_schemas.py``), the provider is sent the model's strict
    schema, and a generation that still fails validation after its retry
    sends the email without Coach notes, scored as ``notes_fallback``.
    """

    operation: Operation
    response_model: type[T]
    model_tier: ModelTier = "daily"
    max_tokens: int = 4096
    falls_back: bool = False
    coach_notes: bool = False

    def model(self, llm: LLMClient) -> str:
        return llm.weekly_model if self.model_tier == "weekly" else llm.daily_model

    def response_schema(self) -> ResponseSchema | None:
        """The strict schema sent to the provider; only for Coach notes."""
        if not self.coach_notes:
            return None
        return response_schema(self.operation.value, self.response_model)


DAILY_BRIEFING = OperationSpec(Operation.DAILY_BRIEFING, DailyBriefingEmail, coach_notes=True)
GYM_ADJUSTMENT = OperationSpec(
    Operation.GYM_ADJUSTMENT, GymAdjustmentResponse, max_tokens=8192, falls_back=True
)
CARDIO_PLAN = OperationSpec(
    Operation.CARDIO_PLAN, CardioPlanV5, model_tier="weekly", max_tokens=8192, coach_notes=True
)
POST_WORKOUT = OperationSpec(Operation.POST_WORKOUT, PostWorkoutEmail, coach_notes=True)
WEEKLY_RECAP = OperationSpec(
    Operation.WEEKLY_RECAP, WeeklyRecapEmail, max_tokens=8192, coach_notes=True
)

OPERATION_SPECS: Mapping[Operation, OperationSpec[Any]] = {
    spec.operation: spec
    for spec in (DAILY_BRIEFING, GYM_ADJUSTMENT, CARDIO_PLAN, POST_WORKOUT, WEEKLY_RECAP)
}


def notes_fall_back(generation: Generation[Any]) -> bool:
    """Whether a Coach notes generation leaves its email without Coach notes.

    Only an answer that came back and failed validation (after its retry) does:
    a provider failure has no answer at all and fails the run as before.
    """
    return generation.parsed is None and generation.response is not None


def code_checks(
    generation: Generation[Any], *, falls_back: bool = False, coach_notes: bool = False
) -> list[tuple[str, bool]]:
    """The code-check scores of one generation, as (name, value) pairs.

    The checks observe values the run already computed and never steer it.
    Every generation emits them, a provider failure included: with no answer,
    ``parse_ok`` and ``needed_retry`` are false (a provider failure is never
    retried) and ``truncated`` is whether the failure was a truncation (no
    provider raises one today; a truncated answer comes back as a response).
    ``fallback_used`` is added when the operation ``falls_back`` (gym slots),
    ``notes_fallback`` when it writes ``coach_notes`` (prompt v5).
    Production scores and the evals harness both come from here.
    """
    checks: list[tuple[str, bool]] = [
        ("parse_ok", generation.parsed is not None),
        ("needed_retry", generation.retried),
        ("truncated", generation.truncated),
    ]
    if falls_back:
        checks.append(("fallback_used", generation.parsed is None))
    if coach_notes:
        checks.append(("notes_fallback", notes_fall_back(generation)))
    return checks


def cardio_session_details(session: CardioSessionV5) -> str:
    """A v5 cardio session's ``PlannedSession.details``: its Blocks and foot (#243).

    The Blocks replace the v4 free-text ``description``; the session's focus is
    stored as its ``notes``.
    """
    return json.dumps(
        {"blocks": [b.model_dump() for b in session.blocks], "foot": session.foot},
        ensure_ascii=False,
    )


class CoachingEngine:
    """Orchestrates coaching insight generation."""

    def __init__(
        self,
        llm_client: LLMClient | None = None,
        tracer: Tracer | None = None,
        clock: Callable[[], datetime] = _utc_now,
        scores: ScoreSink | None = None,
        prompts: PromptStore | None = None,
    ) -> None:
        self._llm = llm_client or get_llm_client()
        self._tracer = tracer or get_tracer()
        self._prompts = prompts or get_prompt_store()
        # Stamps the trace seed of a forced regeneration and the code-check scores.
        self._clock = clock
        self._scores = scores or score_sink_for(self._tracer)

    @property
    def _provider(self) -> str:
        """The provider name recorded on each generation."""
        return self._llm.provider_name

    @staticmethod
    async def _vo2max_summary(
        session: AsyncSession, user_id: int, today: date
    ) -> Vo2maxSummary | None:
        """The 8-week VO2max summary, or None (logged) if it can't be read: the trend
        is context for the coach, not a reason to miss the briefing (#200)."""
        try:
            return await load_vo2max_summary(session, user_id, today)
        except Exception:
            logger.exception("Could not read VO2max for the daily briefing")
            return None

    @staticmethod
    async def _resting_hr_summary(
        session: AsyncSession, user_id: int, today: date
    ) -> RestingHrSummary | None:
        """The resting HR 7-day summary, or None (logged) if it can't be read: the line
        and the ramp-back signal are left out, the briefing still goes out (#201)."""
        try:
            return await load_resting_hr_summary(session, user_id, today)
        except Exception:
            logger.exception("Could not read resting HR for the daily briefing")
            return None

    @staticmethod
    async def _sleep_regularity_summary(
        session: AsyncSession, user_id: int, today: date
    ) -> SleepRegularitySummary | None:
        """The 7-night sleep regularity summary, or None (logged) if it can't be read: the
        prompt says regularity can't be judged, the briefing still goes out (#202)."""
        try:
            return await load_sleep_regularity_summary(session, user_id, today)
        except Exception:
            logger.exception("Could not read sleep regularity for the daily briefing")
            return None

    @staticmethod
    async def _zone2_summary(
        session: AsyncSession, user_id: int, today: date
    ) -> Zone2Summary | None:
        """This week's Zone 2 minutes against the target, or None (logged) if they can't be
        read: the prompt says to infer nothing, the briefing still goes out (#203)."""
        try:
            return await load_zone2_summary(
                session, user_id, today, target=get_settings().zone2_weekly_target_minutes
            )
        except Exception:
            logger.exception("Could not read Zone 2 minutes for the daily briefing")
            return None

    @staticmethod
    async def _strength_minutes(
        session: AsyncSession, user_id: int, week_start: date
    ) -> StrengthMinutesSummary | None:
        """The week's strength minutes, or None (logged) if they can't be read: the flag is
        then unknown and the recap still goes out (#320)."""
        try:
            return await load_strength_minutes(session, user_id, week_start)
        except Exception:
            logger.exception("Could not read strength minutes for the weekly recap")
            return None

    @staticmethod
    async def _vitals_check(session: AsyncSession, user_id: int, today: date) -> VitalsCheck | None:
        """Today's Vitals check, or None (logged) if it can't be read: the prompt says to
        infer nothing, the briefing still goes out (#319)."""
        try:
            return await load_vitals_check(session, user_id, today)
        except Exception:
            logger.exception("Could not read the Vitals check for the daily briefing")
            return None

    async def generate_daily_briefing(
        self,
        session: AsyncSession,
        user_id: int,
        today: date | None = None,
        force: bool = False,
    ) -> CoachingInsight:
        """Generate a daily coaching briefing.

        Gathers context from DB, calls the LLM, validates the response,
        stores the result as a CoachingInsight, and logs the prompt.

        Returns the saved CoachingInsight. ``today`` defaults to the athlete's day on
        their clock (home, or a trip's time zone: #288; the container runs on UTC).
        """
        today = today or current_clock().today(self._clock())

        # Check for existing briefing today
        existing = await session.execute(
            select(CoachingInsight).where(
                CoachingInsight.user_id == user_id,
                CoachingInsight.insight_date == today,
                CoachingInsight.insight_type == InsightType.DAILY_BRIEFING,
            )
        )
        replaced = False
        if existing.scalar_one_or_none() is not None:
            if force:
                replaced = True
                await session.execute(
                    delete(CoachingInsight).where(
                        CoachingInsight.user_id == user_id,
                        CoachingInsight.insight_date == today,
                        CoachingInsight.insight_type == InsightType.DAILY_BRIEFING,
                    )
                )
            else:
                raise PipelineSkip(f"Daily briefing already exists for {today}")

        # Gather context
        health_today = await get_today_health(session, user_id, today)

        # The empty-data guard lives here, not in the scheduler job, so cron,
        # retry loop and dashboard button cannot drift apart on what counts as
        # a day worth briefing about. ``force`` remains the explicit escape
        # hatch, as it is for the already-exists check above.
        if not force:
            missing = missing_recovery_data(health_today)
            if missing is not None:
                raise InsufficientHealthData(missing)

        health_trends = await get_health_trends(session, user_id, days=3, today=today)
        flags = await load_recovery_flags(session, user_id, health_today, today)
        recent_activities = await get_recent_activities(session, user_id, days=3, today=today)
        planned_sessions = await get_today_planned_sessions(session, user_id, today)
        open_this_week = await get_open_this_week(session, user_id, today)
        steps = await load_steps_summary(
            session, user_id, today, target=get_settings().steps_daily_target
        )
        body = await get_body_summary(session, user_id, now=self._clock())
        vo2max = await self._vo2max_summary(session, user_id, today)
        resting_hr = await self._resting_hr_summary(session, user_id, today)
        sleep_regularity = await self._sleep_regularity_summary(session, user_id, today)
        zone2 = await self._zone2_summary(session, user_id, today)
        # Illness and ramp-back (#220); recovery data may only extend a ramp-back.
        life = await life_context_for(
            session,
            user_id,
            today,
            today,
            today=today,
            recovery=recovery_signals(health_today, resting_hr),
        )

        # Build prompts
        variables = daily_briefing_variables(
            health_today=health_today,
            health_trends=health_trends,
            recent_activities=recent_activities,
            planned_workout=planned_sessions if planned_sessions else None,
            steps=steps,
            body=body,
            open_this_week=open_this_week,
            life_context=life,
            vo2max=vo2max,
            resting_hr=resting_hr,
            sleep_regularity=sleep_regularity,
            zone2=zone2,
            recovery_flags=flags,
            vitals=await self._vitals_check(session, user_id, today),
        )
        prompt = await self._serve(Operation.DAILY_BRIEFING, variables)

        now = self._clock()
        run = daily_briefing_run(user_id, today, regenerated_at=now if replaced else None)
        # No valid Coach notes after the retry: stored as ``null``, the email
        # still goes out with its code blocks (#241).
        parsed = await self._generate_coach_notes(
            DAILY_BRIEFING,
            run,
            prompt=prompt,
            variables=variables,
            now=now,
            what="daily briefing",
        )

        return await self._store_insight(
            session, user_id, InsightType.DAILY_BRIEFING, today, parsed, prompt
        )

    async def _generate_insight(
        self,
        spec: OperationSpec[T],
        run: RunSpec,
        *,
        prompt: ServedPrompt,
        variables: Mapping[str, str],
        now: datetime,
        what: str,
    ) -> T:
        """An insight run's one generation, traced and scored on ``run``'s trace.

        Returns the parsed answer. On failure ``RuntimeError`` names ``what`` failed.
        """
        parsed = await self._generate_coach_notes(
            spec, run, prompt=prompt, variables=variables, now=now, what=what
        )
        if parsed is None:  # only a Coach notes spec returns None
            raise RuntimeError(f"Failed to generate {what}: no Coach notes")
        return parsed

    async def _generate_coach_notes(
        self,
        spec: OperationSpec[T],
        run: RunSpec,
        *,
        prompt: ServedPrompt,
        variables: Mapping[str, str],
        now: datetime,
        what: str,
    ) -> T | None:
        """``_generate_insight`` for an operation that may go out without Coach notes.

        When ``spec.coach_notes`` and the answer still fails validation after its
        retry, returns ``None`` (scored ``notes_fallback``): the email is sent with
        its code-rendered blocks only. A provider failure still raises.
        """
        with self._tracer.run(run):
            generation = await self.generate(spec, prompt=prompt, variables=variables)
            self._score_code_checks(run, generation, spec, at=score_timestamp(run.about, now))
            if generation.parsed is None:
                if spec.coach_notes and notes_fall_back(generation):
                    logger.warning(
                        "%s: no valid Coach notes after the retry (%s); sending without them",
                        what,
                        generation.error,
                    )
                    return None
                raise RuntimeError(f"Failed to generate {what}: {generation.error}")
            return generation.parsed

    async def _store_insight(
        self,
        session: AsyncSession,
        user_id: int,
        insight_type: InsightType,
        insight_date: date,
        parsed: BaseModel | None,
        prompt: ServedPrompt,
        *,
        activity_external_id: str | None = None,
        revision: int = 1,
        source_event_id: str | None = None,
    ) -> CoachingInsight:
        """Commit the insight a run produced, recording the prompt that made it.

        ``parsed`` is ``None`` for a Coach notes fallback: the content is JSON
        ``null``, so the insight exists (its email went out) without notes.
        """
        insight = CoachingInsight(
            user_id=user_id,
            insight_date=insight_date,
            insight_type=insight_type,
            content=parsed.model_dump_json() if parsed is not None else "null",
            prompt_version=prompt.artifact_version,
            activity_external_id=activity_external_id,
            revision=revision,
            source_event_id=source_event_id,
        )
        session.add(insight)
        await session.commit()
        await session.refresh(insight)
        return insight

    async def _serve(self, operation: Operation, variables: Mapping[str, str]) -> ServedPrompt:
        """The operation's prompt, compiled. Off the event loop: a cache miss
        fetches from Langfuse synchronously."""
        return await asyncio.to_thread(self._prompts.serve, operation, variables)

    def _score_code_checks(
        self,
        run: RunSpec,
        generation: Generation[T],
        spec: OperationSpec[T],
        *,
        at: datetime,
        qualifier: str | None = None,
        metadata: Mapping[str, object] | None = None,
    ) -> None:
        """Emit the code-check scores of one generation on the run's trace.

        ``qualifier`` tells apart several generations on one trace.
        """
        meta = {"operation": spec.operation.value, **(metadata or {})}
        checks = code_checks(generation, falls_back=spec.falls_back, coach_notes=spec.coach_notes)
        for name, value in checks:
            self._scores.emit(
                Score.boolean(
                    run.trace_id, name, value, timestamp=at, qualifier=qualifier, metadata=meta
                )
            )

    def _score_plan_completion(self, completion: WeekCompletion | None, *, at: datetime) -> None:
        """Emit ``plan_sessions_completed_ratio`` on the recapped week's plan trace.

        A skipped session never reaches prescription fulfillment, so only the
        recap, looking back at the whole week, can count it against the plan.
        No plan, or a plan with no sessions, has no ratio.
        """
        if not completion or not completion["total_sessions"]:
            return
        completed = completion["completed_sessions"]
        planned = completion["total_sessions"]  # excused sessions are already out (#220)
        metadata: dict[str, Any] = {
            "operation": "weekly_recap",
            "completed_sessions": completed,
            "planned_sessions": planned,
            # Already in completed_sessions: the ratio is completion (#217).
            "substituted_sessions": completion["substituted_sessions"],
            # Also in completed_sessions: substitutions on a trip (#221).
            "adapted_sessions": completion["adapted_sessions"],
        }
        if completion.get("excused_sessions"):
            metadata["excused_sessions"] = completion["excused_sessions"]
        self._scores.emit(
            Score.numeric(
                trace_id(weekly_plan_seed(completion["plan_id"])),
                "plan_sessions_completed_ratio",
                completed / planned,
                timestamp=at,
                metadata=metadata,
            )
        )

    async def _call_llm(
        self,
        *,
        system: str,
        user_message: str,
        model: str,
        max_tokens: int = 4096,
        response_schema: ResponseSchema | None = None,
    ) -> LLMResponse:
        """Run the synchronous provider call on a worker thread.

        A provider call can take a minute or more (the Claude Code CLI), and
        the manual generate routes await the engine on the web server's event
        loop. Calling the provider inline would freeze every other request,
        the health check included, until it returned.
        """
        return await asyncio.to_thread(
            self._llm.call,
            system=system,
            user_message=user_message,
            model=model,
            max_tokens=max_tokens,
            response_schema=response_schema,
        )

    async def generate(
        self,
        spec: OperationSpec[T],
        *,
        prompt: ServedPrompt,
        variables: Mapping[str, str],
        metadata: Mapping[str, object] | None = None,
    ) -> Generation[T]:
        """Call the LLM with a compiled prompt and parse the answer; no database.

        Uses the operation's model tier and token budget, and retries once on
        a parse failure (doubling the token budget when the first response
        was truncated and telling the model what was wrong). The retry's text
        slots that still run past their limit are trimmed to fit
        (``parse_response(trim_overlong=True)``) rather than failing it. Each attempt runs
        through ``_attempt``, which records it as its own generation in the
        current trace; ``variables`` (the prompt's variable map) is that
        generation's input, and ``prompt`` (the compiled messages and where
        they came from) is linked to it. ``metadata`` is recorded on every
        attempt's generation (a gym slot's ``qualifier``, which its scores
        reference). The evals harness calls this too.

        Never raises for an LLM or parse failure: the caller reads
        ``Generation.parsed`` (``None`` on failure) and ``Generation.error``.
        """
        user_message = prompt.user
        result = await self._attempt(
            spec,
            attempt=1,
            prompt=prompt,
            user_message=user_message,
            variables=variables,
            max_tokens=spec.max_tokens,
            metadata=metadata,
        )

        # A provider failure (no response at all) is not retried: only a
        # response that came back but did not parse earns a second attempt.
        if result.parsed is None and result.response is not None:
            first_error = result.error
            retry_tokens = spec.max_tokens
            if result.response.stop_reason == "max_tokens":
                retry_tokens = spec.max_tokens * 2
                logger.warning(
                    "Response truncated (stop_reason=max_tokens, used %d tokens). "
                    "Retrying with max_tokens=%d",
                    result.response.output_tokens,
                    retry_tokens,
                )
            retry = await self._attempt(
                spec,
                attempt=2,
                prompt=prompt,
                user_message=(
                    user_message
                    + "\n\nIMPORTANT: Respond ONLY with valid JSON. "
                    + f"Your previous response had this error: {first_error}"
                ),
                variables=variables,
                max_tokens=retry_tokens,
                previous_error=first_error,
                metadata=metadata,
            )
            result = Generation(
                response=retry.response or result.response,
                parsed=retry.parsed,
                error=None if retry.parsed is not None else f"Retry also failed: {retry.error}",
                exception=retry.exception,
                retried=True,
                truncated=_truncated(result.response) or _truncated(retry.response),
            )
        elif result.response is not None:
            result.truncated = _truncated(result.response)

        return result

    async def _attempt(
        self,
        spec: OperationSpec[T],
        *,
        attempt: int,
        prompt: ServedPrompt,
        user_message: str,
        variables: Mapping[str, str],
        max_tokens: int,
        previous_error: str | None = None,
        metadata: Mapping[str, object] | None = None,
    ) -> Generation[T]:
        """One call-and-parse attempt of ``spec``'s operation, recorded as one generation.

        ``attempt`` is 1 for the first try, 2 for the retry; a retry carries
        the parse error of the attempt it follows as ``previous_error`` and
        may raise ``max_tokens`` above the spec's budget. The generation is
        opened and ended here, on the event loop, so the provider's worker
        thread never touches the tracer.
        """
        operation = spec.operation.value
        model = spec.model(self._llm)
        traced = self._tracer.generation(
            GenerationStart(
                operation=operation,
                attempt=attempt,
                provider=self._provider,
                model=model,
                max_tokens=max_tokens,
                input=variables,
                previous_error=previous_error,
                metadata={
                    **(metadata or {}),
                    "prompt_source": prompt.source,
                    "prompt_version": prompt.artifact_version,
                },
                prompt=prompt.link,
            )
        )
        response: LLMResponse | None = None
        try:
            response = await self._call_llm(
                system=prompt.system,
                user_message=user_message,
                model=model,
                max_tokens=max_tokens,
                response_schema=spec.response_schema(),
            )
            # The retry is the last chance before the notes fallback: text slots
            # that still run a little long are trimmed to fit, not thrown away.
            parsed = parse_response(
                response.content, spec.response_model, trim_overlong=attempt > 1
            )
        except Exception as e:
            logger.error("%s attempt %d failed: %s", operation, attempt, e)
            traced.failed(error=str(e), exception=e, response=response)
            return Generation(response=response, parsed=None, error=str(e), exception=e)
        traced.succeeded(response)
        return Generation(response=response, parsed=parsed, error=None)

    async def _materialize_availability(
        self, session: AsyncSession, user_id: int, week_start: date
    ) -> str:
        """Ensure ``week_start`` has availability rows, materializing from the
        standing default schedule if none were declared.

        This is the single seam every weekly-plan generation path passes
        through, so the scheduled run and manual regenerate can't disagree
        about what the week's availability is. Returns ``"declared"`` if the
        week already had rows, ``"default"`` if rows were copied in from
        ``DefaultAvailability``. Raises ``NoAvailabilityConfigured`` if the
        week has no rows and the default is also empty — nothing is written
        in that case.
        """
        existing = await session.execute(
            select(WeeklyAvailability.id).where(
                WeeklyAvailability.user_id == user_id,
                WeeklyAvailability.week_start == week_start,
            )
        )
        if existing.first() is not None:
            return "declared"

        default_slots = await get_default_availability(session, user_id)
        if not default_slots:
            raise NoAvailabilityConfigured(f"No availability configured for week of {week_start}")

        for slot in default_slots:
            session.add(
                WeeklyAvailability(
                    user_id=user_id,
                    week_start=week_start,
                    day_of_week=slot.day_of_week,
                    sport=slot.sport,
                )
            )
        await session.flush()
        return "default"

    async def generate_weekly_plan(
        self,
        session: AsyncSession,
        user_id: int,
        week_start: date,
        force: bool = False,
    ) -> WeeklyPlan:
        """Generate a weekly training plan using two-track system.

        Track 1 (Gym): Uses the user's fixed routine, LLM adjusts weights/RPE only.
        Track 2 (Cardio): LLM designs progressive swimming/running sessions from goals.

        Falls back to all-cardio if no routine is defined.
        """
        if week_start.weekday() != 0:
            raise ValueError("week_start must be a Monday")

        # Check for existing active plan for this week
        existing = await session.execute(
            select(WeeklyPlan).where(
                WeeklyPlan.user_id == user_id,
                WeeklyPlan.week_start == week_start,
                WeeklyPlan.status == "active",
            )
        )
        existing_plan = existing.scalar_one_or_none()
        if existing_plan is not None:
            if force:
                await session.execute(
                    delete(PlannedSession).where(PlannedSession.plan_id == existing_plan.id)
                )
                await session.delete(existing_plan)
                await session.flush()
            else:
                raise PipelineSkip(f"Active plan already exists for week of {week_start}")

        # 1. Gather shared context
        availability_source = await self._materialize_availability(session, user_id, week_start)
        availability = await get_availability_for_week(session, user_id, week_start)
        logger.info(
            "Availability for week %s: %s",
            week_start,
            [(s["day_name"], s["sport"]) for s in availability],
        )

        health_trends_avg = await get_health_trends_averaged(
            session, user_id, days=7, today=week_start
        )
        mesocycle_ctx = await get_mesocycle_context(session, user_id)

        # 2. Fetch routine + sport profiles + last week's full training log
        routine = await get_active_routine(session, user_id)
        sport_profiles = await get_sport_profiles(session, user_id)
        last_week_activities = await get_last_week_all_activities(session, user_id, week_start)
        # An open illness or a ramp-back as the plan is written (#220): a lighter week.
        # Trips entered in advance for the plan week too (#221), to plan around.
        # The plan is never regenerated mid-week when an episode opens later.
        plan_day = current_clock().today(self._clock())
        life = await life_context_for(
            session,
            user_id,
            min(plan_day, week_start),
            max(plan_day, week_start + timedelta(days=6)),
            today=plan_day,
        )

        # 3. Split slots by user-assigned sport
        gym_slots = [s for s in availability if s.get("sport") == "gym"]
        cardio_slots = [s for s in availability if s.get("sport") != "gym"]

        routine_days = routine["days"] if routine else []
        sorted_routine_days = sorted(routine_days, key=lambda d: d.get("order_index", 0))

        # Create the plan record
        plan = WeeklyPlan(
            user_id=user_id,
            week_start=week_start,
            # The legacy column keeps the bare template version; the prompt
            # actually served is recorded per track (gym_prompt_version, ...).
            prompt_version=bundled_version(Operation.CARDIO_PLAN),
            status="active",
            availability_source=availability_source,
        )
        session.add(plan)
        await session.flush()

        all_raw_outputs: list[str] = []
        summaries: list[str] = []

        # One trace for the whole plan: a generation per gym slot plus the
        # cardio generation. plan.id exists now, after the flush above.
        run = weekly_plan_run(plan.id, user_id, week_start)
        scored_at = score_timestamp(run.about, self._clock())
        with self._tracer.run(run):
            # 4. GYM TRACK — one LLM call per gym slot (cycle routine days if needed).
            # Each slot adds exactly one gym PlannedSession, in slot order:
            # plan_linking._gym_slot recovers the slot index from that order.
            for i, slot in enumerate(gym_slots):
                if not sorted_routine_days:
                    logger.warning(
                        "No routine days defined, skipping gym slot day %d",
                        slot["day_of_week"],
                    )
                    continue
                routine_day = sorted_routine_days[i % len(sorted_routine_days)]

                variables = gym_adjustment_variables(
                    routine_day_name=routine_day["name"],
                    routine_exercises=routine_day["exercises"],
                    health_trends=health_trends_avg,
                    last_week_activities=last_week_activities,
                    mesocycle_context=mesocycle_ctx,
                    sport_profiles=sport_profiles,
                    life_context=life,
                )
                prompt = await self._serve(Operation.GYM_ADJUSTMENT, variables)
                plan.gym_prompt_version = prompt.artifact_version

                # The slot's qualifier ties its generations (the retry
                # included) to its code-check and adherence scores.
                qualifier = f"gym_adjustment:{i}"
                gym = await self.generate(
                    GYM_ADJUSTMENT,
                    prompt=prompt,
                    variables=variables,
                    metadata={"qualifier": qualifier, "day_of_week": slot["day_of_week"]},
                )

                self._score_code_checks(
                    run,
                    gym,
                    GYM_ADJUSTMENT,
                    at=scored_at,
                    qualifier=qualifier,
                    metadata={"day_of_week": slot["day_of_week"]},
                )

                if gym.response and gym.response.content:
                    all_raw_outputs.append(gym.response.content)

                if gym.parsed is not None:
                    parsed = gym.parsed
                    # Build from the routine so a hallucinated response can never
                    # invent a prescribed exercise. Names remain display labels;
                    # the echoed catalogue id is the only matching key.
                    exercises_detail = []
                    known_ids = {
                        ex["exercise_id"]
                        for ex in routine_day["exercises"]
                        if ex.get("exercise_id") is not None
                    }
                    adjustments: dict[str, GymAdjustmentExercise] = {}
                    for adjustment in parsed.exercises:
                        if (
                            adjustment.exercise_id is None
                            or adjustment.exercise_id not in known_ids
                        ):
                            logger.warning(
                                "Ignoring gym adjustment for unknown exercise_id %r",
                                adjustment.exercise_id,
                            )
                            continue
                        adjustments.setdefault(adjustment.exercise_id, adjustment)

                    for routine_ex in routine_day["exercises"]:
                        ex = adjustments.get(routine_ex.get("exercise_id"))
                        exercises_detail.append(
                            {
                                "exercise_id": routine_ex.get("exercise_id"),
                                "name": routine_ex["exercise_name"],
                                "target_weight_kg": ex.target_weight_kg if ex else None,
                                **planned_sets(routine_ex["sets"]),
                                "reps": routine_ex["rep_range"],
                                "rpe": ex.target_rpe if ex else None,
                                "rest_seconds": ex.rest_seconds if ex else None,
                                "adjustment_rationale": ex.adjustment_rationale if ex else None,
                                "notes": ex.notes if ex else routine_ex.get("notes"),
                                "superset_group": routine_ex.get("superset_group"),
                            }
                        )

                    details = {"exercises": exercises_detail}
                    planned = PlannedSession(
                        plan_id=plan.id,
                        day_of_week=slot["day_of_week"],
                        sport="gym",
                        title=routine_day["name"],
                        duration_minutes=parsed.estimated_duration_minutes,
                        details=json.dumps(details),
                        notes=parsed.session_notes,
                        track=Track.GYM,
                        intent=SessionIntent.STRENGTH,
                    )
                    session.add(planned)
                else:
                    logger.warning(
                        "Gym adjustment failed for %s, creating session from routine only",
                        routine_day["name"],
                    )
                    exercises_detail = [
                        {
                            "exercise_id": ex.get("exercise_id"),
                            "name": ex["exercise_name"],
                            **planned_sets(ex["sets"]),
                            "reps": ex["rep_range"],
                            "notes": ex.get("notes"),
                            "superset_group": ex.get("superset_group"),
                        }
                        for ex in routine_day["exercises"]
                    ]
                    planned = PlannedSession(
                        plan_id=plan.id,
                        day_of_week=slot["day_of_week"],
                        sport="gym",
                        title=routine_day["name"],
                        duration_minutes=None,
                        details=json.dumps({"exercises": exercises_detail}),
                        notes="LLM adjustment failed — using base routine.",
                        track=Track.GYM,
                        intent=SessionIntent.STRENGTH,
                        generation_error=gym.error or "gym adjustment failed",
                    )
                    session.add(planned)

            # 5. CARDIO TRACK — single LLM call (weekly model, creative task)
            if cardio_slots:
                last_cardio = await get_last_week_cardio_performance(session, user_id, week_start)
                health_trends_list = await get_health_trends(
                    session, user_id, days=7, today=week_start
                )

                variables = cardio_plan_variables(
                    cardio_slots=cardio_slots,
                    last_week_cardio=last_cardio,
                    health_trends=health_trends_list,
                    mesocycle_context=mesocycle_ctx,
                    sport_profiles=sport_profiles,
                    life_context=life,
                )
                prompt = await self._serve(Operation.CARDIO_PLAN, variables)
                plan.cardio_prompt_version = prompt.artifact_version

                cardio = await self.generate(
                    CARDIO_PLAN,
                    prompt=prompt,
                    variables=variables,
                    metadata={"qualifier": "cardio_plan"},
                )

                self._score_code_checks(
                    run, cardio, CARDIO_PLAN, at=scored_at, qualifier="cardio_plan"
                )

                if cardio.response and cardio.response.content:
                    all_raw_outputs.append(cardio.response.content)

                if cardio.parsed is not None:
                    cardio_plan = cardio.parsed
                    summaries.append(cardio_plan.focus)
                    plan.coach_notes = cardio_plan.plan_notes().model_dump_json()
                    # Match LLM sessions to slots by sport — don't trust LLM's day_of_week
                    # Group LLM sessions by sport for matching
                    llm_by_sport: dict[str, list] = {}
                    for s in cardio_plan.sessions:
                        llm_by_sport.setdefault(s.sport, []).append(s)

                    for slot in cardio_slots:
                        sport = slot["sport"]
                        candidates = llm_by_sport.get(sport, [])
                        if candidates:
                            s = candidates.pop(0)
                            if s.day_of_week != slot["day_of_week"]:
                                logger.warning(
                                    "LLM returned day_of_week=%d for %s, slot is day %d"
                                    " — using slot",
                                    s.day_of_week,
                                    sport,
                                    slot["day_of_week"],
                                )
                            planned = PlannedSession(
                                plan_id=plan.id,
                                day_of_week=slot["day_of_week"],
                                sport=sport,
                                title=s.title,
                                duration_minutes=s.duration_minutes,
                                details=cardio_session_details(s),
                                notes=s.focus,
                                track=Track.CARDIO,
                                intent=s.intent,
                            )
                        else:
                            logger.warning(
                                "No LLM session for %s on day %d — creating placeholder",
                                sport,
                                slot["day_of_week"],
                            )
                            planned = PlannedSession(
                                plan_id=plan.id,
                                day_of_week=slot["day_of_week"],
                                sport=sport,
                                title=f"{sport.capitalize()} Session",
                                duration_minutes=None,
                                notes="LLM did not generate a session for this slot.",
                                track=Track.CARDIO,
                                generation_error=f"cardio plan had no {sport} session",
                            )
                        session.add(planned)
                else:
                    logger.error("Cardio plan generation failed: %s", cardio.error)
                    # Create placeholder sessions
                    for slot in cardio_slots:
                        planned = PlannedSession(
                            plan_id=plan.id,
                            day_of_week=slot["day_of_week"],
                            sport=slot["sport"],
                            title=f"{slot['sport'].capitalize()} Session (plan generation failed)",
                            duration_minutes=None,
                            notes="LLM plan generation failed — please reschedule.",
                            track=Track.CARDIO,
                            generation_error=cardio.error or "cardio plan generation failed",
                        )
                        session.add(planned)

        # 6. Finalize plan
        plan.summary = " | ".join(summaries) if summaries else "Weekly training plan"
        plan.raw_llm_output = "\n---\n".join(all_raw_outputs) if all_raw_outputs else None

        await session.commit()
        await session.refresh(plan)

        return plan

    async def generate_post_workout_analysis(
        self,
        session: AsyncSession,
        user_id: int,
        activity_external_id: str,
        force: bool = False,
        *,
        revision_event_id: str | None = None,
    ) -> CoachingInsight:
        """Generate a post-workout analysis for a completed activity.

        The activity is named by its external id, the only name both sides of the health
        seam share. Gathers activity data (through the health module), matches to planned
        session, finds similar activities for trend analysis, calls LLM, stores as
        CoachingInsight, and links to the planned session if found.

        ``revision_event_id`` makes this an **Insight revision**: the earlier insight is
        retained and a new version (revision n+1) is stored, deduplicated by the health
        event id that asked for it, so re-handling the same event changes nothing.

        Returns the saved CoachingInsight.
        """
        existing_rows = (
            (
                await session.execute(
                    select(CoachingInsight)
                    .where(
                        CoachingInsight.user_id == user_id,
                        CoachingInsight.activity_external_id == activity_external_id,
                        CoachingInsight.insight_type == InsightType.POST_WORKOUT,
                    )
                    .order_by(CoachingInsight.revision.desc())
                )
            )
            .scalars()
            .all()
        )
        replaced = False
        revision = 1
        if revision_event_id is not None:
            if any(r.source_event_id == revision_event_id for r in existing_rows):
                raise PipelineSkip(f"Revision for event {revision_event_id} already exists")
            if not existing_rows:
                raise PipelineSkip(
                    f"No post-workout analysis to revise for activity {activity_external_id}"
                )
            replaced = True
            revision = existing_rows[0].revision + 1
        elif existing_rows:
            if force:
                replaced = True
                await session.execute(
                    delete(CoachingInsight).where(
                        CoachingInsight.user_id == user_id,
                        CoachingInsight.activity_external_id == activity_external_id,
                        CoachingInsight.insight_type == InsightType.POST_WORKOUT,
                    )
                )
            else:
                raise PipelineSkip(
                    f"Post-workout analysis already exists for activity {activity_external_id}"
                )

        # Gather context
        activity_dict, gym_details = await get_activity_with_details(
            session, activity_external_id, user_id
        )
        planned_session = await find_matching_planned_session(session, activity_dict, user_id)
        similar = await get_similar_activities(
            session, user_id, activity_dict["sport"], activity_external_id
        )

        # Get health context for the activity date
        import contextlib
        from datetime import datetime as dt

        # The activity's day on the athlete's clock as it was when it started (naive
        # UTC start: a 23:30 local workout is the next UTC day), else today (#227, #288).
        clock = current_clock()
        activity_date = clock.today(self._clock())
        start_time_str = activity_dict.get("start_time")
        if start_time_str:
            with contextlib.suppress(ValueError, TypeError):
                activity_date = clock.local(dt.fromisoformat(start_time_str)).date()
        health_ctx = await get_today_health(session, user_id, activity_date)
        # The workout day's recovery flags (#296): its night and the nights before it.
        flags = await load_recovery_flags(session, user_id, health_ctx, activity_date)
        # Ill or ramping back on the activity's day (#220): light is not a regression.
        life = await life_context_for(
            session, user_id, activity_date, activity_date, today=activity_date
        )

        # Build prompts
        variables = post_workout_variables(
            activity=activity_dict,
            gym_details=gym_details,
            planned_session=planned_session,
            similar_activities=similar,
            health_context=health_ctx,
            life_context=life,
            recovery_flags=flags,
        )
        prompt = await self._serve(Operation.POST_WORKOUT, variables)

        # The week session follows the activity's date, not the run's.
        now = self._clock()
        run = post_workout_run(
            activity_external_id,
            user_id,
            activity_date,
            regenerated_at=now if replaced else None,
        )
        parsed = await self._generate_coach_notes(
            POST_WORKOUT,
            run,
            prompt=prompt,
            variables=variables,
            now=now,
            what="post-workout analysis",
        )

        # Link activity to planned session if found
        if planned_session:
            await link_activity_to_planned_session(
                session,
                user_id,
                activity_external_id,
                planned_session["id"],
                scores=self._scores,
                clock=self._clock,
            )

        return await self._store_insight(
            session,
            user_id,
            InsightType.POST_WORKOUT,
            activity_date,
            parsed,
            prompt,
            activity_external_id=activity_external_id,
            revision=revision,
            source_event_id=revision_event_id,
        )

    async def generate_weekly_recap(
        self,
        session: AsyncSession,
        user_id: int,
        week_start: date,
        force: bool = False,
    ) -> CoachingInsight:
        """Generate a weekly training recap for a completed week.

        Gathers plan adherence, activities, health trends, and mesocycle context,
        calls the LLM, validates the response, stores as CoachingInsight, and logs the prompt.
        The answer is the recap's Coach notes (prompt v5, #242); an answer that still fails
        validation after its retry stores the insight with no notes (``notes_fallback``).

        Returns the saved CoachingInsight.
        """
        if week_start.weekday() != 0:
            raise ValueError("week_start must be a Monday")

        # Check for existing recap for this week
        existing = await session.execute(
            select(CoachingInsight).where(
                CoachingInsight.user_id == user_id,
                CoachingInsight.insight_date == week_start,
                CoachingInsight.insight_type == InsightType.WEEKLY_RECAP,
            )
        )
        replaced = False
        if existing.scalar_one_or_none() is not None:
            if force:
                replaced = True
                await session.execute(
                    delete(CoachingInsight).where(
                        CoachingInsight.user_id == user_id,
                        CoachingInsight.insight_date == week_start,
                        CoachingInsight.insight_type == InsightType.WEEKLY_RECAP,
                    )
                )
            else:
                raise PipelineSkip(f"Weekly recap already exists for week of {week_start}")

        # Gather context. ``today`` bounds an open life context episode (#220).
        today = current_clock().today(self._clock())
        completion = await get_week_completion(session, user_id, week_start, today=today)
        weekly_activities = await get_activities_for_week(session, user_id, week_start)
        health_trends = await get_health_trends(session, user_id, days=7, today=week_start)
        mesocycle_ctx = await get_mesocycle_context(session, user_id)
        routine = await get_active_routine(session, user_id)
        availability = await get_availability_for_week(session, user_id, week_start)
        sport_profiles = await get_sport_profiles(session, user_id)
        weekly_gym_details = await get_gym_details_for_week(session, user_id, week_start)
        gym_history = await get_gym_performance_history(session, user_id, week_start, weeks=3)
        # The week's episodes (#220): low volume while ill is not a performance problem.
        week_end = week_start + timedelta(days=6)
        life = await life_context_for(
            session, user_id, week_start, week_end, today=min(today, week_end)
        )

        # Build prompts
        variables = weekly_recap_variables(
            week_start=week_start,
            plan_adherence=completion,
            weekly_activities=weekly_activities,
            health_trends=health_trends,
            mesocycle_context=mesocycle_ctx,
            routine=routine,
            availability=availability,
            weekly_gym_details=weekly_gym_details,
            gym_history=gym_history,
            sport_profiles=sport_profiles,
            life_context=life,
            strength_minutes=await self._strength_minutes(session, user_id, week_start),
        )
        prompt = await self._serve(Operation.WEEKLY_RECAP, variables)

        # week_start is the recapped week, so the recap joins that week's session.
        now = self._clock()
        # Midnight of the recapped Monday, so a regenerated recap overwrites the ratio.
        self._score_plan_completion(completion, at=score_timestamp(week_start, now))
        run = weekly_recap_run(user_id, week_start, regenerated_at=now if replaced else None)
        parsed = await self._generate_coach_notes(
            WEEKLY_RECAP,
            run,
            prompt=prompt,
            variables=variables,
            now=now,
            what="weekly recap",
        )

        return await self._store_insight(
            session, user_id, InsightType.WEEKLY_RECAP, week_start, parsed, prompt
        )
