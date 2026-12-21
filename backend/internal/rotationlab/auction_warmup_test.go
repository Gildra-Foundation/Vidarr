package rotationlab

import (
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"reflect"
	"strings"
	"testing"
	"time"
)

func TestAuctionWarmScope(t *testing.T) {
	e, err := NewSimCEngine("/bin/true", "", 750)
	if err != nil {
		t.Fatal(err)
	}
	e.auctionBinary = "/bin/false"
	i := SimulationInput{marketCombat: true, auctionWeights: true, ActionListMode: ActionListModeNative, Precision: auctionCandidatePrecision, Spec: "fury-warrior", Targets: 1, FightLengthSeconds: 120, Scenario: "single-target", Armory: &ArmorySnapshot{Profile: json.RawMessage(`{"id":1}`)}}
	owner := strings.Repeat("a", 64)
	key, ok := e.warmKey(owner, i)
	if !ok {
		t.Fatal("not eligible")
	}
	w := e.warmup
	w.key, w.weights, w.expires = key, &auctionStatWeights{}, time.Now().Add(time.Minute)
	for _, other := range []string{"", strings.Repeat("z", 64), strings.Repeat("b", 64)} {
		if k, ok := e.warmKey(other, i); ok && k == key {
			t.Fatal("wrong owner")
		}
	}
	for _, change := range []func(*SimulationInput){
		func(x *SimulationInput) { x.Armory = &ArmorySnapshot{Profile: json.RawMessage(`{"id":2}`)} },
		func(x *SimulationInput) { x.TalentLoadout = "different" },
		func(x *SimulationInput) { x.Precision = auctionFinalistPrecision },
		func(x *SimulationInput) { x.GearChanges = []GearChange{{ItemID: 101}} },
		func(x *SimulationInput) { x.GearChange = &GearChange{} },
		func(x *SimulationInput) { x.FightLengthSeconds = 90 },
		func(x *SimulationInput) { x.Scenario = "execute" },
		func(x *SimulationInput) { x.Targets = 2 },
		func(x *SimulationInput) { x.auctionWeights = false },
		func(x *SimulationInput) { x.marketCombat = false },
		func(x *SimulationInput) { x.withoutSeasonSet = true },
		func(x *SimulationInput) { x.Spec = "augmentation-evoker" },
	} {
		x := i
		change(&x)
		if k, ok := e.warmKey(owner, x); ok && k == key {
			t.Fatalf("cross-context reuse %+v", x)
		}
	}
	if !e.prepareBaseline(context.Background(), key, i) {
		t.Fatal("expected cache hit")
	}
	w.expires = time.Now().Add(-1)
	if _, hit := w.read(key); hit != nil {
		t.Fatal("expired")
	}
	if err := e.acquire(context.Background()); err != nil {
		t.Fatal(err)
	}
	if e.prepareBaseline(context.Background(), key, i) || !w.next.IsZero() {
		t.Fatal("reserved while active")
	}
	e.release()
	if e.prepareBaseline(context.Background(), key, i) || w.next.IsZero() || len(e.limit) != 0 {
		t.Fatal("failure handling")
	}
	if _, hit := w.read(key); hit != nil {
		t.Fatal("published incomplete probes")
	}
}

func TestForegroundInterruptsIdleCalibration(t *testing.T) {
	e, err := NewSimCEngine("/bin/true", "", 750)
	if err != nil {
		t.Fatal(err)
	}
	if err = e.ConfigureRoleEngine("/bin/true"); err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	e.warmup.cancel = cancel
	if err = e.roleEngine.acquire(context.Background()); err != nil {
		t.Fatal(err)
	}
	defer e.roleEngine.release()
	if ctx.Err() == nil {
		t.Fatal("foreground role failed to preempt")
	}
}

func TestAuctionWarmNativeHTTP(t *testing.T) {
	path, exe := os.Getenv("GILDRA_WEIGHTS_ARMORY"), os.Getenv("GILDRA_AUCTION_SIMC")
	if path == "" || exe == "" {
		t.Skip("requires private armory and auction SimC")
	}
	engine, err := NewSimCEngine(os.Getenv("GILDRA_WEIGHTS_SIMC"), "", 750)
	if err != nil {
		t.Fatal(err)
	}
	if err = engine.ConfigureAuctionBinary(exe); err != nil {
		t.Fatal(err)
	}
	mux := http.NewServeMux()
	NewWorkerHandler(engine).Register(mux)
	body, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	run := func(prepare, auction bool) SimulationResult {
		r := httptest.NewRequest("POST", "/v1/wow/rotation/simulations", bytes.NewReader(body))
		r.Header.Set("X-Gildra-Auction-Owner", strings.Repeat("b", 64))
		r.Header.Set("X-Gildra-Auction-Weights", "1")
		if prepare {
			r.Header.Set("X-Gildra-Auction-Prepare", "1")
		}
		if auction {
			r.Header.Set("X-Gildra-Auction-Search", "1")
		}
		w := httptest.NewRecorder()
		start := time.Now()
		mux.ServeHTTP(w, r)
		t.Log("prepare", prepare, "auction", auction, "elapsed", time.Since(start))
		if prepare {
			if w.Code != 204 || w.Header().Get("X-Gildra-Auction-Ready") != "1" {
				t.Fatal(w.Code, "no warmup")
			}
			return SimulationResult{}
		}
		var result SimulationResult
		if w.Code != 201 || json.Unmarshal(w.Body.Bytes(), &result) != nil || result.AuctionWeights == nil {
			t.Fatal(w.Code, "invalid result")
		}
		if auction != (w.Header().Get("X-Gildra-Auction-Reused") == "1") {
			t.Fatal("wrong reuse")
		}
		result.ID = ""
		return result
	}
	original := run(false, false)
	run(true, true)
	run(true, true)
	if !reflect.DeepEqual(original, run(false, true)) {
		t.Fatal("preheated result changed")
	}
}
