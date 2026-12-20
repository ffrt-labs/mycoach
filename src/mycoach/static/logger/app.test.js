const test = require("node:test");
const assert = require("node:assert/strict");
const {
    repRangeLowerBound,
    numOrNull,
    toPayload,
    pruneEmptySets,
    hasPerformedSets,
    topSetForExercise,
    resolveExerciseChoice,
    sessionExerciseFromPrescribed,
    sessionExerciseFromRoutine,
    routineDays,
    sessionFromRoutineDay,
    loggableSessions,
    prescribedMeta,
    outstandingSessions,
    nextOpenSession,
    defaultSetValues,
    prescribedForSet,
    lastPerformedFor,
} = require("./app.js");

test("resolveExerciseChoice turns a cached catalogue name into its stable id", () => {
    const choice = resolveExerciseChoice("barbell squat", [
        { id: "Barbell_Squat", name: "Barbell Squat" },
    ]);

    assert.deepEqual(choice, {
        exercise_id: "Barbell_Squat",
        title: "Barbell Squat",
    });
});

test("sessionExerciseFromPrescribed carries stable identity into offline state", () => {
    const exercise = sessionExerciseFromPrescribed({
        exercise_id: "Barbell_Squat",
        name: "Barbell Squat",
        notes: null,
        sets: 3,
        rep_range: "8-10",
        superset_group: null,
    });

    assert.equal(exercise.exercise_id, "Barbell_Squat");
    assert.equal(exercise.title, "Barbell Squat");
});

test("sessionExerciseFromPrescribed carries the coach's numbers onto the phone", () => {
    // The whole reason the picker moved to the week: a routine day had no
    // weights, a prescription does.
    const exercise = sessionExerciseFromPrescribed({
        exercise_id: "Barbell_Squat",
        name: "Barbell Squat",
        sets: 3,
        rep_range: "5",
        target_weight_kg: 82.5,
        target_rpe: 8,
        rest_seconds: 180,
        superset_group: 2,
    });

    assert.equal(exercise.target_weight_kg, 82.5);
    assert.equal(exercise.target_rpe, 8);
    assert.equal(exercise.rest_seconds, 180);
    assert.equal(exercise.target_sets, 3);
    assert.equal(exercise.rep_range, "5");
    assert.equal(exercise.superset_group, 2);
    assert.deepEqual(exercise.sets, []);
});

test("sessionExerciseFromPrescribed nulls the numbers a routine-built session lacks", () => {
    const exercise = sessionExerciseFromPrescribed({
        exercise_id: null,
        name: "Bulgarian. Split Squat",
        sets: 3,
        rep_range: "8-10",
    });

    assert.equal(exercise.exercise_id, null);
    assert.equal(exercise.target_weight_kg, null);
    assert.equal(exercise.target_rpe, null);
    assert.equal(exercise.rest_seconds, null);
    assert.equal(exercise.superset_group, null);
});

test("loggableSessions keeps gym and drops the sports the logger does not log", () => {
    const week = {
        week_start: "2024-06-10",
        sessions: [
            { id: 1, title: "Push", loggable: true },
            { id: 2, title: "Easy Run", loggable: false },
        ],
    };

    assert.deepEqual(loggableSessions(week), [week.sessions[0]]);
});

test("loggableSessions tolerates no cached week at all", () => {
    assert.deepEqual(loggableSessions(null), []);
    assert.deepEqual(loggableSessions({ week_start: "2024-06-10" }), []);
});

test("prescribedMeta says how many exercises carry the coach's weights", () => {
    const meta = prescribedMeta({
        exercises: [
            { name: "Barbell Squat", target_weight_kg: 82.5 },
            { name: "Leg Press", target_weight_kg: 140 },
            { name: "Plank", target_weight_kg: null },
        ],
    });

    assert.equal(meta, "3 exercises · 2 prescribed");
});

test("prescribedMeta marks a routine-built session as carrying no weights", () => {
    const meta = prescribedMeta({ exercises: [{ name: "Barbell Squat", target_weight_kg: null }] });

    assert.equal(meta, "1 exercise · no weights");
});

test("repRangeLowerBound reads the lower bound of a range like '8-10'", () => {
    assert.equal(repRangeLowerBound("8-10"), 8);
});

test("repRangeLowerBound reads a bare number as its own lower bound", () => {
    assert.equal(repRangeLowerBound("12"), 12);
});

