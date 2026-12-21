package rotationlab

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"net/http"
	"sync"
	"time"

	"github.com/Gildra-Foundation/Gildra/backend/internal/httpjson"
)

type baselineKey [32]byte

// Local to the engine lifetime. Keep one completed measurement, never an
// armory, player identifier, access token or user-supplied result.
type auctionWarmup struct {
	mu      sync.Mutex
	cancel  context.CancelFunc
	active  baselineKey
	done    chan struct{}
	joined  bool
	next    time.Time
	key     baselineKey
	expires time.Time
	result  batchMeasurement
	weights *auctionStatWeights
}

func (e *SimCEngine) warmKey(owner string, input SimulationInput) (baselineKey, bool) {
	if e.warmup == nil || e.auctionBinary == "" || len(owner) != 64 || !input.marketCombat || !input.auctionWeights ||
		input.tankProfile != "" || input.withoutSeasonSet || !isAuctionMeasurement(input) || input.Precision != auctionCandidatePrecision ||
		input.Armory == nil || input.GearChange != nil || len(input.GearChanges) != 0 || auctionPrimary(input.Spec) == "" {
		return baselineKey{}, false
	}
	if _, err := hex.DecodeString(owner); err != nil {
		return baselineKey{}, false
	}
	raw, err := json.Marshal([]any{owner, e.auctionBinary, input})
	if err != nil {
		return baselineKey{}, false
	}
	return sha256.Sum256(raw), true
}

func (w *auctionWarmup) read(key baselineKey) (batchMeasurement, *auctionStatWeights) {
	w.mu.Lock()
	defer w.mu.Unlock()
	if w.key == key && time.Now().Before(w.expires) {
		return w.result, w.weights
	}
	return batchMeasurement{}, nil
}

// Allow one foreground request to reuse its own already-running calibration.
// The computation already holds a permit and is bounded by the preparation
// timeout. All unrelated requests retain normal foreground preemption.
func (w *auctionWarmup) readOrJoin(ctx context.Context, key baselineKey) (batchMeasurement, *auctionStatWeights) {
	w.mu.Lock()
	if w.key == key && time.Now().Before(w.expires) {
		defer w.mu.Unlock()
		return w.result, w.weights
	}
	done := w.done
	if done == nil || w.active != key || w.joined || ctx.Err() != nil {
		w.mu.Unlock()
		return batchMeasurement{}, nil
	}
	w.joined = true
	w.mu.Unlock()
	select {
	case <-done:
		return w.read(key)
	case <-ctx.Done():
		return batchMeasurement{}, nil
	}
}

// Admission is serialized with the foreground fast path. No speculative waiter
// or extra engine process is allowed. All roles share these same permits.
func (e *SimCEngine) prepareBaseline(ctx context.Context, key baselineKey, input SimulationInput) bool {
	w := e.warmup
	if _, weights := w.read(key); weights != nil {
		return true
	}
	w.mu.Lock()
	now := time.Now()
	if now.Before(w.next) || w.cancel != nil || len(e.limit) != 0 || len(e.waiting) != 0 || ctx.Err() != nil {
		w.mu.Unlock()
		return false
	}
	select {
	case e.limit <- struct{}{}:
	default:
		w.mu.Unlock()
		return false
	}
	ctx, cancel := context.WithTimeout(ctx, 12*time.Second)
	w.cancel = cancel
	w.active, w.done, w.joined = key, make(chan struct{}), false
	w.next = now.Add(30 * time.Second)
	w.mu.Unlock()
	defer func() {
		w.mu.Lock()
		cancel()
		w.cancel = nil
		close(w.done)
		w.done = nil
		e.release()
		w.mu.Unlock()
	}()
	m, weights := e.weightedBaseline(ctx, input)
	w.mu.Lock()
	defer w.mu.Unlock()
	if ctx.Err() != nil || weights == nil || m.Iterations != 100 {
		return false
	}
	w.key, w.result, w.weights = key, m, weights
	w.expires = time.Now().Add(5 * time.Minute)
	return true
}

func handleAuctionWarmup(w http.ResponseWriter, r *http.Request, engine SimulationEngine, input SimulationInput) bool {
	native, ok := engine.(*SimCEngine)
	prepare := r.Header.Get("X-Gildra-Auction-Prepare") == "1"
	if ok && input.auctionWeights {
		if key, eligible := native.warmKey(r.Header.Get("X-Gildra-Auction-Owner"), input); eligible {
			if prepare {
				if native.prepareBaseline(r.Context(), key, input) {
					w.Header().Set("X-Gildra-Auction-Ready", "1")
				}
			} else if m, weights := native.warmup.readOrJoin(r.Context(), key); weights != nil {
				w.Header().Set("X-Gildra-Auction-Reused", "1")
				w.Header().Set("X-Gildra-Engine", "simulationcraft")
				httpjson.Write(w, http.StatusCreated, httpjson.PrivateNoStore, measurementResult(input, m, weights, nil))
				return true
			}
		}
	}
	if prepare {
		w.Header().Set("Cache-Control", "private, no-store")
		w.WriteHeader(http.StatusNoContent)
		return true
	}
	return false
}
