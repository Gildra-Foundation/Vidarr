package rotationlab

import (
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"strconv"

	"github.com/Gildra-Foundation/Gildra/backend/internal/httpjson"
)

type presetProvider interface {
	RotationPreset(string, string) (RotationPreset, error)
}

type WorkerHandler struct{ engine SimulationEngine }

func NewWorkerHandler(engine SimulationEngine) *WorkerHandler { return &WorkerHandler{engine: engine} }

const roleBuildHeader = "X-Gildra-Farm-Build"
const roleBuild = "12.1.7.71401"
const roleEngineLabel = "SimulationCraft 1210-01 · 8845492"

// A request for a specific DBC cannot silently fall back to the market engine.
func (h *WorkerHandler) farmEngine(w http.ResponseWriter, r *http.Request) SimulationEngine {
	build := r.Header.Get(roleBuildHeader)
	if build == "" {
		return h.engine
	}
	primary, ok := h.engine.(*SimCEngine)
	if !ok || primary.roleEngine == nil || build != roleBuild || len(r.Header.Values(roleBuildHeader)) != 1 {
		writeProblem(w, http.StatusServiceUnavailable, "farm_build_unavailable", "requested farm build is unavailable")
		return nil
	}
	return primary.roleEngine
}

func confirmFarmBuild(w http.ResponseWriter, r *http.Request, label string) bool {
	if r.Header.Get(roleBuildHeader) == "" {
		return true
	}
	if label != roleEngineLabel {
		writeProblem(w, http.StatusServiceUnavailable, "farm_build_mismatch", "unexpected farm revision")
		return false
	}
	w.Header().Set(roleBuildHeader, roleBuild)
	return true
}

func (h *WorkerHandler) Register(mux *http.ServeMux) {
	h.RegisterNativeRoutes(mux, false)
	mux.HandleFunc("GET /v1/wow/rotation/{slug}", h.preset)
	mux.HandleFunc("POST /v1/wow/rotation/simulations", withWorkerTiming(h.simulate))
}

func (h *WorkerHandler) preset(w http.ResponseWriter, r *http.Request) {
	provider, ok := h.engine.(presetProvider)
	if !ok {
		writeProblem(w, http.StatusNotImplemented, "preset_unavailable", "rotation presets are unavailable")
		return
	}
	preset, err := provider.RotationPreset(r.PathValue("slug"), r.URL.Query().Get("locale"))
	if err != nil {
		writeProblem(w, http.StatusNotFound, "preset_not_found", err.Error())
		return
	}
	httpjson.Write(w, http.StatusOK, "public, max-age=300", preset)
}

// RegisterNativeRoutes serves the same engine capabilities in stateless and
// database-backed worker deployments.
func (h *WorkerHandler) RegisterNativeRoutes(mux *http.ServeMux, postgres bool) {
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, _ *http.Request) { h.health(w, postgres) })
	mux.HandleFunc("POST /v1/wow/gear/variants", withWorkerTiming(h.resolveVariants))
	mux.HandleFunc("POST /v1/wow/rotation/simulations/batch", withWorkerTiming(h.simulateBatch))
}

func (h *WorkerHandler) health(w http.ResponseWriter, postgres bool) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	if native, ok := h.engine.(interface{ NativeSimulationConcurrency() int }); ok {
		if capacity := native.NativeSimulationConcurrency(); capacity >= 1 && capacity <= maxSimCConcurrency {
			w.Header().Set("X-Gildra-Simulation-Concurrency", strconv.Itoa(capacity))
		}
	}
	if e, ok := h.engine.(*SimCEngine); ok {
		if e.auctionBinary != "" {
			w.Header().Set("X-Gildra-Auction-Prepare", "1")
		}
		w.Header().Set("X-Gildra-Simulation-Mixed-Slots", "1")
		w.Header().Set("X-Gildra-Simulation-Armor-Probe", "1")
		w.Header().Set("X-Gildra-Simulation-Quick-Probe", "32")
	}
	if _, ok := h.engine.(batchEngine); ok {
		w.Header().Set("X-Gildra-Simulation-Batch", strconv.Itoa(maxSimulationBatch))
		w.Header().Set("X-Gildra-Simulation-Owned-Batch", "1")
	}
	if postgres {
		_, _ = w.Write([]byte(`{"status":"ok","engine":"simulationcraft","storage":"postgres"}`))
		return
	}
	_, _ = w.Write([]byte(`{"status":"ok","engine":"simulationcraft"}`))
}