test("repRangeLowerBound returns null for empty or unparseable input", () => {
    assert.equal(repRangeLowerBound(""), null);
    assert.equal(repRangeLowerBound(null), null);
    assert.equal(repRangeLowerBound("failure"), null);
});

test("numOrNull parses a numeric string with the given parser", () => {
    assert.equal(numOrNull("82.5", parseFloat), 82.5);
});

test("numOrNull treats an empty string as null, not NaN", () => {
    assert.equal(numOrNull("", parseFloat), null);
});

test("numOrNull treats unparseable input as null", () => {
    assert.equal(numOrNull("abc", parseFloat), null);
});

test("toPayload flattens a session's exercises into one flat sets array", () => {
    const session = {
        id: "s1",
        title: "Push day",
        start_time: "2026-09-01T10:00:00Z",
        end_time: "2026-09-01T11:00:00Z",
        notes: null,
        exercises: [
            {
                exercise_id: "Barbell_Bench_Press_-_Medium_Grip",
                title: "Bench Press",
                notes: null,
                superset_group: null,
                sets: [
                    { weight_kg: 80, reps: 5, rpe: 8, set_type: "normal", prescribed_weight_kg: 80, prescribed_reps: 5 },
                    { weight_kg: 82.5, reps: 4, rpe: null, set_type: "normal" },
                ],
            },
        ],
    };

    const payload = toPayload(session);

    assert.equal(payload.external_id, "s1");
    assert.equal(payload.sport, "gym");
    assert.equal(payload.sets.length, 2);
    assert.deepEqual(payload.sets[0], {
        exercise_id: "Barbell_Bench_Press_-_Medium_Grip",
        exercise_title: "Bench Press",
        exercise_notes: null,
        set_index: 1,
        set_type: "normal",
        superset_id: null,
        weight_kg: 80,
        reps: 5,
        rpe: 8,
        prescribed_weight_kg: 80,
        prescribed_reps: 5,
    });
    assert.equal(payload.sets[1].set_index, 2);
    assert.equal(payload.sets[1].prescribed_weight_kg, null);
});

test("pruneEmptySets drops sets with neither weight nor reps", () => {
    const exercises = [
        {
            title: "Squat",
            sets: [
                { weight_kg: 100, reps: 5 },
                { weight_kg: null, reps: null },
                { weight_kg: null, reps: 3 },
            ],
        },
    ];

    pruneEmptySets(exercises);

    assert.equal(exercises[0].sets.length, 2);
    assert.deepEqual(exercises[0].sets.map((s) => s.reps), [5, 3]);
});

test("hasPerformedSets is false for a session with no sets at all", () => {
    const s = { exercises: [{ title: "Squat", sets: [] }, { title: "Bench", sets: [] }] };
    assert.equal(hasPerformedSets(s), false);
});

test("hasPerformedSets is false when every set has neither weight nor reps (#123's accidental start-and-finish)", () => {
    const s = { exercises: [{ title: "Squat", sets: [{ weight_kg: null, reps: null }] }] };
    assert.equal(hasPerformedSets(s), false);
});

test("hasPerformedSets is true once any set carries weight or reps, warmup or not", () => {
    const s = { exercises: [{ title: "Squat", sets: [{ weight_kg: 60, reps: null, set_type: "warmup" }] }] };
    assert.equal(hasPerformedSets(s), true);
});

test("topSetForExercise picks the heaviest working set", () => {
    const ex = {
        sets: [
            { weight_kg: 80, reps: 8, set_type: "normal" },
            { weight_kg: 100, reps: 3, set_type: "normal" },
            { weight_kg: 90, reps: 5, set_type: "normal" },
        ],
    };
    assert.equal(topSetForExercise(ex), ex.sets[1]);
});

test("topSetForExercise breaks ties in favour of the first set reached", () => {
    const ex = {
        sets: [
            { weight_kg: 100, reps: 5, set_type: "normal" },
            { weight_kg: 100, reps: 4, set_type: "normal" },
        ],
    };
    assert.equal(topSetForExercise(ex), ex.sets[0]);
});

test("topSetForExercise never picks a warmup set", () => {
    const ex = {
        sets: [
            { weight_kg: 120, reps: 5, set_type: "warmup" },
            { weight_kg: 100, reps: 5, set_type: "normal" },
        ],
    };
    assert.equal(topSetForExercise(ex), ex.sets[1]);
});

