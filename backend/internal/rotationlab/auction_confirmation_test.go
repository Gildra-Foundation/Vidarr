package rotationlab

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"testing"
)

// Use the repository's offline armory fixture through the real worker endpoint.
func TestAuctionConfirmationLive(t *testing.T) {
	binary := os.Getenv("GILDRA_CONFIRM_SIMC")
	if binary == "" {
		t.Skip("requires pinned offline SimulationCraft")
	}
	engine, err := NewSimCEngine(binary, "", 750)
	if err != nil {
		t.Fatal(err)
	}
	raw, err := os.ReadFile("../../../apps/gear-desktop/tests/fury-profile.json")
	if err != nil {
		t.Fatal(err)
	}
	var input SimulationInput
	if err = json.Unmarshal(raw, &input); err != nil {
		t.Fatal(err)
	}
	input.GearChange = nil
	mux := http.NewServeMux()
	NewWorkerHandler(engine).Register(mux)
	for _, precision := range []string{auctionFinalistPrecision, auctionConfirmPrecision} {
		input.Precision = precision
		for _, change := range [][]GearChange{nil, {{Slot: "finger1", ItemID: 268252, BonusIDs: []int{12854, 13750}, GemIDs: []int{240900}, EnchantID: 7967}}} {
			input.GearChanges = change
			payload, err := json.Marshal(input)
			if err != nil {
				t.Fatal(err)
			}
			req := httptest.NewRequest("POST", "/v1/wow/rotation/simulations", bytes.NewReader(payload))
			req.Header.Set("X-Gildra-Auction-Search", "1")
			req.Header.Set("Content-Type", "application/json")
			w := httptest.NewRecorder()
			mux.ServeHTTP(w, req)
			if w.Code != 201 {
				t.Fatalf("HTTP %d: %s", w.Code, w.Body.String())
			}
			var score SimulationResult
			if err = json.Unmarshal(w.Body.Bytes(), &score); err != nil {
				t.Fatal(err)
			}
			if score.Iterations != engine.iterationBudget(input) || score.DPSMean <= 0 || score.DPSError <= 0 || score.Confidence != 95 {
				t.Fatal("invalid confirmation result")
			}
			t.Logf("%s edits=%d mean=%.2f se=%.2f %s", precision, len(change), score.DPSMean, score.DPSError, w.Header().Get("Server-Timing"))
		}
	}
}
