package main

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestTailBoundaries(t *testing.T) {
	for _, trailing := range []bool{false, true} {
		for _, n := range []int{0, 1, 99, 100, 101, 125, 2000} {
			var b strings.Builder
			for i := 0; i < n; i++ {
				if i > 0 {
					b.WriteByte('\n')
				}
				fmt.Fprintf(&b, "f%d|target=pi4|reason=verify", i)
			}
			if trailing && n > 0 {
				b.WriteByte('\n')
			}
			p := filepath.Join(t.TempDir(), "ledger")
			if err := os.WriteFile(p, []byte(b.String()), 0600); err != nil {
				t.Fatal(err)
			}
			f, err := os.Open(p)
			if err != nil {
				t.Fatal(err)
			}
			r, err := tailReader(f)
			if err != nil {
				f.Close()
				t.Fatal(err)
			}
			out, err := inventory("quarantine", r)
			f.Close()
			if err != nil {
				t.Fatal(err)
			}
			want := n
			if want > 100 {
				want = 100
			}
			if len(out.Items) != want {
				t.Fatalf("n=%d trailing=%t got=%d want=%d", n, trailing, len(out.Items), want)
			}
			if n > 0 && out.Items[0]["file"] != fmt.Sprintf("f%d", n-want) {
				t.Fatal("tail selection")
			}
		}
	}
}
func TestReceiptFields(t *testing.T) {
	out, err := inventory("receipts", strings.NewReader("{\"deliveryId\":\"a\",\"file\":\"quoted \\\" ü\",\"state\":\"verified\",\"scanScope\":\"target\",\"secret\":\"omit\"}\n"))
	if err != nil || len(out.Items) != 1 {
		t.Fatal("receipt decode")
	}
	r := out.Items[0]
	if len(r) != 4 || r["file"] != "quoted \" ü" || r["state"] != "verified" || r["scan_scope"] != "target" {
		t.Fatal("receipt fields")
	}
	if _, err := inventory("receipts", strings.NewReader("invalid\n")); err == nil {
		t.Fatal("invalid receipt accepted")
	}
	if _, err := inventory("quarantine", strings.NewReader(strings.Repeat("x", rowLimit+1))); err == nil {
		t.Fatal("oversize accepted")
	}
}
