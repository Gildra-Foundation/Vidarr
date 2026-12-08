package main

import (
	"encoding/json"
	"github.com/wowsims/forever/sim"
	"github.com/wowsims/forever/sim/core"
	"os"
)

func main() {
	sim.RegisterAll()
	var ids []int32
	if err := json.NewDecoder(os.Stdin).Decode(&ids); err != nil {
		panic(err)
	}
	results := map[int32]bool{}
	for _, id := range ids {
		results[id] = core.HasItemEffect(id)
	}
	if err := json.NewEncoder(os.Stdout).Encode(results); err != nil {
		panic(err)
	}
}
