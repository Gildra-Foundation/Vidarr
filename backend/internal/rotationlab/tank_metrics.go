package rotationlab

import (
	"encoding/json"
	"errors"
	"math"
)

type TankMetrics struct {
	Profile    string  `json:"profile"`
	DTPS       float64 `json:"dtps"`
	Healing    float64 `json:"healing"`
	Absorption float64 `json:"absorption"`
	Deaths     int     `json:"deaths"`
	Samples    int     `json:"samples"`
}

func readTankMetrics(payload []byte, profile string) (*TankMetrics, error) {
	type metric struct {
		Mean  float64 `json:"mean"`
		Count int     `json:"count"`
	}
	type stats struct{ DTPS, HPS, APS, Deaths metric }
	var report struct {
		Sim struct {
			Players []struct {
				Role string
				Data stats `json:"collected_data"`
			}
		}
	}
	if err := json.Unmarshal(payload, &report); err != nil {
		return nil, err
	}
	if len(report.Sim.Players) != 1 || report.Sim.Players[0].Role != "tank" {
		return nil, errors.New("missing tank")
	}
	data := report.Sim.Players[0].Data
	if data.DTPS.Count < 2 || data.DTPS.Mean <= 0 || math.IsNaN(data.DTPS.Mean) || data.Deaths.Count > data.DTPS.Count {
		return nil, errors.New("invalid tank measurement")
	}
	return &TankMetrics{profile, data.DTPS.Mean, data.HPS.Mean, data.APS.Mean, data.Deaths.Count, data.DTPS.Count}, nil
}
