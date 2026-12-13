package rotationlab

import (
	"encoding/json"
	"errors"
	"math"
	"strings"
)

func validTankSeed(seed string) bool {
	switch seed {
	case "31459", "739391", "2471101", "3241701", "5187329":
		return true
	}
	return false
}

func tankActions(profile string) string {
	const melee = "auto_attack,damage=275000,attack_speed=2"
	const magic = "spell_nuke,damage=375000,cooldown=4"
	switch profile {
	case "melee":
		return melee
	case "magic":
		return magic
	case "mixed":
		return melee + "/" + magic
	}
	return ""
}

type TankMetrics struct {
	DTPSStandardError *float64 `json:"dtpsStandardError,omitempty"`
	Profile           string   `json:"profile"`
	DTPS              float64  `json:"dtps"`
	Healing           float64  `json:"healing"`
	Absorption        float64  `json:"absorption"`
	Deaths            int      `json:"deaths"`
	Samples           int      `json:"samples"`
}

func readTankMetrics(payload []byte, profile string, input *SimulationInput) (*TankMetrics, error) {
	type metric struct {
		Mean  float64 `json:"mean"`
		Count int     `json:"count"`
	}
	type stats struct {
		Rates                  []*float64 `json:"gildra_tank_rates_v1"`
		DTPS, HPS, APS, Deaths metric
		Duration               metric `json:"fight_length"`
	}
	type attack struct {
		Name   string
		Total  metric `json:"total_amount"`
		Actual metric `json:"actual_amount"`
	}
	var report struct {
		Sim struct {
			Targets []struct {
				Name  string
				Stats []attack
			}
			Players []struct {
				Stats []attack
				Gear  map[string]tankItem `json:"gear"`
				Role  string
				Data  stats `json:"collected_data"`
			}
		}
	}
	if err := json.Unmarshal(payload, &report); err != nil {
		return nil, err
	}
	if len(report.Sim.Players) != 1 || report.Sim.Players[0].Role != "tank" {
		return nil, errors.New("missing tank")
	}
	if input != nil {
		if err := confirmTankEquipment(*input, report.Sim.Players[0].Gear); err != nil {
			return nil, err
		}
	}
	data := report.Sim.Players[0].Data
	if data.Duration.Mean <= 0 || data.Duration.Count != data.DTPS.Count || data.DTPS.Count < 2 || data.DTPS.Mean < 0 || math.IsNaN(data.DTPS.Mean) || data.Deaths.Count > data.DTPS.Count {
		return nil, errors.New("invalid tank measurement")
	}
	// This SimC build writes cumulative damage into collected_data.dtps.
	// Check it independently against the enemy, then normalize by fixed time.
	targets := report.Sim.Targets
	if len(targets) != 1 || targets[0].Name != "GearTest" || tankActions(profile) == "" {
		return nil, errors.New("missing enemy")
	}
	expected := map[string]bool{
		"melee_main_hand_": profile != "magic",
		"spell_nuke_":      profile != "melee",
	}
	var actual float64
	for _, hit := range targets[0].Stats {
		matched := false
		for key, pending := range expected {
			if pending && strings.HasPrefix(hit.Name, key) {
				matched = true
				expected[key] = false
				break
			}
		}
		if !matched || hit.Total.Mean <= 0 || hit.Actual.Mean < 0 {
			return nil, errors.New("invalid enemy attack")
		}
		actual += hit.Actual.Mean
	}
	if expected["melee_main_hand_"] || expected["spell_nuke_"] {
		return nil, errors.New("missing enemy attack")
	}
	// Stagger is reported once per player, independently of attack count.
	for _, source := range report.Sim.Players[0].Stats {
		if source.Name == "stagger" {
			actual += source.Actual.Mean
		}
	}
	if math.Abs(actual-data.DTPS.Mean) > 0.001 {
		return nil, errors.New("unverified incoming damage")
	}
	result := &TankMetrics{Profile: profile, DTPS: data.DTPS.Mean / data.Duration.Mean, Healing: data.HPS.Mean, Absorption: data.APS.Mean, Deaths: data.Deaths.Count, Samples: data.DTPS.Count}
	if data.Rates != nil {
		mean, se, err := tankRateStats(data.Rates, result.Samples)
		if err != nil {
			return nil, err
		}
		// A death can end a fight early. In that case the mean of per-fight
		// rates differs from the ratio of total damage and total time.
		if result.Deaths == 0 && math.Abs(mean-result.DTPS) > .001 {
			return nil, errors.New("inconsistent tank rates")
		}
		result.DTPS, result.DTPSStandardError = mean, &se
	}
	return result, nil
}

// Calculate a sample standard error from the exact per-fight DTPS. The
// native report omits the warm-up iteration and may contain genuine zeros.
func tankRateStats(rates []*float64, count int) (float64, float64, error) {
	if count < 2 || len(rates) != count {
		return 0, 0, errors.New("incomplete tank samples")
	}
	var mean, m2 float64
	for i, x := range rates {
		if x == nil || *x < 0 || math.IsNaN(*x) || math.IsInf(*x, 0) {
			return 0, 0, errors.New("invalid tank sample")
		}
		d := *x - mean
		mean += d / float64(i+1)
		m2 += d * (*x - mean)
	}
	se := math.Sqrt(m2 / float64(count-1) / float64(count))
	if math.IsNaN(se) || math.IsInf(se, 0) {
		return 0, 0, errors.New("invalid tank dispersion")
	}
	return mean, se, nil
}
