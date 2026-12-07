// Internal scan-side evidence publisher. The trusted caller owns the scan lock
// and supplies freshly observed target proofs. This command never performs SSH.
package main

import (
	index "../.."
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"reflect"
	"strings"
)

func publish(args []string) (string, error) {
	if len(args) < 5 || len(args) > 68 {
		return "", errors.New("invalid arguments")
	}
	dir, legacy, expected := args[0], args[1], args[2]
	targets := strings.Split(args[3], ",")
	proofs := make([]index.Proof, 0, len(args)-4)
	for _, arg := range args[4:] {
		f := strings.Split(arg, "|")
		if len(f) != 3 {
			return "", errors.New("invalid proof")
		}
		proofs = append(proofs, index.Proof{Target: f[0], RemoteName: f[1], RemoteSHA: f[2]})
	}
	row, err := index.Import(legacy, expected, targets, proofs)
	if err != nil {
		return "", err
	}
	// The existing dispatcher state parent must be a trusted, real directory.
	// Never create the parent or repair permissions on an existing index.
	parent := filepath.Dir(dir)
	info, err := os.Lstat(parent)
	if err != nil || !info.IsDir() || info.Mode().Perm()&0022 != 0 || filepath.Base(dir) != "identity-index-v2" {
		return "", errors.New("invalid state parent")
	}
	if err = os.Mkdir(dir, 0700); err != nil && !errors.Is(err, os.ErrExist) {
		return "", err
	}
	rows, err := index.Load(dir)
	if err != nil {
		return "", err
	}
	kind, old, err := index.Lookup(rows, row.RemoteName, row.SHA, row.Targets)
	if err != nil {
		return "", err
	}
	switch kind {
	case "NOT_FOUND":
	case "MATCH_EXACT":
		if old == nil || !reflect.DeepEqual(*old, row) {
			return "", errors.New("existing record conflict")
		}
	default:
		// Alias decisions belong to the separate scan reuse gate. In particular,
		// never create a second candidate for an already indexed alias.
		return "", fmt.Errorf("index conflict: %s", kind)
	}
	return index.Publish(dir, row)
}

func main() {
	name, err := publish(os.Args[1:])
	if err != nil {
		fmt.Fprintln(os.Stderr, "scan_publish_failed")
		os.Exit(1)
	}
	fmt.Printf("outcome=PUBLISHED\nrecord=%s\n", name)
}
