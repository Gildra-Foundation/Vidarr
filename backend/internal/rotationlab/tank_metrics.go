package rotationlab

import (
	"encoding/json"
	"errors"
	"math"
	"strings"
)

type TankMetrics struct {
	Profile    string  `json:"profile"`
	DTPS       float64 `json:"dtps"`
	Healing    float64 `json:"healing"`
	Absorption float64 `json:"absorption"`
	Deaths     int     `json:"deaths"`
	Samples    int     `json:"samples"`
}

func readTankMetrics(payload []byte, profile string, input *SimulationInput) (*TankMetrics, error) {
	type metric struct {
		Mean  float64 `json:"mean"`
		Count int     `json:"count"`
	}
	type stats struct {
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
	if len(targets) != 1 || targets[0].Name != "GearTest" || len(targets[0].Stats) != 1 {
		return nil, errors.New("missing enemy")
	}
	hit := targets[0].Stats[0]
	prefix := map[string]string{"magic": "spell_nuke_", "melee": "melee_main_hand_"}[profile]
	// Brewmasters absorb and defer part of a hit, then take Stagger damage.
	actual := hit.Actual.Mean
	for _, source := range report.Sim.Players[0].Stats {
		if source.Name == "stagger" {
			actual += source.Actual.Mean
		}
	}
	if prefix == "" || !strings.HasPrefix(hit.Name, prefix) || hit.Total.Mean <= 0 || math.Abs(actual-data.DTPS.Mean) > 0.001 {
		return nil, errors.New("unverified incoming damage")
	}
	return &TankMetrics{profile, data.DTPS.Mean / data.Duration.Mean, data.HPS.Mean, data.APS.Mean, data.Deaths.Count, data.DTPS.Count}, nil
}
