package identityindex

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

var a = strings.Repeat("a", 64)
var b = strings.Repeat("b", 64)

func sample(t *testing.T, name, sha string, targets ...string) Record {
	t.Helper()
	var proofs []Proof
	for _, target := range targets {
		proofs = append(proofs, Proof{target, name, sha})
	}
	r, err := Import(name+"|123:456", sha, targets, proofs)
	if err != nil {
		t.Fatal(err)
	}
	return r
}
func TestImport(t *testing.T) {
	r := sample(t, "target-pi3__build-20261207.zip", a, "pi4", "pi3")
	if r.Semantic != r.RemoteName || !reflect.DeepEqual(r.Targets, []string{"pi3", "pi4"}) || r.LegacyID != "SDD-"+digest([]byte(r.LegacyRecord))[:16] {
		t.Fatal(r)
	}
	for _, p := range []struct {
		name, sha string
		targets   []string
		proofs    []Proof
	}{
		{"file.zip|1:2", a, []string{"pi3"}, nil},
		{"file.zip|1:2", "1-2", []string{"pi3"}, []Proof{{"pi3", "file.zip", "1-2"}}},
		{"file.zip|1:2", a, []string{"pi3", "pi4"}, []Proof{{"pi3", "file.zip", a}}},
		{"file.zip|1:2", a, []string{"pi3"}, []Proof{{"pi3", "file.zip", b}}},
		{"file.zip|1:2", a, []string{"pi3"}, []Proof{{"pi4", "file.zip", a}}},
		{"file.zip|1:2", a, []string{"pi3"}, []Proof{{"pi3", "other.zip", a}}},
		{"../file.zip|1:2", a, []string{"pi3"}, []Proof{{"pi3", "../file.zip", a}}},
		{"file.zip|4294967296:2", a, []string{"pi3"}, []Proof{{"pi3", "file.zip", a}}},
		{"file.zip|1:2", a, []string{"pi3", "pi4"}, []Proof{{"pi3", "file.zip", a}, {"pi3", "file.zip", a}}},
	} {
		if _, err := Import(p.name, p.sha, p.targets, p.proofs); err == nil {
			t.Fatalf("accepted invalid evidence: %+v", p)
		}
	}
}
func TestLookup(t *testing.T) {
	r := sample(t, "file.zip", a, "pi3", "pi4")
	for _, c := range []struct {
		name, sha, want string
		targets         []string
	}{
		{"file.zip", a, "MATCH_EXACT", []string{"pi4", "pi3"}},
		{"file (1).zip", a, "MATCH_ALIAS", []string{"pi3", "pi4"}},
		{"file-1.zip", a, "NOT_FOUND", []string{"pi3", "pi4"}},
		{"file-20261207.zip", a, "NOT_FOUND", []string{"pi3", "pi4"}},
		{"file.zip", b, "SHA_CONFLICT", []string{"pi3", "pi4"}},
		{"file.zip", a, "TARGET_CONFLICT", []string{"pi3"}},
	} {
		got, match, err := Lookup([]Record{r}, c.name, c.sha, c.targets)
		if err != nil || got != c.want || (strings.HasPrefix(got, "MATCH") != (match != nil)) {
			t.Fatalf("%+v: %s %v", c, got, err)
		}
	}
	r2 := sample(t, "file (2).zip", a, "pi3", "pi4")
	if got, _, _ := Lookup([]Record{r, r2}, "file (1).zip", a, []string{"pi3", "pi4"}); got != "AMBIGUOUS" {
		t.Fatal(got)
	}
	r3 := sample(t, "file.zip", b, "pi3", "pi4")
	if got, _, _ := Lookup([]Record{r, r3}, "file.zip", a, []string{"pi3", "pi4"}); got != "SHA_CONFLICT" {
		t.Fatal(got)
	}
	if got, _, _ := Lookup(nil, "file.zip", a, []string{"pi3"}); got != "NOT_FOUND" {
		t.Fatal(got)
	}
}
func TestPublishLoad(t *testing.T) {
	root := t.TempDir()
	dir := filepath.Join(root, "index")
	if err := os.Mkdir(dir, 0700); err != nil {
		t.Fatal(err)
	}
	legacy := filepath.Join(root, "dispatch.done")
	original := []byte("file.zip|123:456|target=pi3\n")
	if err := os.WriteFile(legacy, original, 0600); err != nil {
		t.Fatal(err)
	}
	r := sample(t, "file.zip", a, "pi3")
	id, err := Publish(dir, r)
	if err != nil {
		t.Fatal(err)
	}
	again, err := Publish(dir, r)
	if err != nil || again != id {
		t.Fatal(again, err)
	}
	rows, err := Load(dir)
	if err != nil || len(rows) != 1 || !reflect.DeepEqual(rows[0], r) {
		t.Fatal(rows, err)
	}
	if err = os.WriteFile(filepath.Join(dir, ".pending-interrupted"), []byte("incomplete"), 0600); err != nil {
		t.Fatal(err)
	}
	if rows, err = Load(dir); err != nil || len(rows) != 1 {
		t.Fatal(rows, err)
	}
	if now, err := os.ReadFile(legacy); err != nil || string(now) != string(original) {
		t.Fatal("legacy changed")
	}
	if err = os.WriteFile(filepath.Join(dir, id), []byte("corrupt"), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err = Load(dir); err == nil {
		t.Fatal("corruption accepted")
	}
	if _, err = Publish(dir, r); err == nil {
		t.Fatal("corrupt evidence overwritten")
	}
}
func TestSymlinkAndPermissions(t *testing.T) {
	dir := t.TempDir()
	if err := os.Chmod(dir, 0700); err != nil {
		t.Fatal(err)
	}
	r := sample(t, "file.zip", a, "pi3")
	data, _ := encoded(r)
	path := filepath.Join(dir, digest(data)+".json")
	outside := filepath.Join(t.TempDir(), "outside")
	if err := os.WriteFile(outside, data, 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(outside, path); err != nil {
		t.Fatal(err)
	}
	if _, err := Publish(dir, r); err == nil {
		t.Fatal("symlink accepted")
	}
	if _, err := Load(dir); err == nil {
		t.Fatal("symlink loaded")
	}
	if err := os.Chmod(dir, 0755); err != nil {
		t.Fatal(err)
	}
	if _, err := Load(dir); err == nil {
		t.Fatal("public index accepted")
	}
}

func TestCapacityDoesNotOverwrite(t *testing.T) {
	dir := t.TempDir()
	if err := os.Chmod(dir, 0700); err != nil {
		t.Fatal(err)
	}
	r := sample(t, "file.zip", a, "pi3")
	id, err := Publish(dir, r)
	if err != nil {
		t.Fatal(err)
	}
	for i := 1; i < maxRecords; i++ {
		if err := os.WriteFile(filepath.Join(dir, fmt.Sprintf(".pending-%d", i)), nil, 0600); err != nil {
			t.Fatal(err)
		}
	}
	if again, err := Publish(dir, r); err != nil || again != id {
		t.Fatal("idempotent retry at capacity", err)
	}
	if _, err := Publish(dir, sample(t, "other.zip", a, "pi3")); err == nil {
		t.Fatal("capacity exceeded")
	}
	if rows, err := Load(dir); err != nil || len(rows) != 1 {
		t.Fatal("index became unreadable", err)
	}
}

func TestOversizedRecordDoesNotPoisonIndex(t *testing.T) {
	dir := t.TempDir()
	if err := os.Chmod(dir, 0700); err != nil {
		t.Fatal(err)
	}
	good := sample(t, "file.zip", a, "pi3")
	id, err := Publish(dir, good)
	if err != nil {
		t.Fatal(err)
	}
	var targets []string
	for i := 0; i < 64; i++ {
		targets = append(targets, fmt.Sprintf("target_%02d", i))
	}
	large := sample(t, strings.Repeat("&", 250)+".zip", a, targets...)
	raw, err := json.Marshal(large)
	if err != nil || len(raw) <= maxRecord {
		t.Fatal("fixture must exceed encoded size limit", len(raw), err)
	}
	if _, err := Publish(dir, large); !errors.Is(err, ErrInvalid) {
		t.Fatal("oversized record not rejected", err)
	}
	entries, err := os.ReadDir(dir)
	if err != nil || len(entries) != 1 || entries[0].Name() != id {
		t.Fatal("rejected publication changed index", entries, err)
	}
	rows, err := Load(dir)
	if err != nil || len(rows) != 1 || !reflect.DeepEqual(rows[0], good) {
		t.Fatal("valid index poisoned", rows, err)
	}
	if _, err := Publish(dir, sample(t, "other.zip", a, "pi4")); err != nil {
		t.Fatal("subsequent valid publication failed", err)
	}
}
