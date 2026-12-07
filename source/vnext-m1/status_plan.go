package identityindex

import (
	"reflect"
	"strconv"
)

const (
	ReadyExact     = "READY_EXACT"
	ReadyAlias     = "READY_ALIAS"
	PassExact      = "PASS_EXACT"
	PassAlias      = "PASS_ALIAS_REUSED"
	FailSHA        = "FAIL_SHA_CONFLICT"
	FailTargets    = "FAIL_TARGET_CONFLICT"
	FailQuarantine = "FAIL_QUARANTINED"
	FailTerminal   = "FAIL_TERMINAL_DELIVERY"
	Pending        = "PENDING"
)

// StatusPlan identifies a candidate, not an accepted delivery. ExpectedSHA must
// come from the requested artifact or trusted, previously recorded evidence.
type StatusPlan struct {
	Outcome, Reason, RequestedName, RemoteName, LegacyRecord, ExpectedSHA string
	Targets                                                               []string
}

func statusFailure(outcome, reason string) StatusPlan {
	return StatusPlan{Outcome: outcome, Reason: reason}
}

func validLegacyFor(record, name string) bool {
	m := recordRE.FindStringSubmatch(record)
	if m == nil || m[1] != name || !validName(m[1]) {
		return false
	}
	if _, err := strconv.ParseUint(m[2], 10, 32); err != nil {
		return false
	}
	_, err := strconv.ParseUint(m[3], 10, 64)
	return err == nil
}

// PlanStatus selects exact or alias evidence. For an absent local source with
// no pinned expected digest, only a unique exact recorded name can establish
// expectation; a semantic alias alone cannot prove what the caller requested.
// A legacy record plus independently established SHA can be checked directly,
// but this read-only operation never migrates or publishes historical state.
func PlanStatus(rows []Record, name, expected, legacy string, targets []string) StatusPlan {
	ts, err := targetsOf(targets)
	if err != nil || !validName(name) || !validName(semantic(name)) || len(rows) > maxRecords {
		return statusFailure(FailTerminal, "invalid_request")
	}
	if legacy != "" && (!validLegacyFor(legacy, name) || !hexRE.MatchString(expected)) {
		return statusFailure(FailTerminal, "invalid_legacy_binding")
	}
	if expected == "" {
		for _, r := range rows {
			if r.validate() != nil {
				return statusFailure(FailTerminal, "invalid_index")
			}
			if r.RemoteName != name {
				continue
			}
			if !reflect.DeepEqual(r.Targets, ts) {
				return statusFailure(FailTargets, "recorded_target_conflict")
			}
			if expected != "" && expected != r.SHA {
				return statusFailure(FailSHA, "ambiguous_expected_sha")
			}
			expected = r.SHA
		}
		if expected == "" {
			return statusFailure(FailTerminal, "expected_identity_unavailable")
		}
	}
	if !hexRE.MatchString(expected) {
		return statusFailure(FailTerminal, "invalid_expected_sha")
	}
	kind, r, err := Lookup(rows, name, expected, ts)
	if err != nil {
		return statusFailure(FailTerminal, "invalid_index")
	}
	switch kind {
	case "SHA_CONFLICT":
		return statusFailure(FailSHA, "indexed_sha_conflict")
	case "TARGET_CONFLICT":
		return statusFailure(FailTargets, "indexed_target_conflict")
	case "AMBIGUOUS":
		return statusFailure(FailTerminal, "ambiguous_identity")
	case "MATCH_EXACT", "MATCH_ALIAS":
		if kind == "MATCH_EXACT" && legacy != "" && legacy != r.LegacyRecord {
			return statusFailure(FailTerminal, "inconsistent_legacy_record")
		}
		outcome := ReadyExact
		if kind == "MATCH_ALIAS" {
			outcome = ReadyAlias
		}
		return StatusPlan{outcome, "indexed_candidate", name, r.RemoteName, r.LegacyRecord, expected, ts}
	case "NOT_FOUND":
		if legacy != "" {
			return StatusPlan{ReadyExact, "legacy_candidate", name, name, legacy, expected, ts}
		}
	}
	return statusFailure(FailTerminal, "expected_identity_unavailable")
}

// FreshProof is evidence collected by the trusted service for the selected
// actual remote name. Empty SHA means unavailable; existence alone is not proof.
type FreshProof struct {
	Target, RemoteName, SHA string
	Done, Quarantined       bool
}

// DecideStatus never treats index membership, legacy Done or remote existence
// alone as PASS. Pending is non-terminal and may be retried by bounded wait.
func DecideStatus(plan StatusPlan, proofs []FreshProof) string {
	if plan.Outcome != ReadyExact && plan.Outcome != ReadyAlias {
		switch plan.Outcome {
		case FailSHA, FailTargets, FailQuarantine, FailTerminal:
			return plan.Outcome
		default:
			return FailTerminal
		}
	}
	if !validName(plan.RequestedName) || (plan.Outcome == ReadyExact && plan.RequestedName != plan.RemoteName) || (plan.Outcome == ReadyAlias && (plan.RequestedName == plan.RemoteName || semantic(plan.RequestedName) != semantic(plan.RemoteName))) {
		return FailTerminal
	}
	ts, err := targetsOf(plan.Targets)
	if err != nil || !reflect.DeepEqual(ts, plan.Targets) || !validLegacyFor(plan.LegacyRecord, plan.RemoteName) || !hexRE.MatchString(plan.ExpectedSHA) || len(proofs) != len(ts) {
		return FailTerminal
	}
	by := map[string]FreshProof{}
	for _, p := range proofs {
		if p.RemoteName != plan.RemoteName || !targetRE.MatchString(p.Target) || (p.SHA != "" && !hexRE.MatchString(p.SHA)) {
			return FailTerminal
		}
		if _, exists := by[p.Target]; exists {
			return FailTerminal
		}
		by[p.Target] = p
	}
	for _, t := range ts {
		if _, ok := by[t]; !ok {
			return FailTerminal
		}
	}
	for _, t := range ts {
		if by[t].Quarantined {
			return FailQuarantine
		}
	}
	pending := false
	for _, t := range ts {
		p := by[t]
		if p.Done && p.SHA != "" && p.SHA != plan.ExpectedSHA {
			return FailSHA
		}
		if !p.Done || p.SHA == "" {
			pending = true
		}
	}
	if pending {
		return Pending
	}
	if plan.Outcome == ReadyAlias {
		return PassAlias
	}
	return PassExact
}
