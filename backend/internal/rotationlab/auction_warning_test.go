package rotationlab

import (
	"encoding/json"
	"strings"
	"testing"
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