func (h *WorkerHandler) simulate(w http.ResponseWriter, r *http.Request) {
	// Blizzard specialization payloads can exceed 250 KiB; this internal boundary
	// still enforces a hard cap before decoding.
	r.Body = http.MaxBytesReader(w, r.Body, 1<<20)
	decoder := json.NewDecoder(r.Body)
	decoder.DisallowUnknownFields()
	var input SimulationInput
	if err := decoder.Decode(&input); err != nil {
		writeProblem(w, http.StatusBadRequest, "invalid_request", "invalid simulation request")
		return
	}
	if err := ValidateInput(input); err != nil {
		writeProblem(w, http.StatusBadRequest, "invalid_simulation", err.Error())
		return
	}
	input.marketCombat = r.Header.Get("X-Gildra-Auction-Search") == "1"
	input.auctionWeights = r.Header.Get("X-Gildra-Auction-Weights") == "1"
	if mode := r.Header.Get("X-Gildra-Tank-Profile"); mode != "" {
		if tankActions(mode) == "" || supportedSpecs[input.Spec].Role != "tank" || !isAuctionMeasurement(input) || input.auctionWeights || input.Targets != 1 || r.Header.Get("X-Gildra-Set-Control") != "" {
			writeProblem(w, http.StatusBadRequest, "invalid_tank_profile", "invalid tank profile")
			return
		}
		input.tankProfile = mode
	}
	if seed := r.Header.Get("X-Gildra-Tank-Seed"); seed != "" {
		if input.tankProfile != "mixed" || !validTankSeed(seed) {
			writeProblem(w, http.StatusBadRequest, "invalid_tank_seed", "invalid tank seed")
			return
		}
		input.tankSeed = seed
	}
	if mode := r.Header.Get("X-Gildra-Set-Control"); mode != "" {
		if mode != "midnight-season-2" || input.Armory == nil || !isAuctionMeasurement(input) || input.auctionWeights {
			writeProblem(w, http.StatusBadRequest, "invalid_set_control", "invalid set control")
			return
		}
		input.withoutSeasonSet = true
		w.Header().Set("X-Gildra-Set-Control", mode)
	}
	if r.Header.Get(roleBuildHeader) != "" && (input.tankProfile == "" || input.Armory == nil) {
		writeProblem(w, http.StatusBadRequest, "invalid_tank_profile", "character tank simulation required")
		return
	}
	engine := h.farmEngine(w, r)
	if engine == nil {
		return
	}
	if handleAuctionWarmup(w, r, engine, input) {
		return
	}
	result, err := engine.Simulate(r.Context(), input)
	if err != nil {
		writeWorkerSimulationError(w, err)
		return
	}
	if input.tankSeed != "" {
		w.Header().Set("X-Gildra-Tank-Seed", input.tankSeed)
	}
	if !confirmFarmBuild(w, r, result.Engine) {
		return
	}
	w.Header().Set("X-Gildra-Engine", "simulationcraft")
	httpjson.Write(w, http.StatusCreated, httpjson.PrivateNoStore, result)
}

func (h *WorkerHandler) simulateBatch(w http.ResponseWriter, r *http.Request) {
	engine, ok := h.engine.(batchEngine)
	if !ok {
		writeProblem(w, http.StatusNotImplemented, "batch_unavailable", "native simulation batches are unavailable")
		return
	}
	r.Body = http.MaxBytesReader(w, r.Body, 2<<20)
	decoder := json.NewDecoder(r.Body)
	decoder.DisallowUnknownFields()
	var input simulationBatch
	if err := decoder.Decode(&input); err != nil || decoder.Decode(&struct{}{}) != io.EOF {
		writeProblem(w, http.StatusBadRequest, "invalid_request", "invalid simulation batch")
		return
	}
	input.Base.marketCombat = r.Header.Get("X-Gildra-Auction-Search") == "1"
	results, err := engine.SimulateBatch(r.Context(), input)
	if err != nil {
		writeWorkerSimulationError(w, err)
		return
	}
	if input.MixedSlots {
		w.Header().Set("X-Gildra-Simulation-Mixed-Slots", "1")
	}
	if len(input.Candidates) > 0 && len(input.Candidates[0].OwnedChanges) > 0 {
		w.Header().Set("X-Gildra-Simulation-Owned-Batch", "1")
	}
	w.Header().Set("X-Gildra-Engine", "simulationcraft")
	httpjson.Write(w, http.StatusCreated, httpjson.PrivateNoStore, struct {
		Results []batchMeasurement `json:"results"`
	}{results})
}

func writeWorkerSimulationError(w http.ResponseWriter, err error) {
	if errors.Is(err, errUnsupportedMixedSlots) {
		writeProblem(w, http.StatusUnprocessableEntity, "unsupported_mixed_slots", err.Error())
		return
	}
	if errors.Is(err, errUnsupportedOwnedBatch) {
		writeProblem(w, http.StatusUnprocessableEntity, "unsupported_owned_batch", err.Error())
		return
	}
	if errors.Is(err, errInvalidSimulationBatch) {
		writeProblem(w, http.StatusBadRequest, "invalid_simulation", err.Error())
		return
	}
	if errors.Is(err, ErrUnsupportedCombatModel) {
		writeProblem(w, http.StatusUnprocessableEntity, "unsupported_combat_model", err.Error())
		return
	}
	if errors.Is(err, ErrSimulationBusy) {
		w.Header().Set("Retry-After", "1")
	}
	writeProblem(w, http.StatusServiceUnavailable, "simulation_unavailable", err.Error())
}