test("topSetForExercise returns null when every set is a warmup", () => {
    const ex = { sets: [{ weight_kg: 60, reps: 8, set_type: "warmup" }] };
    assert.equal(topSetForExercise(ex), null);
});

test("topSetForExercise returns null with no sets at all", () => {
    assert.equal(topSetForExercise({ sets: [] }), null);
});

test("topSetForExercise treats a bodyweight exercise's first working set as top", () => {
    const ex = {
        sets: [
            { weight_kg: null, reps: 12, set_type: "normal" },
            { weight_kg: null, reps: 10, set_type: "normal" },
        ],
    };
    assert.equal(topSetForExercise(ex), ex.sets[0]);
});

/* The union rule (#69): a prescription is outstanding unless the server says
   it is done or this phone already holds a session answering it. Cancelling a
   session deletes it locally, so the prescription correctly reappears. */
test("outstandingSessions keeps a prescription nothing has answered", () => {
    const week = [{ id: 1, title: "Push", done: false }];

    assert.deepEqual(outstandingSessions(week, []), week);
});

test("outstandingSessions drops a prescription the server has marked done", () => {
    const week = [{ id: 1, title: "Push", done: true }];

    assert.deepEqual(outstandingSessions(week, []), []);
});

test("outstandingSessions drops a prescription a local session already answers", () => {
    const week = [{ id: 1, title: "Push", done: false }];
    const local = [{ id: "uuid-a", planned_session_id: 1 }];

    assert.deepEqual(outstandingSessions(week, local), []);
});

test("outstandingSessions counts an unsynced local session as consumed", () => {
    // The stale `done` flag is the fallback, not the answer: a session lifted
    // in a basement is consumed long before the server hears about it.
    const week = [{ id: 1, title: "Push", done: false }];
    const local = [{ id: "uuid-a", planned_session_id: 1, synced: false }];

    assert.deepEqual(outstandingSessions(week, local), []);
});

test("nextOpenSession pre-selects the earliest open prescription, even a past day's (#218)", () => {
    // Wednesday: Monday's squat was never lifted, so it comes before Friday's pull.
    const week = {
        week_start: "2024-06-10",
        sessions: [
            { id: 1, title: "Squat Day", loggable: true, done: false },
            { id: 2, title: "Easy Run", loggable: false, done: false },
            { id: 3, title: "Pull Day", loggable: true, done: false },
        ],
    };

    assert.equal(nextOpenSession(week, []), week.sessions[0]);
});

test("nextOpenSession skips what the server or a local session already answers", () => {
    const week = {
        week_start: "2024-06-10",
        sessions: [
            { id: 1, title: "Squat Day", loggable: true, done: true },
            { id: 3, title: "Pull Day", loggable: true, done: false },
            { id: 4, title: "Push Day", loggable: true, done: false },
        ],
    };
    const local = [{ id: "uuid-a", planned_session_id: 3 }];

    assert.equal(nextOpenSession(week, local), week.sessions[2]);
});

test("nextOpenSession pre-selects nothing without a prescription to link to", () => {
    const routineWeek = { week_start: "2024-06-10", sessions: [{ id: null, title: "Push", loggable: true, done: false }] };
    const allDone = { week_start: "2024-06-10", sessions: [{ id: 1, title: "Push", loggable: true, done: true }] };

    assert.equal(nextOpenSession(routineWeek, []), null);
    assert.equal(nextOpenSession(allDone, []), null);
    assert.equal(nextOpenSession(null, []), null);
});

test("outstandingSessions keeps a routine-built session, which has no id to consume", () => {
    const week = [{ id: null, title: "Pull", done: false }];
    const local = [{ id: "uuid-a", planned_session_id: null }];

    assert.deepEqual(outstandingSessions(week, local), week);
});

test("outstandingSessions leaves non-gym sessions in — filtering is the caller's job", () => {
    const week = [{ id: 2, title: "Easy Run", done: false, loggable: false }];

    assert.deepEqual(outstandingSessions(week, []), week);
});

test("toPayload forwards the prescription id the session answers", () => {
    const payload = toPayload({
        id: "uuid-a",
        title: "Push",
        start_time: "2024-06-10T09:00:00",
        end_time: "2024-06-10T10:00:00",
        planned_session_id: 7,
        exercises: [],
    });

    assert.equal(payload.planned_session_id, 7);
});

