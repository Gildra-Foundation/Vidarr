// Offline probe: sequential independent fights from a WoWSims RaidSimRequest.
package main

import (
	"bufio"
	"encoding/json"
	"fmt"
	"os"

	"github.com/wowsims/forever/sim"
	"github.com/wowsims/forever/sim/core"
	"github.com/wowsims/forever/sim/core/proto"
	"google.golang.org/protobuf/encoding/protojson"
)

func run(line []byte) (scores []float64, err error) {
	defer func() {
		if e := recover(); e != nil {
			err = fmt.Errorf("%v", e)
		}
	}()
	req := new(proto.RaidSimRequest)
	if err := protojson.Unmarshal(line, req); err != nil {
		return nil, err
	}
	if req.GetSimOptions().GetIterations() < 1 {
		return nil, fmt.Errorf("positive iterations required")
	}
	req.SimOptions.SaveAllValues = true
	result := core.RunRaidSim(req)
	if e := result.GetError(); e != nil {
		return nil, fmt.Errorf("%s", e.GetMessage())
	}
	scores = result.GetRaidMetrics().GetDps().GetAllValues()
	if len(scores) != int(req.SimOptions.Iterations) {
		return nil, fmt.Errorf("incomplete fight samples: %d", len(scores))
	}
	return scores, nil
}

func main() {
	sim.RegisterAll()
	scanner := bufio.NewScanner(os.Stdin)
	scanner.Buffer(make([]byte, 8192), 8<<20)
	out := json.NewEncoder(os.Stdout)
	for scanner.Scan() {
		scores, err := run(scanner.Bytes())
		if err != nil {
			_ = out.Encode(map[string]string{"error": err.Error()})
		} else {
			_ = out.Encode(map[string]any{"scores": scores})
		}
	}
	if err := scanner.Err(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
