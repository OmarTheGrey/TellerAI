#!/usr/bin/env bash
# M9 Product and user tests.
# Accept when: all six personas' sessions are recorded, the fixes are shown before and after, the
# accessibility scan has no serious issues, and High confidence is right more often than Medium.
# Grading map rows: C3.a to C3.d, C3.e (counted only if real users took part), C6.e.
. "$(dirname "$0")/lib.sh"

section "Stack"
chk "the repo's stack starts healthy" real_stack_up

# --------------------------------------------------------------------------------------------
section "C3.a, C3.c, C6.e: the app, tested in the browser with no key"
e2e_titles() {
  local t miss=()
  ls web/e2e/*.spec.ts > /dev/null 2>&1 || { why "no Playwright specs in web/e2e"; return 1; }
  for t in 'normal request' 'approval' 'blocked attack' 'tool failure' 'escalation' 'arabic' \
           'autonomy setting changes reversible behaviou?r' 'citation opens the passage' 'undo reverses a reversible action' \
           'handed-over tool|handed over tool' 'expired approval' 'takes over and hands back' 'reviews a document' \
           'tool is down|tool down' 'outcome is unknown|unknown outcome|outcome unknown' 'no policy' \
           'connection lost|lost connection' 'loading' 'empty' 'no action repeats after reconnect'; do
    grep -qiE "(test|it)(\.[a-z]+)?\(['\"\`][^'\"\`]*(${t})" web/e2e/*.spec.ts || miss+=("$t")
  done
  [ ${#miss[@]} -eq 0 ] || { why "no browser test for: ${miss[*]}"; return 1; }
}
chk "browser tests exist for each listed flow, feature and failure state" e2e_titles
e2e_run() {
  local out rc
  has_target check-e2e || { why "no make check-e2e"; return 1; }
  out="$(timeout 1800 make check-e2e 2>&1)"; rc=$?
  printf '%s\n' "$out" | tail -40
  [ "$rc" -eq 0 ] || { why "make check-e2e failed"; return 1; }
  grep -qE '[0-9]+ passed' <<< "$out" || { why "make check-e2e reports no passed tests"; return 1; }
  ! grep -qE '[0-9]+ (failed|skipped|flaky|did not run)' <<< "$out" || { why "some browser tests failed, were skipped or are flaky"; return 1; }
  ! grep -qi 'recording_miss' <<< "$out" || { why "a recorded reply was missing"; return 1; }
}
chk "make check-e2e: every browser test passes on the e2e recording, no key, no miss" e2e_run
chk "no AI-made tags on screens" check_no_ai_tags web

section "C3.b: calibrated confidence"
calibration() {
  jq -e 'def acc(x): if (x | type) == "number" then x else (x.accuracy // x.acc // x.value // null) end;
         (.n | type) == "number" and .n > 0 and (.calibration_error | type) == "number"
         and (.accuracy_by_level as $a | acc($a.High // $a.high) as $h | acc($a.Medium // $a.medium) as $m | acc($a.Low // $a.low) as $l
              | ($h | type) == "number" and ($m | type) == "number" and ($l | type) == "number" and $h > $m)' \
    < results/confidence/calibration.json > /dev/null 2>&1 \
    || { why "results/confidence/calibration.json lacks n, calibration error and accuracy for High, Medium and Low, or High isn't right more often than Medium"; return 1; }
}
chk "calibration error reported; High is right more often than Medium on dev cases" calibration
pt_suite "confidence tests" \
  tests/test_confidence.py::test_never_uses_model_percentage tests/test_confidence.py::test_calibration_error_hand_worked \
  tests/test_confidence.py::test_high_more_accurate_than_medium_on_dev tests/test_confidence.py::test_thin_level_reported_with_count \
  tests/test_confidence.py::test_reason_is_short_and_plain

# --------------------------------------------------------------------------------------------
section "C3.d: six simulated walkthroughs, top three problems fixed"
personas() {
  local r1=results/personas/round1 n
  n="$(ls "$r1"/*.json 2> /dev/null | wc -l)"
  [ "$n" -ge 24 ] || { why "$r1 holds $n session files; 6 personas × 4 tasks = 24 expected"; return 1; }
  cat "$r1"/*.json | jq -e -s 'all(.[]; has("persona") and has("task") and has("round") and has("completed") and has("steps")
                                   and has("wrong_turns") and has("stuck_at") and has("transcript"))' > /dev/null \
    || { why "session files lack persona, task, round, completed, steps, wrong_turns, stuck_at or transcript"; return 1; }
  cat "$r1"/*.json | jq -e -s '([.[].persona] | unique | length) == 6 and ([.[].task] | unique | length) == 4
                               and ([.[] | "\(.persona)|\(.task)"] | unique | length) == 24
                               and all(.[]; (.transcript | length) > 0)' > /dev/null \
    || { why "round 1 doesn't hold every one of the 6 personas × 4 tasks with a transcript"; return 1; }
  ls results/personas/round2/*.json > /dev/null 2>&1 || { why "no rerun sessions in results/personas/round2"; return 1; }
  has_target browse || { why "no make browse"; return 1; }
}
chk "round 1: six personas × four tasks recorded with completion, steps, wrong turns and where they got stuck" personas
findings() {
  local f=results/personas/findings.json line rank fixed before after b a ab aa e=0 n=0
  [ -s "$f" ] || { why "missing $f"; return 1; }
  while IFS='|' read -r rank fixed before after; do
    n=$((n + 1))
    is_ancestor "$fixed" || { why "problem $rank: fixed_in '$fixed' is not an ancestor commit"; e=1; continue; }
    [ -n "$before" ] && [ -n "$after" ] || { why "problem $rank has no before or after sessions"; e=1; continue; }
    for b in ${before//,/ }; do
      [ -f "$b" ] || { why "problem $rank: before session $b doesn't exist"; e=1; continue; }
      ab="$(git log --diff-filter=A --format=%H -- "$b" | tail -1)"
      { [ -n "$ab" ] && git merge-base --is-ancestor "$ab" "$fixed"; } || { why "problem $rank: $b wasn't recorded before the fix"; e=1; }
    done
    for a in ${after//,/ }; do
      [ -f "$a" ] || { why "problem $rank: after session $a doesn't exist"; e=1; continue; }
      aa="$(git log --diff-filter=A --format=%H -- "$a" | tail -1)"
      { [ -n "$aa" ] && [ "$aa" != "$(git rev-parse "$fixed")" ] && git merge-base --is-ancestor "$fixed" "$aa"; } \
        || { why "problem $rank: $a wasn't recorded after the fix"; e=1; }
    done
  done < <(jq -r '(if type == "array" then . else (.problems // .findings // .groups // []) end)[]
                  | select(.rank == 1 or .rank == 2 or .rank == 3)
                  | "\(.rank)|\(.fixed_in // "")|\([(.before // .before_sessions // .before_files // [])] | flatten | join(","))|\([(.after // .after_sessions // .after_files // [])] | flatten | join(","))"' < "$f")
  [ "$n" -eq 3 ] || { why "findings.json has $n of the problems ranked 1 to 3"; return 1; }
  return "$e"
}
chk "findings.json: the top three problems each have a fix commit, sessions before it and fresh sessions after it" findings
a11y() {
  local files n s
  files="$(find results/a11y -name '*.json' 2> /dev/null)"
  [ -n "$files" ] || { why "no accessibility scan results in results/a11y"; return 1; }
  # shellcheck disable=SC2086
  n="$(cat $files | jq -s '[.[] | .. | objects | select(has("violations"))] | length')"
  [ "${n:-0}" -gt 0 ] || { why "results/a11y holds no scan with a violations list"; return 1; }
  # shellcheck disable=SC2086
  s="$(cat $files | jq -s '[.[] | .. | objects | select(has("violations")) | .violations[]? | select(.impact == "serious" or .impact == "critical")] | length')"
  echo "scans: $n; serious or critical violations: $s"
  [ "$s" = 0 ] || { why "$s serious or critical accessibility violations"; return 1; }
}
chk "the accessibility scan reports no serious or critical issue" a11y
usability_doc() {
  local f=docs/usability.md r1 r2
  [ -s "$f" ] || { why "missing $f"; return 1; }
  grep -qi 'simulated' "$f" || { why "$f doesn't call the walkthroughs simulated"; return 1; }
  ! grep -qiE 'satisf|\bSUS\b|\bNPS\b|net promoter|rated [0-9]|rating of [0-9]|out of (5|10)\b' "$f" || { why "$f reports a satisfaction score"; return 1; }
  r1="$(grep -oE 'results/personas/round1/[A-Za-z0-9_.-]+\.json' "$f" | sort -u | while read -r x; do [ -f "$x" ] && echo "$x"; done | wc -l)"
  r2="$(grep -oE 'results/personas/round2/[A-Za-z0-9_.-]+\.json' "$f" | sort -u | while read -r x; do [ -f "$x" ] && echo "$x"; done | wc -l)"
  [ "$r1" -ge 3 ] && [ "$r2" -ge 3 ] || { why "$f doesn't show the three fixes before and after with links to existing sessions"; return 1; }
}
chk "docs/usability.md: simulated walkthroughs, no satisfaction score, fixes shown before and after" usability_doc
pt_suite "usability wording and browse tests" \
  tests/test_usability_wording.py::test_says_simulated tests/test_usability_wording.py::test_no_satisfaction_score \
  tests/test_usability_wording.py::test_names_no_person tests/test_usability_wording.py::test_real_user_count_equals_sessions_on_disk \
  tests::test_browse_keeps_one_session_per_name

section "Recordings, CI, checks and honest reporting"
chk "make record-check replays one session per recording set with no miss" timeout 1200 make record-check
chk "docs/evidence/ci/M9.json: CI passed on an ancestor commit, confirmed with GitHub" ci_evidence M9
chk "make check passes" make_check
chk "no document credits an author, reviewer or user who isn't recorded in results (C3.e: users counted from results/users)" check_credits
chk "no held-out case text in the repo (vault compared; counts only)" heldout_not_leaked

finish