test("toPayload sends a null prescription id for an unprescribed session", () => {
    const payload = toPayload({
        id: "uuid-b",
        title: "Push",
        start_time: "2024-06-10T09:00:00",
        end_time: null,
        exercises: [],
    });

    assert.equal(payload.planned_session_id, null);
});

/* #54: the coach's numbers are the *editable default* of a new set, not a
   placeholder — the first set of a prescribed exercise starts on the target
   weight, later sets carry the previous set forward exactly as before. */
test("defaultSetValues prefills the first set of a prescribed exercise from the coach's numbers", () => {
    const ex = { target_weight_kg: 82.5, rep_range: "5" };

    assert.deepEqual(defaultSetValues(ex, null), { weight_kg: 82.5, reps: 5 });
});

test("defaultSetValues reads the lower bound of a rep range for the first set", () => {
    const ex = { target_weight_kg: null, rep_range: "8-10" };

    assert.deepEqual(defaultSetValues(ex, null), { weight_kg: null, reps: 8 });
});

test("defaultSetValues leaves an ad-hoc exercise's first set blank", () => {
    const ex = { target_weight_kg: null, rep_range: null };

    assert.deepEqual(defaultSetValues(ex, null), { weight_kg: null, reps: null });
});

test("defaultSetValues carries the previous set forward once one exists, ignoring the prescription", () => {
    const ex = { target_weight_kg: 82.5, rep_range: "5" };
    const prev = { weight_kg: 85, reps: 4 };

    assert.deepEqual(defaultSetValues(ex, prev), { weight_kg: 85, reps: 4 });
});

test("defaultSetValues does not resurrect a previous set's blanked-out values", () => {
    const ex = { target_weight_kg: 82.5, rep_range: "5" };
    const prev = { weight_kg: null, reps: null };

    assert.deepEqual(defaultSetValues(ex, prev), { weight_kg: null, reps: null });
});

test("defaultSetValues starts an unprescribed exercise's first set on last session's first working set", () => {
    const ex = { target_weight_kg: null, rep_range: null };
    const last = { sets: [
        { set_index: 0, set_type: "warmup", weight_kg: 40, reps: 10 },
        { set_index: 1, set_type: "normal", weight_kg: 70, reps: 8 },
        { set_index: 2, set_type: "normal", weight_kg: 72.5, reps: 6 },
    ] };

    assert.deepEqual(defaultSetValues(ex, null, last), { weight_kg: 70, reps: 8 });
});

test("defaultSetValues takes a routine's rep range but last session's weight", () => {
    const ex = { target_weight_kg: null, rep_range: "10-12" };
    const last = { sets: [{ set_index: 0, set_type: "normal", weight_kg: 22.5, reps: 12 }] };

    assert.deepEqual(defaultSetValues(ex, null, last), { weight_kg: 22.5, reps: 10 });
});

test("defaultSetValues keeps the coach's target over last session's numbers", () => {
    const ex = { target_weight_kg: 82.5, rep_range: "5" };
    const last = { sets: [{ set_index: 0, set_type: "normal", weight_kg: 80, reps: 5 }] };

    assert.deepEqual(defaultSetValues(ex, null, last), { weight_kg: 82.5, reps: 5 });
});

test("defaultSetValues carries the previous set forward over last session's numbers", () => {
    const ex = { target_weight_kg: null, rep_range: null };
    const last = { sets: [{ set_index: 0, set_type: "normal", weight_kg: 80, reps: 5 }] };

    assert.deepEqual(defaultSetValues(ex, { weight_kg: 85, reps: 4 }, last), { weight_kg: 85, reps: 4 });
});

test("defaultSetValues falls back to a warm-up when last session logged nothing else", () => {
    const ex = { target_weight_kg: null, rep_range: null };
    const last = { sets: [{ set_index: 0, set_type: "warmup", weight_kg: 20, reps: 10 }] };

    assert.deepEqual(defaultSetValues(ex, null, last), { weight_kg: 20, reps: 10 });
});

/* #58 reads this off GymWorkoutDetail (#50) to compare plan against actual —
   it must be captured when the set is logged, not reconstructed later. */
test("prescribedForSet stamps a prescribed exercise's target onto a new set", () => {
    const ex = { target_weight_kg: 82.5, rep_range: "8-10" };

    assert.deepEqual(prescribedForSet(ex), { prescribed_weight_kg: 82.5, prescribed_reps: 8 });
});

