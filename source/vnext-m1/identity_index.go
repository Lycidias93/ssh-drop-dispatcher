// Package identityindex implements an additive, source-only M1 evidence index.
package identityindex

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"reflect"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"unicode"
	"unicode/utf8"
)

const Schema = "SDD_IDENTITY_INDEX_V2"
const Policy = "v4115"
const maxRecord = 65536
const maxRecords = 4096

var targetRE = regexp.MustCompile(`^[a-z0-9_]{1,32}$`)
var aliasRE = regexp.MustCompile(`^(.*) \([1-9][0-9]*\)(\.[^/]+)$`)
var hexRE = regexp.MustCompile(`^[0-9a-f]{64}$`)
var recordRE = regexp.MustCompile(`^([^|]+)\|([0-9]+):([0-9]+)$`)
var ErrInvalid = errors.New("invalid identity evidence")

type Proof struct {
	Target     string `json:"target"`
	RemoteName string `json:"remoteName"`
	RemoteSHA  string `json:"remoteSha256"`
}

type Record struct {
	Schema       string   `json:"schema"`
	Policy       string   `json:"policy"`
	LegacyRecord string   `json:"legacyRecord"`
	LegacyID     string   `json:"legacyDeliveryId"`
	Semantic     string   `json:"semanticName"`
	RemoteName   string   `json:"remoteName"`
	SHA          string   `json:"sha256"`
	Targets      []string `json:"targets"`
	Proofs       []Proof  `json:"proofs"`
}

func digest(b []byte) string { h := sha256.Sum256(b); return hex.EncodeToString(h[:]) }
func validName(s string) bool {
	if s == "" || s == "." || s == ".." || len(s) > 255 || !utf8.ValidString(s) || strings.ContainsAny(s, "/\\|") {
		return false
	}
	for _, r := range s {
		if unicode.IsControl(r) {
			return false
		}
	}
	return true
}
func semantic(s string) string { return aliasRE.ReplaceAllString(s, "${1}${2}") }
func targetsOf(in []string) ([]string, error) {
	if len(in) == 0 || len(in) > 64 {
		return nil, ErrInvalid
	}
	set := map[string]bool{}
	for _, t := range in {
		t = strings.ToLower(t)
		if !targetRE.MatchString(t) {
			return nil, ErrInvalid
		}
		set[t] = true
	}
	out := make([]string, 0, len(set))
	for t := range set {
		out = append(out, t)
	}
	sort.Strings(out)
	return out, nil
}

// Import requires the exact legacy record plus an independently established
// expected SHA and fresh target-specific proof from the trusted dispatcher.
// A cksum record, a filename, an old marker or remote existence alone is not proof.
// The caller remains responsible for establishing freshness and remote trust.
func Import(legacy, expectedSHA string, targets []string, proofs []Proof) (Record, error) {
	m := recordRE.FindStringSubmatch(legacy)
	if m == nil || !validName(m[1]) || !validName(semantic(m[1])) || !hexRE.MatchString(expectedSHA) {
		return Record{}, ErrInvalid
	}
	if _, err := strconv.ParseUint(m[2], 10, 32); err != nil {
		return Record{}, ErrInvalid
	}
	if _, err := strconv.ParseUint(m[3], 10, 64); err != nil {
		return Record{}, ErrInvalid
	}
	ts, err := targetsOf(targets)
	if err != nil || len(proofs) != len(ts) {
		return Record{}, ErrInvalid
	}
	by := map[string]Proof{}
	for _, p := range proofs {
		if !targetRE.MatchString(p.Target) || p.RemoteName != m[1] || p.RemoteSHA != expectedSHA {
			return Record{}, ErrInvalid
		}
		if _, ok := by[p.Target]; ok {
			return Record{}, ErrInvalid
		}
		by[p.Target] = p
	}
	sorted := make([]Proof, 0, len(ts))
	for _, t := range ts {
		p, ok := by[t]
		if !ok {
			return Record{}, ErrInvalid
		}
		sorted = append(sorted, p)
	}
	return Record{Schema, Policy, legacy, "SDD-" + digest([]byte(legacy))[:16], semantic(m[1]), m[1], expectedSHA, ts, sorted}, nil
}
func (r Record) validate() error {
	rebuilt, err := Import(r.LegacyRecord, r.SHA, r.Targets, r.Proofs)
	if err != nil || !reflect.DeepEqual(rebuilt, r) {
		return ErrInvalid
	}
	return nil
}

// Lookup returns candidates only; never a delivery PASS. The caller must
// reverify the selected remote name on all targets before alias reuse.
func Lookup(rows []Record, name, sha string, targets []string) (string, *Record, error) {
	ts, err := targetsOf(targets)
	if err != nil || !validName(name) || !hexRE.MatchString(sha) || len(rows) > maxRecords {
		return "", nil, ErrInvalid
	}
	var exact, alias *Record
	shaConflict, targetConflict, ambiguous := false, false, false
	for _, r := range rows {
		if err := r.validate(); err != nil {
			return "", nil, err
		}
		if r.Semantic != semantic(name) {
			continue
		}
		if r.SHA != sha {
			shaConflict = true
			continue
		}
		if !reflect.DeepEqual(r.Targets, ts) {
			targetConflict = true
			continue
		}
		candidate := r
		if r.RemoteName == name {
			if exact != nil && !reflect.DeepEqual(*exact, r) {
				ambiguous = true
			}
			exact = &candidate
			continue
		}
		if alias != nil && !reflect.DeepEqual(*alias, r) {
			ambiguous = true
		}
		alias = &candidate
	}
	if shaConflict {
		return "SHA_CONFLICT", nil, nil
	}
	if targetConflict {
		return "TARGET_CONFLICT", nil, nil
	}
	if ambiguous {
		return "AMBIGUOUS", nil, nil
	}
	if exact != nil {
		return "MATCH_EXACT", exact, nil
	}
	if alias != nil {
		return "MATCH_ALIAS", alias, nil
	}
	return "NOT_FOUND", nil, nil
}

