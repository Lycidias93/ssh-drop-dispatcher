// Internal, read-only M1 status decision adapter. No SSH or state writes.
package main

import (
	index "../.."
	"errors"
	"fmt"
	"os"
	"strings"
)

func fail(reason string) {
	fmt.Printf("outcome=%s\nreason=%s\n", index.FailTerminal, reason)
}

func main() {
	args := os.Args[1:]
	if len(args) == 0 {
		fail("invalid_arguments")
		return
	}
	switch args[0] {
	case "plan":
		if len(args) < 6 || len(args) > 69 {
			fail("invalid_arguments")
			return
		}
		rows, err := index.Load(args[1])
		if err != nil {
			// Only a genuinely absent index is equivalent to no evidence.
			// An existing index with a missing/corrupt member fails closed.
			if _, statErr := os.Lstat(args[1]); !errors.Is(statErr, os.ErrNotExist) {
				fail("index_unavailable")
				return
			}
			rows = nil
		}
		p := index.PlanStatus(rows, args[2], args[3], args[4], args[5:])
		fmt.Printf("outcome=%s\nreason=%s\n", p.Outcome, p.Reason)
		if p.Outcome == index.ReadyExact || p.Outcome == index.ReadyAlias {
			fmt.Printf("remote_name=%s\nlegacy_record=%s\nexpected_sha256=%s\ntargets=%s\n", p.RemoteName, p.LegacyRecord, p.ExpectedSHA, strings.Join(p.Targets, ","))
		}
	case "decide":
		if len(args) < 8 || len(args) > 71 {
			fail("invalid_arguments")
			return
		}
		p := index.StatusPlan{Outcome: args[1], RequestedName: args[2], RemoteName: args[3], LegacyRecord: args[4], ExpectedSHA: args[5], Targets: strings.Split(args[6], ",")}
		var proofs []index.FreshProof
		for _, arg := range args[7:] {
			f := strings.Split(arg, "|")
			if len(f) != 4 || (f[1] != "yes" && f[1] != "no") || (f[2] != "yes" && f[2] != "no") {
				fail("invalid_proof")
				return
			}
			proofs = append(proofs, index.FreshProof{Target: f[0], RemoteName: p.RemoteName, SHA: f[3], Done: f[1] == "yes", Quarantined: f[2] == "yes"})
		}
		fmt.Printf("outcome=%s\n", index.DecideStatus(p, proofs))
	default:
		fail("invalid_operation")
	}
}
