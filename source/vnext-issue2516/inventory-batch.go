// SDD read-only bounded inventory decoder. No network or writes.
package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"strings"
)

const rowLimit = 256 * 1024
const tailLimit = 101 * rowLimit

type result struct {
	OK      bool                `json:"ok"`
	Name    string              `json:"name"`
	Columns []string            `json:"columns"`
	Items   []map[string]string `json:"items"`
}

func fallback(s string) string {
	if s == "" {
		return "unknown"
	}
	return s
}
func quarantine(line string) map[string]string {
	parts := strings.Split(line, "|")
	row := map[string]string{"file": parts[0], "target": "unknown", "reason": "unknown"}
	for _, p := range parts[1:] {
		k, v, ok := strings.Cut(p, "=")
		if ok && (k == "target" || k == "reason") {
			row[k] = fallback(v)
		}
	}
	return row
}
func receipt(line string) (map[string]string, error) {
	var r struct {
		ID    string `json:"deliveryId"`
		File  string `json:"file"`
		Final string `json:"finalState"`
		State string `json:"state"`
		Scope string `json:"scanScope"`
	}
	if err := json.Unmarshal([]byte(line), &r); err != nil {
		return nil, fmt.Errorf("invalid receipt record")
	}
	if r.Final == "" {
		r.Final = r.State
	}
	return map[string]string{"delivery_id": fallback(r.ID), "file": fallback(r.File), "state": fallback(r.Final), "scan_scope": fallback(r.Scope)}, nil
}

// Read only the bounded tail at one size snapshot; never scan an old, large ledger.
func tailReader(f *os.File) (io.Reader, error) {
	st, err := f.Stat()
	if err != nil || !st.Mode().IsRegular() {
		return nil, fmt.Errorf("inventory is not regular")
	}
	size := st.Size()
	if size == 0 {
		return strings.NewReader(""), nil
	}
	end := size
	count := 0
	buf := make([]byte, 64*1024)
	for end > 0 {
		start := end - int64(len(buf))
		if start < 0 {
			start = 0
		}
		if size-start > tailLimit {
			start = size - tailLimit
		}
		if start >= end {
			return nil, fmt.Errorf("inventory tail exceeds limit")
		}
		b := buf[:int(end-start)]
		if _, err := f.ReadAt(b, start); err != nil {
			return nil, fmt.Errorf("inventory changed during read")
		}
		for i := len(b) - 1; i >= 0; i-- {
			if b[i] != '\n' || start+int64(i) == size-1 {
				continue
			}
			count++
			if count == 100 {
				off := start + int64(i) + 1
				return io.NewSectionReader(f, off, size-off), nil
			}
		}
		end = start
	}
	return io.NewSectionReader(f, 0, size), nil
}
func splitLine(data []byte, atEOF bool) (int, []byte, error) {
	if i := bytes.IndexByte(data, '\n'); i >= 0 {
		return i + 1, data[:i], nil
	}
	if atEOF && len(data) > 0 {
		return len(data), data, nil
	}
	return 0, nil, nil
}
func inventory(kind string, r io.Reader) (result, error) {
	out := result{OK: true, Name: kind, Items: []map[string]string{}}
	switch kind {
	case "quarantine":
		out.Columns = []string{"file", "target", "reason"}
	case "receipts":
		out.Columns = []string{"delivery_id", "file", "state", "scan_scope"}
	default:
		return out, fmt.Errorf("unsupported inventory")
	}
	scanner := bufio.NewScanner(r)
	scanner.Buffer(make([]byte, 4096), rowLimit)
	scanner.Split(splitLine)
	for scanner.Scan() {
		line := scanner.Text()
		if line == "" {
			continue
		}
		if len(out.Items) >= 100 {
			return out, fmt.Errorf("inventory tail overflow")
		}
		if kind == "quarantine" {
			out.Items = append(out.Items, quarantine(line))
		} else {
			row, err := receipt(line)
			if err != nil {
				return out, err
			}
			out.Items = append(out.Items, row)
		}
	}
	if err := scanner.Err(); err != nil {
		return out, fmt.Errorf("inventory read failed")
	}
	return out, nil
}
func main() {
	if len(os.Args) != 3 {
		fmt.Fprintln(os.Stderr, "invalid inventory arguments")
		os.Exit(64)
	}
	var r io.Reader = strings.NewReader("")
	if os.Args[2] != "/dev/null" {
		f, err := os.Open(os.Args[2])
		if err != nil {
			fmt.Fprintln(os.Stderr, "inventory unavailable")
			os.Exit(69)
		}
		defer f.Close()
		r, err = tailReader(f)
		if err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(65)
		}
	}
	out, err := inventory(os.Args[1], r)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(65)
	}
	if err = json.NewEncoder(os.Stdout).Encode(out); err != nil {
		os.Exit(74)
	}
}
