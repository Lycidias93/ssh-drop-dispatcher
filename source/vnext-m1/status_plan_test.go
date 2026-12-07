package identityindex

import "testing"

func TestStatusPlan(t *testing.T) {
	r := sample(t, "file.zip", a, "pi3", "pi4")
	ts := []string{"pi4", "pi3"}
	cases := []struct {
		name, sha, legacy, want string
		rows                    []Record
		targets                 []string
	}{
		{"file.zip", a, r.LegacyRecord, ReadyExact, []Record{r}, ts},
		{"file (1).zip", a, "file (1).zip|123:456", ReadyAlias, []Record{r}, ts},
		{"file.zip", "", "", ReadyExact, []Record{r}, ts},
		{"file (1).zip", "", "", FailTerminal, []Record{r}, ts},
		{"file.zip", b, r.LegacyRecord, FailSHA, []Record{r}, ts},
		{"file.zip", a, r.LegacyRecord, FailTargets, []Record{r}, []string{"pi3"}},
		{"file.zip", a, "file.zip|1:2", FailTerminal, []Record{r}, ts},
		{"file.zip", a, r.LegacyRecord, ReadyExact, nil, ts},
		{"file.zip", "", "", FailTerminal, nil, ts},
		{"file.zip", a, "other.zip|123:456", FailTerminal, nil, ts},
		{"file.zip", a, "", FailTerminal, nil, ts},
		{"file.zip", "1-2", r.LegacyRecord, FailTerminal, nil, ts},
	}
	for _, c := range cases {
		p := PlanStatus(c.rows, c.name, c.sha, c.legacy, c.targets)
		if p.Outcome != c.want {
			t.Fatalf("%+v: %+v", c, p)
		}
		if p.Outcome == ReadyAlias && p.RemoteName != r.RemoteName {
			t.Fatal("alias must verify actual remote name", p)
		}
	}
	other := sample(t, "file.zip", b, "pi3", "pi4")
	if p := PlanStatus([]Record{r, other}, "file.zip", "", "", ts); p.Outcome != FailSHA {
		t.Fatal(p)
	}
}

func TestStatusTerminalOutcomes(t *testing.T) {
	r := sample(t, "file.zip", a, "pi3", "pi4")
	ts := []string{"pi3", "pi4"}
	exact := PlanStatus([]Record{r}, "file.zip", a, r.LegacyRecord, ts)
	alias := PlanStatus([]Record{r}, "file (1).zip", a, "file (1).zip|123:456", ts)
	good := []FreshProof{{"pi3", "file.zip", a, true, false}, {"pi4", "file.zip", a, true, false}}
	cases := []struct {
		plan   StatusPlan
		proofs []FreshProof
		want   string
	}{
		{exact, good, PassExact},
		{alias, good, PassAlias},
		{exact, []FreshProof{good[0], {"pi4", "file.zip", b, true, false}}, FailSHA},
		{exact, []FreshProof{good[0], {"pi4", "file.zip", a, true, true}}, FailQuarantine},
		{exact, []FreshProof{good[0], {"pi4", "file.zip", "", true, false}}, Pending},
		{exact, []FreshProof{good[0], {"pi4", "file.zip", b, false, false}}, Pending},
		{exact, []FreshProof{good[0], good[0]}, FailTerminal},
		{exact, []FreshProof{good[0], {"pi4", "file (1).zip", a, true, false}}, FailTerminal},
		{exact, good[:1], FailTerminal},
		{statusFailure(FailTargets, "conflict"), nil, FailTargets},
		{statusFailure(FailSHA, "conflict"), nil, FailSHA},
	}
	for _, c := range cases {
		if got := DecideStatus(c.plan, c.proofs); got != c.want {
			t.Fatalf("%+v: %s", c, got)
		}
	}
}
