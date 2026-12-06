package main

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

func TestCore072CollectionPayload(t *testing.T) {
	d := t.TempDir()
	if err := os.Mkdir(filepath.Join(d, "requests"), 0700); err != nil {
		t.Fatal(err)
	}
	rt := runtime{runtimeDir: d}
	p := filepath.Join(d, "requests", "request.json")
	record := target{Name: "fixture", Aliases: "fixture", SSHAlias: "fixture", SSHPort: 22, RemoteDrop: "/fixture", Platform: "linux", Shell: "sh", SCPMode: "default"}
	for _, op := range []string{"preview", "apply"} {
		for _, tc := range []struct {
			name string
			mode json.RawMessage
			ok   bool
		}{
			{"canonical", nil, true}, {"legacy_matching", json.RawMessage(`"` + op + `"`), true},
			{"legacy_wrong", json.RawMessage(`"wrong"`), false},
			{"legacy_opposite", json.RawMessage(`"` + map[string]string{"preview": "apply", "apply": "preview"}[op] + `"`), false},
			{"legacy_null", json.RawMessage(`null`), false},
			{"legacy_empty", json.RawMessage(`""`), false},
			{"legacy_number", json.RawMessage(`1`), false},
		} {
			t.Run(op+"/"+tc.name, func(t *testing.T) {
				b, err := json.Marshal(collectionRequest{Name: "targets", Mode: tc.mode, Records: []target{record}})
				if err != nil {
					t.Fatal(err)
				}
				if err = os.WriteFile(p, b, 0600); err != nil {
					t.Fatal(err)
				}
				_, err = rt.readCollectionRequest(p, op)
				if (err == nil) != tc.ok {
					t.Fatalf("unexpected result: %v", err)
				}
			})
		}
	}
	b, _ := json.Marshal(collectionRequest{Name: "targets", Records: []target{record}})
	if err := os.WriteFile(p, b, 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := rt.readCollectionRequest(p, "invalid"); err == nil {
		t.Fatal("invalid operation accepted")
	}
	if _, err := rt.readCollectionRequest(filepath.Join(d, "outside"), "preview"); err == nil {
		t.Fatal("outside path accepted")
	}
	if err := os.WriteFile(p, append(b, []byte(" {}")...), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := rt.readCollectionRequest(p, "preview"); err == nil {
		t.Fatal("trailing JSON accepted")
	}
}