test("prescribedForSet leaves an ad-hoc exercise's set unprescribed, not falsely missed", () => {
    const ex = { target_weight_kg: null, rep_range: null };

    assert.deepEqual(prescribedForSet(ex), { prescribed_weight_kg: null, prescribed_reps: null });
});

/* #70 serves last_performed keyed by exercise_id, falling back to title only
   for a custom (null-id) exercise. The grey reference row (#54) reads it here. */
test("lastPerformedFor matches a catalogued exercise by exercise_id", () => {
    const cache = [
        { exercise_id: "Barbell_Squat", title: "Barbell Squat", date: "2026-09-01", sets: [{ weight_kg: 100, reps: 5 }] },
    ];

    assert.deepEqual(lastPerformedFor(cache, { exercise_id: "Barbell_Squat", title: "Squat" }), cache[0]);
});

test("lastPerformedFor matches a custom exercise by title, since it has no exercise_id", () => {
    const cache = [
        { exercise_id: null, title: "Bulgarian. Split Squat", date: "2026-09-01", sets: [{ weight_kg: null, reps: 12 }] },
    ];

    assert.deepEqual(
        lastPerformedFor(cache, { exercise_id: null, title: "Bulgarian. Split Squat" }),
        cache[0]
    );
});

test("lastPerformedFor returns null for an exercise never trained before", () => {
    assert.equal(lastPerformedFor([], { exercise_id: "Barbell_Squat", title: "Barbell Squat" }), null);
});

test("lastPerformedFor never matches a custom exercise's title against a catalogued entry with the same name", () => {
    const cache = [
        { exercise_id: "Barbell_Squat", title: "Barbell Squat", date: "2026-09-01", sets: [] },
    ];

    assert.equal(lastPerformedFor(cache, { exercise_id: null, title: "Barbell Squat" }), null);
});

test("routineDays lists the routine's days in routine order, skipping empty ones", () => {
    const days = routineDays({
        days: [
            { name: "Pull", order_index: 1, exercises: [{ exercise_name: "Row" }] },
            { name: "Rest", order_index: 2, exercises: [] },
            { name: "Push", order_index: 0, exercises: [{ exercise_name: "Bench Press" }] },
        ],
    });

    assert.deepEqual(days.map((d) => d.name), ["Push", "Pull"]);
});

test("routineDays is empty with no active routine", () => {
    // The server answers `null` when no routine is active; the button hides.
    assert.deepEqual(routineDays(null), []);
    assert.deepEqual(routineDays({ days: [] }), []);
});

test("sessionExerciseFromRoutine carries the routine's targets, with no weights", () => {
    const exercise = sessionExerciseFromRoutine({
        exercise_id: "Barbell_Squat",
        exercise_name: "Barbell Squat",
        notes: "Belt on",
        sets: 4,
        rep_range: "5-6",
        superset_group: null,
    });

    assert.deepEqual(exercise, {
        exercise_id: "Barbell_Squat",
        title: "Barbell Squat",
        notes: "Belt on",
        sets: [],
        target_sets: 4,
        rep_range: "5-6",
        superset_group: null,
    });
});

test("sessionFromRoutineDay never claims a prescription", () => {
    // #145/#146: starting from the routine is choosing not to follow the plan.
    const now = new Date("2026-09-26T17:32:00Z");
    const s = sessionFromRoutineDay(
        {
            name: "Squat Day",
            exercises: [
                { exercise_name: "Leg Press", order_index: 1, sets: 3, rep_range: "10-12" },
                { exercise_name: "Barbell Squat", order_index: 0, sets: 4, rep_range: "5-6" },
            ],
        },
        now,
        "abc",
    );

    assert.equal(s.planned_session_id, null);
    assert.equal(s.title, "Squat Day");
    assert.equal(s.start_time, now.toISOString());
    assert.equal(s.synced, false);
    assert.deepEqual(s.exercises.map((e) => e.title), ["Barbell Squat", "Leg Press"]);
});

test("a routine session's payload carries no planned_session_id", () => {
    const s = sessionFromRoutineDay(
        { name: "Push", exercises: [{ exercise_name: "Bench Press", order_index: 0, sets: 3, rep_range: "8" }] },
        new Date("2026-09-26T17:32:00Z"),
        "abc",
    );
    s.exercises[0].sets = [{ set_type: "normal", weight_kg: 60, reps: 8 }];

    const workout = toPayload(s);
    assert.equal(workout.planned_session_id, null);
    assert.equal(workout.sets.length, 1);
});
