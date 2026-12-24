package rotationlab

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestAuctionModelWarning(t *testing.T) {
	input := nativeGearInput(t)
	for _, level := range []string{"trivial", "implementation_not_yet_verified", "using_unverified_values", "implementation_notes", "moderate", "future_level", "severe", "not_yet_implemented"} {
		t.Run(level, func(t *testing.T) {
			payload := strings.Replace(batchReportFixture, `"sim":`, `"logs":[{"level":"`+level+`","message":"private player info"}],"sim":`, 1)
			rows, err := parseSimulationBatch(input, []byte(payload), 3, 100)
			if level == "severe" || level == "not_yet_implemented" {
				if err == nil || rows != nil {
					t.Fatal("unusable model reached scoring")
				}
				return
			}
			if err != nil || len(rows) != 3 {
				t.Fatalf("missing rows: %v", err)
			}
			for _, m := range rows {
				for _, result := range []any{m, measurementResult(input, m, nil, nil)} {
					encoded, err := json.Marshal(result)
					if err != nil || strings.Contains(string(encoded), "private player info") ||
						strings.Contains(string(encoded), `"simcModelWarningV1":true`) != (level != "trivial") {
						t.Fatalf("unexpected model warning for %s", level)
					}
				}
			}
		})
	}
}

func TestAuctionStderrWarning(t *testing.T) {
	for _, text := range []string{"Severe: hidden", "Trivial: ok\r\nNot Yet Implemented: hidden", "Error: bad", strings.Repeat("x", maxSimCOutputBytes)} {
		if _, err := auctionStderrWarning([]byte(text)); err == nil || strings.Contains(err.Error(), "hidden") {
			t.Fatal("unsafe diagnostic")
		}
	}
	if warn, err := auctionStderrWarning([]byte("Trivial: nothing\r\n")); warn || err != nil {
		t.Fatal("unexpected warning")
	}
	if warn, err := auctionStderrWarning([]byte("Trivial: ok\nImplementation Not Yet Verified: item")); !warn || err != nil {
		t.Fatal("missing warning")
	}
}

func TestAuctionProfilesetWarningsSimC(t *testing.T) {
	binary, dir := os.Getenv("GILDRA_ROTATION_SIMC"), os.Getenv("GILDRA_MID2_DIR")
	if binary == "" || dir == "" {
		t.Skip("requires native SimC and MID2")
	}
	input := nativeGearInput(t)
	input.Spec = "assassination-rogue"
	input.Armory = nil
	input.TalentLoadout = ""
	input.Precision = auctionCandidatePrecision
	file := supportedSpecs[input.Spec].ProfileFile
	profile, err := os.ReadFile(filepath.Join(dir, file))
	if err != nil {
		t.Fatal(err)
	}
	var lines []string
	var feet string
	for _, line := range strings.Split(string(profile), "\n") {
		switch {
		case strings.HasPrefix(line, "feet="):
			feet = line
		case strings.HasPrefix(line, "omnium_talents="):
		default:
			lines = append(lines, line)
		}
	}
	if !strings.Contains(feet, "/13767/") {
		t.Fatal("expected Adorned Fang control")
	}
	clean := strings.Replace(feet, "/13767/", "/", 1)
	work := t.TempDir()
	if err := os.WriteFile(filepath.Join(work, file), []byte(strings.Join(lines, "\n")), 0600); err != nil {
		t.Fatal(err)
	}
	e := SimCEngine{binary: binary, auctionBinary: binary, profileDir: work, iterations: 100, timeout: 30 * time.Second}
	for _, order := range [][]string{{clean}, {feet}, {clean, feet}, {feet, clean}} {
		b := simulationBatch{Base: input}
		for _, line := range order {
			b.Candidates = append(b.Candidates, batchCandidate{ownedLines: []string{line}})
		}
		rows, err := e.runPreparedBatch(context.Background(), b, nil)
		if err != nil || len(rows) != len(order) {
			t.Fatalf("native controls: %v", err)
		}
		for _, row := range rows {
			if row.ModelWarning != (len(order) > 1 || order[0] == feet) {
				t.Fatalf("wrong warning for %v", order)
			}
		}
	}
}