func encoded(r Record) ([]byte, error) {
	if err := r.validate(); err != nil {
		return nil, err
	}
	data, err := json.Marshal(r)
	if err != nil {
		return nil, err
	}
	if len(data) > maxRecord {
		return nil, ErrInvalid
	}
	return data, nil
}
func privateDir(dir string) error {
	info, err := os.Lstat(dir)
	if err != nil {
		return err
	}
	if !info.IsDir() || info.Mode().Perm() != 0700 {
		return ErrInvalid
	}
	return nil
}
func readRecord(path string) (Record, []byte, error) {
	var r Record
	before, err := os.Lstat(path)
	if err != nil {
		return r, nil, err
	}
	if !before.Mode().IsRegular() || before.Mode().Perm() != 0600 || before.Size() > maxRecord {
		return r, nil, ErrInvalid
	}
	f, err := os.Open(path)
	if err != nil {
		return r, nil, err
	}
	defer f.Close()
	after, err := f.Stat()
	if err != nil || !os.SameFile(before, after) {
		return r, nil, ErrInvalid
	}
	data, err := io.ReadAll(io.LimitReader(f, maxRecord+1))
	if err != nil || len(data) > maxRecord {
		return r, nil, ErrInvalid
	}
	if err = json.Unmarshal(data, &r); err != nil {
		return r, nil, ErrInvalid
	}
	canonical, err := encoded(r)
	if err != nil || string(canonical) != string(data) || filepath.Base(path) != digest(data)+".json" {
		return r, nil, ErrInvalid
	}
	return r, data, nil
}

// Publish creates immutable content-addressed evidence in a caller-owned,
// trusted private directory. No old DB, receipt, marker or binding is modified.
// Same-directory hard linking is atomic and never replaces an existing record.
func Publish(dir string, r Record) (string, error) {
	data, err := encoded(r)
	if err != nil {
		return "", err
	}
	if err = privateDir(dir); err != nil {
		return "", err
	}
	final := filepath.Join(dir, digest(data)+".json")
	if _, existing, err := readRecord(final); err == nil {
		if string(existing) != string(data) {
			return "", ErrInvalid
		}
		return syncPublished(dir, final)
	} else if !errors.Is(err, os.ErrNotExist) {
		return "", err
	}
	entries, err := directoryEntries(dir)
	if err != nil {
		return "", err
	}
	if len(entries) >= maxRecords {
		return "", fmt.Errorf("index capacity exceeded")
	}
	temp, err := os.CreateTemp(dir, ".pending-")
	if err != nil {
		return "", err
	}
	defer os.Remove(temp.Name())
	_, err = temp.Write(data)
	if err == nil {
		err = temp.Sync()
	}
	closeErr := temp.Close()
	if err != nil {
		return "", err
	}
	if closeErr != nil {
		return "", closeErr
	}
	if err = os.Link(temp.Name(), final); err != nil && !errors.Is(err, os.ErrExist) {
		return "", err
	}
	_, actual, err := readRecord(final)
	if err != nil || string(data) != string(actual) {
		return "", ErrInvalid
	}
	return syncPublished(dir, final)
}

func syncPublished(dir, final string) (string, error) {
	d, err := os.Open(dir)
	if err != nil {
		return "", err
	}
	defer d.Close()
	if err = d.Sync(); err != nil {
		return "", err
	}
	return filepath.Base(final), nil
}

// Load rejects malformed, corrupt, unrecognized or excessive evidence. Orphan
// staging files are ignored, never used as evidence. Writers must serialize
// logical delivery decisions with the existing dispatcher scan lock.
func Load(dir string) ([]Record, error) {
	if err := privateDir(dir); err != nil {
		return nil, err
	}
	entries, err := directoryEntries(dir)
	if err != nil {
		return nil, err
	}
	rows := make([]Record, 0, len(entries))
	for _, e := range entries {
		if strings.HasPrefix(e.Name(), ".pending-") {
			continue
		}
		r, _, err := readRecord(filepath.Join(dir, e.Name()))
		if err != nil {
			return nil, err
		}
		rows = append(rows, r)
	}
	return rows, nil
}

func directoryEntries(dir string) ([]os.DirEntry, error) {
	d, err := os.Open(dir)
	if err != nil {
		return nil, err
	}
	defer d.Close()
	entries, err := d.ReadDir(maxRecords + 1)
	if err != nil && err != io.EOF {
		return nil, err
	}
	if len(entries) > maxRecords {
		return nil, fmt.Errorf("index capacity exceeded")
	}
	return entries, nil
}
