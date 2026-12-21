//go:build linux

package rotationlab

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"regexp"
	"strconv"
	"syscall"
	"testing"
	"time"
)

// TestAuctionWorkerReplay measures the actual HTTP handler and SimC subprocess.
// Use a private JSON array of {kind,path,body}. Never log payloads or responses.
func TestAuctionWorkerReplay(t *testing.T) {
	path := os.Getenv("GILDRA_WORKER_CASES")
	if path == "" {
		t.Skip("requires private auction replay and SimC")
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	var cases []struct {
		Kind, Path string
		Body       json.RawMessage
	}
	if err := json.Unmarshal(raw, &cases); err != nil || len(cases) == 0 {
		t.Fatal("invalid replay")
	}
	engine, err := NewSimCEngine(os.Getenv("SIMC_BINARY"), os.Getenv("SIMC_FURY_PROFILE"), 750)
	if err != nil {
		t.Fatal(err)
	}
	mux := http.NewServeMux()
	NewWorkerHandler(engine).Register(mux)
	timing := regexp.MustCompile(`(queue|native);dur=([0-9.]+)`)
	cpu := func() float64 {
		var usage syscall.Rusage
		if err := syscall.Getrusage(syscall.RUSAGE_SELF, &usage); err != nil {
			t.Fatal(err)
		}
		return float64(usage.Utime.Nano()+usage.Stime.Nano()) / 1e6
	}
	for i, job := range cases {
		req := httptest.NewRequest(http.MethodPost, job.Path, bytes.NewReader(job.Body))
		req.Header.Set("Content-Type", "application/json")
		w := httptest.NewRecorder()
		before := cpu()
		start := time.Now()
		mux.ServeHTTP(w, req)
		wall := float64(time.Since(start)) / 1e6
		parent := cpu() - before
		if w.Code/100 != 2 {
			t.Fatalf("case %d: HTTP %d", i, w.Code)
		}
		times := map[string]float64{}
		for _, m := range timing.FindAllStringSubmatch(w.Header().Get("Server-Timing"), -1) {
			ms, err := strconv.ParseFloat(m[2], 64)
			if err != nil {
				t.Fatal(err)
			}
			times[m[1]] = ms
		}
		if times["native"] <= 0 {
			t.Fatalf("case %d: missing native time (cache hit?)", i)
		}
		line, err := json.Marshal(map[string]any{"kind": job.Kind, "parentCPUms": parent,
			"handlerMs": wall - times["queue"] - times["native"], "nativeMs": times["native"],
			"queueMs": times["queue"], "wallMs": wall})
		if err != nil {
			t.Fatal(err)
		}
		t.Logf("worker %s", line)
	}
}
